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


async def test_count_and_filter_by_region(client, session, clean_db, tmp_path):
    # the country drills to its regions, a region to its cities
    await loaded_fixture(session, clean_db, tmp_path)
    response = await client.get(
        "/stats/metadata", params={"entity": "buildings", "by": "region,country"}
    )
    assert response.json()["buckets"] == [
        {"key": ["Berlin", "DE"], "n": 1},
        {"key": ["Zürich", "CH"], "n": 1},
    ]
    response = await client.get(
        "/stats/metadata",
        params={
            "entity": "buildings",
            "by": "city",
            "filter": json.dumps({"$building": {"region": ["Zürich"]}}),
        },
    )
    assert response.json()["buckets"] == [{"key": ["Zurich"], "n": 1}]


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


async def test_buildings_by_id_follow_the_filters(client, session, clean_db, tmp_path):
    # the data hub map shows the buildings of these buckets
    fx = await loaded_fixture(session, clean_db, tmp_path)
    b1, b2 = str(fx.buildings["B1"]), str(fx.buildings["B2"])

    async def ids(**params) -> set:
        response = await client.get(
            "/stats/metadata",
            params={"entity": "buildings", "by": "building", **params},
        )
        assert response.status_code == 200
        return {b["key"][0] for b in response.json()["buckets"]}

    assert await ids() == {b1, b2}
    assert await ids(filter=json.dumps({"$building": {"country": "CH"}})) == {b1}
    # only S3 in B2 has pm2_5
    assert await ids(parameters="pm2_5") == {b2}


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


async def test_availability_counts_unknown_as_no_value(client, session, clean_db):
    cache.clear()
    fx = await make_catalog(session)
    b1 = await session.get(Building, fx.buildings["B1"])
    b2 = await session.get(Building, fx.buildings["B2"])
    b1.socioeconomic_status = " Unknown"
    b2.socioeconomic_status = "low-income"
    b1.age_group = ""
    session.add_all([b1, b2])
    await session.commit()
    response = await client.get(
        "/stats/metadata",
        params={
            "entity": "buildings",
            "agg": "availability",
            "fields": "socioeconomic_status,age_group,construction_year",
        },
    )
    assert {b["key"][0]: b["availability"] for b in response.json()["buckets"]} == {
        "socioeconomic_status": {"present": 1, "total": 2},
        "age_group": {"present": 0, "total": 2},
        "construction_year": {"present": 1, "total": 2},
    }


async def test_instrument_availability_follows_the_filters(
    client, session, clean_db, tmp_path
):
    fx = await loaded_fixture(session, clean_db, tmp_path)
    instruments = {
        i.identifier: i for i in (await session.exec(select(Instrument))).all()
    }
    instruments["I1"].placement = "desk"
    instruments["I1"].equipment_grade_rating = "research"
    instruments["I2"].placement = "unknown"
    session.add_all(instruments.values())
    await session.commit()

    async def availability(**params) -> dict:
        response = await client.get(
            "/stats/metadata",
            params={
                "entity": "instruments",
                "agg": "availability",
                "fields": "placement,equipment_grade_rating",
                **params,
            },
        )
        assert response.status_code == 200, response.text
        return {b["key"][0]: b["availability"] for b in response.json()["buckets"]}

    assert await availability() == {
        "placement": {"present": 1, "total": 2},
        "equipment_grade_rating": {"present": 1, "total": 2},
    }
    # I1 measured in both buildings, I2 in B2 only
    swiss = json.dumps({"$building": {"country": "CH"}})
    assert await availability(filter=swiss) == {
        "placement": {"present": 1, "total": 1},
        "equipment_grade_rating": {"present": 1, "total": 1},
    }
    in_s3 = json.dumps({"$space": {"id": [fx.spaces["S3"]]}})
    assert (await availability(filter=in_s3))["placement"] == {
        "present": 1,
        "total": 2,
    }
    # D2's pm2_5 series overlaps the range, but I2's only reading (the
    # 2023-03-07 sample) falls after it: I2 does not count
    before_sample = {"from": "2023-03-01", "to": "2023-03-07"}
    assert (await availability(**before_sample))["placement"] == {
        "present": 1,
        "total": 1,
    }
    # a range after every reading leaves no instrument
    assert (await availability(**{"from": "2030-01-01"}))["placement"] == {
        "present": 0,
        "total": 0,
    }
    response = await client.get(
        "/stats/metadata",
        params={"entity": "instruments", "by": "placement", "parameters": "co2"},
    )
    assert response.json()["buckets"] == [{"key": ["desk"], "n": 1}]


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


