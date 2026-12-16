"""The Custom Pair chart from the stored sums and pools
(docs/266-correlation-matrix-pair-cells.md)."""

import json
import math
import time

import pytest
from api.models.catalog import Dataset, Study
from api.models.explore import ExploreQuery
from api.models.measurement import (
    explore_pair_month,
    explore_pair_point,
    explore_pair_pool,
)
from api.services.catalog_version import CatalogVersionService
from api.services.explore import (
    pair_moments,
    pair_points,
    ranks,
    relationships,
    warmup,
)
from api.services.explore.cache import cache
from api.services.explore.relationships import RelationshipService
from sqlalchemy import func, literal
from sqlmodel import select
from tests.test_matrix_cells import matrix
from tests.test_stats_metadata import buckets_of
from tests.test_stats_relationships import with_study_b

PAIR = ("air_temperature", "co2")


@pytest.fixture(autouse=True)
def no_minimum(monkeypatch):
    monkeypatch.setattr(relationships, "MIN_SPACES", 1)
    monkeypatch.setattr(relationships, "MIN_PAIRS", 1)


@pytest.fixture
def calls(monkeypatch):
    """The calls of the slow paths, by name: the cells computed, the pools
    built and the dots read from the measurements."""
    made: dict[str, list] = {"cells": [], "pools": [], "dots": []}
    compute_cells = RelationshipService.compute_cells
    dots = RelationshipService._dots
    build_pool = relationships.build_pool

    async def spy_cells(self, grain, query, filter, pairs):
        made["cells"].append(list(pairs))
        return await compute_cells(self, grain, query, filter, pairs)

    async def spy_dots(self, buckets, *args):
        made["dots"].append(len(buckets))
        made.setdefault("datasets", []).append(args[-1])
        return await dots(self, buckets, *args)

    async def spy_pool(session, pair, *args):
        made["pools"].append(pair)
        return await build_pool(session, pair, *args)

    monkeypatch.setattr(RelationshipService, "compute_cells", spy_cells)
    monkeypatch.setattr(RelationshipService, "_dots", spy_dots)
    monkeypatch.setattr(relationships, "build_pool", spy_pool)
    return made


def assert_close(stored, live, path=""):
    """Equal, floats to a relative 1e-9: the sums add in another order."""
    if isinstance(live, float):
        assert stored == pytest.approx(live, rel=1e-9, abs=1e-12), path
    elif isinstance(live, dict):
        assert stored.keys() == live.keys(), path
        for key in live:
            assert_close(stored[key], live[key], f"{path}.{key}")
    elif isinstance(live, (list, tuple)):
        assert len(stored) == len(live), path
        for i, (mine, theirs) in enumerate(zip(stored, live)):
            assert_close(mine, theirs, f"{path}[{i}]")
    else:
        assert stored == live, path


async def pairs(client, **params):
    params = {"agg": "pairs", "x": "co2", "y": "air_temperature", **params}
    if isinstance(params.get("filter"), dict):
        params["filter"] = json.dumps(params["filter"])
    response = await client.get("/stats/relationships", params=params)
    assert response.status_code == 200, response.text
    return response.json()["buckets"]


@pytest.mark.parametrize(
    "fields",
    [
        {"agg": "pairs", "x": "co2", "y": "air_temperature"},
        {"agg": "pairs", "x": "air_temperature", "y": "co2"},
        {"agg": "pairs", "x": "co2", "y": "air_temperature", "by": ["space_type"]},
        {"agg": "pairs", "x": "co2", "y": "air_temperature", "by": ["country"]},
        {
            "agg": "pairs",
            "x": "co2",
            "y": "air_temperature",
            "filter": {"$building": {"country": ["CH"]}},
        },
        {
            "agg": "pairs",
            "x": "co2",
            "y": "air_temperature",
            "from": "2023-03-01",
            "to": "2023-04-01",
        },
        {"agg": "partners", "x": "co2"},
        {
            "agg": "partners",
            "x": "air_temperature",
            "filter": {"identifier": "study-b"},
        },
    ],
)
async def test_sums_give_the_live_result(
    session, clean_db, tmp_path, monkeypatch, calls, fields
):
    """Over whole months, the fit and the partners come from the sums and
    equal the result of the measurements."""
    await with_study_b(session, clean_db, tmp_path)
    if "filter" in fields:
        fields = {**fields, "filter": json.dumps(fields["filter"])}
    query = ExploreQuery(**fields)

    async def run():
        cache.clear()
        return (await RelationshipService(session).query(query, 1)).model_dump()

    live_calls = []
    for name in ("_fit", "_partner_rows"):
        original = getattr(RelationshipService, name)

        async def spy(self, *args, original=original, name=name):
            live_calls.append(name)
            return await original(self, *args)

        monkeypatch.setattr(RelationshipService, name, spy)
    stored = await run()
    assert stored["buckets"]
    assert calls["cells"] == [] and live_calls == []
    monkeypatch.setattr(relationships, "whole_months", lambda query: False)
    monkeypatch.setattr(pair_moments, "whole_months", lambda query: False)
    assert_close(stored, await run())
    assert len(live_calls) == 1


