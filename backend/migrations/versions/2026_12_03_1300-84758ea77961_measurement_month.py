"""measurement month

The readings of each series by month, with the shape of `measurement_day`:
the metric pairs and partners of the relationships chapter read this small
view instead of `measurement_day` when the period starts and ends on a month
(docs/199-explore-filter-change-latency.md, phase 4). The migration fills the
view, and `MeasurementService.refresh_all()` keeps it up to date after
`measurement_day`.

Revision ID: 84758ea77961
Revises: b3e9d27a4c61
Create Date: 2026-12-03 13:00:00

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "84758ea77961"
down_revision: Union[str, None] = "b3e9d27a4c61"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

AGGREGATE_KEYS = "dataset_id, study_id, building_id, space_id, instrument_id, parameter"


def upgrade() -> None:
    # WITH NO DATA keeps the creation transactional; the refresh below fills it.
    # One index for the parameter and the period instead of one per key.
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
    # Without data, the charts of a database with data are empty until the
    # next refresh_all. A refresh cannot run inside a transaction.
    with op.get_context().autocommit_block():
        op.execute("CALL refresh_continuous_aggregate('measurement_month', NULL, NULL)")


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW measurement_month")