async def test_ashrae_group_drills_into_its_zones(client, session, clean_db):
    cache.clear()
    fx = await make_catalog(session)
    session.add_all(
        [
            Building(identifier="B3", ashrae_zone="4A", study_id=fx.study_id),
            Building(identifier="B4", ashrae_zone="4C", study_id=fx.study_id),
            Building(identifier="B5", ashrae_zone="7", study_id=fx.study_id),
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

    # B1 and B2 of the catalog have no ASHRAE zone
    assert await counts("ashrae_group") == {"4": 2, "7": 1, None: 2}
    assert await counts("ashrae_zone", {"ashrae_group": "4"}) == {"4A": 1, "4C": 1}
    assert await counts("ashrae_zone", {"ashrae_zone": ["7"]}) == {"7": 1}
    assert await counts("ashrae_zone", {"ashrae_group": [None]}) == {None: 2}
    for group in ["9", "4A", [["4"]], 4]:
        response = await client.get(
            "/stats/metadata",
            params={
                "entity": "buildings",
                "by": "ashrae_zone",
                "filter": json.dumps({"$building": {"ashrae_group": group}}),
            },
        )
        assert response.status_code == 422, group


async def test_building_category_drills_into_its_types(client, session, clean_db):
    cache.clear()
    fx = await make_catalog(session)
    b1 = await session.get(Building, fx.buildings["B1"])
    b2 = await session.get(Building, fx.buildings["B2"])
    b1.type, b2.type = "dwelling", "row-house"
    session.add_all(
        [
            b1,
            b2,
            Building(identifier="B3", type="School", study_id=fx.study_id),
            Building(identifier="B4", type="ice arena", study_id=fx.study_id),
            Building(identifier="B5", type="unknown", study_id=fx.study_id),
            Building(identifier="B6", study_id=fx.study_id),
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

    # a type of no category is "other"; no type and "unknown" are in none
    assert await counts("building_category") == {
        "residential": 2,
        "school": 1,
        "other": 1,
        None: 2,
    }
    # a click on a category keeps its types, as the drill refines the filter
    assert await counts("building_type", {"building_category": "residential"}) == {
        "dwelling": 1,
        "row-house": 1,
    }
    assert await counts("building_type", {"building_category": ["other", None]}) == {
        "ice arena": 1,
        "unknown": 1,
        None: 1,
    }
    for category in ["villa", [["school"]], 3]:
        response = await client.get(
            "/stats/metadata",
            params={
                "entity": "buildings",
                "by": "building_type",
                "filter": json.dumps({"$building": {"building_category": category}}),
            },
        )
        assert response.status_code == 422, category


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


async def test_time_resolution_counts_and_drills(client, session, clean_db, tmp_path):
    fx = await loaded_fixture(session, clean_db, tmp_path)

    async def get(entity: str, by: str, filter: dict | None = None, **params):
        params = {"entity": entity, "by": by, **params}
        if filter is not None:
            params["filter"] = json.dumps({"$dataset": filter})
        response = await client.get("/stats/metadata", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    # D1 reads every 10 minutes, D2 every hour: one row per parameter
    body = await get("datasets", "time_resolution,parameter")
    assert buckets_of(body) == {
        ("300", "air_temperature"): {"key": ["300", "air_temperature"], "n": 1},
        ("300", "co2"): {"key": ["300", "co2"], "n": 1},
        ("900", "pm2_5"): {"key": ["900", "pm2_5"], "n": 1},
    }
    # a click keeps the parameters in the band, and the spaces that read them
    body = await get("spaces", "space_type", {"time_resolution": "300"})
    assert buckets_of(body) == {  # S1 and S2
        ("office",): {"key": ["office"], "n": 1},
        ("meeting room",): {"key": ["meeting room"], "n": 1},
    }
    body = await get("datasets", "parameter", {"time_resolution": "300"})
    assert {b["key"][0] for b in body["buckets"]} == {"co2", "air_temperature"}
    # the same row as `parameters`: D1 has no pm2_5, D2 no 10-minute readings
    body = await get(
        "datasets", "dataset", {"time_resolution": "300"}, parameters="pm2_5"
    )
    assert body["buckets"] == []
    # the empty state reads the readings of the band
    assert body["meta"]["available_parameters"] == ["air_temperature", "co2"]

    # bands in the order of their bounds, not by count; no time step last
    pm = await session.get(DatasetParameter, (fx.datasets["D2"], "pm2_5"))
    pm.time_step = 30
    temperature = await session.get(
        DatasetParameter, (fx.datasets["D1"], "air_temperature")
    )
    temperature.time_step = None
    session.add_all([pm, temperature])
    await session.commit()
    cache.clear()
    body = await get("spaces", "time_resolution")
    assert body["buckets"] == [
        {"key": ["0"], "n": 1},
        {"key": ["300"], "n": 2},
        {"key": [None], "n": 2},
    ]
    body = await get("datasets", "parameter", {"time_resolution": ["0", None]})
    assert {b["key"][0] for b in body["buckets"]} == {"pm2_5", "air_temperature"}


async def test_study_duration_counts_and_drills(client, session, clean_db):
    cache.clear()
    await make_catalog(session)  # study-a has no duration
    session.add_all(
        [
            Study(identifier=f"s-{months}", name=f"{months} months", duration=months)
            for months in (1, 2, 3, 12, 30, 36)
        ]
        + [Study(identifier="s-none", name="No duration")]
    )
    await session.commit()

    async def get(by: str, filter: dict | None = None):
        params = {"entity": "studies", "by": by}
        if filter is not None:
            params["filter"] = json.dumps(filter)
        return await client.get("/stats/metadata", params=params)

    response = await get("study_duration")
    assert response.status_code == 200, response.text
    # a band is keyed by its lower bound, and the bands keep their order
    assert response.json()["buckets"] == [
        {"key": ["0"], "n": 1},
        {"key": ["1"], "n": 2},
        {"key": ["6"], "n": 1},
        {"key": ["24"], "n": 2},
        {"key": [None], "n": 2},
    ]
    response = await get("study", {"study_duration": "24"})
    assert {b["key"][0] for b in response.json()["buckets"]} == {"s-30", "s-36"}
    response = await get("study", {"study_duration": ["0", None]})
    assert {b["key"][0] for b in response.json()["buckets"]} == {
        "s-1",
        "s-none",
        "study-a",
    }
    for band in ["5", ["1", "7"], {"a": 1}, 3]:
        response = await get("study", {"study_duration": band})
        assert response.status_code == 422, band
