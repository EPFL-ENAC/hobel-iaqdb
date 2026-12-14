"""measurement sample

The samples longer than one hour (passive samplers, 24-h filters) leave
`measurement_hour`, and so every view on it, for a view of their own,
`measurement_sample` (docs/236-non-continuous-samples.md). A continuous
aggregate cannot change its query: the migration drops `measurement_hour`
and the views on it, and creates them again. Only the WHERE clause of
`measurement_hour` changes. The migration fills the views.

Revision ID: e5a1c3f7d902
Revises: 84758ea77961
Create Date: 2026-12-03 14:00:00

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5a1c3f7d902"
down_revision: Union[str, None] = "84758ea77961"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

AGGREGATE_KEYS = "dataset_id, study_id, building_id, space_id, instrument_id, parameter"
# the same as `BIN_WIDTHS` of api/services/explore/tables.py at this revision
BIN_WIDTHS = {"co2": 10, "tvoc": 1}
# a row longer than this is a sample: `day` up to SAMPLE_DAY, else `long_term`
SAMPLE_HOUR = "INTERVAL '1 hour'"
SAMPLE_DAY = "INTERVAL '25 hours'"
# the start of a row, from which its length counts: `ts` is the end time of
# a row that is not `time_integrated` and gives a timestamp at its end, so
# the length is `end_ts - start_ts`, as `SPAN_SQL` in services/measurement.py
START = "coalesce(start_ts, ts)"
# the views in the order of their refresh: a view after the view it reads
VIEWS = (
    "measurement_hour",
    "measurement_day",
    "measurement_month",
    "measurement_hour_bin",
)


def _create_chain(where: str) -> None:
    """`measurement_hour` with this WHERE clause, and the views on it as
    their migrations created them, without data."""
    op.execute(
        f"""
        CREATE MATERIALIZED VIEW measurement_hour
        WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
        SELECT {AGGREGATE_KEYS},
               time_bucket(INTERVAL '1 hour', ts) AS hour,
               count(*) AS n, avg(value) AS mean,
               min(value) AS min, max(value) AS max
        FROM measurement
        WHERE {where}
        GROUP BY {AGGREGATE_KEYS}, hour
        WITH NO DATA
        """
    )
    op.execute(
        f"""
        CREATE MATERIALIZED VIEW measurement_day
        WITH (timescaledb.continuous, timescaledb.materialized_only = true) AS
        SELECT {AGGREGATE_KEYS},
               time_bucket(INTERVAL '1 day', hour) AS day,
               sum(n) AS n, sum(mean * n) / sum(n) AS mean,
               min(min) AS min, max(max) AS max
        FROM measurement_hour
        GROUP BY {AGGREGATE_KEYS}, day
        WITH NO DATA
        """
    )
    for view, bucket in (("measurement_hour", "hour"), ("measurement_day", "day")):
        op.execute(
            f"CREATE INDEX ix_{view}_dataset_parameter_{bucket}"
            f" ON {view} (dataset_id, parameter, {bucket})"
        )
    op.execute(
        f"""
        CREATE MATERIALIZED VIEW measurement_month
        WITH (timescaledb.continuous, timescaledb.materialized_only = true,
              timescaledb.create_group_indexes = false) AS
        SELECT {AGGREGATE_KEYS},
               time_bucket(INTERVAL '1 month', day) AS month,
               sum(n) AS n, sum(mean * n) / sum(n) AS mean,
               min(min) AS min, max(max) AS max
        FROM measurement_day
        GROUP BY {AGGREGATE_KEYS}, month
        WITH NO DATA
        """
    )
    op.execute(
        "CREATE INDEX ix_measurement_month_parameter_month"
        " ON measurement_month (parameter, month)"
    )
    whens = " ".join(
        f"WHEN '{parameter}' THEN ceil(mean / {width}::float8) - 1"
        for parameter, width in BIN_WIDTHS.items()
    )
    bin_ = f"CASE parameter {whens} END"
    parameters = ", ".join(f"'{parameter}'" for parameter in BIN_WIDTHS)
    op.execute(
        f"""
        CREATE MATERIALIZED VIEW measurement_hour_bin
        WITH (timescaledb.continuous, timescaledb.materialized_only = true,
              timescaledb.create_group_indexes = false) AS
        SELECT {AGGREGATE_KEYS},
               time_bucket(INTERVAL '1 month', hour) AS month,
               {bin_} AS bin,
               count(*) AS hours, sum(n) AS n,
               sum(mean * n) AS weighted, sum(mean) AS total,
               sum(mean * mean) AS squares,
               min(mean) AS low, max(mean) AS high
        FROM measurement_hour
        WHERE parameter IN ({parameters})
        GROUP BY {AGGREGATE_KEYS}, month, {bin_}
        WITH NO DATA
        """
    )
    op.execute(
        "CREATE INDEX ix_measurement_hour_bin_parameter_month"
        " ON measurement_hour_bin (parameter, month)"
    )


def _drop_chain() -> None:
    # TimescaleDB does not drop a continuous aggregate on another one with
    # CASCADE: the migration drops the views from the top of the chain down
    for view in reversed(VIEWS):
        op.execute(f"DROP MATERIALIZED VIEW {view}")


def _refresh(views) -> None:
    # A refresh cannot run inside a transaction.
    with op.get_context().autocommit_block():
        for view in views:
            op.execute(f"CALL refresh_continuous_aggregate('{view}', NULL, NULL)")


def upgrade() -> None:
    _drop_chain()
    _create_chain(
        f"data_type <> 'statistical'"
        f" AND (end_ts IS NULL OR end_ts <= {START} + {SAMPLE_HOUR})"
    )
    averaging = (
        f"CASE WHEN end_ts <= {START} + {SAMPLE_DAY} THEN 'day' ELSE 'long_term' END"
    )
    op.execute(
        f"""
        CREATE MATERIALIZED VIEW measurement_sample
        WITH (timescaledb.continuous, timescaledb.materialized_only = true,
              timescaledb.create_group_indexes = false) AS
        SELECT {AGGREGATE_KEYS},
               time_bucket(INTERVAL '1 day', ts) AS day,
               {averaging} AS averaging,
               count(*) AS n, avg(value) AS mean,
               min(value) AS min, max(value) AS max
        FROM measurement
        WHERE data_type <> 'statistical' AND end_ts > {START} + {SAMPLE_HOUR}
        GROUP BY {AGGREGATE_KEYS}, day, {averaging}
        WITH NO DATA
        """
    )
    op.execute(
        "CREATE INDEX ix_measurement_sample_parameter_day"
        " ON measurement_sample (parameter, day)"
    )
    _refresh((*VIEWS, "measurement_sample"))


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW measurement_sample")
    _drop_chain()
    _create_chain("data_type <> 'statistical'")
    _refresh(VIEWS)
