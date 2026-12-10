"""The sums behind the Pearson r of the matrix and of the Custom Pair chart
(docs/266-correlation-matrix-pair-cells.md).

`explore_pair_month` holds, per pair of parameters (a < b), dataset, space
and month, the count and the sums of x, y, x², y² and xy over the co-timed
hourly means: the same rows the hourly matrix pairs, one value per
(dataset, building, space, hour, parameter), the highest when several
instruments measure it. Pearson's r is a function of those sums, so the r of
any union of rows, a filter, comes from adding them: one small statement
instead of a pivot of `measurement_hour`. The sums are NUMERIC: exact, so a
constant variable gives no r, as `corr()` does.

The same sums give the least-squares line of a pair (`least_squares`), its
fit by any split of ids (`fit_rows_statement`) and the partners of a
parameter with their counts (`partner_rows`)."""

from datetime import datetime
from decimal import Decimal, localcontext

from api.models.explore import ExploreQuery
from api.models.measurement import explore_pair_build, explore_pair_month
from api.services.explore.facts import whole_months
from api.services.explore.filters import apply_id_filter, criteria_of
from api.services.explore.matrix_cells import EMPTY_CELL, Cell, Pair
from sqlalchemy import Numeric, case, cast, func, or_, select, text, tuple_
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
    statement = in_scope(statement, query, filter).group_by(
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


def in_scope(statement, query: ExploreQuery, filter: dict):
    """The rows of the sums in the period and the filter of the query."""
    t = explore_pair_month
    if query.from_:
        statement = statement.where(t.c.month >= query.from_)
    if query.to:
        statement = statement.where(t.c.month < query.to)
    return apply_id_filter(t, statement, filter, [t.c.a, t.c.b], literal=True)


def least_squares(n, sx, sy, sxx, syy, sxy) -> tuple:
    """(slope, intercept, r2, r) of y on x from the sums, as `regr_slope`,
    `regr_intercept`, `regr_r2` and `corr` give them: no fit for a constant
    x, r2 = 1 and no r for a constant y. The sums are exact: 60 digits keep
    the differences of large products exact enough."""
    if not n:
        return None, None, None, None
    with localcontext() as context:
        context.prec = 60
        n = Decimal(n)
        spread_x = n * sxx - sx * sx
        spread_y = n * syy - sy * sy
        product = n * sxy - sx * sy
        if spread_x <= 0:
            return None, None, None, None
        slope = product / spread_x
        intercept = (sy - slope * sx) / n
        if spread_y <= 0:
            return float(slope), float(intercept), 1.0, None
        r = product / (spread_x * spread_y).sqrt()
        return float(slope), float(intercept), float(r * r), float(r)


def fit_rows_statement(pair: Pair, flip: bool, keys: list, select_from, query, filter):
    """The rows of a pairs fit from the sums, grouped by the keys, then by
    the keys and the study: (*keys, n, Σx, Σy, Σx², Σy², Σxy, n_spaces,
    study_id, grouping). `flip` when x is the second parameter of the pair.
    `select_from` is the sums joined to what the keys read."""
    t = explore_pair_month
    sx, sy, sxx, syy = (
        (t.c.sy, t.c.sx, t.c.syy, t.c.sxx)
        if flip
        else (t.c.sx, t.c.sy, t.c.sxx, t.c.syy)
    )
    study = t.c.study_id
    statement = (
        select(
            *keys,
            func.sum(t.c.n),
            func.sum(sx),
            func.sum(sy),
            func.sum(sxx),
            func.sum(syy),
            func.sum(t.c.sxy),
            func.count(t.c.space_id.distinct()),
            study,
            func.grouping(study),
        )
        .select_from(select_from)
        .where(t.c.a == pair[0], t.c.b == pair[1])
    )
    statement = in_scope(statement, query, filter)
    return statement.group_by(func.grouping_sets(tuple_(*keys), tuple_(*keys, study)))


def fit_rows(rows, width: int) -> list[tuple]:
    """`fit_rows_statement` rows as the rows of `relationships.fit_statement`:
    (*keys, n, slope, intercept, r2, r, n_spaces, study_id, grouping)."""
    fitted = []
    for row in rows:
        keys, (n, sx, sy, sxx, syy, sxy, spaces, study, pooled) = (
            row[:width],
            row[width:],
        )
        n = int(n or 0)
        fit = least_squares(n, sx, sy, sxx, syy, sxy)
        fitted.append((*keys, n, *fit, int(spaces), study, pooled))
    return fitted


async def partner_rows(
    session: AsyncSession, x: str, query: ExploreQuery, filter: dict
) -> list[tuple[str, int, int]]:
    """The parameters measured with x, from the sums: (parameter, co-timed
    hours, spaces behind them), the n and n_spaces of their matrix cell."""
    t = explore_pair_month
    other = case((t.c.a == x, t.c.b), else_=t.c.a).label("other")
    statement = select(
        other, func.sum(t.c.n), func.count(t.c.space_id.distinct())
    ).where(or_(t.c.a == x, t.c.b == x))
    statement = in_scope(statement, query, filter).group_by(other)
    return [
        (slug, int(n), int(spaces))
        for slug, n, spaces in (await session.exec(statement)).all()
    ]