async def test_spearman_pairs_read_the_matrix_cell(
    client, session, clean_db, tmp_path, monkeypatch, calls
):
    await with_study_b(session, clean_db, tmp_path)
    bucket = (await pairs(client, method="spearman"))[0]
    assert calls["cells"] == [[PAIR]]
    # the matrix reads the cell the pairs stored
    cell = (await matrix(client, "spearman", parameters="co2,air_temperature"))[PAIR]
    assert calls["cells"] == [[PAIR]]
    assert bucket["n"] == cell["n"]
    assert bucket["fit"]["r"] == pytest.approx(cell["fit"]["r"])
    assert bucket["within"] == cell["within"]
    # and they equal the ranks of the measurements
    monkeypatch.setattr(relationships, "whole_months", lambda query: False)
    live = (await pairs(client, method="spearman", to="2024-01-02"))[0]
    assert live["n"] == bucket["n"]
    assert live["fit"]["r"] == pytest.approx(bucket["fit"]["r"])
    # a split ranks inside each bucket: computed from the measurements
    split = await pairs(client, method="spearman", by="space_type")
    assert len(split) > 1
    assert len(calls["cells"]) == 1


async def test_the_pool_is_built_once(client, session, clean_db, tmp_path, calls):
    await with_study_b(session, clean_db, tmp_path)
    bucket = (await pairs(client))[0]
    assert calls["pools"] == [PAIR]
    # few rows: the pool holds every one, and the dots are all of them
    assert bucket["sampled"] is False
    assert len(bucket["points"]) == bucket["n"]
    rows = select(func.count()).select_from(explore_pair_point)
    assert (await session.exec(rows)).one() == bucket["n"]
    step = select(explore_pair_pool.c.step)
    assert (await session.exec(step)).one() == 1
    # splits, filters and the other way round read the same pool
    await pairs(client, by="space_type")
    await pairs(client, filter={"$building": {"country": ["CH"]}})
    await pairs(client, x="air_temperature", y="co2")
    assert calls["pools"] == [PAIR]
    assert calls["dots"] == []
    # a data change: the pool is built again
    await CatalogVersionService(session).bump()
    await session.commit()
    again = (await pairs(client))[0]
    assert calls["pools"] == [PAIR, PAIR]
    assert again["points"] == bucket["points"]


async def test_the_fill_job_builds_the_pools(
    client, session, clean_db, tmp_path, calls
):
    await with_study_b(session, clean_db, tmp_path)
    pair_count = select(func.count()).select_from(
        select(explore_pair_month.c.a, explore_pair_month.c.b).distinct().subquery()
    )
    total = (await session.exec(pair_count)).one()
    assert total
    assert await warmup.fill_pools(clean_db, time.monotonic() + 600) == total
    assert await warmup.fill_pools(clean_db, time.monotonic() + 600) == 0
    # the chart reads the pool of the job: no build, no scan for its dots
    built = list(calls["pools"])
    assert PAIR in built
    bucket = (await pairs(client))[0]
    assert len(bucket["points"]) == bucket["n"]
    assert calls["pools"] == built
    assert calls["dots"] == []
    # a data change: the pools are stale, the job builds them again
    await CatalogVersionService(session).bump()
    await session.commit()
    assert await warmup.fill_pools(clean_db, time.monotonic() + 600) == total
    # no time left: the stale pools go, nothing is built
    await CatalogVersionService(session).bump()
    await session.commit()
    assert await warmup.fill_pools(clean_db, time.monotonic() - 1) == 0
    stored = select(func.count()).select_from(explore_pair_pool)
    assert (await session.exec(stored)).one() == 0
    points = select(func.count()).select_from(explore_pair_point)
    assert (await session.exec(points)).one() == 0


