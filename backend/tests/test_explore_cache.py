"""The explore cache across its tiers (docs/199-explore-load-performance.md):
process memory, the `explore_cache` table, the computation, and the warm-up
job that computes the stale rows again."""

import asyncio
import gzip
import json
import time
from datetime import datetime, timedelta, timezone

import pytest
from api.models.explore import ExploreQuery
from api.models.measurement import ExploreCacheEntry
from api.scripts.explore_bench import REQUESTS, url_of
from api.services.catalog_version import CatalogVersionService
from api.services.explore import cache as explore_cache
from api.services.explore import warmup
from api.services.explore.cache import cache, key_of, unless_gone
from api.services.explore.load import heavy
from api.services.explore.routes import ROUTES, explore_params
from sqlalchemy import text
from sqlmodel.ext.asyncio.session import AsyncSession
from tests.fixtures import make_catalog
from tests.test_stats_metadata import loaded_fixture

BY_COUNTRY = {"entity": "buildings", "by": "country"}


def source(response) -> str:
    """Where the body came from, as Server-Timing tells it."""
    return response.headers["server-timing"].split('desc="', 1)[1].split('"', 1)[0]


async def table(session) -> dict[str, tuple]:
    """(catalog_version, hits) per `by` of the stored metadata rows."""
    rows = await session.exec(
        text("SELECT params, catalog_version, hits FROM explore_cache")
    )
    return {",".join(p.get("by", [])): (v, h) for p, v, h in rows.all()}


async def bump(session) -> None:
    await CatalogVersionService(session).bump()
    await session.commit()


async def test_the_table_serves_after_a_restart(client, session):
    await make_catalog(session)
    first = await client.get("/stats/metadata", params=BY_COUNTRY)
    assert first.status_code == 200, first.text
    assert source(first) == "computed"
    assert source(await client.get("/stats/metadata", params=BY_COUNTRY)) == "memory"
    # a restart: the memory is gone, the table stays
    cache.memory.clear()
    again = await client.get("/stats/metadata", params=BY_COUNTRY)
    assert source(again) == "table"
    assert again.json() == first.json()
    assert again.headers["etag"] == first.headers["etag"]
    # the computation and the table read count, the memory read does not
    assert await table(session) == {"country": (1, 2)}


async def test_a_data_change_computes_again(client, session):
    await make_catalog(session)
    first = await client.get("/stats/metadata", params=BY_COUNTRY)
    await bump(session)
    second = await client.get("/stats/metadata", params=BY_COUNTRY)
    assert source(second) == "computed"
    assert second.json()["meta"]["version"] == 2
    assert second.headers["etag"] != first.headers["etag"]
    # one row per route and parameters, whatever the versions
    assert await table(session) == {"country": (2, 2)}


async def test_gzip_is_sent_as_stored(client, session):
    await make_catalog(session)
    compressed = await client.get(
        "/stats/metadata", params=BY_COUNTRY, headers={"Accept-Encoding": "gzip"}
    )
    assert compressed.headers["content-encoding"] == "gzip"
    assert "Accept-Encoding" in compressed.headers["vary"]
    plain = await client.get(
        "/stats/metadata", params=BY_COUNTRY, headers={"Accept-Encoding": "identity"}
    )
    assert "content-encoding" not in plain.headers
    assert json.loads(plain.content) == compressed.json()
    stored = await session.exec(text("SELECT body FROM explore_cache"))
    assert json.loads(gzip.decompress(stored.one()[0])) == compressed.json()


async def test_study_summaries_are_cached_and_revalidated(client, session):
    await make_catalog(session)
    first = await client.get("/catalog/study-summaries", params={"range": "[0,999]"})
    assert first.status_code == 200, first.text
    assert first.headers["cache-control"] == "no-cache"
    body = first.json()
    assert body["total"] == 1
    # the catalog shape keeps its null fields
    assert "description" in body["data"][0]
    second = await client.get("/catalog/study-summaries", params={"range": "[0,999]"})
    assert source(second) == "memory"
    etag = first.headers["etag"]
    cached = await client.get(
        "/catalog/study-summaries",
        params={"range": "[0,999]"},
        headers={"If-None-Match": etag},
    )
    assert cached.status_code == 304
    await bump(session)
    changed = await client.get("/catalog/study-summaries", params={"range": "[0,999]"})
    assert source(changed) == "computed"


