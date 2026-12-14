"""The continuous aggregates, as Core tables for query building only.

They live on their own MetaData so Alembic never tries to create them: the
migration owns them (they are TimescaleDB materialized views)."""

from api.models.measurement import measurement
from sqlalchemy import (
    TIMESTAMP,
    BigInteger,
    Column,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    select,
    union_all,
)

aggregates_metadata = MetaData()


def _aggregate(name: str, bucket: str) -> Table:
    return Table(
        name,
        aggregates_metadata,
        Column("dataset_id", Integer),
        Column("study_id", Integer),
        Column("building_id", Integer),
        Column("space_id", Integer),
        Column("instrument_id", Integer),
        Column("parameter", String),
        Column(bucket, TIMESTAMP),
        Column("n", BigInteger),
        Column("mean", Float),
        Column("min", Float),
        Column("max", Float),
    )


measurement_hour = _aggregate("measurement_hour", "hour")
measurement_day = _aggregate("measurement_day", "day")
# the metric pairs and partners over whole months (relationships.space_grain)
measurement_month = _aggregate("measurement_month", "month")

# the samples longer than one hour, by the day they start
# (docs/236-non-continuous-samples.md): `measurement_hour` and the views on
# it leave them out. `averaging` is `day` up to 25 hours, else `long_term`.
measurement_sample = _aggregate("measurement_sample", "day")
measurement_sample.append_column(Column("averaging", String))
SAMPLE_AVERAGINGS = ("day", "long_term")

# the columns that `measurement_day` and `measurement_sample` share
DAY_COLUMNS = (
    "dataset_id",
    "study_id",
    "building_id",
    "space_id",
    "instrument_id",
    "parameter",
    "day",
    "n",
    "mean",
    "min",
    "max",
)


def day_rows(averagings: tuple[str, ...], name: str = "day_rows"):
    """`measurement_day` and the samples of these averaging periods, in the
    columns of `measurement_day`. A condition on the subquery reaches both
    sides of the UNION ALL."""
    day, sample = measurement_day, measurement_sample
    continuous = select(*(day.c[c] for c in DAY_COLUMNS))
    samples = select(*(sample.c[c] for c in DAY_COLUMNS)).where(
        sample.c.averaging.in_(averagings)
    )
    return union_all(continuous, samples).subquery(name)


# the width of a bin of `measurement_hour_bin`, in the unit of the parameter.
# The migration that creates the view holds the same widths: a change here
# needs a migration that creates the view again.
BIN_WIDTHS = {"co2": 10, "tvoc": 1}

# the hourly means of each series and month, by bin: bin k holds the means in
# (k * width, (k + 1) * width]
measurement_hour_bin = Table(
    "measurement_hour_bin",
    aggregates_metadata,
    Column("dataset_id", Integer),
    Column("study_id", Integer),
    Column("building_id", Integer),
    Column("space_id", Integer),
    Column("instrument_id", Integer),
    Column("parameter", String),
    Column("month", TIMESTAMP),
    Column("bin", Float),
    # hourly means in the bin, and the readings behind them
    Column("hours", BigInteger),
    Column("n", BigInteger),
    # sums of mean * n, of mean and of mean * mean
    Column("weighted", Float),
    Column("total", Float),
    Column("squares", Float),
    # the lowest and the highest hourly mean in the bin
    Column("low", Float),
    Column("high", Float),
)

# the views without an index on the id columns (create_group_indexes =
# false): a filter reaches them as a subquery, because there a literal list of
# ids only adds planning time (filters.apply_fact_filter)
WITHOUT_ID_INDEXES = frozenset({"measurement_hour_bin", "measurement_month"})

# the continuous aggregates, in the order of their refresh: a view after the
# view it reads. `measurement_month` before `measurement_hour_bin`: the bin
# path reads the sample of each group from `measurement_month`, so during a
# refresh that view has every series of the bin view (measurements._binned)
CONTINUOUS_AGGREGATES = (
    "measurement_hour",
    "measurement_day",
    "measurement_month",
    "measurement_hour_bin",
    "measurement_sample",
)

# grain -> (table, time column name, value column name, count column or None)
GRAIN_TABLES = {
    "month": (measurement_month, "month", "mean", "n"),
    "day": (measurement_day, "day", "mean", "n"),
    "hour": (measurement_hour, "hour", "mean", "n"),
    "raw": (measurement, "ts", "value", None),
}


def instrument_links(from_=None, to=None):
    """The instruments behind the readings: one row per study, dataset,
    building, space, instrument and parameter of `measurement_day` and
    `measurement_sample`, within [from_, to) when given. The catalog links an
    instrument to its study only, so this is the exact link from an
    instrument to the places and the series it measured."""
    day = day_rows(SAMPLE_AVERAGINGS)
    links = select(
        day.c.study_id,
        day.c.dataset_id,
        day.c.building_id,
        day.c.space_id,
        day.c.instrument_id,
        day.c.parameter,
    ).distinct()
    if from_:
        links = links.where(day.c.day >= from_)
    if to:
        links = links.where(day.c.day < to)
    return links.subquery("instrument_link")
