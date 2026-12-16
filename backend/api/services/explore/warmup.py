"""Warm-up job of the explore cache (docs/199-explore-load-performance.md).

After a data change or a deploy, the rows of `explore_cache` are stale. Every
POLL seconds the job reads the catalog version. When the version stayed the
same for SETTLE seconds (a data upload bumps it many times), the job computes
the stale rows again: most read first, one at a time, for the budget at most.
A row read fewer than MIN_HITS times (a one-off filter, a script) waits for
its next request. With the rest of the budget it builds the pools of dots of
the Custom Pair chart (`fill_pools`), then fills the stored cells of the
correlation matrix (`fill_matrix_cells`), then the Spearman cells of the
Custom Pair splits (`fill_split_cells`). A Postgres advisory lock lets one
process run it at a time, whatever the number of pods. Rows that nobody read
for UNREAD go. Each check also adds the reads that the memory of this process
served to the table."""

import asyncio
import logging
import time
from datetime import timedelta

from api.config import config
from api.models.explore import ExploreQuery
from api.models.measurement import (
    ExploreCacheEntry,
    ExploreMatrixCell,
    explore_pair_month,
    explore_pair_pool,
)
from api.services.catalog_version import CatalogVersionService
from api.services.explore.cache import cache, key_of
from api.services.explore.dimensions import resolve
from api.services.explore.filters import resolve_fact_filter
from api.services.explore.load import heavy
from api.services.explore.matrix_cells import (
    CellStore,
    cell_code,
    split_scope,
    unfiltered_scope,
)
from api.services.explore.pair_points import drop_stale_pools
from api.services.explore.relationships import SPLIT_DIMENSIONS, RelationshipService
from api.services.explore.routes import ROUTES
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import cast, delete, func, or_, text, tuple_
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

logger = logging.getLogger(__name__)

# key of the advisory lock: the issue number, in a range no other lock uses
LOCK = 199_000_001
POLL = 60
SETTLE = 300
UNREAD = timedelta(days=30)
MIN_HITS = 2


async def run(engine: AsyncEngine) -> None:
    """Check forever; the lifespan cancels the task. The first check warms at
    once: a deploy changes the code version, not the catalog version."""
    seen: tuple[int, float] | None = None
    while True:
        await asyncio.sleep(POLL)
        try:
            async with AsyncSession(engine) as session:
                await cache.flush_reads(session)
                version = await CatalogVersionService(session).get()
            now = time.monotonic()
            if seen is None:
                seen = (version, now - SETTLE)
            elif seen[0] != version:
                seen = (version, now)
            if now - seen[1] >= SETTLE:
                await warm(engine, config.EXPLORE_WARMUP_BUDGET)
        except Exception:
            logger.exception("explore cache warm-up failed")


async def warm(engine: AsyncEngine, budget: float) -> int:
    """Compute the stale rows again, most read first, for `budget` seconds:
    the number of rows computed. 0 at once if another process runs it."""
    async with engine.connect() as conn:
        # no transaction stays open while the job computes
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        lock = {"key": LOCK}
        locked = await conn.execute(text("SELECT pg_try_advisory_lock(:key)"), lock)
        if not locked.scalar():
            return 0
        try:
            deadline = time.monotonic() + budget
            done = await _warm(engine, budget)
            await fill_pools(engine, deadline)
            await fill_matrix_cells(engine, deadline)
            await fill_split_cells(engine, deadline)
            return done
        finally:
            await conn.execute(text("SELECT pg_advisory_unlock(:key)"), lock)


async def _warm(engine: AsyncEngine, budget: float) -> int:
    deadline = time.monotonic() + budget
    table = ExploreCacheEntry
    async with AsyncSession(engine) as session:
        await session.exec(
            delete(table).where(col(table.read_at) < func.now() - UNREAD)
        )
        version = await CatalogVersionService(session).get()
        code = cache.code_version
        stale = (
            await session.exec(
                select(table.key, table.route, table.params)
                .where(
                    or_(
                        col(table.catalog_version) != version,
                        col(table.code_version) != code,
                    ),
                    col(table.hits) >= MIN_HITS,
                )
                .order_by(col(table.hits).desc(), col(table.read_at).desc())
            )
        ).all()
        await session.commit()
    done = 0
    for key, route, params in stale:
        if time.monotonic() > deadline:
            break
        async with AsyncSession(engine, expire_on_commit=False) as session:
            if await CatalogVersionService(session).get() != version:
                # a newer change: the next check starts over
                break
            if route in ROUTES and key_of(route, params) == key:
                try:
                    # a row stored in an older form: no request reads it again
                    if ROUTES[route].form(params) == params:
                        await cache.get(session, route, params, version, read=False)
                        done += 1
                        continue
                except (HTTPException, ValidationError):
                    # the parameters no longer make a valid request
                    await session.rollback()
                except Exception:
                    logger.exception("explore cache warm-up of %s failed", key)
                    continue
            await session.exec(delete(table).where(col(table.key) == key))
            await session.commit()
    if stale:
        logger.info("explore cache warm-up: %d of %d stale rows", done, len(stale))
    return done


