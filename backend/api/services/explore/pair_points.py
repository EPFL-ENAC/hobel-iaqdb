"""The dots of the Custom Pair chart
(docs/266-correlation-matrix-pair-cells.md).

A pairs chart shows at most SAMPLE dots, picked from every paired row of its
filter: a scan of the measurements on every view. The pool of a pair keeps
about POOL of its hourly rows instead, one in `step` by a hash of the row, so
any filter or split keeps the same share of its rows. A chart then picks its
dots from the pool, a read of a few thousand rows. The first chart of a pair
builds its pool; a new catalog or code version builds it again.

A bucket with few rows has few rows in the pool. Below POOL_MIN dots, or
below its own row count if smaller, the pool is too thin for the bucket: that
bucket picks its dots from the measurements, as before, but the scan reads
only the datasets of the thin buckets (`thin_datasets`)."""

import math
from datetime import datetime, timezone

from api.models.catalog import Building, Dataset, Space, Study
from api.models.measurement import (
    explore_pair_month,
    explore_pair_point,
    explore_pair_pool,
)
from api.services.explore.dimensions import Frame
from api.services.explore.envelope import key_text
from api.services.explore.filters import apply_id_filter
from sqlalchemy import BigInteger, String, delete, func, literal, or_, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

Pair = tuple[str, str]

# rows a pool keeps, about
POOL = 20_000
# dots a bucket needs from the pool, or all of its rows if it has fewer
POOL_MIN = 500

# the entities a pair table joins by its `<entity>_id` columns
ID_MODELS = {"study": Study, "building": Building, "space": Space, "dataset": Dataset}


def id_frame(table, time=None) -> Frame:
    """The dimensions of a table with the `<entity>_id` columns of a fact
    but no instrument: the catalog entities, and the time if it has one."""
    available = {
        entity: (model, col(model.id) == table.c[f"{entity}_id"], ())
        for entity, model in ID_MODELS.items()
    }
    return Frame("pair", table, available, time=time)


def splits_by_ids(specs, time: bool) -> bool:
    """Whether `id_frame` serves every dimension of `specs`: the catalog
    ones, and the time ones if the table has a time."""
    return all(
        spec.entity in ID_MODELS or (time and spec.entity == "time") for spec in specs
    )


async def pool_step(
    session: AsyncSession, pair: Pair, version: int, code: str
) -> int | None:
    """The step of the pool of the pair, None if it has no valid pool."""
    t = explore_pair_pool
    statement = select(t.c.step).where(
        t.c.a == pair[0],
        t.c.b == pair[1],
        t.c.catalog_version == version,
        t.c.code_version == code,
    )
    return (await session.exec(statement)).first()


async def build_pool(
    session: AsyncSession, pair: Pair, rows, version: int, code: str
) -> int:
    """Store the pool of the pair from `rows`, a select of (dataset_id,
    study_id, building_id, space_id, time, x, y) over every hourly row of the
    pair, and commit. A lock on the pair makes a second request wait for the
    first one's pool, not build it again. Returns the step."""
    a, b = pair
    lock = func.hashtextextended(literal(f"explore_pair_pool:{a}:{b}"), 0)
    await session.exec(select(func.pg_advisory_xact_lock(lock)))
    step = await pool_step(session, pair, version, code)
    if step is not None:
        await session.commit()
        return step
    sums = explore_pair_month
    total = (
        await session.exec(
            select(func.coalesce(func.sum(sums.c.n), 0)).where(
                sums.c.a == a, sums.c.b == b
            )
        )
    ).one()
    step = max(1, math.ceil(int(total) / POOL))
    points = explore_pair_point
    await session.exec(delete(points).where(points.c.a == a, points.c.b == b))
    source = rows.subquery("rows")
    # the same rows at any filter: a hash of the row, not its rank
    row_hash = func.hashtextextended(
        func.concat_ws(
            ":",
            source.c.dataset_id,
            source.c.building_id,
            source.c.space_id,
            source.c.time,
        ),
        0,
    )
    kept = select(
        source.c.dataset_id,
        source.c.study_id,
        source.c.building_id,
        source.c.space_id,
        literal(a, String),
        literal(b, String),
        source.c.time,
        source.c.x,
        source.c.y,
    ).where(row_hash % literal(step, BigInteger) == 0)
    columns = ["dataset_id", "study_id", "building_id", "space_id"]
    columns += ["a", "b", "hour", "x", "y"]
    await session.exec(insert(points).from_select(columns, kept))
    pool = explore_pair_pool
    values = {
        "a": a,
        "b": b,
        "catalog_version": version,
        "code_version": code,
        "step": step,
        "built_at": datetime.now(timezone.utc),
    }
    statement = insert(pool).values(values)
    await session.exec(
        statement.on_conflict_do_update(
            index_elements=[pool.c.a, pool.c.b],
            set_={name: statement.excluded[name] for name in list(values)[2:]},
        )
    )
    await session.commit()
    return step


