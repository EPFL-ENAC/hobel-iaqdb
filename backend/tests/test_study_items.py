"""Study sub-listings are paged and sorted server-side."""

import json

from api.models.catalog import Building, Study
from tests.fixtures import make_catalog


async def test_study_buildings_paged_and_sorted(session, client):
    fx = await make_catalog(session)
    params = {"range": json.dumps([0, 0]), "sort": json.dumps(["identifier", "DESC"])}
    res = await client.get(f"/catalog/study/{fx.study_id}/buildings", params=params)
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 2
    assert [b["identifier"] for b in body["data"]] == ["B2"]
    assert [s["identifier"] for s in body["data"][0]["spaces"]] == ["S3"]

    res = await client.get(f"/catalog/study/{fx.study_id}/datasets")
    assert res.json()["total"] == 2 and len(res.json()["data"]) == 2


async def test_study_summaries_skip_buildings_without_country(session, client):
    fx = await make_catalog(session)
    session.add(Building(identifier="B3", study_id=fx.study_id))
    await session.commit()
    res = await client.get(
        "/catalog/study-summaries", params={"range": json.dumps([0, 9])}
    )
    assert res.status_code == 200
    (summary,) = res.json()["data"]
    assert summary["name"] == "Study A"
    assert sorted(summary["countries"]) == ["CH", "DE"]


async def test_study_summaries_carry_years_and_counts(session, client):
    fx = await make_catalog(session)
    study = await session.get(Study, fx.study_id)
    study.start_year, study.end_year = 2019, 2021
    session.add(Building(identifier="B3", study_id=fx.study_id))
    await session.commit()
    res = await client.get(
        "/catalog/study-summaries", params={"range": json.dumps([0, 9])}
    )
    assert res.status_code == 200
    (summary,) = res.json()["data"]
    assert (summary["start_year"], summary["end_year"]) == (2019, 2021)
    assert (summary["buildings_count"], summary["datasets_count"]) == (3, 2)


async def test_study_summaries_of_a_study_without_buildings(session, client):
    await make_catalog(session)
    session.add(Study(identifier="study-b", name="Study B"))
    await session.commit()
    params = {"range": json.dumps([0, 9]), "sort": json.dumps(["identifier", "ASC"])}
    res = await client.get("/catalog/study-summaries", params=params)
    assert res.status_code == 200
    a, b = res.json()["data"]
    assert a["cities"] == ["Berlin, DE", "Zurich, CH"]
    assert (b["buildings_count"], b["datasets_count"]) == (0, 0)
    assert (b["countries"], b["cities"]) == ([], [])
