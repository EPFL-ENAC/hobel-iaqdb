"""explore pair points

The dots of the Custom Pair chart
(docs/266-correlation-matrix-pair-cells.md):

- `explore_pair_pool`: the pairs with a pool of dots, at the catalog and
  code version it was built at.
- `explore_pair_point`: per pair, a sample of about 20,000 of its hourly
  rows, the pool a chart picks its dots from.

The tables start empty: the first chart of a pair builds its pool.

Revision ID: b1b61b1a7b08
Revises: 5e1c9a7d3b20
Create Date: 2026-12-10 16:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b1b61b1a7b08"
down_revision: Union[str, None] = "5e1c9a7d3b20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _fk(column: str, table: str, nullable: bool = True) -> sa.Column:
    return sa.Column(
        column,
        sa.Integer(),
        sa.ForeignKey(f"{table}.id", ondelete="CASCADE"),
        nullable=nullable,
    )


def upgrade() -> None:
    op.create_table(
        "explore_pair_pool",
        sa.Column("a", sa.String(), primary_key=True),
        sa.Column("b", sa.String(), primary_key=True),
        sa.Column("catalog_version", sa.Integer(), nullable=False),
        sa.Column("code_version", sa.String(), nullable=False),
        sa.Column("step", sa.BigInteger(), nullable=False),
        sa.Column("built_at", sa.TIMESTAMP(timezone=True), nullable=False),
    )
    op.create_table(
        "explore_pair_point",
        _fk("dataset_id", "dataset", nullable=False),
        _fk("study_id", "study", nullable=False),
        _fk("building_id", "building"),
        _fk("space_id", "space"),
        sa.Column("a", sa.String(), nullable=False),
        sa.Column("b", sa.String(), nullable=False),
        sa.Column("hour", sa.TIMESTAMP(), nullable=False),
        sa.Column("x", sa.Float(), nullable=False),
        sa.Column("y", sa.Float(), nullable=False),
    )
    op.create_index("ix_explore_pair_point_a_b", "explore_pair_point", ["a", "b"])
    for column in ("dataset_id", "study_id", "building_id", "space_id"):
        op.create_index(
            f"ix_explore_pair_point_{column}", "explore_pair_point", [column]
        )


def downgrade() -> None:
    op.drop_table("explore_pair_point")
    op.drop_table("explore_pair_pool")
