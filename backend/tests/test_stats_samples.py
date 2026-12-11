"""#236: a sample with an end time shows in the charts of its averaging
period (docs/236-non-continuous-samples.md). D3 holds formaldehyde samples:

- S3: 30 min at 50 (an hourly reading), 24 h at 40 (a daily value) and
  5 days at 20 (a long-term value);
- S1: 5 days at 30 (a long-term value, the only formaldehyde of S1).
"""

from datetime import timedelta

import pytest
from api.models.catalog import Dataset
from api.services.measurement import MeasurementService
from tests.fixtures import START, Row, write_csv
from tests.test_stats_metadata import buckets_of, loaded_fixture

SLUG = "formaldehyde"


def sample(building: str, space: str, value: float, start, length) -> Row:
    return Row(
        "D3",
        building,
        space,
        SLUG,
        str(value),
        "µg/m³",
        start=start.isoformat(),
        end=(start + length).isoformat(),
        data_type="time_integrated",
        instrument="I2",
    )


async def load_samples(session, engine, tmp_path):
    fx = await loaded_fixture(session, engine, tmp_path)
    dataset = Dataset(name="D3", description="passive samplers", study_id=fx.study_id)
    session.add(dataset)
    await session.commit()
    rows = [
        sample("B2", "S3", 50, START + timedelta(hours=1), timedelta(minutes=30)),
        sample("B2", "S3", 40, START + timedelta(days=2), timedelta(days=1)),
        sample("B2", "S3", 20, START, timedelta(days=5)),
        sample("B1", "S1", 30, START, timedelta(days=5)),
    ]
    path = write_csv(tmp_path / "d3.csv", rows)
    await MeasurementService(engine).load(dataset.id, [path])
    return fx


async def stats(client, grain: str, by: str = "parameter", **params) -> dict:
    response = await client.get(
        "/stats/measurements",
        params={"agg": "stats", "by": by, "parameters": SLUG, "grain": grain, **params},
    )
    assert response.status_code == 200, response.text
    return buckets_of(response.json())


async def test_each_sample_in_the_charts_of_its_period(
    client, session, clean_db, tmp_path
):
    await load_samples(session, clean_db, tmp_path)

    # hourly: the 30-min sample only
    hour = (await stats(client, "hour"))[(SLUG,)]
    assert (hour["n"], hour["n_records"]) == (1, 1)
    assert hour["stats"]["mean"] == pytest.approx(50)

    # daily: the 30-min sample on its day and the 24-h sample
    day = (await stats(client, "day"))[(SLUG,)]
    assert (day["n"], day["n_records"]) == (2, 2)
    assert day["stats"]["mean"] == pytest.approx(45)
    assert day["stats"]["max"] == pytest.approx(50)

    # long-term: every sample, one reading each, in the mean of its space
    space = await stats(client, "space", by="country")
    assert space[("DE",)]["stats"]["mean"] == pytest.approx((50 + 40 + 20) / 3)
    assert space[("DE",)]["n_records"] == 3
    assert space[("CH",)]["stats"]["mean"] == pytest.approx(30)

    # the 5-day samples are no daily value above a daily threshold
    response = await client.get(
        "/stats/measurements",
        params={
            "agg": "exceedance",
            "by": "parameter",
            "parameters": SLUG,
            "grain": "day",
            "threshold": 30,
        },
    )
    exceedance = buckets_of(response.json())[(SLUG,)]["exceedance"]
    assert (exceedance["n_above"], exceedance["share"]) == (2, 1.0)


async def test_counts_hold_every_sample(client, session, clean_db, tmp_path):
    await load_samples(session, clean_db, tmp_path)
    for grain, records in (("day", 4), ("hour", 1), ("raw", 4)):
        params = {"agg": "count", "by": "parameter", "parameters": SLUG}
        response = await client.get(
            "/stats/measurements", params={**params, "grain": grain}
        )
        bucket = buckets_of(response.json())[(SLUG,)]
        assert bucket["n_records"] == records, grain

    # S1 has a long-term sample only: it has formaldehyde all the same
    response = await client.get(
        "/stats/metadata",
        params={"entity": "spaces", "by": "country", "parameters": SLUG},
    )
    counts = {key: b["n"] for key, b in buckets_of(response.json()).items()}
    assert counts == {("CH",): 1, ("DE",): 1}
