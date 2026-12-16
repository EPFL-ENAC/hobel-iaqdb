"""The statistics and the exceedance at grain=hour from `measurement_hour_bin`
and at grain=day from `measurement_day_bin` (api/services/explore/bins.py),
against the same queries on `measurement_hour` and `measurement_day`."""

import json
import math
import random
import statistics
from datetime import date

import pytest
from api.models.explore import ExploreQuery
from api.services.explore import bins
from api.services.explore.cache import cache
from api.services.explore.dimensions import resolve
from api.services.explore.facts import BinFact
from api.services.explore.measurements import SHARES, MeasurementQueryService
from api.services.explore.tables import BIN_WIDTHS, DAY_BIN_WIDTHS
from sqlalchemy import text
from tests.expected import percentile
from tests.test_stats_metadata import loaded_fixture

WIDTH = BIN_WIDTHS["co2"]


def binned(values: list[float], width: int) -> list[tuple[int, float, float]]:
    """The (hours, low, high) of each bin of these values, in bin order."""
    groups: dict[int, list[float]] = {}
    for value in values:
        groups.setdefault(bins.bin_of(value, width), []).append(value)
    return [(len(vs), min(vs), max(vs)) for _, vs in sorted(groups.items())]


def test_first_bin_above_needs_a_bin_edge():
    assert bins.first_bin_above(600, 10) == 60
    assert bins.first_bin_above(1200, 10) == 120
    assert bins.first_bin_above(232, 1) == 232
    for threshold in (605, 600.0001, 232.275, math.inf, -math.inf, math.nan):
        width = 1 if threshold == 232.275 else 10
        assert bins.first_bin_above(threshold, width) is None, threshold


def test_first_bin_above_splits_the_means():
    """A mean is above the threshold if and only if its bin is the first bin
    above it or a higher one, also for the floats next to the threshold."""
    for threshold, width in ((600, 10), (1200, 10), (232, 1), (0.5, 1)):
        above = bins.first_bin_above(threshold, width)
        if above is None:
            continue
        near = [threshold]
        for _ in range(3):
            near = [
                math.nextafter(near[0], -math.inf),
                *near,
                math.nextafter(near[-1], math.inf),
            ]
        for mean in near + [threshold - width, threshold + width]:
            assert (mean > threshold) == (bins.bin_of(mean, width) >= above), mean


def test_percentiles_are_within_one_width():
    rng = random.Random(7)
    for size in (1, 2, 3, 50, 1000):
        values = [rng.gauss(800, 200) for _ in range(size)]
        found = bins.percentiles(binned(values, WIDTH), SHARES)
        for share, value in zip(SHARES, found):
            assert abs(value - percentile(values, share)) < WIDTH, (size, share)


def test_percentiles_are_exact_with_two_means_a_bin():
    values = [1.5, 3, 12, 18, 25, 49.5, 50, 77]
    found = bins.percentiles(binned(values, WIDTH), SHARES)
    assert found == pytest.approx([percentile(values, s) for s in SHARES])


def test_standard_deviation():
    values = [420.5, 431.25, 600, 799.75]
    total, squares = sum(values), sum(v * v for v in values)
    found = bins.standard_deviation(len(values), total, squares)
    assert found == pytest.approx(statistics.stdev(values))
    assert bins.standard_deviation(1, 600.0, 360000.0) is None


