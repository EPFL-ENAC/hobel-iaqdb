"""building ashrae zone

The ASHRAE 169 climate zone of a building (4A, 7), found from its
coordinates (docs/235-ashrae-climate-zones.md). The column starts empty: a
data upload fills it for the buildings it loads, and `make fill-locations`
fills it for the buildings loaded before.

Revision ID: a3c9e5b71d42
Revises: 5e8a1c3d9f27
Create Date: 2026-12-10 15:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a3c9e5b71d42"
down_revision: Union[str, None] = "5e8a1c3d9f27"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "building",
        sa.Column("ashrae_zone", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("building", "ashrae_zone")
