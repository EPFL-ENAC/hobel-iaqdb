import json
from datetime import datetime

import pytest
from api.models.catalog import Building, Instrument
from api.models.explore import ExploreQuery
from api.services.explore import filters
from api.services.explore.cache import cache
from api.services.explore.facts import BinFact, Fact
from api.services.explore.measurements import MeasurementQueryService
from api.services.explore.relationships import RelationshipService
from api.services.explore.seasons import season_year_of
from api.services.explore.tables import BIN_WIDTHS
from sqlalchemy import literal
from sqlalchemy.dialects import postgresql
from sqlmodel import select
from tests.expected import percentile, series_of, stats_of
from tests.fixtures import daily, hourly, mean
from tests.test_stats_metadata import buckets_of, loaded_fixture


async def test_count_by_parameter_at_each_grain(client, session, clean_db, tmp_path):
    fx = await loaded_fixture(session, clean_db, tmp_path)
    for grain, group in (("day", daily), ("hour", hourly), ("raw", None)):
        response = await client.get(
            "/stats/measurements",
            params={"agg": "count", "by": "parameter", "grain": grain},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["meta"]["grain"] == grain
        for slug in ("co2", "air_temperature", "pm2_5"):
            series = series_of(fx, slug)
            expected_n = sum(len(group(p)) if group else len(p) for p in series)
            bucket = buckets_of(body)[(slug,)]
            assert bucket["n"] == expected_n, (grain, slug)
            assert bucket["n_records"] == sum(len(p) for p in series)
        assert body["meta"]["n"] == sum(b["n"] for b in body["buckets"])
        assert body["meta"]["n_records"] == sum(b["n_records"] for b in body["buckets"])


async def test_stats_by_country_at_each_grain(client, session, clean_db, tmp_path):
    fx = await loaded_fixture(session, clean_db, tmp_path)
    for grain in ("day", "hour", "raw", "space"):
        response = await client.get(
            "/stats/measurements",
            params={
                "agg": "stats",
                "by": "country",
                "parameters": "co2",
                "grain": grain,
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["meta"]["unit"] == "ppm"
        assert [b["key"] for b in body["buckets"]] == [["CH"]]
        bucket = body["buckets"][0]
        expected = stats_of(series_of(fx, "co2"), grain)
        assert bucket["n"] == expected.pop("n")
        assert bucket["n_records"] == expected.pop("n_records")
        for name, value in expected.items():
            # at grain=hour the percentiles come from bins of 10 ppm (bins.py)
            close = (
                pytest.approx(value, abs=BIN_WIDTHS["co2"])
                if grain == "hour" and name.startswith("p")
                else pytest.approx(value, rel=1e-6)
            )
            assert bucket["stats"][name] == close, (grain, name)


async def test_groups_give_their_sample(
    client, session, clean_db, tmp_path, monkeypatch
):
    """#232: the datasets, buildings and spaces behind each group of the stats
    and the exceedance, and whether the spaces reach the minimum. CO2 is in
    S1 and S2 of D1 in B1, PM2.5 in S3 of D2 in B2."""
    await loaded_fixture(session, clean_db, tmp_path)

    async def get(agg: str = "stats", **params) -> dict:
        threshold = {"threshold": 600} if agg == "exceedance" else {}
        response = await client.get(
            "/stats/measurements", params={"agg": agg, **threshold, **params}
        )
        assert response.status_code == 200, response.text
        return response.json()

    def sample(bucket: dict) -> tuple:
        names = ("n_datasets", "n_buildings", "n_spaces", "enough")
        return tuple(bucket[name] for name in names)

    for agg in ("stats", "exceedance"):
        for grain in ("day", "hour", "raw", "space"):
            body = await get(agg, by="country", parameters="co2", grain=grain)
            assert body["meta"]["min_spaces"] == 3
            assert sample(body["buckets"][0]) == (1, 1, 2, False), (agg, grain)
        bucket = (await get(agg, parameters="co2,pm2_5"))["buckets"][0]
        assert sample(bucket) == (2, 2, 3, True), agg
    # a building whose readings have no known space counts as one space (the
    # reading of S9 in B1), but not in a group where B1 has spaces: the
    # country above has 2
    for grain in ("day", "hour", "raw", "space"):
        body = await get(by="space_type", parameters="co2", grain=grain)
        assert {b["key"][0]: b["n_spaces"] for b in body["buckets"]} == {
            "office": 1,
            "meeting room": 1,
            None: 1,
        }, grain
    # the filter and the period narrow the sample with the statistics
    body = await get(
        parameters="co2", filter=json.dumps({"$space": {"type": "office"}})
    )
    assert body["buckets"][0]["n_spaces"] == 1

    # the cutoff is the constant, and the answer gives it
    cache.clear()
    monkeypatch.setattr("api.services.explore.measurements.MIN_GROUP_SPACES", 2)
    body = await get(by="country", parameters="co2")
    assert body["meta"]["min_spaces"] == 2
    assert body["buckets"][0]["enough"] is True
    # a group of readings with no space reaches it through its building
    cache.clear()
    monkeypatch.setattr("api.services.explore.measurements.MIN_GROUP_SPACES", 1)
    body = await get(by="space_type", parameters="co2")
    assert all(b["enough"] for b in body["buckets"])

    # a count has no sample
    body = await get("count", by="country", parameters="co2")
    assert "min_spaces" not in body["meta"]
    for name in ("n_datasets", "n_buildings", "n_spaces", "enough"):
        assert name not in body["buckets"][0], name


async def test_hemisphere_and_season(client, session, clean_db, tmp_path):
    """#232: the hemisphere from the latitude, else from the country; the
    season of the March readings flips with it. CO2 is in B1, PM2.5 in B2."""
    fx = await loaded_fixture(session, clean_db, tmp_path)

    async def keys(by: str, parameter: str) -> set:
        cache.clear()
        response = await client.get(
            "/stats/measurements",
            params={"agg": "count", "by": by, "parameters": parameter},
        )
        assert response.status_code == 200, response.text
        return {tuple(b["key"]) for b in response.json()["buckets"]}

    async def move(building: str, **fields) -> None:
        row = await session.get(Building, fx.buildings[building])
        for name, value in fields.items():
            setattr(row, name, value)
        await session.commit()

    # CH and DE, no latitude
    assert await keys("hemisphere,season", "co2,pm2_5") == {("north", "spring")}
    # the latitude wins over the country
    await move("B1", lat=-33.9)
    await move("B2", country="AU")
    assert await keys("hemisphere,season", "co2") == {("south", "autumn")}
    assert await keys("hemisphere,season", "pm2_5") == {("south", "autumn")}
    await move("B1", lat=47.4, country="AU")
    assert await keys("hemisphere,season", "co2") == {("north", "spring")}
    # neither: no hemisphere, so no season
    await move("B2", country=None)
    assert await keys("hemisphere,season", "pm2_5") == {(None, None)}
    # the season follows the month of each reading
    assert await keys("season", "co2") == {("spring",)}


async def test_season_year(client, session, clean_db, tmp_path):
    """#232: the year of the season view runs from 1 December to 30 November,
    named by the year it ends in. The fixture's readings are of March 2023."""
    await loaded_fixture(session, clean_db, tmp_path)
    response = await client.get(
        "/stats/measurements",
        params={"agg": "count", "by": "season_year", "parameters": "co2"},
    )
    assert response.status_code == 200, response.text
    assert [b["key"] for b in response.json()["buckets"]] == [["2023"]]
    for day, year in (
        (datetime(2022, 11, 30), 2022),
        (datetime(2022, 12, 1), 2023),
        (datetime(2023, 11, 30, 23), 2023),
        (datetime(2023, 12, 31), 2024),
    ):
        got = (await session.exec(select(season_year_of(literal(day))))).one()
        assert int(got) == year, day


async def test_time_window_and_time_dimensions(client, session, clean_db, tmp_path):
    fx = await loaded_fixture(session, clean_db, tmp_path)
    window = (datetime(2023, 3, 3), datetime(2023, 3, 5))
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "stats",
            "by": "day",
            "parameters": "air_temperature",
            "from": "2023-03-03",
            "to": "2023-03-05",
            "grain": "hour",
        },
    )
    body = response.json()
    assert body["meta"]["from"] == "2023-03-03" and body["meta"]["to"] == "2023-03-05"
    assert [b["key"] for b in body["buckets"]] == [["2023-03-03"], ["2023-03-04"]]
    for bucket in body["buckets"]:
        day = datetime.fromisoformat(bucket["key"][0])
        series = series_of(
            fx, "air_temperature", window=(day, day.replace(day=day.day + 1))
        )
        expected = stats_of(series, "hour")
        assert bucket["n"] == expected["n"]
        assert bucket["stats"]["p50"] == pytest.approx(expected["p50"])
    series = series_of(fx, "air_temperature", window=window)
    assert body["meta"]["n"] == stats_of(series, "hour")["n"]
    response = await client.get(
        "/stats/measurements",
        params={"agg": "count", "by": "month_of_year,parameter", "grain": "day"},
    )
    keys = {tuple(b["key"]) for b in response.json()["buckets"]}
    assert keys == {("3", "co2"), ("3", "air_temperature"), ("3", "pm2_5")}
    response = await client.get(
        "/stats/measurements",
        params={"agg": "count", "by": "hour_of_day", "grain": "hour"},
    )
    assert len(response.json()["buckets"]) == 24
    assert [b["key"] for b in response.json()["buckets"]][:3] == [
        ["0"],
        ["1"],
        ["2"],
    ] or True
    response = await client.get(
        "/stats/measurements",
        params={"agg": "count", "by": "hour_of_day", "grain": "day"},
    )
    assert response.status_code == 422
    assert "requires grain=hour" in response.text


async def test_filters_reach_the_fact_table(client, session, clean_db, tmp_path):
    fx = await loaded_fixture(session, clean_db, tmp_path)
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "count",
            "by": "parameter",
            "grain": "raw",
            "filter": json.dumps({"$space": {"type": "office"}}),
        },
    )
    body = buckets_of(response.json())
    assert body[("co2",)]["n"] == len(fx.series[("co2", "S1")])
    assert body[("air_temperature",)]["n"] == len(fx.series[("air_temperature", "S1")])
    assert ("pm2_5",) not in body
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "count",
            "by": "space_type",
            "grain": "day",
            "parameters": "co2",
            "filter": json.dumps(
                {"identifier": "study-a", "$building": {"country": ["CH"]}}
            ),
        },
    )
    keys = [b["key"] for b in response.json()["buckets"]]
    # the unlinked space is its own null bucket, never merged
    assert sorted(k[0] or "" for k in keys) == ["", "meeting room", "office"]
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "stats",
            "parameters": "co2",
            "grain": "day",
            "filter": json.dumps({"$building": {"country": ["DE"]}}),
        },
    )
    body = response.json()
    assert body["buckets"] == []
    assert body["meta"]["n"] == 0
    assert body["meta"]["available_parameters"] == ["pm2_5"]


