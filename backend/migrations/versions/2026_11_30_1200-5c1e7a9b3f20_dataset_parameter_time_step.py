"""dataset_parameter time step

The median time one reading covers, per dataset and parameter: the time
resolution chart of Explore groups by it (docs/228-coverage-views.md). The
backfill reads every reading, one dataset at a time, with the statement of
MeasurementService._summarize: about 1 s per million readings.

Revision ID: 5c1e7a9b3f20
Revises: 36610982079d
Create Date: 2026-11-30 12:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5c1e7a9b3f20"
down_revision: Union[str, None] = "36610982079d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BACKFILL = sa.text(
    """
    UPDATE dataset_parameter dp SET time_step = s.time_step
    FROM (
        SELECT parameter,
               ceil(extract(epoch FROM
                   percentile_disc(0.5) WITHIN GROUP (ORDER BY span)
                   FILTER (WHERE span > interval '0')))::int AS time_step
        FROM (
            SELECT parameter,
                   coalesce(end_ts - start_ts, lead(ts) OVER (
                       PARTITION BY space_id, instrument_id, parameter
                       ORDER BY ts) - ts) AS span
            FROM measurement
            WHERE dataset_id = :id
        ) m
        GROUP BY parameter
    ) s
    WHERE dp.dataset_id = :id AND dp.parameter = s.parameter
    """
)


def upgrade() -> None:
    op.add_column("dataset_parameter", sa.Column("time_step", sa.Integer()))
    connection = op.get_bind()
    ids = connection.execute(
        sa.text("SELECT DISTINCT dataset_id FROM dataset_parameter ORDER BY 1")
    ).scalars()
    for dataset_id in list(ids):
        connection.execute(BACKFILL, {"id": dataset_id})


def downgrade() -> None:
    op.drop_column("dataset_parameter", "time_step")
