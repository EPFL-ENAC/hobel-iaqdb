"""Dimension registry (design §5) and the FROM clause it drives.

A dimension is a key the client groups by. Each one knows which catalog
entity it reads, how a bucket key becomes a filter criterion (`filter_path`)
and what to drill into next. Adding a dimension is one entry here."""

from dataclasses import dataclass
from typing import Any, Callable

from api.models.explore import Dimension
from api.services.ashrae import ASHRAE_ZONES
from api.services.explore.seasons import hemisphere_of, season_of, season_year_of
from fastapi import HTTPException
from sqlalchemy import and_, case, extract, func, or_

# The Köppen-Geiger climate zones of each main group: A tropical, B dry
# (arid and semiarid), C temperate, D continental, E polar.
KOPPEN_GROUPS: dict[str, tuple[str, ...]] = {
    "A": ("Af", "Am", "Aw"),
    "B": ("BWh", "BWk", "BSh", "BSk"),
    "C": ("Csa", "Csb", "Csc", "Cwa", "Cwb", "Cwc", "Cfa", "Cfb", "Cfc"),
    "D": (
        "Dsa", "Dsb", "Dsc", "Dsd",
        "Dwa", "Dwb", "Dwc", "Dwd",
        "Dfa", "Dfb", "Dfc", "Dfd",
    ),  # fmt: skip
    "E": ("ET", "EF"),
}
ZONE_GROUPS = {zone: group for group, zones in KOPPEN_GROUPS.items() for zone in zones}


def climate_group_of(climate_zone: Any) -> Any:
    """The group of a zone, from the mapping; null for a zone outside it
    ("NA", at sea)."""
    return case(ZONE_GROUPS, value=climate_zone)


# The ASHRAE 169 zones of each thermal number, 0 (extremely hot) to 8
# (subarctic) (docs/235-ashrae-climate-zones.md).
ASHRAE_GROUPS: dict[str, tuple[str, ...]] = {
    number: tuple(zone for zone in ASHRAE_ZONES if zone[0] == number)
    for number in "012345678"
}
ASHRAE_ZONE_GROUPS = {
    zone: group for group, zones in ASHRAE_GROUPS.items() for zone in zones
}


def ashrae_group_of(ashrae_zone: Any) -> Any:
    """The thermal number of an ASHRAE zone; null without a zone."""
    return case(ASHRAE_ZONE_GROUPS, value=ashrae_zone)


# The building types of each category, as the data and the contribution form
# spell them, in lower case (#289). A type of no category, known, is "other";
# no type, or "unknown", is in no category. A new spelling lands in "other"
# until it is added here.
BUILDING_CATEGORIES: dict[str, tuple[str, ...]] = {
    "residential": (
        "dwelling",
        "single-family residential",
        "singlefamily residential",
        "multi-family residential",
        "multifamily residential",
        "residential unspecified",
        "multistory apartment building",
        "detached house",
        "row-house",
        "student residence",
    ),
    "school": ("school",),
    "daycare": ("daycare",),
    "office": ("office",),
    "hotel": ("hotel",),
    "outdoor": ("outdoor/non-building",),
}
OTHER_CATEGORY = "other"
TYPE_CATEGORIES = {
    kind: category for category, kinds in BUILDING_CATEGORIES.items() for kind in kinds
}


def building_category_of(building_type: Any) -> Any:
    """The category of a building type; null without a type."""
    kind = func.lower(building_type)
    return case(
        TYPE_CATEGORIES,
        value=kind,
        else_=case(
            (or_(kind.is_(None), kind == "unknown"), None), else_=OTHER_CATEGORY
        ),
    )


@dataclass(frozen=True)
class Bands:
    """Ordered bands of a number, each up to and with its bound: bounds
    (60, 300) make the bands [.., 60], (60, 300] and (300, ..). A band is
    keyed by the bound below it, "0" for the first, so the keys sort as
    numbers. A null number is in no band."""

    bounds: tuple[int, ...]

    @property
    def keys(self) -> list[str]:
        return ["0", *(str(b) for b in self.bounds)]

    def of(self, value: Any) -> Any:
        whens = [(value <= bound, key) for bound, key in zip(self.bounds, self.keys)]
        return case(*whens, (value.isnot(None), self.keys[-1]))

    def clause(self, value: Any, keys: list[str | None]) -> Any:
        """The rows whose number is in one of the bands; None, with no number."""
        unknown = [k for k in keys if k is not None and k not in self.keys]
        if unknown:
            raise HTTPException(
                status_code=422,
                detail=f"unknown bands {unknown}, expected one of {self.keys}",
            )
        clauses = []
        for key in [k for k in keys if k is not None]:
            i = self.keys.index(key)
            parts = []
            if i > 0:
                parts.append(value > self.bounds[i - 1])
            if i < len(self.bounds):
                parts.append(value <= self.bounds[i])
            clauses.append(and_(*parts))
        if None in keys:
            clauses.append(value.is_(None))
        return or_(*clauses)


