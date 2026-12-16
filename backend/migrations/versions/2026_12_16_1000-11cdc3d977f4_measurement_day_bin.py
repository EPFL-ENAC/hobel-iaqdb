"""measurement day bin

The daily means of each series, by month, in bins of a fixed width per
parameter: the statistics and the exceedance of the daily means read this
small view instead of `measurement_day`
(docs/199-explore-filter-change-latency.md, phase 7). The migration fills the
view, and `MeasurementService.refresh_all()` keeps it up to date after
`measurement_day`.

Revision ID: 11cdc3d977f4
Revises: a3c9e5b71d42
Create Date: 2026-12-16 10:00:00

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "11cdc3d977f4"
down_revision: Union[str, None] = "a3c9e5b71d42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

AGGREGATE_KEYS = "dataset_id, study_id, building_id, space_id, instrument_id, parameter"
# the width of a bin, in the unit of the parameter: the same as
# `DAY_BIN_WIDTHS` of api/services/explore/tables.py at this revision. Every
# daily reference level of PM2.5 and PM10 is a whole number.
DAY_BIN_WIDTHS = {"pm2_5": 1, "pm10": 1}


def upgrade() -> None:
    # bin k holds the means in (k * width, (k + 1) * width], as float8
    # arithmetic gives it: `mean > k * width` is `bin >= k`
    whens = " ".join(
        f"WHEN '{parameter}' THEN ceil(mean / {width}::float8) - 1"
        for parameter, width in DAY_BIN_WIDTHS.items()
    )
    bin_ = f"CASE parameter {whens} END"
    parameters = ", ".join(f"'{parameter}'" for parameter in DAY_BIN_WIDTHS)
    # the columns in the order of `measurement_day_bin` in tables.py: the
    # query adds the daily samples to the view with a UNION ALL
    # (tables.day_bin_rows). WITH NO DATA keeps the creation transactional;
    # the refresh below fills it. One index for the parameter and the period
    # instead of one per key.
    op.execute(
        f"""
        CREATE MATERIALIZED VIEW measurement_day_bin
        WITH (timescaledb.continuous, timescaledb.materialized_only = true,
              timescaledb.create_group_indexes = false) AS
        SELECT {AGGREGATE_KEYS},
               time_bucket(INTERVAL '1 month', day) AS month,
               {bin_} AS bin,
               sum(n) AS n,
               sum(mean * n) AS weighted, sum(mean) AS total,
               sum(mean * mean) AS squares,
               min(mean) AS low, max(mean) AS high,
               count(*) AS days
        FROM measurement_day
        WHERE parameter IN ({parameters})
        GROUP BY {AGGREGATE_KEYS}, month, {bin_}
        WITH NO DATA
        """
    )
    op.execute(
        "CREATE INDEX ix_measurement_day_bin_parameter_month"
        " ON measurement_day_bin (parameter, month)"
    )
    # Without data, the charts of a database with data are empty until the
    # next refresh_all. A refresh cannot run inside a transaction.
    with op.get_context().autocommit_block():
        op.execute(
            "CALL refresh_continuous_aggregate('measurement_day_bin', NULL, NULL)"
        )


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW measurement_day_bin")
