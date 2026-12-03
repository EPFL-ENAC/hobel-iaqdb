"""measurement hour bin

The hourly means of each series, by month, in bins of a fixed width per
parameter: the statistics and the exceedance of the hourly means read this
small view instead of `measurement_hour`
(docs/199-explore-filter-change-latency.md, phase 3). The migration fills the
view, and `MeasurementService.refresh_all()` keeps it up to date after
`measurement_hour`.

Revision ID: b3e9d27a4c61
Revises: 7d2f4b8c1e95
Create Date: 2026-12-03 12:00:00

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b3e9d27a4c61"
down_revision: Union[str, None] = "7d2f4b8c1e95"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

AGGREGATE_KEYS = "dataset_id, study_id, building_id, space_id, instrument_id, parameter"
# the width of a bin, in the unit of the parameter: the same as
# `BIN_WIDTHS` of api/services/explore/tables.py at this revision. Every
# hourly reference level of CO2 is a multiple of 10 ppm.
BIN_WIDTHS = {"co2": 10, "tvoc": 1}


def upgrade() -> None:
    # bin k holds the means in (k * width, (k + 1) * width], as float8
    # arithmetic gives it: `mean > k * width` is `bin >= k`
    whens = " ".join(
        f"WHEN '{parameter}' THEN ceil(mean / {width}::float8) - 1"
        for parameter, width in BIN_WIDTHS.items()
    )
    bin_ = f"CASE parameter {whens} END"
    parameters = ", ".join(f"'{parameter}'" for parameter in BIN_WIDTHS)
    # WITH NO DATA keeps the creation transactional; the refresh below fills it.
    # One index for the parameter and the period instead of one per key.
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
    # Without data, the charts of a database with data are empty until the
    # next refresh_all. A refresh cannot run inside a transaction.
    with op.get_context().autocommit_block():
        op.execute(
            "CALL refresh_continuous_aggregate('measurement_hour_bin', NULL, NULL)"
        )


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW measurement_hour_bin")