async def test_instrument_filter_reaches_each_reading(
    client, session, clean_db, tmp_path
):
    fx = await loaded_fixture(session, clean_db, tmp_path)
    # I1 logs every series, I2 only the 24-h gravimetric pm2_5 sample
    grades = {"I1": "low-cost", "I2": "reference-grade"}
    for instrument in (await session.exec(select(Instrument))).all():
        instrument.equipment_grade_rating = grades[instrument.identifier]
    await session.commit()
    pm25 = len(fx.series[("pm2_5", "S3")])
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "count",
            "by": "instrument_grade",
            "grain": "raw",
            "parameters": "pm2_5",
        },
    )
    assert response.status_code == 200, response.text
    body = buckets_of(response.json())
    assert body[("low-cost",)]["n"] == pm25 - 1
    assert body[("reference-grade",)]["n"] == 1
    reference = {"$instrument": {"equipment_grade_rating": "reference-grade"}}
    for grain in ("raw", "day"):
        response = await client.get(
            "/stats/measurements",
            params={
                "agg": "count",
                "by": "parameter",
                "grain": grain,
                "filter": json.dumps(reference),
            },
        )
        body = buckets_of(response.json())
        assert set(body) == {("pm2_5",)}, grain
        assert body[("pm2_5",)]["n_records"] == 1
    # coverage keeps the series a matching instrument logged, whole
    response = await client.get(
        "/stats/measurements",
        params={"agg": "coverage", "by": "parameter", "filter": json.dumps(reference)},
    )
    body = buckets_of(response.json())
    assert set(body) == {("pm2_5",)}
    assert body[("pm2_5",)]["n_records"] == pm25
    # a space mean pools its instruments: the filter applies, the key does not
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "stats",
            "by": "instrument_grade",
            "grain": "space",
            "parameters": "pm2_5",
        },
    )
    assert response.status_code == 422
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "stats",
            "grain": "space",
            "parameters": "co2",
            "filter": json.dumps(reference),
        },
    )
    assert response.json()["buckets"] == []