async def test_a_sampled_pool_gives_the_dots(
    client, session, clean_db, tmp_path, monkeypatch, calls
):
    await with_study_b(session, clean_db, tmp_path)
    n = (await pairs(client))[0]["n"]
    await session.exec(explore_pair_pool.delete())
    await session.commit()
    cache.clear()
    calls["pools"].clear()
    # a pool of about a quarter of the rows, 20 dots at most
    monkeypatch.setattr(pair_points, "POOL", math.ceil(n / 4))
    monkeypatch.setattr(relationships, "POOL_MIN", 5)
    monkeypatch.setattr(relationships, "SAMPLE", 20)
    first = (await pairs(client))[0]
    assert calls["pools"] == [PAIR]
    assert calls["dots"] == []
    assert first["n"] == n
    assert first["sampled"] is True
    assert 5 <= len(first["points"]) <= 20
    cache.clear()
    second = (await pairs(client))[0]
    assert second["points"] == first["points"]


async def test_a_thin_pool_falls_back_to_the_measurements(
    client, session, clean_db, tmp_path, monkeypatch, calls
):
    await with_study_b(session, clean_db, tmp_path)
    # a pool of about 3 rows: below the 500 dots a bucket needs
    monkeypatch.setattr(pair_points, "POOL", 3)
    bucket = (await pairs(client))[0]
    assert calls["pools"] == [PAIR]
    assert calls["dots"] == [1]
    assert bucket["sampled"] is False
    assert len(bucket["points"]) == bucket["n"]


async def test_only_the_thin_buckets_read_the_measurements(
    client, session, clean_db, tmp_path, calls
):
    await with_study_b(session, clean_db, tmp_path)
    full = buckets_of({"buckets": await pairs(client, by="study")})
    assert len(full) == 2 and calls["dots"] == []
    # the pool loses the rows of study B: its bucket is thin
    study = (
        await session.exec(select(Study).where(Study.identifier == "study-b"))
    ).one()
    dataset = (await session.exec(select(Dataset).where(Dataset.name == "D3"))).one()
    points = explore_pair_point
    await session.exec(points.delete().where(points.c.study_id == study.id))
    await session.commit()
    # the other way round: the same pool, not the cached response. Clearing
    # the cache would change the code version and build the pool again
    mixed = await pairs(client, x="air_temperature", y="co2", by="study")
    mixed = buckets_of({"buckets": mixed})
    assert calls["pools"] == [PAIR]
    assert calls["dots"] == [1]
    assert calls["datasets"] == [[dataset.id]]
    assert list(mixed) == list(full)
    for key, bucket in full.items():
        assert mixed[key]["n"] == bucket["n"]
        assert sorted((y, x) for x, y in mixed[key]["points"]) == sorted(
            map(tuple, bucket["points"])
        )


async def test_live_paths_and_refusals(client, session, clean_db, tmp_path, calls):
    await with_study_b(session, clean_db, tmp_path)
    # a filter on instruments: the sums pool them, so the measurements answer
    bucket = (await pairs(client, filter={"$instrument": {"identifier": ["I1"]}}))[0]
    assert bucket["n"] > 0
    assert calls["pools"] == []
    assert calls["dots"] == [1]
    # an instrument split: the rows have no instrument any more
    params = {"agg": "pairs", "x": "co2", "y": "air_temperature"}
    params["by"] = "instrument_grade"
    response = await client.get("/stats/relationships", params=params)
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("by", [None, "space_type", "building_type"])
@pytest.mark.parametrize(
    "x, y", [("co2", "air_temperature"), ("air_temperature", "co2")]
)
async def test_spearman_ranked_in_the_backend_equals_sql(
    client, session, clean_db, tmp_path, monkeypatch, by, x, y
):
    """The ranks of pandas (ranks.py) give the fit of the SQL window sorts."""
    await with_study_b(session, clean_db, tmp_path)
    monkeypatch.setattr(relationships, "whole_months", lambda query: False)
    params = {"method": "spearman", "x": x, "y": y, **({"by": by} if by else {})}
    ranked = await pairs(client, **params)
    cache.clear()
    monkeypatch.setattr(relationships, "RANKED_GRAINS", ())
    live = await pairs(client, **params)
    assert len(ranked) > (1 if by == "space_type" else 0)
    assert_close(ranked, live)


