"""Server cache and HTTP validators of the explore routes, in three tiers:
process memory, then the `explore_cache` table, then the computation
(docs/199-explore-load-performance.md).

An entry is the gzip JSON body of one route and its canonical parameters, at
one catalog version and one code version. A data change bumps the catalog
version and a deploy changes the code version: the row stays, stale, until a
request or the warm-up job (`warmup.py`) computes it again. The ETag hashes
the same three things, so a matching `If-None-Match` answers 304 without a
database read. Identical concurrent requests collapse into one computation."""

import asyncio
import gzip
import hashlib
import json
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from api.models.measurement import ExploreCacheEntry
from api.services.explore.routes import ROUTES
from cachetools import TTLCache
from fastapi import Request, Response
from sqlalchemy import bindparam, func, update
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession


def source_version(files: tuple[str, ...] | None = None) -> str:
    """sha1 of the backend code: new code can answer the same query
    differently (a new dimension in the schema), so its entries are new. A
    deploy that changes no Python file keeps them. The server does not import
    `api/scripts`, so a change there keeps them too. `files`, paths under
    `api/`, hashes those only."""
    root = Path(__file__).resolve().parents[2]
    digest = hashlib.sha1()
    paths = [root / f for f in files] if files else root.rglob("*.py")
    for path in sorted(paths):
        if path.relative_to(root).parts[0] == "scripts":
            continue
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


CODE_VERSION = source_version()


def key_of(route: str, params: dict) -> str:
    payload = {"route": route, "params": params}
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(text.encode()).hexdigest()


def etag_of(key: str, version: int, code: str) -> str:
    return '"' + hashlib.sha1(f"{key}:{version}:{code}".encode()).hexdigest() + '"'


@dataclass(frozen=True)
class Entry:
    body: bytes  # the JSON body, gzip-compressed
    compute_ms: float


async def compute_entry(
    session: AsyncSession, route: str, params: dict, version: int
) -> Entry:
    spec = ROUTES[route]
    started = time.perf_counter()
    result = await spec.compute(session, params, version)
    compute_ms = (time.perf_counter() - started) * 1000
    text = result.model_dump_json(by_alias=True, exclude_none=spec.exclude_none)
    # mtime=0: the same body gives the same bytes
    return Entry(gzip.compress(text.encode(), compresslevel=6, mtime=0), compute_ms)


class ExploreCache:
    def __init__(self, maxsize: int = 1024, ttl: int = 600):
        self.memory: TTLCache = TTLCache(maxsize=maxsize, ttl=ttl)
        self.locks: dict[tuple, asyncio.Lock] = {}
        # the tasks in line for the lock of each slot: the computation of a
        # client that left goes on while another request waits for it
        self.waiting: dict[tuple, set[asyncio.Task]] = {}
        # reads that memory served, by key, until `flush_reads` adds them to
        # the table: the most read answers come from memory most of the time
        self.reads: Counter[str] = Counter()
        # bumped by clear(): the table rows of the old generation no longer match
        self.generation = 0

    @property
    def code_version(self) -> str:
        return f"{CODE_VERSION}.{self.generation}"

    async def get(
        self,
        session: AsyncSession,
        route: str,
        params: dict,
        version: int,
        read: bool = True,
    ) -> tuple[Entry, str]:
        """The entry and where it came from: "memory", "table" or
        "computed". `read=False` is the warm-up job: it counts no read."""
        key = key_of(route, params)
        slot = self.slot_of(route, params, version)
        code = self.code_version
        entry = self.memory.get(slot)
        if entry is not None:
            if read:
                self.reads[key] += 1
            return entry, "memory"
        lock = self.locks.setdefault(slot, asyncio.Lock())
        task = asyncio.current_task()
        line = self.waiting.setdefault(slot, set())
        line.add(task)
        try:
            await lock.acquire()
        finally:
            line.discard(task)
            if not line and self.waiting.get(slot) is line:
                del self.waiting[slot]
        try:
            entry = self.memory.get(slot)
            if entry is not None:
                if read:
                    self.reads[key] += 1
                return entry, "memory"
            entry = await self._read(session, key, version, code, read)
            source = "table"
            if entry is None:
                entry = await compute_entry(session, route, params, version)
                await self._write(
                    session, key, route, params, version, code, entry, read
                )
                source = "computed"
            self.memory[slot] = entry
        finally:
            # also after an error (a 422) or a cancel: the requests in line
            # take this lock in turn, a later one makes a new lock
            lock.release()
            if self.locks.get(slot) is lock:
                del self.locks[slot]
        return entry, source

    def slot_of(self, route: str, params: dict, version: int) -> tuple:
        return (key_of(route, params), version, self.code_version)

    def others_wait(self, slot: tuple, task: asyncio.Task) -> bool:
        """Whether other requests wait in line for the computation of `task`.
        A task that is itself in line computes nothing yet, so no request
        waits for it."""
        line = self.waiting.get(slot, set())
        return task not in line and bool(line)

    async def flush_reads(self, session: AsyncSession) -> int:
        """Add the reads that memory served to `hits` and `read_at` of their
        rows: the warm-up computes the most read rows first, and drops the
        unread ones. The number of keys."""
        reads, self.reads = self.reads, Counter()
        if not reads:
            return 0
        table = ExploreCacheEntry.__table__
        statement = (
            update(table)
            .where(table.c.key == bindparam("read_key"))
            .values(hits=table.c.hits + bindparam("reads"), read_at=func.now())
        )
        rows = [{"read_key": key, "reads": n} for key, n in reads.items()]
        await session.exec(statement, params=rows)
        await session.commit()
        return len(rows)

    async def _read(
        self, session: AsyncSession, key: str, version: int, code: str, read: bool
    ) -> Entry | None:
        table = ExploreCacheEntry
        match = (
            col(table.key) == key,
            col(table.catalog_version) == version,
            col(table.code_version) == code,
        )
        if read:
            statement = (
                update(table)
                .where(*match)
                .values(hits=col(table.hits) + 1, read_at=func.now())
                .returning(col(table.body), col(table.compute_ms))
            )
        else:
            statement = select(table.body, table.compute_ms).where(*match)
        row = (await session.exec(statement)).first()
        await session.commit()
        return Entry(row[0], row[1]) if row else None

    async def _write(
        self,
        session: AsyncSession,
        key: str,
        route: str,
        params: dict,
        version: int,
        code: str,
        entry: Entry,
        read: bool,
    ) -> None:
        table = ExploreCacheEntry.__table__
        now = func.now()
        statement = insert(table).values(
            key=key,
            route=route,
            params=params,
            catalog_version=version,
            code_version=code,
            body=entry.body,
            compute_ms=entry.compute_ms,
            hits=int(read),
            read_at=now,
            updated_at=now,
        )
        new = statement.excluded
        statement = statement.on_conflict_do_update(
            index_elements=[table.c.key],
            set_={
                "catalog_version": new.catalog_version,
                "code_version": new.code_version,
                "body": new.body,
                "compute_ms": new.compute_ms,
                "hits": table.c.hits + int(read),
                "read_at": now if read else table.c.read_at,
                "updated_at": now,
            },
            # a slow request of an older version keeps a newer row
            where=table.c.catalog_version <= new.catalog_version,
        )
        await session.exec(statement)
        await session.commit()

    def clear(self) -> None:
        """Forget every entry: the memory now, the table rows through the
        code version they no longer match."""
        # not `waiting`: the requests in line still wait, and each leaves the
        # line itself (get)
        self.memory.clear()
        self.locks.clear()
        self.reads.clear()
        self.generation += 1