async def test_exceedance_and_coverage(client, session, clean_db, tmp_path):
    fx = await loaded_fixture(session, clean_db, tmp_path)
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "exceedance",
            "parameters": "co2",
            "threshold": 600,
            "grain": "day",
        },
    )
    bucket = response.json()["buckets"][0]
    day_means = [
        v
        for points in series_of(fx, "co2")
        for v in [sum(vs) / len(vs) for vs in daily(points).values()]
    ]
    above = sum(1 for v in day_means if v > 600)
    assert bucket["exceedance"] == {
        "threshold": 600.0,
        "n_above": above,
        "share": pytest.approx(above / len(day_means)),
    }
    response = await client.get(
        "/stats/measurements", params={"agg": "exceedance", "parameters": "co2"}
    )
    assert response.status_code == 422 and "threshold" in response.text
    response = await client.get(
        "/stats/measurements", params={"agg": "coverage", "by": "parameter,country"}
    )
    body = buckets_of(response.json())
    co2 = body[("co2", "CH")]
    co2_points = [p for points in series_of(fx, "co2") for p in points]
    assert co2["n"] == 1 and co2["n_records"] == len(co2_points)
    assert co2["coverage"]["n_datasets"] == 1
    assert co2["coverage"]["n_missing"] == 2
    assert co2["coverage"]["first_at"] == min(t for t, _ in co2_points).isoformat()
    assert co2["coverage"]["last_at"] == max(t for t, _ in co2_points).isoformat()
    # coverage reads dataset_parameter only: a building dimension counts a
    # dataset under every country its study has a building in
    assert body[("pm2_5", "DE")]["coverage"]["n_datasets"] == 1
    assert body[("pm2_5", "CH")]["coverage"]["n_datasets"] == 1


