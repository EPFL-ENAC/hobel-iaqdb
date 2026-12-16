"""The fact side shared by measurement and relationship queries: which
table a grain reads, the FROM clause around it, the common WHERE clauses and
the raw-grain cap."""

from api.models.catalog import Building, Dataset, Instrument, Space, Study
from api.models.explore import ExploreQuery
from api.models.measurement import DatasetParameter
from api.services.explore.dimensions import Frame
from api.services.explore.filters import (
    apply_criteria,
    apply_dataset_criteria,
    apply_fact_filter,
    criteria_of,
)
from api.services.explore.tables import (
    GRAIN_TABLES,
    SAMPLE_AVERAGINGS,
    WITHOUT_ID_INDEXES,
    day_rows,
    day_sample_bins,
    measurement_day_bin,
    measurement_hour_bin,
    month_rows,
)
from fastapi import HTTPException
from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

# raw readings a single request may scan; above it the client falls back to hour
RAW_CAP = 20_000_000

# catalog entity -> its model and the fact column that holds its id
JOINS = {
    "study": (Study, "study_id"),
    "building": (Building, "building_id"),
    "space": (Space, "space_id"),
    "dataset": (Dataset, "dataset_id"),
    "instrument": (Instrument, "instrument_id"),
}


class Fact:
    """A grain's table with its time and value columns, possibly aliased.

    At grain=day, `samples` adds the samples of these averaging periods to
    `measurement_day` (docs/236-non-continuous-samples.md): `("day",)` for
    the daily values, `SAMPLE_AVERAGINGS` to count every record. Without
    it, the day is the continuous readings only. At grain=month, it adds
    them to `measurement_month` (`month_rows`), for the series of a month."""

    # the entities a row joins: each reading has its own instrument
    entities = ("study", "building", "space", "dataset", "instrument")

    def __init__(
        self, grain: str, alias: str | None = None, samples: tuple[str, ...] = ()
    ):
        table, time, value, n = GRAIN_TABLES[grain]
        # whether a filter goes in as a literal list of ids (filters.py)
        self.indexed = table.name not in WITHOUT_ID_INDEXES
        if samples:
            rows = {"day": day_rows, "month": month_rows}.get(grain)
            if rows is None:
                raise ValueError(f"samples are by day or month, not by {grain}")
            table = rows(samples, alias or f"{grain}_rows")
        elif alias:
            table = table.alias(alias)
        self.grain = grain
        self.table = table
        self.time = self.table.c[time]
        self.value = self.table.c[value]
        # readings behind a row: 1 at raw, the bucket count otherwise
        self.n = self.table.c[n] if n else None
        self.c = self.table.c

    def frame(self) -> Frame:
        t = self.table
        available = {}
        for entity in self.entities:
            model, column = JOINS[entity]
            available[entity] = (model, col(model.id) == t.c[column], ())
        return Frame("fact", t, available, time=self.time, parameter=t.c.parameter)

    def records(self):
        return func.sum(self.n) if self.n is not None else func.count()

    def where(
        self, statement, query: ExploreQuery, filter: dict, parameters: list[str]
    ):
        if parameters:
            statement = statement.where(self.c.parameter.in_(parameters))
        if query.from_:
            statement = statement.where(self.time >= query.from_)
        if query.to:
            statement = statement.where(self.time < query.to)
        if self.grain == "raw" and query.qualifier:
            statement = statement.where(self.c.value_qualifier.in_(query.qualifier))
        return apply_fact_filter(self.table, statement, filter, literal=self.indexed)


def whole_months(query: ExploreQuery) -> bool:
    """Whether the period starts and ends on a month: a monthly table then
    selects the readings of a daily or an hourly one. `to` is exclusive."""
    return all(day is None or day.day == 1 for day in (query.from_, query.to))


class BinFact(Fact):
    """grain=hour from `measurement_hour_bin`, grain=day from
    `measurement_day_bin` (bins.py): the means by series, month and bin. The
    time is the month, so a period must start and end on a month. With
    `samples`, grain=day reads the daily samples in the same bins
    (`day_sample_bins`): `sources` gives both."""

    def __init__(self, grain: str = "hour", samples: bool = False):
        self.grain = grain
        if grain == "hour" and not samples:
            self.table = measurement_hour_bin
            # the means in a bin, hourly or daily
            self.means = self.table.c.hours
        elif grain == "day":
            self.table = day_sample_bins() if samples else measurement_day_bin
            self.means = self.table.c.days
        else:
            raise ValueError(f"no bins by {grain}, samples {samples}")
        self.time = self.table.c.month
        # the means are in bins: `low`, `high` and the sums replace them
        self.value = None
        self.n = self.table.c.n
        self.c = self.table.c
        self.indexed = False

    @staticmethod
    def sources(grain: str) -> list["BinFact"]:
        """The bin facts of a grain: at grain=day, the view and the daily
        samples, as the live query at grain=day reads both."""
        if grain == "day":
            return [BinFact("day"), BinFact("day", samples=True)]
        return [BinFact(grain)]


class SpaceFact(Fact):
    """grain=space: one row per (dataset, space, parameter), the mean of its
    readings over the query period, from `measurement_day` and every sample
    longer than one hour. Long-term references (annual guidelines) compare
    with it. A sample counts as one reading. The period, the parameters and
    the filter apply inside, so `where` adds nothing."""

    # a space mean pools the instruments of the space: no instrument key
    entities = ("study", "building", "space", "dataset")

    def __init__(self, query: ExploreQuery, filter: dict):
        day = Fact("day", samples=SAMPLE_AVERAGINGS)
        keys = (
            day.c.dataset_id,
            day.c.study_id,
            day.c.building_id,
            day.c.space_id,
            day.c.parameter,
        )
        inner = select(
            *keys,
            (func.sum(day.value * day.n) / func.sum(day.n)).label("mean"),
            func.sum(day.n).label("n"),
        )
        inner = day.where(inner, query, filter, query.parameters).group_by(*keys)
        self.grain = "space"
        self.table = inner.subquery("space_mean")
        # no time column: a time dimension is refused by `resolve`
        self.time = None
        self.value = self.table.c.mean
        self.n = self.table.c.n
        self.c = self.table.c

    def where(
        self, statement, query: ExploreQuery, filter: dict, parameters: list[str]
    ):
        return statement


async def check_raw_cap(
    session: AsyncSession, filter: dict, parameters: list[str]
) -> int:
    """Raw readings the filter can reach, from `dataset_parameter`; a
    request above the cap is refused with the count (no silent downgrade)."""
    cap = RAW_CAP
    statement = select(func.coalesce(func.sum(DatasetParameter.n_records), 0)).join(
        Dataset, col(Dataset.id) == col(DatasetParameter.dataset_id)
    )
    if parameters:
        statement = statement.where(col(DatasetParameter.parameter).in_(parameters))
    criteria = criteria_of(filter)
    if "dataset" in criteria:
        statement = apply_dataset_criteria(statement, criteria["dataset"])
    if "study" in criteria:
        statement = statement.join(Study, col(Study.id) == col(Dataset.study_id))
        statement = apply_criteria(statement, Study, criteria["study"])
    matched = int((await session.exec(statement)).one())
    if matched > cap:
        raise HTTPException(
            status_code=422,
            detail=f"grain=raw covers {matched} records, above the cap of {cap};"
            " use grain=hour",
        )
    return matched