async def test_empty_filter_blocks_share_one_entry(client, session):
    """The page sends empty entity blocks that a script leaves out: they
    filter nothing, so both read one entry. A block with a key does not."""
    await make_catalog(session)
    page = {"$building": {}, "$instrument": {}, "$space": {}}
    first = await client.get(
        "/stats/metadata", params={**BY_COUNTRY, "filter": json.dumps(page)}
    )
    assert source(first) == "computed"
    for filter in ({"$dataset": {}}, {}):
        same = await client.get(
            "/stats/metadata", params={**BY_COUNTRY, "filter": json.dumps(filter)}
        )
        assert source(same) == "memory"
        assert same.headers["etag"] == first.headers["etag"]
    # the --cold mode of the benchmark script relies on this
    other = {"$dataset": {"bust": None}}
    busted = await client.get(
        "/stats/metadata", params={**BY_COUNTRY, "filter": json.dumps(other)}
    )
    assert source(busted) == "computed"
    assert busted.json() == first.json()


async def test_the_page_stores_its_params_in_canonical_form(
    client, session, clean_db, tmp_path
):
    """The warm-up drops a row whose parameters are not in the form of today:
    the rows of the default page must keep their form through the table."""
    await loaded_fixture(session, clean_db, tmp_path)
    for line in REQUESTS.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            await client.get(url_of("", line.split("|", 2)[2], 2019, None))
    rows = (await session.exec(text("SELECT route, params FROM explore_cache"))).all()
    assert {"metadata", "measurements", "relationships"} <= {r for r, _ in rows}
    for route, params in rows:
        assert ROUTES[route].form(params) == params, route


async def test_memory_reads_reach_the_table(client, session):
    await make_catalog(session)
    assert source(await client.get("/stats/metadata", params=BY_COUNTRY)) == (
        "computed"
    )
    for _ in range(3):
        served = await client.get("/stats/metadata", params=BY_COUNTRY)
        assert source(served) == "memory"
    assert await table(session) == {"country": (1, 1)}
    assert await cache.flush_reads(session) == 1
    assert await table(session) == {"country": (1, 4)}
    assert await cache.flush_reads(session) == 0


async def test_a_failed_computation_leaves_no_lock(client, session):
    await make_catalog(session)
    response = await client.get(
        "/stats/relationships", params={"agg": "matrix", "parameters": "co2"}
    )
    assert response.status_code == 422
    assert cache.locks == {}


async def test_a_heavy_query_waits_without_a_connection(session):
    """The session gives its connection back to the pool before the wait."""
    await session.exec(text("SELECT 1"))
    assert session.in_transaction()
    async with heavy(session):
        assert not session.in_transaction()
        assert (await session.exec(text("SELECT 1"))).one() == (1,)
    # a light query keeps its transaction
    async with heavy(session, gated=False):
        assert session.in_transaction()


async def test_warm_up_computes_stale_rows_most_read_first(
    client, session, clean_db, monkeypatch
):
    await make_catalog(session)
    for by, reads in (("country", 1), ("building_type", 3), ("climate_group", 2)):
        for _ in range(reads):
            cache.memory.clear()
            await client.get(
                "/stats/metadata", params={"entity": "buildings", "by": by}
            )
    await bump(session)
    computed = []
    get = cache.get

    async def recording(session, route, params, version, read=True):
        computed.append(params["by"][0])
        return await get(session, route, params, version, read)

    monkeypatch.setattr(cache, "get", recording)
    assert await warmup.warm(clean_db, budget=60) == 2
    assert computed == ["building_type", "climate_group"]
    # fresh now, and the warm-up read nothing; the country chart, read once,
    # waits for its next request
    assert await table(session) == {
        "country": (1, 1),
        "building_type": (2, 3),
        "climate_group": (2, 2),
    }
    monkeypatch.undo()
    cache.memory.clear()
    served = await client.get(
        "/stats/metadata", params={"entity": "buildings", "by": "building_type"}
    )
    assert source(served) == "table"
    assert served.json()["meta"]["version"] == 2
    # a second run computes nothing
    assert await warmup.warm(clean_db, budget=60) == 0