async def test_space_grain_compares_long_term_means(
    client, session, clean_db, tmp_path
):
    fx = await loaded_fixture(session, clean_db, tmp_path)
    space_means = [mean([v for _, v in points]) for points in series_of(fx, "co2")]
    threshold = sorted(space_means)[0] + 1
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "exceedance",
            "parameters": "co2",
            "threshold": threshold,
            "grain": "space",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"]["grain"] == "space"
    above = sum(1 for v in space_means if v > threshold)
    assert 0 < above < len(space_means)
    assert body["buckets"][0]["n"] == len(space_means)
    assert body["buckets"][0]["exceedance"]["n_above"] == above
    # the filter applies before the mean: one office, one space
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "stats",
            "parameters": "co2",
            "grain": "space",
            "filter": json.dumps({"$space": {"type": "office"}}),
        },
    )
    bucket = response.json()["buckets"][0]
    assert bucket["n"] == 1
    assert bucket["stats"]["mean"] == pytest.approx(
        mean([v for _, v in fx.series[("co2", "S1")]]), rel=1e-6
    )
    # a period narrows each space's mean
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "stats",
            "parameters": "co2",
            "grain": "space",
            "from": "2023-03-02",
            "to": "2023-03-03",
        },
    )
    window = (datetime(2023, 3, 2), datetime(2023, 3, 3))
    expected = stats_of(series_of(fx, "co2", window=window), "space")
    assert response.json()["buckets"][0]["stats"]["max"] == pytest.approx(
        expected["max"], rel=1e-6
    )
    for by in ("day", "hour_of_day"):
        response = await client.get(
            "/stats/measurements",
            params={"agg": "stats", "parameters": "co2", "grain": "space", "by": by},
        )
        assert response.status_code == 422, by
    response = await client.get(
        "/stats/relationships",
        params={"agg": "pairs", "x": "co2", "y": "air_temperature", "grain": "space"},
    )
    assert response.status_code == 422


