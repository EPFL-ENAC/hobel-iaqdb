"""The parity test of "Compare my data" (#234, docs/234-compare-my-data.md).

The browser computes the levels of a reader's own file with copies of the
SQL formulas. This test loads the shared fixture through the data upload and
checks that `/stats/measurements` gives the values of `expected.json`.
`frontend/src/utils/compare/levels.spec.ts` checks the browser against the
same file. If the SQL changes and the browser does not, one of the two fails.
"""

import csv
import json
from pathlib import Path

import pytest
from api.models.catalog import Dataset
from api.services.explore.cache import cache
from api.services.measurement import MeasurementService
from tests.fixtures import Row, make_catalog, write_csv

FIXTURE = Path(__file__).parent / "compare_parity"
TOLERANCE = 1e-9


def long_rows() -> list[Row]:
    """The wide file as long rows of D1 in building B1: one row for each
    cell of a mapped column, empty cells included."""
    mapping = json.loads((FIXTURE / "mapping.json").read_text(encoding="utf-8"))
    timestamp = mapping["timestamp"]["column"]
    with (FIXTURE / "readings.csv").open(encoding="utf-8", newline="") as stream:
        wide = list(csv.DictReader(stream))
    return [
        Row(
            "D1",
            "B1",
            series["space"],
            series["parameter"],
            row[series["column"]],
            series["unit"],
            timestamp=row[timestamp],
        )
        for row in wide
        for series in mapping["series"]
    ]


@pytest.fixture
async def parity(session, clean_db, tmp_path):
    cache.clear()
    fx = await make_catalog(session)
    path = write_csv(tmp_path / "compare_parity.csv", long_rows())
    await MeasurementService(clean_db).load(fx.datasets["D1"], [path])
    mapping = json.loads((FIXTURE / "mapping.json").read_text(encoding="utf-8"))
    expected = json.loads((FIXTURE / "expected.json").read_text(encoding="utf-8"))
    return fx, mapping, expected


def close(value: float | None) -> object:
    return None if value is None else pytest.approx(value, rel=TOLERANCE)


def assert_stats(bucket: dict, expected: dict, where: tuple) -> None:
    assert bucket["n"] == expected["n"], where
    assert bucket["n_records"] == expected["n_records"], where
    for name in ("mean", "sd", "min", "p05", "p25", "p50", "p75", "p95", "max"):
        assert bucket["stats"][name] == close(expected[name]), (*where, name)


async def test_bins_match_the_load_report(session, parity):
    fx, mapping, expected = parity
    report = (await session.get(Dataset, fx.datasets["D1"])).load_report
    bins = expected["bins"]
    columns = {s["column"]: s["parameter"] for s in mapping["series"]}
    assert report["loaded"] == sum(b["loaded"] for b in bins.values())
    assert report["missing"] == sum(b["missing"] for b in bins.values())
    assert report["unparseable_timestamp"] == sum(
        b["unparseable_timestamp"] for b in bins.values()
    )
    unparseable: dict[str, int] = {}
    for column, b in bins.items():
        if b["unparseable_value"]:
            slug = columns[column]
            unparseable[slug] = unparseable.get(slug, 0) + b["unparseable_value"]
    assert report["unparseable_value"] == unparseable


async def test_levels_match_the_browser(client, parity):
    _, mapping, expected = parity
    period = mapping["period"]
    for slug, threshold in mapping["thresholds"].items():
        for grain, levels in expected["levels"][slug].items():
            params = {"by": "parameter", "parameters": slug, "grain": grain, **period}
            response = await client.get(
                "/stats/measurements", params={"agg": "stats", **params}
            )
            assert response.status_code == 200, response.text
            [bucket] = response.json()["buckets"]
            assert_stats(bucket, levels["stats"], (slug, grain))

            response = await client.get(
                "/stats/measurements",
                params={"agg": "exceedance", "threshold": threshold, **params},
            )
            assert response.status_code == 200, response.text
            [bucket] = response.json()["buckets"]
            above = levels["exceedance"]
            assert bucket["n"] == above["n"], (slug, grain)
            assert bucket["exceedance"]["n_above"] == above["n_above"], (slug, grain)
            assert bucket["exceedance"]["share"] == close(above["share"])


async def test_pattern_matches_the_browser(client, parity):
    _, mapping, expected = parity
    for slug, views in expected["pattern"].items():
        for by, groups in views.items():
            response = await client.get(
                "/stats/measurements",
                params={
                    "agg": "stats",
                    "by": by,
                    "parameters": slug,
                    "grain": "day",
                    **mapping["period"],
                },
            )
            assert response.status_code == 200, response.text
            buckets = {b["key"][0]: b for b in response.json()["buckets"]}
            assert sorted(buckets) == sorted(groups), (slug, by)
            for key, stats in groups.items():
                assert_stats(buckets[key], stats, (slug, by, key))
