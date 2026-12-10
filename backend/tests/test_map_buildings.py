"""The buildings of the data hub map (docs/259-study-page-details-and-readme.md)."""

from api.models.catalog import Building
from tests.fixtures import make_catalog


async def test_map_buildings_name_their_study_and_carry_no_color(session, client):
    fx = await make_catalog(session)
    building = await session.get(Building, fx.buildings["B1"])
    building.long, building.lat = 8.54, 47.37
    await session.commit()

    res = await client.get("/map/buildings")
    assert res.status_code == 200
    # B2 has no coordinates, so the map leaves it out
    (feature,) = res.json()["features"]
    assert feature["geometry"]["coordinates"] == [8.54, 47.37]
    properties = feature["properties"]
    # the popup links to the study page by the study identifier
    assert (properties["study_id"], properties["study_name"]) == ("study-a", "Study A")
    assert properties["spaces_count"] == 2
    # all the markers are red: no color for each study
    assert "color" not in properties
    # the distinct types of its spaces, joined by "|"
    assert properties["mechanical_ventilation_types"] == "mechanical|natural"


async def test_map_buildings_are_gzipped_when_the_client_accepts_it(session, client):
    fx = await make_catalog(session)
    building = await session.get(Building, fx.buildings["B1"])
    building.long, building.lat = 8.54, 47.37
    await session.commit()

    res = await client.get("/map/buildings", headers={"Accept-Encoding": "gzip"})
    assert res.headers["content-encoding"] == "gzip"
    assert len(res.json()["features"]) == 1

    res = await client.get("/map/buildings", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in res.headers
    assert len(res.json()["features"]) == 1