@pytest.mark.parametrize(
    "fields, width",
    [
        ({"agg": "stats", "by": ["country", "season_year"]}, WIDTH),
        ({"agg": "stats", "from": date(2023, 3, 1), "to": date(2023, 4, 1)}, WIDTH),
        ({"agg": "exceedance", "threshold": 600}, WIDTH),
        ({"agg": "stats", "parameters": ["tvoc"]}, BIN_WIDTHS["tvoc"]),
        # a time dimension, or a period that cuts a month
        ({"agg": "stats", "by": ["day"]}, None),
        ({"agg": "stats", "by": ["hour_of_day"]}, None),
        ({"agg": "stats", "from": date(2023, 3, 2)}, None),
        ({"agg": "stats", "to": date(2023, 3, 4)}, None),
        # a threshold inside a bin
        ({"agg": "exceedance", "threshold": 605}, None),
        # a parameter without bins, or two widths
        ({"agg": "stats", "parameters": ["air_temperature"]}, None),
        ({"agg": "stats", "parameters": ["co2", "air_temperature"]}, None),
        ({"agg": "stats", "parameters": ["co2", "tvoc"]}, None),
        ({"agg": "stats", "parameters": []}, None),
        # other aggregates and grains
        ({"agg": "count"}, None),
        ({"agg": "stats", "grain": "day"}, None),
        ({"agg": "stats", "grain": "space"}, None),
        # day bins, for the particles only
        ({"agg": "stats", "grain": "day", "parameters": ["pm2_5"]}, 1),
        ({"agg": "stats", "grain": "day", "parameters": ["pm2_5", "pm10"]}, 1),
        (
            {
                "agg": "exceedance",
                "grain": "day",
                "parameters": ["pm10"],
                "threshold": 45,
            },
            1,
        ),
        (
            {"agg": "exceedance", "grain": "day", "parameters": ["pm2_5"]}
            | {"threshold": 15.5},
            None,
        ),
        ({"agg": "stats", "grain": "hour", "parameters": ["pm2_5"]}, None),
        (
            {"agg": "stats", "grain": "day", "by": ["day"], "parameters": ["pm2_5"]},
            None,
        ),
    ],
)
def test_width_for(fields, width):
    fields = {"parameters": ["co2"], "grain": "hour", **fields}
    query = ExploreQuery(**fields)
    specs = resolve(query.by, query.grain)
    assert bins.width_for(query.agg, query.grain, query, specs) == width


async def test_view_bins_match_the_widths(session, clean_db, tmp_path):
    """Each row of the view holds means of one bin of `bin_of`: the widths of
    the migration are those of `BIN_WIDTHS`."""
    await loaded_fixture(session, clean_db, tmp_path)
    rows = (
        await session.exec(
            text("SELECT parameter, bin, low, high, hours FROM measurement_hour_bin")
        )
    ).all()
    assert rows
    for parameter, bin_, low, high, _ in rows:
        width = BIN_WIDTHS[parameter]
        assert bins.bin_of(low, width) == bin_ == bins.bin_of(high, width)
    hours = (
        await session.exec(
            text(
                "SELECT count(*) FROM measurement_hour"
                " WHERE parameter IN ('co2', 'tvoc')"
            )
        )
    ).one()[0]
    assert sum(row[4] for row in rows) == hours


async def test_day_view_bins_match_the_widths(session, clean_db, tmp_path):
    """The same for `measurement_day_bin` and `DAY_BIN_WIDTHS`, and the daily
    samples in their own bins (`BinFact(samples=True)`)."""
    await loaded_fixture(session, clean_db, tmp_path)
    rows = (
        await session.exec(
            text("SELECT parameter, bin, low, high, days FROM measurement_day_bin")
        )
    ).all()
    assert rows
    for parameter, bin_, low, high, _ in rows:
        width = DAY_BIN_WIDTHS[parameter]
        assert bins.bin_of(low, width) == bin_ == bins.bin_of(high, width)
    days = (
        await session.exec(
            text(
                "SELECT count(*) FROM measurement_day"
                " WHERE parameter IN ('pm2_5', 'pm10')"
            )
        )
    ).one()[0]
    assert sum(row[4] for row in rows) == days
    fact = BinFact("day", samples=True)
    samples = (await session.exec(fact.table.select())).all()
    assert [(r.parameter, r.bin, r.low, r.days) for r in samples] == [
        ("pm2_5", bins.bin_of(12.0, 1), 12.0, 1)
    ]


@pytest.mark.parametrize(
    "fields",
    [
        {"agg": "stats", "by": ["country"]},
        {"agg": "exceedance", "by": ["country"], "threshold": 700},
    ],
)
async def test_a_group_without_a_month_row_has_no_sample(
    session, clean_db, tmp_path, monkeypatch, fields
):
    """A group of the bin view that `measurement_month` lacks (a refresh
    between the two views, a stale view) gets an empty sample, not an error:
    the charts hide it."""
    await loaded_fixture(session, clean_db, tmp_path)

    async def no_months(self, query, filter, specs, samples=()):
        return {}

    monkeypatch.setattr(MeasurementQueryService, "_month_sample", no_months)
    query = ExploreQuery(parameters=["co2"], grain="hour", **fields)
    assert bins.width_for(query.agg, "hour", query, resolve(query.by, "hour"))
    result = await MeasurementQueryService(session).query(query, 1)
    assert result.buckets
    for bucket in result.buckets:
        assert (bucket.n_spaces, bucket.enough) == (0, False)


