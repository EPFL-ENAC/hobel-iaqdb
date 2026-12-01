"""dataset_parameter time step

The median time one reading covers, per dataset and parameter: the time
resolution chart of Explore groups by it (docs/228-coverage-views.md).

The column starts empty. The backend runs this migration before it starts,
and a fill reads every reading: about 1 s per million readings. A data upload
fills it, and `make fill-time-steps` fills it for the data already loaded.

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


def upgrade() -> None:
    op.add_column("dataset_parameter", sa.Column("time_step", sa.Integer()))


def downgrade() -> None:
    op.drop_column("dataset_parameter", "time_step")
