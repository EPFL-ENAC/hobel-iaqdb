from unittest.mock import MagicMock, patch

from api.models.catalog import Building
from api.scripts.fill_regions import fill_regions
from api.services import geo
from api.services.catalog_version import CatalogVersionService
from api.services.geo import GeoService
from api.services.study_parser import StudyParser
from sqlmodel import select


def fake_get(url, params=None, **kwargs):
    resp = MagicMock()
    if "locations" in params:
        resp.json.return_value = {"results": [{"elevation": 495.4}]}
    elif params["q"] == "nowhere":
        resp.json.return_value = []
    else:
        resp.json.return_value = [{"lon": "6.6323", "lat": "46.5197"}]
    return resp


def test_locate_buildings_cached():
    geo._geocode.cache_clear()
    geo._elevation.cache_clear()
    buildings = [
        Building(id=0, identifier="a", city="Lausanne", country="CH"),
        Building(id=1, identifier="b", city=" lausanne ", country="ch"),
        Building(id=2, identifier="c", city="Lausanne", country="CH", altitude=1),
        Building(id=3, identifier="d", city="nowhere", country="CH"),
    ]
    parser = StudyParser()
    with patch.object(geo.requests, "get", side_effect=fake_get) as get:
        parser.locate_buildings(buildings)
    # one geocoding for Lausanne, one for nowhere, one elevation
    assert get.call_count == 3
    a = buildings[0]
    assert (a.long, a.lat, a.altitude) == (6.6323, 46.5197, 495)
    assert a.climate_zone == "Cfb"
    assert a.timezone == "Europe/Zurich"
    assert buildings[1].lat == a.lat
    assert buildings[2].altitude == 1  # existing value kept
    assert buildings[3].lat is None
    assert [e.loc for e in parser.errors] == ["building[3].city"]


def test_locate_failure_not_cached():
    geo._geocode.cache_clear()
    with patch.object(geo.requests, "get", side_effect=OSError("down")):
        assert GeoService().locate("Geneva", "CH") is None
    with patch.object(geo.requests, "get", side_effect=fake_get):
        assert GeoService().locate("Geneva", "CH") is not None


def test_read_region():
    service = GeoService()
    # EPFL, Lausanne
    assert service.readRegion(6.566, 46.519, "CH") == "Vaud"
    assert service.readRegion(6.566, 46.519, "ch") == "Vaud"
    # a point in Switzerland with the country of a neighbor gives no region
    assert service.readRegion(6.566, 46.519, "FR") is None
    # just off the coast of Lisbon: the nearest region of the country
    assert service.readRegion(-9.5, 38.75, "PT") == "Lisboa"
    # a city located by the center of its box, 0.17 off the coast of Shanghai
    assert service.readRegion(122.038, 31.271, "CN") == "Shanghai"
    # further out at sea: no region
    assert service.readRegion(-10.0, 38.75, "PT") is None
    assert service.readRegion(None, 46.519, "CH") is None
    assert service.readRegion(6.566, 46.519, None) is None
    assert service.readRegion(6.566, 46.519, "XX") is None


async def test_fill_regions(session):
    session.add_all(
        [
            Building(identifier="B1", country="CH", long=6.566, lat=46.519),
            Building(identifier="B2", country="CH"),
            Building(identifier="B3", country="CH", region="Zürich"),
        ]
    )
    await session.commit()
    assert await fill_regions(session) == 1
    assert await CatalogVersionService(session).get() == 2
    buildings = (await session.exec(select(Building))).all()
    assert {b.identifier: b.region for b in buildings} == {
        "B1": "Vaud",
        "B2": None,
        # a region set before is kept
        "B3": "Zürich",
    }
