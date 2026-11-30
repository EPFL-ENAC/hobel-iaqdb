import json
from datetime import datetime

from api.models.catalog import Building, Instrument, Space, Study
from api.models.measurement import DatasetParameter
from api.services.explore.cache import cache
from api.services.measurement import MeasurementService
from sqlmodel import select
from tests.fixtures import make_catalog, make_fixture


async def loaded_fixture(session, engine, tmp_path):
    cache.clear()
    fx = await make_fixture(session, tmp_path)
    service = MeasurementService(engine)
    for name, paths in fx.files.items():
        await service.load(fx.datasets[name], paths)
    return fx


def buckets_of(body: dict) -> dict:
    return {tuple(b["key"]): b for b in body["buckets"]}


async def test_count_by_dimension(client, session, clean_db, tmp_path):
    await loaded_fixture(session, clean_db, tmp_path)
    response = await client.get(
        "/stats/metadata", params={"entity": "buildings", "by": "country"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["meta"] == {
        "source": "metadata",
        "agg": "count",
        "grain": "entity",
        "dimensions": ["country"],
        "parameters": [],
        "n": 2,
        "version": 1,
    }
    assert body["buckets"] == [
        {"key": ["CH"], "n": 1},
        {"key": ["DE"], "n": 1},
    ]
    response = await client.get(
        "/stats/metadata", params={"entity": "spaces", "by": "ventilation_type,country"}
    )
    assert buckets_of(response.json()) == {
        ("natural", "CH"): {"key": ["natural", "CH"], "n": 1},
        ("natural", "DE"): {"key": ["natural", "DE"], "n": 1},
        ("mechanical", "CH"): {"key": ["mechanical", "CH"], "n": 1},
    }
    # the order is deterministic: n desc then key
    assert [b["key"] for b in response.json()["buckets"]] == [
        ["mechanical", "CH"],
        ["natural", "CH"],
        ["natural", "DE"],
    ]


async def test_count_datasets_with_parameter_and_filter(
    client, session, clean_db, tmp_path
):
    await loaded_fixture(session, clean_db, tmp_path)
    response = await client.get(
        "/stats/metadata",
        params={"entity": "datasets", "by": "parameter", "parameters": "co2,pm2_5"},
    )
    assert buckets_of(response.json()) == {
        ("co2",): {"key": ["co2"], "n": 1},
        ("pm2_5",): {"key": ["pm2_5"], "n": 1},
    }
    assert "unit" not in response.json()["meta"]
    response = await client.get(
        "/stats/metadata",
        params={
            "entity": "datasets",
            "by": "country",
            "filter": json.dumps({"$building": {"country": ["DE"]}}),
        },
    )
    assert response.json()["buckets"] == [{"key": ["DE"], "n": 2}]
    response = await client.get(
        "/stats/metadata",
        params={
            "entity": "studies",
            "by": "climate_zone",
            "filter": json.dumps({"identifier": ["nope"]}),
            "parameters": "co2",
        },
    )
    body = response.json()
    assert body["buckets"] == []
    assert body["meta"]["n"] == 0
    assert body["meta"]["available_parameters"] == []


async def test_count_within_time_range(client, session, clean_db, tmp_path):
    # every reading of the fixture falls within March 2023
    await loaded_fixture(session, clean_db, tmp_path)
    params = {"entity": "datasets", "by": "country"}
    response = await client.get(
        "/stats/metadata", params={**params, "from": "2023-01-01", "to": "2024-01-01"}
    )
    assert buckets_of(response.json()) == {
        ("CH",): {"key": ["CH"], "n": 2},
        ("DE",): {"key": ["DE"], "n": 2},
    }
    response = await client.get(
        "/stats/metadata", params={**params, "from": "2024-01-01"}
    )
    assert response.json()["buckets"] == []
    response = await client.get(
        "/stats/metadata", params={**params, "to": "2023-01-01"}
    )
    assert response.json()["buckets"] == []
    # the parameter and the range hold on the same dataset
    response = await client.get(
        "/stats/metadata",
        params={**params, "parameters": "co2", "from": "2023-03-01"},
    )
    assert buckets_of(response.json()) == {
        ("CH",): {"key": ["CH"], "n": 1},
        ("DE",): {"key": ["DE"], "n": 1},
    }
    # a building or space counts by its own readings, not its study's: only
    # S3 in B2 has pm2_5, though D2 shares the study with B1's S1 and S2
    for entity in ("spaces", "buildings"):
        response = await client.get(
            "/stats/metadata",
            params={
                "entity": entity,
                "by": "country",
                "parameters": "pm2_5",
                "from": "2023-03-01",
            },
        )
        assert response.json()["buckets"] == [{"key": ["DE"], "n": 1}], entity
    response = await client.get(
        "/stats/metadata",
        params={"entity": "spaces", "by": "parameter", "from": "2023-03-01"},
    )
    assert {b["key"][0]: b["n"] for b in response.json()["buckets"]} == {
        "co2": 2,
        "air_temperature": 2,
        "pm2_5": 1,
    }
    response = await client.get(
        "/stats/metadata",
        params={
            "entity": "buildings",
            "agg": "availability",
            "fields": "climate_zone",
            "from": "2024-01-01",
        },
    )
    assert response.json()["buckets"] == [
        {
            "key": ["climate_zone"],
            "n": 0,
            "availability": {"present": 0, "total": 0},
        }
    ]


async def test_buildings_and_spaces_count_by_their_own_readings(
    client, session, clean_db, tmp_path
):
    # without a range too: only S3 in B2 has pm2_5, though D2 shares the
    # study with B1's S1 and S2
    await loaded_fixture(session, clean_db, tmp_path)
    for entity in ("spaces", "buildings"):
        response = await client.get(
            "/stats/metadata",
            params={"entity": entity, "by": "country", "parameters": "pm2_5"},
        )
        assert response.json()["buckets"] == [{"key": ["DE"], "n": 1}], entity
    response = await client.get(
        "/stats/metadata", params={"entity": "spaces", "by": "parameter"}
    )
    assert {b["key"][0]: b["n"] for b in response.json()["buckets"]} == {
        "co2": 2,
        "air_temperature": 2,
        "pm2_5": 1,
    }
    # without a pollutant, every space of the catalog in scope counts
    response = await client.get(
        "/stats/metadata", params={"entity": "spaces", "by": "country"}
    )
    assert buckets_of(response.json()) == {
        ("CH",): {"key": ["CH"], "n": 2},
        ("DE",): {"key": ["DE"], "n": 1},
    }


async def test_statistics_only_pollutant_counts_every_space_of_the_study(
    client, session, clean_db, tmp_path
):
    # D2 also lists relative humidity, with no daily readings of it: only
    # statistics, which name no space, so every space of the study counts
    fx = await loaded_fixture(session, clean_db, tmp_path)
    session.add(
        DatasetParameter(
            dataset_id=fx.datasets["D2"],
            parameter="relative_humidity",
            unit="%",
            n_records=10,
            n_missing=0,
            first_at=datetime(2023, 3, 1),
            last_at=datetime(2023, 3, 2),
            n_buildings=0,
            n_spaces=0,
        )
    )
    await session.commit()
    cache.clear()
    response = await client.get(
        "/stats/metadata", params={"entity": "spaces", "by": "parameter"}
    )
    assert {b["key"][0]: b["n"] for b in response.json()["buckets"]} == {
        "co2": 2,
        "air_temperature": 2,
        "pm2_5": 1,
        "relative_humidity": 3,
    }
    response = await client.get(
        "/stats/metadata",
        params={
            "entity": "buildings",
            "by": "country",
            "parameters": "relative_humidity",
        },
    )
    assert buckets_of(response.json()) == {
        ("CH",): {"key": ["CH"], "n": 1},
        ("DE",): {"key": ["DE"], "n": 1},
    }


async def test_empty_state_lists_available_parameters(
    client, session, clean_db, tmp_path
):
    await loaded_fixture(session, clean_db, tmp_path)
    response = await client.get(
        "/stats/metadata",
        params={"entity": "datasets", "by": "country", "parameters": "radon"},
    )
    body = response.json()
    assert body["buckets"] == []
    assert body["meta"]["available_parameters"] == ["air_temperature", "co2", "pm2_5"]


async def test_availability(client, session, clean_db, tmp_path):
    await loaded_fixture(session, clean_db, tmp_path)
    response = await client.get(
        "/stats/metadata",
        params={
            "entity": "buildings",
            "agg": "availability",
            "fields": "climate_zone,timezone,construction_year",
        },
    )
    assert response.status_code == 200
    assert buckets_of(response.json()) == {
        ("climate_zone",): {
            "key": ["climate_zone"],
            "n": 2,
            "availability": {"present": 2, "total": 2},
        },
        ("construction_year",): {
            "key": ["construction_year"],
            "n": 1,
            "availability": {"present": 1, "total": 2},
        },
        ("timezone",): {
            "key": ["timezone"],
            "n": 0,
            "availability": {"present": 0, "total": 2},
        },
    }
    response = await client.get(
        "/stats/metadata", params={"entity": "spaces", "agg": "availability"}
    )
    keys = {b["key"][0] for b in response.json()["buckets"]}
    assert "occupancy_density" in keys and "id" not in keys and "identifier" not in keys


async def test_building_descriptor_and_band_dimensions(client, session, clean_db):
    cache.clear()
    fx = await make_catalog(session)
    b1 = await session.get(Building, fx.buildings["B1"])
    b1.outdoor_env = "urban"
    session.add(b1)
    await session.commit()

    async def counts(by: str) -> dict:
        response = await client.get(
            "/stats/metadata", params={"entity": "buildings", "by": by}
        )
        assert response.status_code == 200
        return {b["key"][0]: b["n"] for b in response.json()["buckets"]}

    assert await counts("outdoor_env") == {"urban": 1, None: 1}
    # B1 stands at 400 m, built in 1990; B2 has neither
    assert await counts("altitude_band") == {"250": 1, None: 1}
    assert await counts("construction_decade") == {"1990": 1, None: 1}
    # a descriptor dimension is a filter too
    response = await client.get(
        "/stats/metadata",
        params={
            "entity": "buildings",
            "by": "country",
            "filter": json.dumps({"$building": {"outdoor_env": "urban"}}),
        },
    )
    assert [b["key"] for b in response.json()["buckets"]] == [["CH"]]


async def test_validation_errors(client, session, clean_db, tmp_path):
    await loaded_fixture(session, clean_db, tmp_path)
    cases = [
        ({"by": "country"}, "entity is required"),
        ({"entity": "buildings", "by": "nope"}, "unknown dimension"),
        ({"entity": "buildings", "by": "month"}, "time dimensions"),
        ({"entity": "buildings", "parameters": "xyz"}, "unknown parameters"),
        ({"entity": "buildings", "by": "a,b,c"}, "at most 2"),
        ({"entity": "buildings", "filter": "{"}, "not JSON"),
        (
            {"entity": "buildings", "filter": json.dumps({"$building": {"nope": 1}})},
            "unknown filter field",
        ),
        (
            {"entity": "buildings", "agg": "availability", "fields": "nope"},
            "unknown fields",
        ),
    ]
    for params, message in cases:
        response = await client.get("/stats/metadata", params=params)
        assert response.status_code == 422, params
        assert message in json.dumps(response.json()), params


async def test_cache_etag_and_version(client, session, clean_db, tmp_path):
    await loaded_fixture(session, clean_db, tmp_path)
    params = {"entity": "buildings", "by": "country"}
    first = await client.get("/stats/metadata", params=params)
    etag = first.headers["etag"]
    cached = await client.get(
        "/stats/metadata", params=params, headers={"If-None-Match": etag}
    )
    assert cached.status_code == 304
    # the same query with keys in another order and a canonical-equivalent
    # filter hits the same entry
    same = await client.get(
        "/stats/metadata",
        params={"by": "country", "entity": "buildings", "filter": "{}"},
    )
    assert same.headers["etag"] == etag
    # a data change bumps the version and the ETag
    from api.services.catalog_version import CatalogVersionService

    await CatalogVersionService(session).bump()
    await session.commit()
    bumped = await client.get("/stats/metadata", params=params)
    assert bumped.headers["etag"] != etag
    assert bumped.json()["meta"]["version"] == 2


async def test_climate_group_drills_into_its_zones(client, session, clean_db):
    cache.clear()
    fx = await make_catalog(session)
    # B1 is Cfb, B2 is Dfb; "NA" (the raster at sea) is in no group
    session.add_all(
        [
            Building(identifier="B3", climate_zone="Csa", study_id=fx.study_id),
            Building(identifier="B4", climate_zone="NA", study_id=fx.study_id),
            Building(identifier="B5", study_id=fx.study_id),
        ]
    )
    await session.commit()

    async def counts(by: str, filter: dict | None = None) -> dict:
        params = {"entity": "buildings", "by": by}
        if filter is not None:
            params["filter"] = json.dumps({"$building": filter})
        response = await client.get("/stats/metadata", params=params)
        assert response.status_code == 200, response.text
        return {b["key"][0]: b["n"] for b in response.json()["buckets"]}

    assert await counts("climate_group") == {"C": 2, "D": 1, None: 2}
    # a click on a group keeps its zones, as the drill refines the filter
    assert await counts("climate_zone", {"climate_group": "C"}) == {
        "Cfb": 1,
        "Csa": 1,
    }
    # the null group holds what no group maps
    assert await counts("climate_zone", {"climate_group": ["D", None]}) == {
        "Dfb": 1,
        "NA": 1,
        None: 1,
    }
    # with a column criterion next to it
    assert await counts("city", {"climate_group": "C", "country": "CH"}) == {
        "Zurich": 1
    }


async def test_unknown_climate_group_is_refused(client, clean_db):
    # a list or an object is unhashable: refused, not a 500
    for group in ["X", [["C"]], {"a": 1}, ["C", {"a": 1}], 3]:
        response = await client.get(
            "/stats/metadata",
            params={
                "entity": "buildings",
                "by": "climate_zone",
                "filter": json.dumps({"$building": {"climate_group": group}}),
            },
        )
        assert response.status_code == 422, group


async def test_space_and_instrument_dimensions(client, session, clean_db, tmp_path):
    await loaded_fixture(session, clean_db, tmp_path)
    spaces = (await session.exec(select(Space))).all()
    for space in spaces:
        space.air_filtration = "yes" if space.identifier == "S1" else None
    # I1 logs every series, I2 only the 24-h gravimetric pm2_5 sample of S3
    instruments = (await session.exec(select(Instrument))).all()
    grades = {"I1": "low-cost", "I2": "reference-grade"}
    for instrument in instruments:
        instrument.equipment_grade_rating = grades[instrument.identifier]
        instrument.placement = "wall mounted"
    session.add(Study(identifier="study-b", name="Study B"))
    await session.commit()

    async def counts(entity: str, by: str, filter: dict | None = None) -> dict:
        params = {"entity": entity, "by": by}
        if filter is not None:
            params["filter"] = json.dumps(filter)
        response = await client.get("/stats/metadata", params=params)
        assert response.status_code == 200, response.text
        return {b["key"][0]: b["n"] for b in response.json()["buckets"]}

    assert await counts("spaces", "air_filtration") == {"yes": 1, None: 2}
    assert await counts("studies", "instrument_grade") == {
        "low-cost": 1,
        "reference-grade": 1,
        None: 1,
    }
    assert await counts("studies", "placement") == {"wall mounted": 1, None: 1}
    # an entity counts for an instrument only if it holds readings of it:
    # the reference instrument measured D2, in S3 of the school B2
    reference = {"$instrument": {"equipment_grade_rating": "reference-grade"}}
    assert await counts("datasets", "study", reference) == {"study-a": 1}
    assert await counts("buildings", "building_type", reference) == {"school": 1}
    assert await counts("spaces", "space_type", reference) == {"classroom": 1}
    low_cost = {"$instrument": {"equipment_grade_rating": "low-cost"}}
    assert await counts("spaces", "space_type", low_cost) == {
        "office": 1,
        "meeting room": 1,
        "classroom": 1,
    }