# Seconds one reading covers: a minute, 5 and 15 minutes, an hour, a day and
# two weeks. Loggers keep exact steps, so a step on a bound is the usual case.
TIME_RESOLUTION = Bands((60, 300, 900, 3600, 86400, 1209600))
# Months of the field campaign: 1, 3, 6, 12 and 24.
STUDY_DURATION = Bands((1, 3, 6, 12, 24))


class Frame:
    """A FROM clause built lazily: entities are joined the first time a
    dimension or a filter needs them, as LEFT OUTER JOINs so a missing
    building or space becomes the `null` bucket."""

    def __init__(
        self,
        root_entity: str,
        root: Any,
        available: dict[str, tuple[Any, Any, tuple[str, ...]]],
        time: Any = None,
        parameter: Any = None,
    ):
        # joins chain on the table; mapped classes stay the column source
        self.select_from = getattr(root, "__table__", root)
        self.available = available
        self.used: dict[str, Any] = {root_entity: root}
        self.time = time
        self.parameter = parameter

    def use(self, entity: str) -> Any:
        if entity in self.used:
            return self.used[entity]
        if entity not in self.available:
            raise HTTPException(
                status_code=422, detail=f"'{entity}' is not reachable from this query"
            )
        target, onclause, dependencies = self.available[entity]
        for dependency in dependencies:
            self.use(dependency)
        self.select_from = self.select_from.outerjoin(target, onclause)
        self.used[entity] = target
        return target

    def time_column(self) -> Any:
        if self.time is None:
            raise HTTPException(
                status_code=422, detail="time dimensions need a measurement query"
            )
        return self.time

    def parameter_column(self) -> Any:
        if self.parameter is None:
            raise HTTPException(
                status_code=422, detail="'parameter' needs a measurement query"
            )
        return self.parameter


@dataclass(frozen=True)
class DimensionSpec:
    key: str
    label: str
    entity: str
    filter_path: str | None
    drill_to: str | None
    kind: str
    column: Callable[[Frame], Any]
    # only meaningful at this grain (hour_of_day needs hourly buckets)
    grain: str | None = None
    # bands: buckets in the order of their keys, as numbers, not by count
    ordered: bool = False

    def describe(self) -> Dimension:
        return Dimension(
            key=self.key,
            label=self.label,
            entity=self.entity,
            filter_path=self.filter_path,
            drill_to=self.drill_to,
            kind=self.kind,
        )


def _category(key, label, entity, attr, filter_path, drill_to) -> DimensionSpec:
    return DimensionSpec(
        key,
        label,
        entity,
        filter_path,
        drill_to,
        "category",
        lambda f: getattr(f.use(entity), attr),
    )


def _band(key, label, entity, attr, step) -> DimensionSpec:
    """A number in bands of `step`, keyed by their lower bound ("250"): for
    histograms, so no filter path (the filters take ranges)."""
    return DimensionSpec(
        key,
        label,
        entity,
        None,
        None,
        "category",
        lambda f: func.floor(getattr(f.use(entity), attr) / step) * step,
    )


def _bands(key, label, entity, attr, bands: Bands, filter_path) -> DimensionSpec:
    """A number in named bands (see `Bands`): the filter at `filter_path`
    takes band keys, see filters.DERIVED_FIELDS and FRAME_FIELDS."""
    return DimensionSpec(
        key,
        label,
        entity,
        filter_path,
        None,
        "category",
        lambda f: bands.of(getattr(f.use(entity), attr)),
        ordered=True,
    )


def _time(key, label, trunc, drill_to) -> DimensionSpec:
    return DimensionSpec(
        key,
        label,
        "time",
        "from",
        drill_to,
        "time",
        lambda f: func.date_trunc(trunc, f.time_column()),
    )


