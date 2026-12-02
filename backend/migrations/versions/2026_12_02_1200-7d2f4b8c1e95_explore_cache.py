"""explore cache

The responses of the Explore API, kept across restarts and pods so that a
page load reads them instead of computing them again
(docs/199-explore-load-performance.md). The table starts empty: the first
request of each chart fills its row.

Revision ID: 7d2f4b8c1e95
Revises: 5c1e7a9b3f20
Create Date: 2026-12-02 12:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "7d2f4b8c1e95"
down_revision: Union[str, None] = "5c1e7a9b3f20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "explore_cache",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("route", sa.String(), nullable=False),
        sa.Column("params", postgresql.JSONB(), nullable=False),
        sa.Column("catalog_version", sa.Integer(), nullable=False),
        sa.Column("code_version", sa.String(), nullable=False),
        sa.Column("body", sa.LargeBinary(), nullable=False),
        sa.Column("compute_ms", sa.Float(), nullable=False),
        sa.Column("hits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("read_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("explore_cache")
