"""Limits on the explore queries that scan many rows. The Explore page sends
its charts in parallel: without a limit the heavy ones share the database
CPUs and all of them finish late. With a limit the light charts go first and
the heavy ones run in turn."""

import asyncio
import weakref
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlmodel.ext.asyncio.session import AsyncSession

# heavy queries a process runs at the same time
HEAVY_QUERIES = 2
# memory a sort of Spearman ranks gets: the default spills to disk
SORT_MEMORY = "64MB"

# one semaphore per event loop: the tests run each test in its own loop
_slots: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = (
    weakref.WeakKeyDictionary()
)


def _slot() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    slot = _slots.get(loop)
    if slot is None:
        slot = _slots[loop] = asyncio.Semaphore(HEAVY_QUERIES)
    return slot


@asynccontextmanager
async def heavy(session: AsyncSession, gated: bool = True):
    """Run the body in one of the HEAVY_QUERIES slots; `gated=False` runs it
    at once, for the light variants of a route. The session commits before
    the wait: its connection goes back to the pool. Else each request in line
    keeps a connection idle in a transaction, and a burst of heavy charts
    empties the pool for every other route. The statements of the body start
    a new transaction. The sessions of the routes do not expire their objects
    on commit (`expire_on_commit=False`), so the objects read before stay."""
    if not gated:
        yield
        return
    if session.in_transaction():
        await session.commit()
    async with _slot():
        yield


@asynccontextmanager
async def sort_memory(session: AsyncSession, needed: bool = True):
    """Give the statements of the body SORT_MEMORY, for this transaction
    only. RESET at the end, not a savepoint: releasing a savepoint keeps a
    SET LOCAL. On an error the rollback drops it."""
    if not needed:
        yield
        return
    await session.exec(text(f"SET LOCAL work_mem = '{SORT_MEMORY}'"))
    yield
    await session.exec(text("RESET work_mem"))