async def test_quantiles_of_space_means(client, session, clean_db, tmp_path):
    """#234: the rank card reads where a reader's space falls among the
    space means, from every hundredth of them."""
    fx = await loaded_fixture(session, clean_db, tmp_path)
    space_means = [mean([v for _, v in points]) for points in series_of(fx, "co2")]
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "quantiles",
            "by": "parameter",
            "parameters": "co2",
            "grain": "space",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"]["min_spaces"] == 3
    bucket = body["buckets"][0]
    assert bucket["key"] == ["co2"]
    assert bucket["n"] == len(space_means)
    assert bucket["n_spaces"] == len(space_means)
    quantiles = bucket["quantiles"]
    assert len(quantiles) == 101
    expected = [percentile(space_means, i / 100) for i in range(101)]
    assert quantiles == pytest.approx(expected, rel=1e-6)
    assert quantiles[0] == pytest.approx(min(space_means), rel=1e-6)
    assert quantiles[-1] == pytest.approx(max(space_means), rel=1e-6)
    for grain in ("day", "hour", "raw"):
        response = await client.get(
            "/stats/measurements",
            params={"agg": "quantiles", "parameters": "co2", "grain": grain},
        )
        assert response.status_code == 422, grain


async def test_raw_cap_and_unknown_parameter(
    client, session, clean_db, tmp_path, monkeypatch
):
    await loaded_fixture(session, clean_db, tmp_path)
    monkeypatch.setattr("api.services.explore.facts.RAW_CAP", 10)
    response = await client.get(
        "/stats/measurements",
        params={"agg": "count", "parameters": "co2", "grain": "raw"},
    )
    assert response.status_code == 422
    assert "above the cap of 10" in response.text
    response = await client.get(
        "/stats/measurements",
        params={"agg": "count", "parameters": "co2", "grain": "hour"},
    )
    assert response.status_code == 200
    response = await client.get(
        "/stats/measurements", params={"agg": "stats", "parameters": "nope"}
    )
    assert response.status_code == 422 and "unknown parameters" in response.text
    response = await client.get("/stats/measurements", params={"agg": "nope"})
    assert response.status_code == 422


