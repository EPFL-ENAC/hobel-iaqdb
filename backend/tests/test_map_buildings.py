"""The buildings of the data hub map (docs/259-study-page-details-and-readme.md)."""

from api.models.catalog import Building
from api.services.catalog_version import CatalogVersionService
from sqlmodel import select
from tests.fixtures import make_catalog
from tests.test_explore_cache import source


async def place(session, *identifiers: str) -> None:
    """Give coordinates to the fixture buildings with these identifiers."""
    fx = await make_catalog(session)
    for identifier in identifiers:
        building = await session.get(Building, fx.buildings[identifier])
        building.long, building.lat = 8.54, 47.37
    await session.commit()


async def test_map_buildings_name_their_study_and_carry_no_color(session, client):
    await place(session, "B1")

    res = await client.get("/map/buildings")
    assert res.status_code == 200
    features = {f["properties"]["identifier"]: f for f in res.json()["features"]}
    feature = features["B1"]
    assert feature["geometry"]["coordinates"] == [8.54, 47.37]
    properties = feature["properties"]
    # the popup links to the study page by the study identifier
    assert (properties["study_id"], properties["study_name"]) == ("study-a", "Study A")
    assert properties["spaces_count"] == 2
    # all the markers are red: no color for each study
    assert "color" not in properties


async def test_map_buildings_without_coordinates_have_no_geometry(session, client):
    await place(session, "B1")
    building = (
        await session.exec(select(Building).where(Building.identifier == "B2"))
    ).one()
    # a longitude alone is not a point, and a city can be missing
    building.long, building.city = 8.54, None
    await session.commit()

    res = await client.get("/map/buildings")
    assert res.status_code == 200, res.text
    features = {f["properties"]["identifier"]: f for f in res.json()["features"]}
    # the map counts the building in its country
    assert features["B2"]["geometry"] is None
    assert features["B2"]["properties"]["country"] == building.country


async def test_map_buildings_join_the_ventilation_types_of_their_spaces(
    session, client
):
    await place(session, "B1", "B2")
    features = (await client.get("/map/buildings")).json()["features"]
    types = {
        f["properties"]["identifier"]: f["properties"]["mechanical_ventilation_types"]
        for f in features
    }
    # each type once, joined by "|": the filter and the popup split them
    assert sorted(types["B1"].split("|")) == ["mechanical", "natural"]
    assert types["B2"] == "natural"


async def test_map_buildings_are_cached_gzip_and_revalidated(session, client):
    await place(session, "B1")
    first = await client.get("/map/buildings", headers={"Accept-Encoding": "gzip"})
    assert first.status_code == 200, first.text
    assert first.headers["content-encoding"] == "gzip"
    assert first.headers["cache-control"] == "no-cache"
    second = await client.get("/map/buildings")
    assert source(second) == "memory"
    assert second.json() == first.json()
    # a browser that has the buildings gets a 304, without a body
    cached = await client.get(
        "/map/buildings", headers={"If-None-Match": first.headers["etag"]}
    )
    assert cached.status_code == 304
    # a change of the catalog computes them again
    await CatalogVersionService(session).bump()
    await session.commit()
    changed = await client.get("/map/buildings")
    assert source(changed) == "computed"