async def test_warm_up_drops_invalid_and_unread_rows(session, clean_db):
    now = datetime.now(timezone.utc)
    metadata = explore_params(ExploreQuery.model_validate(BY_COUNTRY))

    def row(route: str, params: dict, read_at: datetime) -> ExploreCacheEntry:
        return ExploreCacheEntry(
            key=key_of(route, params),
            route=route,
            params=params,
            catalog_version=0,
            code_version="old",
            body=gzip.compress(b"{}"),
            compute_ms=1.0,
            hits=warmup.MIN_HITS,
            read_at=read_at,
            updated_at=read_at,
        )

    session.add_all(
        [
            # no longer a valid query
            row("metadata", {"entity": "nope"}, now),
            # a route that is gone
            row("gone", {}, now),
            # valid, but nobody read it for 40 days
            row("schema", {}, now - timedelta(days=40)),
            # valid, but in an older form: the views no longer store an
            # empty filter block, so no request reads this key again
            row("metadata", {**metadata, "filter": '{"$space":{}}'}, now),
        ]
    )
    await session.commit()
    assert await warmup.warm(clean_db, budget=60) == 0
    assert (await session.exec(text("SELECT count(*) FROM explore_cache"))).one() == (
        0,
    )


async def test_warm_up_runs_in_one_process(session, clean_db):
    await make_catalog(session)
    async with clean_db.connect() as other:
        await other.execute(text(f"SELECT pg_advisory_lock({warmup.LOCK})"))
        # another process holds the lock: this one returns at once
        assert await warmup.warm(clean_db, budget=60) == 0
        await other.execute(text(f"SELECT pg_advisory_unlock({warmup.LOCK})"))


@pytest.mark.parametrize(
    "params",
    [
        {"agg": "pairs", "x": "space.occupancy_density", "y": "co2"},
        {"agg": "partners", "x": "space.occupancy_density"},
    ],
)
async def test_metric_queries_read_days_with_the_hourly_result(
    client, session, clean_db, tmp_path, params
):
    """A metric query at grain hour reads `measurement_day`: the mean of each
    space is the one of its raw readings."""
    await loaded_fixture(session, clean_db, tmp_path)
    hour = (await client.get("/stats/relationships", params=params)).json()
    raw = await client.get("/stats/relationships", params={**params, "grain": "raw"})
    raw = raw.json()
    assert len(hour["buckets"]) == len(raw["buckets"]) > 0
    for got, expected in zip(hour["buckets"], raw["buckets"]):
        assert got["key"] == expected["key"]
        assert got["n"] == expected["n"]
        assert got.get("n_spaces") == expected.get("n_spaces")
        for (gx, gy), (ex, ey) in zip(
            got.get("points", []), expected.get("points", [])
        ):
            assert gx == pytest.approx(ex)
            assert gy == pytest.approx(ey)


class LeavingClient:
    """The receive side of a GET whose client closes the connection after
    `after` seconds, as uvicorn gives it."""

    def __init__(self, after: float):
        self.after = after
        self.sent_body = False

    async def receive(self) -> dict:
        if not self.sent_body:
            self.sent_body = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.sleep(self.after)
        return {"type": "http.disconnect"}


async def running(engine, marker: str) -> int:
    """The statements of the other connections whose text holds `marker`."""
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT count(*) FROM pg_stat_activity"
                " WHERE state = 'active' AND pid <> pg_backend_pid()"
                " AND query LIKE :marker"
            ),
            {"marker": f"%{marker}%"},
        )
        return rows.scalar_one()


