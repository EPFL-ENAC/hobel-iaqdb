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

# grain -> (table, time column name, value column name, count column or None)
GRAIN_TABLES = {
    "day": (measurement_day, "day", "mean", "n"),
    "hour": (measurement_hour, "hour", "mean", "n"),
    "raw": (measurement, "ts", "value", None),
}


def instrument_links(from_=None, to=None):
    """The instruments behind the readings: one row per study, dataset,
    building, space, instrument and parameter of `measurement_day`, within
    [from_, to) when given. The catalog links an instrument to its study
    only, so this is the exact link from an instrument to the places and the
    series it measured."""
    day = measurement_day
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
