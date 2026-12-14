"""`GET /stats/metadata`: group-by over catalog rows."""

from api.models.catalog import Building, Dataset, Instrument, Space, Study
from api.models.explore import Availability, Bucket, ExploreQuery, ExploreResult, Meta
from api.models.measurement import DatasetParameter
from api.services.explore.dimensions import Frame, resolve
from api.services.explore.envelope import (
    check_parameters,
    common_unit,
    finish,
    key_text,
)
from api.services.explore.filters import apply_joined_filter, parse_filter
from api.services.explore.tables import SAMPLE_AVERAGINGS, day_rows, instrument_links
from fastapi import HTTPException
from sqlalchemy import String, and_, func, or_
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

ROOTS = {
    "studies": Study,
    "buildings": Building,
    "spaces": Space,
    "datasets": Dataset,
    "instruments": Instrument,
}
ENTITY_OF = {
    "studies": "study",
    "buildings": "building",
    "spaces": "space",
    "datasets": "dataset",
    "instruments": "instrument",
}
# text that stands for no value: the catalog writes "unknown" when a study did
# not know
NO_VALUE_TEXT = ("", "unknown")
# columns a client never asks the availability of
IDENTITY_FIELDS = {
    "id",
    "identifier",
    "study_id",
    "building_id",
    "dataset_id",
    "folder",
}


def metadata_frame(entity: str, query: ExploreQuery) -> Frame:
    """Join paths from each root entity to the others (study is the hub).
    Instruments join through `instrument_links`: an entity counts for an
    instrument only if it holds readings of that instrument."""
    if entity == "instruments":
        return _instrument_frame(query)
    parameter = (
        DatasetParameter,
        col(DatasetParameter.dataset_id) == col(Dataset.id),
        ("dataset",),
    )
    if entity == "studies":
        available = {
            "building": (Building, col(Building.study_id) == col(Study.id), ()),
            "space": (Space, col(Space.study_id) == col(Study.id), ()),
            "dataset": (Dataset, col(Dataset.study_id) == col(Study.id), ()),
            "parameter": parameter,
        }
    elif entity == "buildings":
        available = {
            "study": (Study, col(Study.id) == col(Building.study_id), ()),
            "space": (Space, col(Space.building_id) == col(Building.id), ()),
            "dataset": (Dataset, col(Dataset.study_id) == col(Building.study_id), ()),
            "parameter": parameter,
        }
    elif entity == "spaces":
        available = {
            "building": (Building, col(Building.id) == col(Space.building_id), ()),
            "study": (Study, col(Study.id) == col(Space.study_id), ()),
            "dataset": (Dataset, col(Dataset.study_id) == col(Space.study_id), ()),
            "parameter": parameter,
        }
    else:
        available = {
            "study": (Study, col(Study.id) == col(Dataset.study_id), ()),
            "building": (Building, col(Building.study_id) == col(Dataset.study_id), ()),
            "space": (Space, col(Space.study_id) == col(Dataset.study_id), ()),
            "parameter": (
                DatasetParameter,
                col(DatasetParameter.dataset_id) == col(Dataset.id),
                (),
            ),
        }
    links = instrument_links()
    own = links.c[f"{ENTITY_OF[entity]}_id"]
    available["instrument_link"] = (links, own == col(ROOTS[entity].id), ())
    available["instrument"] = (
        Instrument,
        col(Instrument.id) == links.c.instrument_id,
        ("instrument_link",),
    )
    frame = Frame(ENTITY_OF[entity], ROOTS[entity], available)
    frame.parameter = None
    return frame


def _instrument_frame(query: ExploreQuery) -> Frame:
    """From an instrument to the study that lists it, and through its readings
    to the datasets, buildings, spaces and pollutants it measured. With a
    range, only its readings within it link it: a series that overlaps the
    range does not count an instrument whose own readings all fall outside."""
    links = instrument_links(query.from_, query.to)
    measured = ("instrument_link",)
    available = {
        "instrument_link": (links, links.c.instrument_id == col(Instrument.id), ()),
        "study": (Study, col(Study.id) == col(Instrument.study_id), ()),
        "dataset": (Dataset, col(Dataset.id) == links.c.dataset_id, measured),
        "building": (Building, col(Building.id) == links.c.building_id, measured),
        "space": (Space, col(Space.id) == links.c.space_id, measured),
        "parameter": (
            DatasetParameter,
            and_(
                col(DatasetParameter.dataset_id) == links.c.dataset_id,
                col(DatasetParameter.parameter) == links.c.parameter,
            ),
            measured,
        ),
    }
    frame = Frame("instrument", Instrument, available)
    frame.parameter = None
    return frame


def is_filled(column):
    """If a field holds a value, it is filled in. NULL, an empty text and the
    text "unknown", in any case, are no value."""
    if isinstance(getattr(column.type, "impl", column.type), String):
        return and_(
            column.isnot(None), func.lower(func.trim(column)).notin_(NO_VALUE_TEXT)
        )
    return column.isnot(None)


def _parameter_column(frame: Frame):
    return col(frame.use("parameter").parameter)