async def test_a_client_that_leaves_stops_its_query(session, clean_db):
    """The page aborts the requests of an old filter: their query stops in
    Postgres, and the session works for the next request."""
    marker = "explore_cancel_test"

    async def slow():
        await session.exec(text(f"SELECT pg_sleep(5) AS {marker}"))
        return "done"

    started = time.perf_counter()
    found = await unless_gone(LeavingClient(0.2), slow(), ("slot",))
    assert found is None
    assert time.perf_counter() - started < 2
    await session.rollback()
    for _ in range(20):
        if not await running(clean_db, marker):
            break
        await asyncio.sleep(0.05)
    assert await running(clean_db, marker) == 0
    assert (await session.exec(text("SELECT 1"))).one() == (1,)


async def test_a_waiting_request_keeps_the_computation(session, clean_db, monkeypatch):
    """If its client leaves while another request waits for the same answer,
    the computation goes on, and both requests get it once computed."""
    calls = []
    real = explore_cache.compute_entry

    async def slow_compute(session, route, params, version):
        calls.append(route)
        await asyncio.sleep(0.4)
        return await real(session, route, params, version)

    monkeypatch.setattr(explore_cache, "compute_entry", slow_compute)
    await make_catalog(session)
    params = {"entity": "buildings", "by": ["country"]}
    slot = cache.slot_of("metadata", params, 1)

    async def other():
        async with AsyncSession(clean_db, expire_on_commit=False) as own:
            await asyncio.sleep(0.05)
            return await cache.get(own, "metadata", params, 1)

    waiting = asyncio.ensure_future(other())
    first = await unless_gone(
        LeavingClient(0.2), cache.get(session, "metadata", params, 1), slot
    )
    second = await waiting
    assert first is not None and first[1] == "computed"
    assert second[1] == "memory"
    assert calls == ["metadata"]
    assert cache.waiting == {} and cache.locks == {}


async def test_the_computation_stops_once_every_client_left(
    session, clean_db, monkeypatch
):
    """A request in line keeps no computation going once its own client left:
    it leaves the line, and the computation it waited for stops."""
    calls = []

    async def slow_compute(session, route, params, version):
        calls.append(route)
        await asyncio.sleep(5)

    monkeypatch.setattr(explore_cache, "compute_entry", slow_compute)
    params = {"entity": "buildings", "by": ["country"]}
    slot = cache.slot_of("metadata", params, 1)

    async def other():
        async with AsyncSession(clean_db, expire_on_commit=False) as own:
            await asyncio.sleep(0.05)
            work = cache.get(own, "metadata", params, 1)
            return await unless_gone(LeavingClient(0.25), work, slot)

    started = time.perf_counter()
    waiting = asyncio.ensure_future(other())
    work = cache.get(session, "metadata", params, 1)
    first = await unless_gone(LeavingClient(0.1), work, slot)
    second = await waiting
    assert first is None and second is None
    assert time.perf_counter() - started < 2
    assert calls == ["metadata"]
    assert cache.waiting == {} and cache.locks == {}
    assert slot not in cache.memory


async def test_clear_keeps_the_requests_in_line(session, clean_db, monkeypatch):
    """`clear()` while a request waits for a computation: the request stays
    in line, and the line is empty once it has its answer."""
    real = explore_cache.compute_entry

    async def slow_compute(session, route, params, version):
        await asyncio.sleep(0.3)
        return await real(session, route, params, version)

    monkeypatch.setattr(explore_cache, "compute_entry", slow_compute)
    await make_catalog(session)
    params = {"entity": "buildings", "by": ["country"]}
    slot = cache.slot_of("metadata", params, 1)

    async def other():
        async with AsyncSession(clean_db, expire_on_commit=False) as own:
            await asyncio.sleep(0.05)
            return await cache.get(own, "metadata", params, 1)

    first = asyncio.ensure_future(cache.get(session, "metadata", params, 1))
    second = asyncio.ensure_future(other())
    await asyncio.sleep(0.15)
    cache.clear()
    assert cache.others_wait(slot, first)
    assert (await first)[1] == "computed"
    assert (await second)[1] == "memory"
    assert cache.waiting == {}