DIMENSIONS: dict[str, DimensionSpec] = {
    d.key: d
    for d in (
        _category("study", "Study", "study", "identifier", "identifier", "dataset"),
        _category("dataset", "Dataset", "dataset", "id", "$dataset.id", None),
        # the data hub map shows the buildings a filter keeps, by their id
        _category("building", "Building", "building", "id", "$building.id", None),
        _category(
            "country", "Country", "building", "country", "$building.country", "region"
        ),
        # first administrative level, from the coordinates (docs/235-region-level.md)
        _category("region", "Region", "building", "region", "$building.region", "city"),
        _category("city", "City", "building", "city", "$building.city", "study"),
        DimensionSpec(
            "climate_group",
            "Climate group",
            "building",
            # no column of the building: see filters.DERIVED_FIELDS
            "$building.climate_group",
            "climate_zone",
            "category",
            lambda f: climate_group_of(f.use("building").climate_zone),
        ),
        _category(
            "climate_zone",
            "Climate zone",
            "building",
            "climate_zone",
            "$building.climate_zone",
            "country",
        ),
        # ASHRAE 169, from the coordinates (docs/235-ashrae-climate-zones.md)
        DimensionSpec(
            "ashrae_group",
            "ASHRAE climate group",
            "building",
            # no column of the building: see filters.DERIVED_FIELDS
            "$building.ashrae_group",
            "ashrae_zone",
            "category",
            lambda f: ashrae_group_of(f.use("building").ashrae_zone),
        ),
        _category(
            "ashrae_zone",
            "ASHRAE climate zone",
            "building",
            "ashrae_zone",
            "$building.ashrae_zone",
            "country",
        ),
        # residential, school, office...: a group of building types (#289)
        DimensionSpec(
            "building_category",
            "Building category",
            "building",
            # no column of the building: see filters.DERIVED_FIELDS
            "$building.building_category",
            "building_type",
            "category",
            lambda f: building_category_of(f.use("building").type),
        ),
        _category(
            "building_type",
            "Building type",
            "building",
            "type",
            "$building.type",
            "country",
        ),
        _category(
            "ventilation",
            "Mechanical ventilation",
            "building",
            "mechanical_ventilation",
            "$building.mechanical_ventilation",
            "ventilation_type",
        ),
        _category(
            "ventilation_type",
            "Ventilation type",
            "space",
            "mechanical_ventilation_type",
            "$space.mechanical_ventilation_type",
            "space_type",
        ),
        _category(
            "outdoor_env",
            "Outdoor environment",
            "building",
            "outdoor_env",
            "$building.outdoor_env",
            None,
        ),
        _category(
            "age_group",
            "Occupant age group",
            "building",
            "age_group",
            "$building.age_group",
            None,
        ),
        _category(
            "socioeconomic_status",
            "Socioeconomic status",
            "building",
            "socioeconomic_status",
            "$building.socioeconomic_status",
            None,
        ),
        _band("altitude_band", "Altitude", "building", "altitude", 250),
        _band(
            "construction_decade",
            "Construction decade",
            "building",
            "construction_year",
            10,
        ),
        _category("space_type", "Space type", "space", "type", "$space.type", None),
        _bands(
            "time_resolution",
            "Time resolution",
            "parameter",
            "time_step",
            TIME_RESOLUTION,
            "$dataset.time_resolution",
        ),
        _bands(
            "study_duration",
            "Study duration",
            "study",
            "duration",
            STUDY_DURATION,
            "study_duration",
        ),
        _category(
            "occupancy", "Occupancy", "space", "occupancy", "$space.occupancy", None
        ),
        _category(
            "air_filtration",
            "Air filtration",
            "space",
            "air_filtration",
            "$space.air_filtration",
            None,
        ),
        _category(
            "instrument_grade",
            "Instrument grade",
            "instrument",
            "equipment_grade_rating",
            "$instrument.equipment_grade_rating",
            None,
        ),
        _category(
            "placement",
            "Sampling location",
            "instrument",
            "placement",
            "$instrument.placement",
            None,
        ),
        DimensionSpec(
            "parameter",
            "Parameter",
            "parameter",
            "parameters",
            None,
            "category",
            lambda f: f.parameter_column(),
        ),
        _time("year", "Year", "year", "month"),
        _time("month", "Month", "month", "day"),
        _time("day", "Day", "day", None),
        DimensionSpec(
            "month_of_year",
            "Month of year",
            "time",
            None,
            None,
            "category",
            lambda f: extract("month", f.time_column()),
        ),
        DimensionSpec(
            "hemisphere",
            "Hemisphere",
            "building",
            None,
            None,
            "category",
            lambda f: hemisphere_of(f.use("building")),
        ),
        DimensionSpec(
            "season",
            "Season",
            "time",
            None,
            None,
            "category",
            lambda f: season_of(f.time_column(), f.use("building")),
        ),
        DimensionSpec(
            "season_year",
            "Season year",
            "time",
            None,
            None,
            "category",
            lambda f: season_year_of(f.time_column()),
        ),
        DimensionSpec(
            "hour_of_day",
            "Hour of day",
            "time",
            None,
            None,
            "category",
            lambda f: extract("hour", f.time_column()),
            grain="hour",
        ),
    )
}


def resolve(keys: list[str], grain: str | None) -> list[DimensionSpec]:
    specs = []
    for key in keys:
        spec = DIMENSIONS.get(key)
        if spec is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"unknown dimension '{key}',"
                    f" expected one of {sorted(DIMENSIONS)}"
                ),
            )
        if spec.grain and spec.grain != grain:
            raise HTTPException(
                status_code=422, detail=f"'{key}' requires grain={spec.grain}"
            )
        if spec.kind == "time" and grain == "space":
            raise HTTPException(
                status_code=422,
                detail=f"'{key}' needs grain day, hour or raw: grain=space"
                " has one mean per space over the whole period",
            )
        specs.append(spec)
    return specs