async def fill_pools(engine: AsyncEngine, deadline: float) -> int:
    """Build the pools of dots of the Custom Pair chart
    (docs/266-correlation-matrix-pair-cells.md) that are not stored, one pair
    at a time, the pairs measured in the most spaces first, until `deadline`,
    and drop the pools of another catalog or code version. A chart that finds
    no pool builds it first, a scan of every hour of the pair: each change of
    the X or Y menu would wait for one. Returns the pools built."""
    async with AsyncSession(engine) as session:
        version = await CatalogVersionService(session).get()
        await drop_stale_pools(session, version, cell_code())
        pairs, pool = explore_pair_month, explore_pair_pool
        todo = (
            await session.exec(
                select(pairs.c.a, pairs.c.b)
                .where(tuple_(pairs.c.a, pairs.c.b).not_in(select(pool.c.a, pool.c.b)))
                .group_by(pairs.c.a, pairs.c.b)
                .order_by(
                    func.count(pairs.c.space_id.distinct()).desc(),
                    pairs.c.a,
                    pairs.c.b,
                )
            )
        ).all()
        await session.commit()
    done = 0
    for a, b in todo:
        if time.monotonic() > deadline:
            break
        async with AsyncSession(engine, expire_on_commit=False) as session:
            if await CatalogVersionService(session).get() != version:
                # a newer change: the next check starts over
                break
            try:
                await RelationshipService(session).ensure_pool((a, b), version)
            except Exception:
                logger.exception("pool of %s and %s failed", a, b)
                continue
            done += 1
    if todo:
        logger.info("pair pools: %d of %d built", done, len(todo))
    return done


async def fill_matrix_cells(engine: AsyncEngine, deadline: float) -> int:
    """Compute the unfiltered Spearman cells of the correlation matrix
    (docs/266-correlation-matrix-pair-cells.md) that are not stored, one
    pair at a time, the pairs measured in the most spaces first, until
    `deadline`. The next check goes on where this one stopped. Pearson needs
    no cells: the sums answer it. Returns the cells computed."""
    async with AsyncSession(engine) as session:
        version = await CatalogVersionService(session).get()
        code = cell_code()
        await CellStore(session).drop_stale(version, code)
        scope, params = unfiltered_scope()
        pairs = explore_pair_month
        stored = select(ExploreMatrixCell.a, ExploreMatrixCell.b).where(
            col(ExploreMatrixCell.scope) == scope,
            col(ExploreMatrixCell.method) == "spearman",
        )
        todo = (
            await session.exec(
                select(pairs.c.a, pairs.c.b)
                .where(tuple_(pairs.c.a, pairs.c.b).not_in(stored))
                .group_by(pairs.c.a, pairs.c.b)
                .order_by(
                    func.count(pairs.c.space_id.distinct()).desc(),
                    pairs.c.a,
                    pairs.c.b,
                )
            )
        ).all()
        await session.commit()
    done = 0
    query = ExploreQuery(method="spearman")
    for a, b in todo:
        if time.monotonic() > deadline:
            break
        async with AsyncSession(engine, expire_on_commit=False) as session:
            if await CatalogVersionService(session).get() != version:
                # a newer change: the next check starts over
                break
            service = RelationshipService(session)
            filter = await resolve_fact_filter(session, {})
            try:
                async with heavy(session):
                    cells = await service.compute_cells("hour", query, filter, [(a, b)])
                await CellStore(session).write(
                    scope, params, "spearman", cells, version, code
                )
                await session.commit()
            except Exception:
                logger.exception("matrix cell of %s and %s failed", a, b)
                continue
            done += 1
    if todo:
        logger.info("matrix cells: %d of %d pairs computed", done, len(todo))
    return done


async def fill_split_cells(engine: AsyncEngine, deadline: float) -> int:
    """Compute the unfiltered Spearman cells of each bucket of each split of
    the Custom Pair chart that are not stored: one pair at a time, the pairs
    measured in the most spaces first, until `deadline`. One scan of a pair
    gives the cells of all its splits. A Spearman split ranks every hour of
    the pair: on the largest pairs, longer than a request may wait. Returns
    the pairs computed."""
    query = ExploreQuery(method="spearman")
    _, params = unfiltered_scope()
    async with AsyncSession(engine) as session:
        version = await CatalogVersionService(session).get()
        code = cell_code()
        table = ExploreMatrixCell
        # the splits stored, per pair: unfiltered params with "by" and "key"
        stored = (
            select(table.a, table.b, table.params["by"])
            .where(
                col(table.method) == "spearman",
                col(table.catalog_version) == version,
                col(table.code_version) == code,
                table.params.op("?")("by"),
                table.params.op("-")(text("'{by,key}'::text[]")) == cast(params, JSONB),
            )
            .distinct()
        )
        done = {(a, b, tuple(by)) for a, b, by in (await session.exec(stored)).all()}
        pairs = explore_pair_month
        ordered = (
            select(pairs.c.a, pairs.c.b)
            .group_by(pairs.c.a, pairs.c.b)
            .order_by(
                func.count(pairs.c.space_id.distinct()).desc(), pairs.c.a, pairs.c.b
            )
        )
        todo = []
        for a, b in (await session.exec(ordered)).all():
            missing = [d for d in SPLIT_DIMENSIONS if (a, b, (d,)) not in done]
            if missing:
                todo.append((a, b, missing))
        await session.commit()
    done = 0
    for a, b, dimensions in todo:
        if time.monotonic() > deadline:
            break
        async with AsyncSession(engine, expire_on_commit=False) as session:
            if await CatalogVersionService(session).get() != version:
                # a newer change: the next check starts over
                break
            service = RelationshipService(session)
            filter = await resolve_fact_filter(session, {})
            splits = [resolve([d], "hour") for d in dimensions]
            try:
                async with heavy(session):
                    computed = await service.split_cells(
                        "hour", query, filter, (a, b), splits
                    )
                entries = [
                    (*split_scope(query, "hour", [d], key), (a, b), cell)
                    for d, cells in zip(dimensions, computed)
                    for key, cell in cells.items()
                ]
                await CellStore(session).write_many("spearman", entries, version, code)
                await session.commit()
            except Exception:
                logger.exception("split cells of %s and %s failed", a, b)
                continue
            done += 1
    if todo:
        logger.info("split cells: %d of %d pairs computed", done, len(todo))
    return done