def _measured_within(frame: Frame, statement, query: ExploreQuery):
    """Keep the entities with a dataset measured within [from, to): a
    `dataset_parameter` span overlapping it, as coverage reads it. With
    `parameters` the same row must match, so a pollutant measured outside
    the range does not count.

    A building or space joins `dataset_parameter` on its study only, so
    whenever that row is in the query (a range, `parameters`, a `parameter`
    key), the building or space needs readings of its own in it: a study
    that measured a pollutant in one space does not make its other spaces
    count for it. A dataset with no daily readings of the pollutant, only
    statistics, names no space or building for it: its study's buildings and
    spaces all count, as before."""
    ranged = query.from_ is not None or query.to is not None
    if ranged:
        dp = frame.use("parameter")
        if query.from_:
            statement = statement.where(col(dp.last_at) >= query.from_)
        if query.to:
            statement = statement.where(col(dp.first_at) < query.to)
    if query.entity in ("buildings", "spaces") and "parameter" in frame.used:
        statement = statement.where(_own_readings(frame, query))
    return statement


def _own_readings(frame: Frame, query: ExploreQuery):
    """The condition that the building or space has readings of its own of the
    joined `dataset_parameter` row, within the range, or that the row names no
    building or space at all (`n_buildings`, `n_spaces`: statistics, or
    readings linked to none). An outer join on the distinct triples, not a
    correlated EXISTS: under an OR the planner runs one per row.
    The rows are those of `measurement_day` and of every sample.
    ponytail: one scan of `measurement_day` when no range or `parameters`
    bound it (cached per catalog version); a stored (owner, dataset,
    parameter) table refreshed at load if it gets slow."""
    dp = frame.use("parameter")
    day = day_rows(SAMPLE_AVERAGINGS)
    buildings = query.entity == "buildings"
    owner = day.c.building_id if buildings else day.c.space_id
    own = select(owner.label("owner_id"), day.c.dataset_id, day.c.parameter).distinct()
    if query.from_:
        own = own.where(day.c.day >= query.from_)
    if query.to:
        own = own.where(day.c.day < query.to)
    if query.parameters:
        own = own.where(day.c.parameter.in_(query.parameters))
    own = own.subquery("own_readings")
    frame.available["own_readings"] = (
        own,
        and_(
            own.c.owner_id == ROOTS[query.entity].id,
            own.c.dataset_id == dp.dataset_id,
            own.c.parameter == dp.parameter,
        ),
        ("parameter",),
    )
    own = frame.use("own_readings")
    named = col(dp.n_buildings) if buildings else col(dp.n_spaces)
    return or_(own.c.owner_id.isnot(None), named == 0)


class MetadataService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def query(self, query: ExploreQuery, version: int) -> ExploreResult:
        if query.entity is None:
            raise HTTPException(status_code=422, detail="entity is required")
        agg = query.agg or "count"
        if agg not in ("count", "availability"):
            raise HTTPException(
                status_code=422, detail="agg must be count or availability"
            )
        filter = parse_filter(query.filter)
        parameters = await check_parameters(self.session, query.parameters)
        if agg == "availability":
            buckets, specs = await self._availability(query, filter)
        else:
            buckets, specs = await self._count(query, filter)
        meta = Meta(
            source="metadata",
            agg=agg,
            grain="entity",
            dimensions=[s.key for s in specs],
            parameters=query.parameters,
            unit=common_unit(parameters),
            **{"from": query.from_},
            to=query.to,
            n=0,
            version=version,
        )
        return await finish(
            self.session, query, filter, meta, buckets, specs, SAMPLE_AVERAGINGS
        )

    async def _count(self, query: ExploreQuery, filter: dict):
        specs = resolve(query.by, None)
        frame = metadata_frame(query.entity, query)
        frame.parameter = None
        root = ROOTS[query.entity]
        keys = []
        for spec in specs:
            if spec.key == "parameter":
                keys.append(_parameter_column(frame))
            else:
                keys.append(spec.column(frame))
        statement = select(*keys, func.count(func.distinct(root.id)))
        statement = apply_joined_filter(frame, statement, filter)
        if query.parameters:
            statement = statement.where(_parameter_column(frame).in_(query.parameters))
        statement = _measured_within(frame, statement, query)
        statement = statement.select_from(frame.select_from).group_by(*keys)
        rows = (await self.session.exec(statement)).all()
        buckets = [
            Bucket(key=[key_text(v) for v in row[:-1]], n=int(row[-1])) for row in rows
        ]
        return buckets, specs

    async def _availability(self, query: ExploreQuery, filter: dict):
        if query.by:
            raise HTTPException(status_code=422, detail="availability takes no `by`")
        root = ROOTS[query.entity]
        fields = query.fields or nullable_fields(root)
        unknown = [f for f in fields if f not in root.model_fields]
        if unknown:
            raise HTTPException(status_code=422, detail=f"unknown fields {unknown}")
        frame = metadata_frame(query.entity, query)
        statement = select(
            func.count(func.distinct(root.id)),
            *[
                func.count(func.distinct(root.id)).filter(is_filled(getattr(root, f)))
                for f in fields
            ],
        )
        statement = apply_joined_filter(frame, statement, filter)
        if query.parameters:
            statement = statement.where(_parameter_column(frame).in_(query.parameters))
        statement = _measured_within(frame, statement, query)
        statement = statement.select_from(frame.select_from)
        row = (await self.session.exec(statement)).one()
        total = int(row[0])
        buckets = [
            Bucket(
                key=[field],
                n=int(present),
                availability=Availability(present=int(present), total=total),
            )
            for field, present in zip(fields, row[1:])
        ]
        return buckets, []


def nullable_fields(model) -> list[str]:
    return [
        name
        for name, info in model.model_fields.items()
        if name not in IDENTITY_FIELDS and not info.is_required()
    ]