@pytest.mark.parametrize(
    "fields",
    [
        {"agg": "stats", "by": ["country"]},
        {"agg": "stats", "by": ["space_type", "month"]},
        {"agg": "stats", "by": ["season", "hemisphere"]},
        {"agg": "stats", "by": ["year", "month_of_year"]},
        {"agg": "stats", "by": ["placement"], "from": "2023-03-01"},
        {"agg": "stats", "filter": {"$space": {"type": "office"}}},
        {"agg": "stats", "filter": {"$instrument": {"identifier": "I2"}}},
        {"agg": "stats", "to": "2023-02-01"},
        {"agg": "exceedance", "by": ["space_type"], "threshold": 600},
        {"agg": "exceedance", "by": ["country"], "threshold": 700},
        {"agg": "exceedance", "threshold": 2000},
        {
            "agg": "exceedance",
            "filter": {"$building": {"country": ["DE"]}},
            "threshold": 600,
        },
    ],
)
async def test_bins_give_the_hourly_result(
    session, clean_db, tmp_path, monkeypatch, fields
):
    """The view gives the result of `measurement_hour`: the counts, the
    sample, the mean, the minimum, the maximum and the exceedance exactly,
    the standard deviation to rounding, and each percentile within a width."""
    await loaded_fixture(session, clean_db, tmp_path)
    query = parsed({"parameters": ["co2"], "grain": "hour", **fields})
    await assert_bins_match(session, monkeypatch, query, "BIN_WIDTHS", WIDTH)


@pytest.mark.parametrize(
    "fields",
    [
        {"agg": "stats"},
        {"agg": "stats", "by": ["country"]},
        {"agg": "stats", "by": ["month"], "parameters": ["pm2_5", "pm10"]},
        {"agg": "stats", "filter": {"$instrument": {"identifier": "I2"}}},
        {"agg": "stats", "from": "2023-03-01", "to": "2023-04-01"},
        {"agg": "exceedance", "by": ["building_type"], "threshold": 10},
        # the daily sample (12.0) on the edge of a bin, then above
        {"agg": "exceedance", "threshold": 12},
        {"agg": "exceedance", "by": ["month_of_year"], "threshold": 11},
        {
            "agg": "exceedance",
            "filter": {"$building": {"country": ["DE"]}},
            "threshold": 10,
        },
    ],
)
async def test_day_bins_give_the_daily_result(
    session, clean_db, tmp_path, monkeypatch, fields
):
    """`measurement_day_bin` and the daily samples give the result of
    `measurement_day` and the daily samples, as the hour view does at
    grain=hour."""
    await loaded_fixture(session, clean_db, tmp_path)
    query = parsed({"parameters": ["pm2_5"], "grain": "day", **fields})
    await assert_bins_match(
        session, monkeypatch, query, "DAY_BIN_WIDTHS", 1, non_empty=True
    )


def parsed(fields: dict) -> ExploreQuery:
    if "filter" in fields:
        fields = {**fields, "filter": json.dumps(fields["filter"])}
    return ExploreQuery(**fields)


async def assert_bins_match(
    session, monkeypatch, query, widths: str, width: int, non_empty=False
):
    """The query on the bins of `widths` (a name in `bins`) against the same
    query without them. With `non_empty`, the query must find something."""
    specs = resolve(query.by, query.grain)
    assert bins.width_for(query.agg, query.grain, query, specs) == width

    async def run():
        cache.clear()
        result = await MeasurementQueryService(session).query(query, 1)
        return result.model_dump()

    binned_result = await run()
    monkeypatch.setattr(bins, widths, {})
    assert bins.width_for(query.agg, query.grain, query, specs) is None
    live_result = await run()

    def buckets(result: dict) -> list[dict]:
        return sorted(result["buckets"], key=lambda bucket: str(bucket["key"]))

    assert binned_result["buckets"] or not non_empty
    assert len(binned_result["buckets"]) == len(live_result["buckets"])
    for found, expected in zip(buckets(binned_result), buckets(live_result)):
        found_stats, expected_stats = found.pop("stats"), expected.pop("stats")
        found_exceedance = found.pop("exceedance")
        expected_exceedance = expected.pop("exceedance")
        assert found == expected
        if query.agg == "exceedance":
            assert found_exceedance == pytest.approx(expected_exceedance)
            continue
        for name, value in expected_stats.items():
            if value is None:
                assert found_stats[name] is None, name
            elif name.startswith("p"):
                assert abs(found_stats[name] - value) < width, name
            elif name == "sd":
                # from the sum of the squares, not from the deviations
                assert found_stats[name] == pytest.approx(value, rel=1e-6), name
            else:
                assert found_stats[name] == pytest.approx(value, rel=1e-9), name
    assert binned_result["meta"] == live_result["meta"]
