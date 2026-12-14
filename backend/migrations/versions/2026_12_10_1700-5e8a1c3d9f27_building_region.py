"""building region

The first administrative level of a building (state, province, canton),
found from its coordinates (docs/235-region-level.md). The column starts
empty: a data upload fills it for the buildings it loads, and
`make fill-locations` fills it for the buildings loaded before.

Revision ID: 5e8a1c3d9f27
Revises: b1b61b1a7b08
Create Date: 2026-12-10 17:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5e8a1c3d9f27"
down_revision: Union[str, None] = "b1b61b1a7b08"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "building",
        sa.Column("region", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("building", "region")
