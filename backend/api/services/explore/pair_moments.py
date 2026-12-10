"""The sums behind the Pearson r of a matrix
(docs/266-correlation-matrix-pair-cells.md).

`explore_pair_month` holds, per pair of parameters (a < b), dataset, space
and month, the count and the sums of x, y, x², y² and xy over the co-timed
hourly means: the same rows the hourly matrix pairs, one value per
(dataset, building, space, hour, parameter), the highest when several
instruments measure it. Pearson's r is a function of those sums, so the r of
any union of rows, a filter, comes from adding them: one small statement
instead of a pivot of `measurement_hour`. The sums are NUMERIC: exact, so a
constant variable gives no r, as `corr()` does."""

from datetime import datetime

from api.models.explore import ExploreQuery
from api.models.measurement import explore_pair_build, explore_pair_month
from api.services.explore.facts import whole_months
from api.services.explore.filters import apply_id_filter, criteria_of
from api.services.explore.matrix_cells import EMPTY_CELL, Cell, Pair
from sqlalchemy import Numeric, cast, func, select, text, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlmodel.ext.asyncio.session import AsyncSession

# a copy is in the migration that creates the table: change both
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

# the datasets whose sums are missing or older than their last load. A
# dataset in a load (no `load_finished_at`) is always built again: its data
# can change before the load ends
STALE_SQL = """
SELECT d.id, d.load_finished_at
FROM dataset d
LEFT JOIN explore_pair_build b ON b.dataset_id = d.id
WHERE b.dataset_id IS NULL
   OR d.load_finished_at IS NULL
   OR b.loaded_at IS DISTINCT FROM d.load_finished_at
ORDER BY d.id
"""


class PairMomentService:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine

    async def sync(self) -> list[int]:
        """Build the sums of every stale dataset again, each in its own
        transaction: a reader sees the old sums or the new ones. Run after
        the continuous aggregates are refreshed. Returns the datasets
        built."""
        async with self.engine.connect() as conn:
            stale = (await conn.execute(text(STALE_SQL))).all()
        for dataset_id, loaded_at in stale:
            await self.build(dataset_id, loaded_at)
        return [dataset_id for dataset_id, _ in stale]

    async def build(self, dataset_id: int, loaded_at: datetime | None) -> None:
        table = explore_pair_build
        async with self.engine.begin() as conn:
            await conn.execute(
                explore_pair_month.delete().where(
                    explore_pair_month.c.dataset_id == dataset_id
                )
            )
            await conn.execute(text(BUILD_SQL).bindparams(id=dataset_id))
            statement = insert(table).values(dataset_id=dataset_id, loaded_at=loaded_at)
            await conn.execute(
                statement.on_conflict_do_update(
                    index_elements=[table.c.dataset_id],
                    set_={"loaded_at": statement.excluded.loaded_at},
                )
            )


def answers_pearson(grain: str, query: ExploreQuery, filter: dict) -> bool:
    """Whether the sums answer a Pearson matrix: hourly means, a period of
    whole months, and no filter on instruments (the sums pool them)."""
    return (
        grain == "hour"
        and whole_months(query)
        and "instrument" not in criteria_of(filter)
    )


async def pearson_cells(
    session: AsyncSession, pairs: list[Pair], query: ExploreQuery, filter: dict
) -> dict[Pair, Cell]:
    """The Pearson cells of `pairs` from the sums: one statement, grouped by
    pair, then by pair and study."""
    t = explore_pair_month
    study = t.c.study_id
    n, sx, sy = func.sum(t.c.n), func.sum(t.c.sx), func.sum(t.c.sy)
    sxx, syy, sxy = func.sum(t.c.sxx), func.sum(t.c.syy), func.sum(t.c.sxy)
    nn = cast(n, Numeric)
    spread = (nn * sxx - sx * sx) * (nn * syy - sy * sy)
    r = (nn * sxy - sx * sy) / func.nullif(func.sqrt(spread), 0)
    statement = select(
        t.c.a,
        t.c.b,
        study,
        func.grouping(study),
        n,
        func.count(t.c.space_id.distinct()),
        r,
    ).where(tuple_(t.c.a, t.c.b).in_(pairs))
    if query.from_:
        statement = statement.where(t.c.month >= query.from_)
    if query.to:
        statement = statement.where(t.c.month < query.to)
    statement = apply_id_filter(t, statement, filter, [t.c.a, t.c.b], literal=True)
    statement = statement.group_by(
        func.grouping_sets(tuple_(t.c.a, t.c.b), tuple_(t.c.a, t.c.b, study))
    )
    cells = {pair: EMPTY_CELL() for pair in pairs}
    studies: dict[Pair, list] = {pair: [] for pair in pairs}
    for a, b, study_id, pooled, count, spaces, value in (
        await session.exec(statement)
    ).all():
        value = None if value is None else float(value)
        if pooled:
            cells[(a, b)] = Cell(int(count), int(spaces), value)
        else:
            studies[(a, b)].append((study_id, int(count), int(spaces), value))
    for pair, cell in cells.items():
        cell.studies = sorted(studies[pair])
    return cells
