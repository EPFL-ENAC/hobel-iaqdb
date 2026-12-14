"""The stored parts of the correlation matrix: the sums behind Pearson and
the cells by scope (docs/266-correlation-matrix-pair-cells.md)."""

import json
import time
from datetime import date, timedelta

import pytest
from api.models.catalog import Dataset, Space
from api.models.explore import ExploreQuery
from api.models.measurement import ExploreMatrixCell, explore_pair_month
from api.services.catalog_version import CatalogVersionService
from api.services.explore import warmup
from api.services.explore.filters import parse_filter, resolve_fact_filter
from api.services.explore.matrix_cells import Cell
from api.services.explore.pair_moments import PairMomentService, pearson_cells
from api.services.explore.relationships import RelationshipService
from sqlalchemy import func, text
from sqlmodel import select
from tests.test_stats_metadata import buckets_of
from tests.test_stats_relationships import with_study_b

PAIRS = [
    ("air_temperature", "co2"),
    ("air_temperature", "pm2_5"),
    ("co2", "pm2_5"),
]
PARAMETERS = "co2,air_temperature,pm2_5"


@pytest.fixture(autouse=True)
def no_minimum(monkeypatch):
    from api.services.explore import relationships

    monkeypatch.setattr(relationships, "MIN_SPACES", 1)
    monkeypatch.setattr(relationships, "MIN_PAIRS", 1)


@pytest.fixture
def computed(monkeypatch):
    """The pairs each `compute_cells` call computes, in call order."""
    calls: list[list[tuple[str, str]]] = []
    original = RelationshipService.compute_cells

    async def spy(self, grain, query, filter, pairs):
        calls.append(list(pairs))
        return await original(self, grain, query, filter, pairs)

    monkeypatch.setattr(RelationshipService, "compute_cells", spy)
    return calls


def assert_same(stored: Cell, live: Cell):
    assert stored.n == live.n
    assert stored.n_spaces == live.n_spaces
    if live.r is None:
        assert stored.r is None
    else:
        assert stored.r == pytest.approx(live.r, rel=1e-9)
    assert [s[:3] for s in stored.studies] == [s[:3] for s in live.studies]
    for mine, theirs in zip(stored.studies, live.studies):
        assert (mine[3] is None) == (theirs[3] is None)
        if theirs[3] is not None:
            assert mine[3] == pytest.approx(theirs[3], rel=1e-9)


async def matrix(client, method: str, filter: dict | None = None, **params):
    params = {"agg": "matrix", "parameters": PARAMETERS, "method": method, **params}
    if filter is not None:
        params["filter"] = json.dumps(filter)
    response = await client.get("/stats/relationships", params=params)
    assert response.status_code == 200, response.text
    return buckets_of(response.json())


async def test_pearson_sums_equal_the_live_cells(session, clean_db, tmp_path):
    await with_study_b(session, clean_db, tmp_path)
    service = RelationshipService(session)
    for filter, period in (
        (None, {}),
        ({"$building": {"country": ["CH"]}}, {}),
        ({"identifier": "study-b"}, {}),
        ({"$space": {"type": ["office"]}}, {}),
        # readings every 10 minutes: the band (300 s, 900 s]
        ({"$dataset": {"time_resolution": ["300"]}}, {}),
        (None, {"from": date(2023, 3, 1), "to": date(2023, 4, 1)}),
    ):
        raw = json.dumps(filter) if filter else None
        query = ExploreQuery(method="pearson", filter=raw, **period)
        resolved = await resolve_fact_filter(session, parse_filter(query.filter))
        stored = await pearson_cells(session, PAIRS, query, resolved)
        live = await service.compute_cells("hour", query, resolved, PAIRS)
        assert any(cell.n for cell in live.values()), filter
        for pair in PAIRS:
            assert_same(stored[pair], live[pair])


async def test_a_constant_variable_has_no_r(session, clean_db, tmp_path):
    await with_study_b(session, clean_db, tmp_path)
    t = explore_pair_month
    # x is 5 in every hour: its spread n·Σx² − (Σx)² is 0
    connection = await session.connection()
    row = (await connection.execute(t.select().limit(1))).one()._asdict()
    row.update(a="aaa", b="bbb", n=4, sx=20, sxx=100, sy=10, syy=30, sxy=50)
    await session.exec(t.insert().values(**row))
    cells = await pearson_cells(
        session,
        [("aaa", "bbb")],
        ExploreQuery(method="pearson"),
        await resolve_fact_filter(session, {}),
    )
    assert cells[("aaa", "bbb")].n == 4
    assert cells[("aaa", "bbb")].r is None