@pytest.fixture
def no_pandas(monkeypatch):
    """Every pair over MAX_RANKED_ROWS: Postgres ranks, pandas never."""
    monkeypatch.setattr(relationships, "MAX_RANKED_ROWS", 0)

    def refuse(*args):
        raise AssertionError("pandas ranked a pair over MAX_RANKED_ROWS")

    monkeypatch.setattr(relationships, "ranked_fit_rows", refuse)


@pytest.mark.parametrize("by", ["space_type", "building_type"])
async def test_spearman_over_the_row_bound_ranks_in_postgres(
    client, session, clean_db, tmp_path, monkeypatch, by
):
    """A pair over MAX_RANKED_ROWS gives the r of pandas from Postgres: the
    stored split cells and the live fit alike (v1.8.2 OOM)."""
    await with_study_b(session, clean_db, tmp_path)
    stored = await pairs(client, method="spearman", by=by)
    monkeypatch.setattr(relationships, "whole_months", lambda query: False)
    cache.clear()
    live = await pairs(client, method="spearman", by=by)
    monkeypatch.setattr(relationships, "whole_months", lambda query: True)
    cache.clear()
    monkeypatch.setattr(relationships, "MAX_RANKED_ROWS", 0)
    monkeypatch.setattr(relationships, "ranked_fit_rows", None)
    assert_close(await pairs(client, method="spearman", by=by), stored)
    monkeypatch.setattr(relationships, "whole_months", lambda query: False)
    cache.clear()
    assert_close(await pairs(client, method="spearman", by=by), live)


async def test_the_fill_job_ranks_large_pairs_in_postgres(
    client, session, clean_db, tmp_path, no_pandas
):
    await with_study_b(session, clean_db, tmp_path)
    assert await warmup.fill_split_cells(clean_db, time.monotonic() + 600) == 1
    for dimension in warmup.SPLIT_DIMENSIONS:
        assert await pairs(client, method="spearman", by=dimension)


async def test_the_copy_stops_at_its_bound(session, clean_db, tmp_path):
    """A day row can pair readings of different hours: the COPY bounds the
    rows the hourly sums let through."""
    await with_study_b(session, clean_db, tmp_path)
    service = RelationshipService(session)
    everything = await relationships.resolve_fact_filter(session, {})
    query = ExploreQuery(method="spearman")
    frame = await service._pair_frame("day", query, everything, PAIR)
    assert frame is not None and len(frame) > 1
    statement = select(
        *[literal(1).label(c) for c in ranks.IDS],
        literal(1.0).label("x"),
        literal(2.0).label("y"),
    )
    assert await ranks.copy_frame(session, statement, max_rows=0) is None
    assert len(await ranks.copy_frame(session, statement, max_rows=1)) == 1


@pytest.fixture
def splits(monkeypatch):
    """The splits ranked from the measurements: one per call."""
    made = []
    split_cells = RelationshipService.split_cells

    async def spy(self, grain, query, filter, pair, specs, *more):
        made.append([[spec.key for spec in split] for split in specs])
        return await split_cells(self, grain, query, filter, pair, specs, *more)

    monkeypatch.setattr(RelationshipService, "split_cells", spy)
    return made


async def test_spearman_splits_store_their_cells(
    client, session, clean_db, tmp_path, monkeypatch, splits
):
    await with_study_b(session, clean_db, tmp_path)
    stored = await pairs(client, method="spearman", by="space_type")
    assert splits == [[["space_type"]]]
    # the other way round: a response of its own, the cells of the pair
    other = await pairs(
        client, method="spearman", by="space_type", x="air_temperature", y="co2"
    )
    assert splits == [[["space_type"]]]
    assert [b["fit"]["r"] for b in other] == [b["fit"]["r"] for b in stored]
    assert [b["within"] for b in other] == [b["within"] for b in stored]
    # a filter has cells of its own
    filtered = {"$building": {"country": ["CH"]}}
    await pairs(client, method="spearman", by="space_type", filter=filtered)
    assert len(splits) == 2
    # the r of each bucket and of its studies are those of the measurements
    monkeypatch.setattr(relationships, "whole_months", lambda query: False)
    cache.clear()
    live = await pairs(client, method="spearman", by="space_type")
    assert len(splits) == 2
    assert_close(stored, live)