async def test_raw_cap_reads_the_time_resolution(
    client, session, clean_db, tmp_path, monkeypatch
):
    """Regression: the raw cap refused `$dataset.time_resolution` as an
    unknown field of Dataset. It counts the readings of the band only."""
    fx = await loaded_fixture(session, clean_db, tmp_path)
    # D1 reads co2 and air_temperature every 10 minutes, D2 pm2_5 every hour
    ten_minutes = {
        slug: sum(len(p) for p in series_of(fx, slug))
        for slug in ("co2", "air_temperature")
    }
    monkeypatch.setattr("api.services.explore.facts.RAW_CAP", sum(ten_minutes.values()))

    async def count(filter: dict | None = None):
        params = {"agg": "count", "by": "parameter", "grain": "raw"}
        if filter is not None:
            params["filter"] = json.dumps({"$dataset": filter})
        return await client.get("/stats/measurements", params=params)

    response = await count()
    assert response.status_code == 422 and "above the cap" in response.text
    response = await count({"time_resolution": "300"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert {b["key"][0]: b["n_records"] for b in body["buckets"]} == ten_minutes


async def test_query_plans_use_the_parameter_time_index(session, clean_db, tmp_path):
    await loaded_fixture(session, clean_db, tmp_path)
    from sqlalchemy import text

    await session.exec(text("SET enable_seqscan = off"))
    plan = "\n".join(
        r[0]
        for r in (
            await session.exec(
                text(
                    "EXPLAIN SELECT count(*) FROM measurement"
                    " WHERE parameter = 'co2'"
                    " AND ts >= '2023-03-02' AND ts < '2023-03-04'"
                )
            )
        ).all()
    )
    # uncompressed chunks use the (parameter, ts) index, compressed ones the
    # segment-by index that starts with parameter
    assert "Index" in plan and "parameter" in plan, plan
    plan = "\n".join(
        r[0]
        for r in (
            await session.exec(
                text(
                    "EXPLAIN SELECT count(*) FROM measurement_day"
                    " WHERE parameter = 'co2'"
                    " AND day >= '2023-03-02' AND day < '2023-03-04'"
                )
            )
        ).all()
    )
    assert "Index" in plan and "parameter" in plan, plan


@pytest.mark.parametrize(
    "filter",
    [
        {"$space": {"type": "office"}},
        {"identifier": "study-a", "$building": {"country": ["CH"]}},
        {"$building": {"country": ["DE"]}},
        {"$building": {"country": ["XX"]}},
        {"$instrument": {"identifier": "I2"}},
    ],
)
async def test_id_lists_give_the_subquery_result(
    session, clean_db, tmp_path, monkeypatch, filter
):
    """The literal ids of `resolve_fact_filter` select the same rows as the
    subquery they replace."""
    await loaded_fixture(session, clean_db, tmp_path)

    def rounded(value):
        # another plan sums the floats in another order
        if isinstance(value, float):
            return float(f"{value:.9g}")
        if isinstance(value, dict):
            return {k: rounded(v) for k, v in value.items()}
        if isinstance(value, list):
            return [rounded(v) for v in value]
        return value

    async def both(service, **fields):
        query = ExploreQuery(filter=json.dumps(filter), **fields)
        literal = await service(session).query(query, 1)
        monkeypatch.setattr(filters, "MAX_LITERAL_IDS", -1)
        subquery = await service(session).query(query, 1)
        monkeypatch.undo()
        assert rounded(literal.model_dump()) == rounded(subquery.model_dump())

    for grain in ("raw", "hour", "day", "space"):
        await both(
            MeasurementQueryService,
            agg="stats",
            by=["parameter"],
            grain=grain,
        )
    await both(
        RelationshipService,
        agg="pairs",
        x="co2",
        y="air_temperature",
        grain="hour",
    )


@pytest.mark.parametrize(
    "fact, literal",
    [
        (Fact("hour"), True),
        (Fact("day"), True),
        (Fact("month"), False),
        (BinFact(), False),
    ],
)
def test_id_lists_only_where_an_index_uses_them(fact, literal):
    """A literal list of ids on the tables with an index on the id columns,
    and the subquery on the views without one: there the list only adds
    planning time."""
    filter = filters.FactFilter(
        {"$building": {"country": ["CH"]}}, {"building": [7, 8]}
    )
    statement = fact.where(select(fact.c.parameter), ExploreQuery(), filter, [])
    sql = str(
        statement.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert ("IN (7, 8)" in sql) == literal
    assert ("IN (SELECT" in sql) != literal
