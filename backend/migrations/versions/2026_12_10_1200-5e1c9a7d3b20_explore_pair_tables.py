"""explore pair tables

The stored parts of the correlation matrix
(docs/266-correlation-matrix-pair-cells.md):

- `explore_pair_month`: per pair of parameters, dataset, space and month,
  the sums of the co-timed hourly means. The Pearson r of any filter comes
  from them.
- `explore_pair_build`: the datasets that table holds, at their last load.
- `explore_matrix_cell`: the cells of the matrices computed, by scope.

The migration fills the sums of every dataset, one statement each: one
statement for all of them runs out of memory. `MeasurementService
.refresh_all()` keeps them up to date. Pairs are in code-point order
(`COLLATE "C"`), as Python sorts the parameters of a query. The build
statement is a copy of `BUILD_SQL` in `api/services/explore/pair_moments.py`:
a change there needs a migration that builds the table again.

Revision ID: 5e1c9a7d3b20
Revises: 84758ea77961
Create Date: 2026-12-10 12:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "5e1c9a7d3b20"
down_revision: Union[str, None] = "84758ea77961"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BUILD_SQL = """
WITH v AS (
    SELECT dataset_id, study_id, building_id, space_id, hour, parameter,
           max(mean) AS v
    FROM measurement_hour
    WHERE dataset_id = :id
    GROUP BY dataset_id, study_id, building_id, space_id, hour, parameter
)
INSERT INTO explore_pair_month
    (dataset_id, study_id, building_id, space_id, a, b, month,
     n, sx, sy, sxx, syy, sxy)
SELECT x.dataset_id, x.study_id, x.building_id, x.space_id,
       x.parameter, y.parameter, time_bucket(INTERVAL '1 month', x.hour),
       count(*), sum(x.v::numeric), sum(y.v::numeric),
       sum(x.v::numeric * x.v::numeric), sum(y.v::numeric * y.v::numeric),
       sum(x.v::numeric * y.v::numeric)
FROM v x
JOIN v y
  ON y.dataset_id = x.dataset_id
 AND y.study_id = x.study_id
 AND y.hour = x.hour
 AND y.building_id IS NOT DISTINCT FROM x.building_id
 AND y.space_id IS NOT DISTINCT FROM x.space_id
 AND x.parameter < y.parameter COLLATE "C"
GROUP BY 1, 2, 3, 4, 5, 6, 7
"""


def _fk(column: str, table: str, nullable: bool = True) -> sa.Column:
    return sa.Column(
        column,
        sa.Integer(),
        sa.ForeignKey(f"{table}.id", ondelete="CASCADE"),
        nullable=nullable,
    )


def upgrade() -> None:
    op.create_table(
        "explore_pair_month",
        _fk("dataset_id", "dataset", nullable=False),
        _fk("study_id", "study", nullable=False),
        _fk("building_id", "building"),
        _fk("space_id", "space"),
        sa.Column("a", sa.String(), nullable=False),
        sa.Column("b", sa.String(), nullable=False),
        sa.Column("month", sa.TIMESTAMP(), nullable=False),
        sa.Column("n", sa.BigInteger(), nullable=False),
        *(
            sa.Column(name, sa.Numeric(), nullable=False)
            for name in ("sx", "sy", "sxx", "syy", "sxy")
        ),
    )
    op.create_index("ix_explore_pair_month_a_b", "explore_pair_month", ["a", "b"])
    for column in ("dataset_id", "study_id", "building_id", "space_id"):
        op.create_index(
            f"ix_explore_pair_month_{column}", "explore_pair_month", [column]
        )
    op.create_table(
        "explore_pair_build",
        sa.Column(
            "dataset_id",
            sa.Integer(),
            sa.ForeignKey("dataset.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("loaded_at", sa.TIMESTAMP(timezone=True)),
    )
    op.create_table(
        "explore_matrix_cell",
        sa.Column("scope", sa.String(), primary_key=True),
        sa.Column("method", sa.String(), primary_key=True),
        sa.Column("a", sa.String(), primary_key=True),
        sa.Column("b", sa.String(), primary_key=True),
        sa.Column("params", postgresql.JSONB(), nullable=False),
        sa.Column("catalog_version", sa.Integer(), nullable=False),
        sa.Column("code_version", sa.String(), nullable=False),
        sa.Column("n", sa.BigInteger(), nullable=False),
        sa.Column("n_spaces", sa.Integer(), nullable=False),
        sa.Column("r", sa.Float()),
        sa.Column("studies", postgresql.JSONB(), nullable=False),
        sa.Column("computed_at", sa.TIMESTAMP(timezone=True), nullable=False),
    )
    bind = op.get_bind()
    datasets = bind.execute(
        sa.text("SELECT id, load_finished_at FROM dataset ORDER BY id")
    ).all()
    for dataset_id, loaded_at in datasets:
        bind.execute(sa.text(BUILD_SQL).bindparams(id=dataset_id))
        bind.execute(
            sa.text(
                "INSERT INTO explore_pair_build (dataset_id, loaded_at)"
                " VALUES (:id, :loaded_at)"
            ).bindparams(id=dataset_id, loaded_at=loaded_at)
        )


def downgrade() -> None:
    op.drop_table("explore_matrix_cell")
    op.drop_table("explore_pair_build")
    op.drop_table("explore_pair_month")