async def test_one_scan_stores_every_choice_of_the_split_menu(
    client, session, clean_db, tmp_path, calls, splits
):
    await with_study_b(session, clean_db, tmp_path)
    first, *rest = warmup.SPLIT_DIMENSIONS
    await pairs(client, method="spearman", by=first)
    assert splits == [[[first]]]
    # the other splits and no split read the cells of that scan
    for dimension in rest:
        assert await pairs(client, method="spearman", by=dimension)
    bucket = (await pairs(client, method="spearman"))[0]
    assert len(splits) == 1
    assert calls["cells"] == []
    # the cell of the pair is the one the matrix computes
    service = RelationshipService(session)
    everything = await relationships.resolve_fact_filter(session, {})
    query = ExploreQuery(method="spearman")
    cell = (await service.compute_cells("hour", query, everything, [PAIR]))[PAIR]
    assert bucket["n"] == cell.n
    assert bucket["n_spaces"] == cell.n_spaces
    assert bucket["fit"]["r"] == pytest.approx(cell.r)
    version = await CatalogVersionService(session).get()
    stored = await service._stored_cells("hour", query, everything, [PAIR], version)
    stored = stored[PAIR]
    assert len(calls["cells"]) == 1
    assert stored.studies == [
        (study, n, n_spaces, pytest.approx(r)) for study, n, n_spaces, r in cell.studies
    ]


async def test_postgres_ranks_only_the_split_asked_for(
    client, session, clean_db, tmp_path, splits, no_pandas
):
    """Over MAX_RANKED_ROWS each split is a scan: the others wait."""
    await with_study_b(session, clean_db, tmp_path)
    first, second, _ = warmup.SPLIT_DIMENSIONS
    await pairs(client, method="spearman", by=first)
    await pairs(client, method="spearman", by=second)
    assert splits == [[[first]], [[second]]]


async def test_a_filter_brings_a_large_pair_under_the_row_bound(
    session, clean_db, tmp_path, monkeypatch
):
    """The bound counts the rows of the filter, not of the pair."""
    await with_study_b(session, clean_db, tmp_path)
    service = RelationshipService(session)
    everything = await relationships.resolve_fact_filter(session, {})
    raw = json.dumps({"identifier": "study-b"})
    query = ExploreQuery(method="spearman", filter=raw)
    kept = relationships.parse_filter(query.filter)
    kept = await relationships.resolve_fact_filter(session, kept)
    whole = await service._pair_frame("hour", ExploreQuery(), everything, PAIR)
    part = await service._pair_frame("hour", query, kept, PAIR)
    assert 0 < len(part) < len(whole)
    monkeypatch.setattr(relationships, "MAX_RANKED_ROWS", len(part))
    assert await service._pair_frame("hour", ExploreQuery(), everything, PAIR) is None
    assert len(await service._pair_frame("hour", query, kept, PAIR)) == len(part)
    # the months that hold the period count at least its rows
    query = ExploreQuery(method="spearman", filter=raw, **{"from": "2024-01-02"})
    assert await service._pair_frame("hour", query, kept, PAIR) is not None


async def test_the_fill_job_stores_the_split_cells(
    client, session, clean_db, tmp_path, splits
):
    await with_study_b(session, clean_db, tmp_path)
    assert await warmup.fill_split_cells(clean_db, time.monotonic() + 600) == 1
    # one scan for every split of the pair
    assert splits == [[[d] for d in warmup.SPLIT_DIMENSIONS]]
    assert await warmup.fill_split_cells(clean_db, time.monotonic() + 600) == 0
    for dimension in warmup.SPLIT_DIMENSIONS:
        assert await pairs(client, method="spearman", by=dimension)
    assert len(splits) == 1
    # a data change: the cells are stale, the job computes them again
    await CatalogVersionService(session).bump()
    await session.commit()
    assert await warmup.fill_split_cells(clean_db, time.monotonic() + 600) == 1
    # no time left: nothing computed
    await CatalogVersionService(session).bump()
    await session.commit()
    assert await warmup.fill_split_cells(clean_db, time.monotonic() - 1) == 0