cache = ExploreCache()


def accepts_gzip(request: Request) -> bool:
    for part in request.headers.get("accept-encoding", "").split(","):
        name, _, weight = part.partition(";")
        if name.strip().lower() not in ("gzip", "*"):
            continue
        weight = weight.strip().lower()
        try:
            return not weight.startswith("q=") or float(weight[2:]) > 0
        except ValueError:
            return True
    return False


# the status of a request whose client left before the answer (as nginx logs it)
CLIENT_GONE = 499
# seconds between two looks at the line of a computation whose client left
LINE_CHECK = 0.1


async def _disconnect(request: Request) -> None:
    """Return when the client closes the connection. The explore routes read
    no body, so every message before it is the empty request body."""
    while (await request.receive())["type"] != "http.disconnect":
        pass


async def unless_gone(request: Request, work, slot: tuple):
    """The result of `work`, or None if the client left first and no other
    request waits in line for this computation (`ExploreCache.others_wait`),
    or all those that waited left too. Starlette goes on with a handler whose
    client left: the page aborts a request when its filter changes, and
    without this its query runs to the end (4.5 s and more, measured on
    2026-12-03). The cancel stops the query in Postgres, or the wait for a
    heavy slot, and the session rolls back when the request ends."""
    task = asyncio.ensure_future(work)
    gone = asyncio.ensure_future(_disconnect(request))
    try:
        await asyncio.wait({task, gone}, return_when=asyncio.FIRST_COMPLETED)
        # after the client left: compute on while another request waits in
        # line for this computation, and stop once the last one left too
        while not task.done() and cache.others_wait(slot, task):
            await asyncio.wait({task}, timeout=LINE_CHECK)
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            return None
        return await task
    finally:
        gone.cancel()
        task.cancel()


async def respond(
    request: Request, session: AsyncSession, route: str, params: dict, version: int
) -> Response:
    """The response of a route: 304 when the client has it, else the gzip
    body as stored (decompressed for a client without gzip). Server-Timing
    tells where the body came from and what it cost to compute."""
    etag = etag_of(key_of(route, params), version, cache.code_version)
    headers = {
        "ETag": etag,
        "Cache-Control": ROUTES[route].cache_control,
        "Vary": "Accept-Encoding",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    started = time.perf_counter()
    found = await unless_gone(
        request,
        cache.get(session, route, params, version),
        cache.slot_of(route, params, version),
    )
    if found is None:
        return Response(status_code=CLIENT_GONE)
    entry, source = found
    served_ms = (time.perf_counter() - started) * 1000
    headers[
        "Server-Timing"
    ] = f'cache;desc="{source}";dur={served_ms:.1f}, compute;dur={entry.compute_ms:.1f}'
    body = entry.body
    if accepts_gzip(request):
        headers["Content-Encoding"] = "gzip"
    else:
        body = gzip.decompress(body)
    return Response(body, media_type="application/json", headers=headers)