async def thin_datasets(
    session: AsyncSession, pair: Pair, specs, query, filter, thin: list[tuple]
) -> list[int]:
    """The datasets with rows of the `thin` bucket keys, from the sums of the
    pair: the datasets a scan for their dots must read. The sums have no
    hour: a time key matches every month of the period."""
    t = explore_pair_month
    frame = id_frame(t)
    at = [i for i, spec in enumerate(specs) if spec.entity != "time"]
    keys = [specs[i].column(frame) for i in at]
    statement = (
        select(t.c.dataset_id, *keys)
        .select_from(frame.select_from)
        .where(t.c.a == pair[0], t.c.b == pair[1])
        .distinct()
    )
    # whole months that hold the period: a superset of its rows
    if query.from_:
        statement = statement.where(t.c.month >= query.from_.replace(day=1))
    if query.to:
        statement = statement.where(t.c.month < query.to)
    statement = apply_id_filter(t, statement, filter, [t.c.a, t.c.b], literal=True)
    rows = (await session.exec(statement)).all()
    if not keys:
        # one column: the rows are the dataset ids
        return sorted(set(rows))
    wanted = {tuple(key[i] for i in at) for key in thin}
    return sorted(
        {row[0] for row in rows if tuple(key_text(v) for v in row[1:]) in wanted}
    )


def numbered_points(pair: Pair, flip: bool, specs, query, filter):
    """The pool rows of the filter as `numbered` rows: the keys of `specs`
    as k0, k1…, x, y, the row's number in its bucket and its bucket's count.
    `flip` when x is the second parameter of the pair."""
    t = explore_pair_point
    frame = id_frame(t, t.c.hour)
    keys = [spec.column(frame) for spec in specs]
    x, y = (t.c.y, t.c.x) if flip else (t.c.x, t.c.y)
    order = [t.c.dataset_id, t.c.space_id, t.c.hour]
    statement = numbered(keys, x, y, order).select_from(frame.select_from)
    statement = statement.where(t.c.a == pair[0], t.c.b == pair[1])
    if query.from_:
        statement = statement.where(t.c.hour >= query.from_)
    if query.to:
        statement = statement.where(t.c.hour < query.to)
    return apply_id_filter(t, statement, filter, [t.c.a, t.c.b], literal=True)


def numbered(keys: list, x, y, order: list):
    """(k0, k1…, x, y, rn, n): each row's number in its bucket in a stable
    order, and the bucket's count."""
    partition = keys or None
    return select(
        *(key.label(f"k{i}") for i, key in enumerate(keys)),
        x.label("x"),
        y.label("y"),
        func.row_number().over(partition_by=partition, order_by=order).label("rn"),
        func.count().over(partition_by=partition).label("n"),
    )


async def drop_stale_pools(session: AsyncSession, version: int, code: str) -> None:
    """Delete the pools of another catalog or code version, and their rows."""
    pool, points = explore_pair_pool, explore_pair_point
    stale = select(pool.c.a, pool.c.b).where(
        or_(pool.c.catalog_version != version, pool.c.code_version != code)
    )
    await session.exec(delete(points).where(tuple_(points.c.a, points.c.b).in_(stale)))
    await session.exec(
        delete(pool).where(
            or_(pool.c.catalog_version != version, pool.c.code_version != code)
        )
    )