async def test_a_new_parameter_computes_its_pairs_only(
    client, session, clean_db, tmp_path, computed
):
    await with_study_b(session, clean_db, tmp_path)
    filter = {"$building": {"country": ["CH"]}}
    params = {"agg": "matrix", "parameters": "co2,air_temperature"}
    params.update(method="spearman", filter=json.dumps(filter))
    response = await client.get("/stats/relationships", params=params)
    assert response.status_code == 200, response.text
    assert computed == [[("air_temperature", "co2")]]
    # pm2_5 is measured alone: its pairs are empty without a scan
    cells = await matrix(client, "spearman", filter)
    assert len(computed) == 1
    assert cells[("co2", "pm2_5")]["n"] == 0
    # a data change: the cells are computed again
    await CatalogVersionService(session).bump()
    await session.commit()
    again = await matrix(client, "spearman", filter)
    assert computed[1:] == [[("air_temperature", "co2")]]
    assert again == cells


async def test_pearson_reads_the_sums(client, session, clean_db, tmp_path, computed):
    await with_study_b(session, clean_db, tmp_path)
    await matrix(client, "pearson")
    await matrix(client, "pearson", {"$building": {"country": ["CH"]}})
    assert computed == []
    # the sums pool the instruments: a filter on them computes the cells
    await matrix(client, "pearson", {"$instrument": {"identifier": ["I1"]}})
    # a period of whole days, not months: computed too
    await matrix(client, "pearson", None, **{"from": "2023-03-02"})
    assert len(computed) == 2


async def test_one_study_reads_the_filled_cells(
    client, session, clean_db, tmp_path, computed
):
    await with_study_b(session, clean_db, tmp_path)
    filled = await warmup.fill_matrix_cells(clean_db, time.monotonic() + 600)
    # pm2_5 is measured alone: one pair has sums
    assert filled == 1
    assert await warmup.fill_matrix_cells(clean_db, time.monotonic() + 600) == 0
    computed.clear()
    filter = {"identifier": "study-b"}
    cells = await matrix(client, "spearman", filter)
    assert computed == []
    query = ExploreQuery(method="spearman", filter=json.dumps(filter))
    resolved = await resolve_fact_filter(session, parse_filter(query.filter))
    live = await RelationshipService(session).compute_cells(
        "hour", query, resolved, [("air_temperature", "co2")]
    )
    cell = cells[("air_temperature", "co2")]
    assert cell["n"] == live[("air_temperature", "co2")].n
    assert cell["fit"]["r"] == pytest.approx(live[("air_temperature", "co2")].r)
    # unfiltered: read too. Pairs with no sums are never measured together:
    # empty at once
    computed.clear()
    await matrix(client, "spearman")
    assert computed == []


async def test_a_data_change_drops_the_filled_cells(session, clean_db, tmp_path):
    await with_study_b(session, clean_db, tmp_path)
    await warmup.fill_matrix_cells(clean_db, time.monotonic() + 600)
    await CatalogVersionService(session).bump()
    await session.commit()
    assert await warmup.fill_matrix_cells(clean_db, time.monotonic() + 600) == 1
    count = select(func.count()).select_from(ExploreMatrixCell)
    assert (await session.exec(count)).one() == 1
    # no time left: nothing computed
    await CatalogVersionService(session).bump()
    await session.commit()
    assert await warmup.fill_matrix_cells(clean_db, time.monotonic() - 1) == 0


async def test_sums_follow_the_loads(session, clean_db, tmp_path):
    await with_study_b(session, clean_db, tmp_path)
    service = PairMomentService(clean_db)
    # a load builds the sums before it ends: the next sync builds them again
    await service.sync()
    assert await service.sync() == []
    dataset = (await session.exec(select(Dataset).where(Dataset.name == "D3"))).one()
    rows = select(func.count()).where(explore_pair_month.c.dataset_id == dataset.id)
    before = (await session.exec(rows)).one()
    assert before > 0
    # a new load of one dataset builds its sums only, to the same rows
    dataset.load_finished_at = dataset.load_finished_at + timedelta(minutes=1)
    session.add(dataset)
    await session.commit()
    assert await service.sync() == [dataset.id]
    assert (await session.exec(rows)).one() == before
    # a deleted space takes its sums with it
    space = (await session.exec(select(Space).where(Space.identifier == "S4"))).one()
    of_space = select(func.count()).where(explore_pair_month.c.space_id == space.id)
    assert (await session.exec(of_space)).one() > 0
    await session.exec(text("DELETE FROM space WHERE id = :id").bindparams(id=space.id))
    await session.commit()
    assert (await session.exec(of_space)).one() == 0
