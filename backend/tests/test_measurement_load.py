import csv
import json
from datetime import timedelta

import pytest
from api.models.catalog import Dataset
from api.models.measurement import DatasetParameter, Parameter
from api.services.measurement import MeasurementService, parameter_names
from sqlalchemy import text
from sqlmodel import select
from tests.fixtures import (
    CSV_COLUMNS,
    D1_REPORT,
    DAILY_SAMPLES,
    DAYS,
    START,
    Row,
    daily,
    hourly,
    make_fixture,
    mean,
    write_csv,
)


async def load_all(session, engine, tmp_path):
    fx = await make_fixture(session, tmp_path)
    service = MeasurementService(engine)
    reports = {
        name: await service.load(fx.datasets[name], paths)
        for name, paths in fx.files.items()
    }
    return fx, reports


async def test_report_bins(session, clean_db, tmp_path):
    fx, reports = await load_all(session, clean_db, tmp_path)
    report = reports["D1"]
    expected_loaded = sum(
        len(v) for (slug, space), v in fx.series.items() if slug != "pm2_5"
    )
    assert report.loaded == expected_loaded
    assert report.model_dump(exclude={"loaded"}) == D1_REPORT
    assert reports["D2"].loaded == len(fx.series[("pm2_5", "S3")])
    assert reports["D2"].rejected == 0
    dataset = await session.get(Dataset, fx.datasets["D1"])
    await session.refresh(dataset)
    assert dataset.summary_status == "ready"
    assert dataset.load_report["unlinked_space"] == 1
    assert dataset.load_started_at <= dataset.load_finished_at


async def test_rows_and_units(session, clean_db, tmp_path):
    fx, _ = await load_all(session, clean_db, tmp_path)
    rows = (
        await session.exec(
            text(
                "SELECT space_id, parameter, ts, value, data_type, start_ts, end_ts"
                " FROM measurement WHERE dataset_id = :id ORDER BY ts"
            ).bindparams(id=fx.datasets["D2"])
        )
    ).all()
    assert len(rows) == len(fx.series[("pm2_5", "S3")])
    integrated = rows[-1]
    assert integrated.data_type == "time_integrated"
    assert integrated.value == pytest.approx(12.0)  # mg/m³ -> µg/m³
    assert integrated.ts == integrated.start_ts
    assert integrated.end_ts is not None
    assert all(r.space_id == fx.spaces["S3"] for r in rows)
    # decimal comma, tz offset and unknown space rows of D1
    tail = (
        await session.exec(
            text(
                "SELECT space_id, parameter, value FROM measurement"
                " WHERE dataset_id = :id AND ts = '2023-03-07 01:00' ORDER BY value"
            ).bindparams(id=fx.datasets["D1"])
        )
    ).all()
    assert [(r.parameter, r.value) for r in tail] == [
        ("air_temperature", 21.5),
        ("co2", 500.0),
        ("co2", 510.0),
    ]
    assert tail[2].space_id is None


async def test_dataset_parameter_summary(session, clean_db, tmp_path):
    fx, _ = await load_all(session, clean_db, tmp_path)
    rows = (
        await session.exec(
            select(DatasetParameter).where(
                DatasetParameter.dataset_id == fx.datasets["D1"]
            )
        )
    ).all()
    by_slug = {r.parameter: r for r in rows}
    assert set(by_slug) == {"co2", "air_temperature"}
    co2 = by_slug["co2"]
    assert co2.n_records == sum(
        len(v) for (slug, _), v in fx.series.items() if slug == "co2"
    )
    assert co2.n_missing == 2
    assert co2.unit == "ppm"
    assert co2.n_buildings == 1 and co2.n_spaces == 2  # S9 is unlinked
    assert co2.first_at == fx.series[("co2", "S1")][0][0]
    assert co2.last_at == fx.series[("co2", "S1")][-1][0]
    # readings every 10 minutes; S1 ends on a 70-minute gap, S9 has one reading
    assert co2.time_step == 600


async def test_time_step_takes_the_period_of_a_sample(session, clean_db, tmp_path):
    fx, _ = await load_all(session, clean_db, tmp_path)
    pm = await session.get(DatasetParameter, (fx.datasets["D2"], "pm2_5"))
    # hourly readings, and one 24-hour sample of another instrument: the median
    assert pm.time_step == 3600
    # the sample alone: its period, though no reading follows it
    sample = Row(
        "D2",
        "B2",
        "S3",
        "pm2_5",
        "12",
        "µg/m³",
        start=START.isoformat(),
        end=(START + timedelta(days=1)).isoformat(),
        data_type="time_integrated",
    )
    path = write_csv(tmp_path / "sample.csv", [sample])
    await MeasurementService(clean_db).load(fx.datasets["D2"], [path])
    await session.refresh(pm)
    assert pm.time_step == 86400
    # one reading, no period: no time step
    reading = Row("D2", "B2", "S3", "pm2_5", "12", "µg/m³", timestamp=START.isoformat())
    path = write_csv(tmp_path / "reading.csv", [reading])
    await MeasurementService(clean_db).load(fx.datasets["D2"], [path])
    await session.refresh(pm)
    assert pm.time_step is None


async def test_fill_time_steps_of_data_loaded_before(session, clean_db, tmp_path):
    """Migration 5c1e7a9b3f20 leaves the time steps empty. The fill sets the
    values of a data upload, one dataset at a time, and a second run skips
    the datasets already filled."""
    await load_all(session, clean_db, tmp_path)

    async def time_steps():
        columns = select(
            DatasetParameter.dataset_id,
            DatasetParameter.parameter,
            DatasetParameter.time_step,
        )
        return {(d, p): step for d, p, step in (await session.exec(columns)).all()}

    uploaded = await time_steps()
    assert None not in uploaded.values()
    await session.exec(text("UPDATE dataset_parameter SET time_step = NULL"))
    await session.commit()
    service = MeasurementService(clean_db)
    ids = await service.datasets_without_time_step()
    assert ids == sorted({d for d, _ in uploaded})
    await service.fill_time_steps(ids[0])
    assert await service.datasets_without_time_step() == ids[1:]
    for dataset_id in ids[1:]:
        await service.fill_time_steps(dataset_id)
    assert await time_steps() == uploaded
    assert await service.datasets_without_time_step() == []


async def test_continuous_aggregates_match_raw(session, clean_db, tmp_path):
    fx, _ = await load_all(session, clean_db, tmp_path)
    for (slug, space), points in fx.series.items():
        if space == "S9":
            continue
        hours = (
            await session.exec(
                text(
                    "SELECT hour, n, mean, min, max FROM measurement_hour"
                    " WHERE parameter = :slug AND space_id = :space ORDER BY hour"
                ).bindparams(slug=slug, space=fx.spaces[space])
            )
        ).all()
        expected = hourly(points)
        assert [h.hour for h in hours] == sorted(expected)
        for h in hours:
            values = expected[h.hour]
            assert h.n == len(values)
            assert h.mean == pytest.approx(mean(values))
            assert (h.min, h.max) == (min(values), max(values))
        days = (
            await session.exec(
                text(
                    "SELECT day, n, mean FROM measurement_day"
                    " WHERE parameter = :slug AND space_id = :space ORDER BY day"
                ).bindparams(slug=slug, space=fx.spaces[space])
            )
        ).all()
        readings = [p for p in points if p not in DAILY_SAMPLES]
        expected_days = daily(readings)
        assert [d.day for d in days] == sorted(expected_days)
        for d in days:
            assert d.n == len(expected_days[d.day])
            assert d.mean == pytest.approx(mean(expected_days[d.day]))
    # the 24-h sample is a daily value of its own (#236)
    samples = (
        await session.exec(
            text("SELECT day, averaging, n, mean FROM measurement_sample")
        )
    ).all()
    assert [(s.day, s.averaging, s.n, s.mean) for s in samples] == [
        (START + timedelta(days=DAYS), "day", 1, pytest.approx(value))
        for _, value in DAILY_SAMPLES
    ]


async def test_statistical_rows_are_stored_apart(session, clean_db, tmp_path):
    fx, reports = await load_all(session, clean_db, tmp_path)
    assert reports["D1"].statistical == 1
    n = (
        await session.exec(
            text("SELECT count(*) FROM measurement WHERE data_type = 'statistical'")
        )
    ).scalar()
    assert n == 0
    rows = (
        await session.exec(
            text(
                "SELECT parameter, statistic, start_ts, end_ts, value, space_id"
                " FROM measurement_statistic"
            )
        )
    ).all()
    assert rows == [
        ("co2", "p95", START, START + timedelta(days=DAYS), 700.0, fx.spaces["S1"])
    ]


async def test_reload_is_idempotent_and_delete_cascades(session, clean_db, tmp_path):
    fx, _ = await load_all(session, clean_db, tmp_path)
    service = MeasurementService(clean_db)
    before = (await session.exec(text("SELECT count(*) FROM measurement"))).scalar()
    await service.load(fx.datasets["D1"], fx.files["D1"])
    after = (await session.exec(text("SELECT count(*) FROM measurement"))).scalar()
    assert before == after
    hours_before = (
        await session.exec(text("SELECT count(*) FROM measurement_hour"))
    ).scalar()
    dataset = await session.get(Dataset, fx.datasets["D2"])
    await session.delete(dataset)
    await session.commit()
    await service.refresh_all()
    left = (
        await session.exec(text("SELECT count(DISTINCT dataset_id) FROM measurement"))
    ).scalar()
    assert left == 1
    hours_after = (
        await session.exec(text("SELECT count(*) FROM measurement_hour"))
    ).scalar()
    assert hours_after == hours_before - len(hourly(fx.series[("pm2_5", "S3")]))
    summaries = (
        await session.exec(text("SELECT count(*) FROM dataset_parameter"))
    ).scalar()
    assert summaries == 2


async def test_compression_and_empty_file(session, clean_db, tmp_path):
    fx, _ = await load_all(session, clean_db, tmp_path)
    service = MeasurementService(clean_db)
    chunks = (
        await session.exec(
            text(
                "SELECT count(*) FROM timescaledb_information.chunks"
                " WHERE hypertable_name = 'measurement' AND is_compressed"
            )
        )
    ).scalar()
    assert chunks >= 1
    partial = tmp_path / "partial.csv"
    partial.write_text(",".join(["dataset_id", "parameter", "value"]) + "\n")
    with pytest.raises(ValueError, match="missing columns"):
        await service.load(fx.datasets["D2"], [partial])
    dataset = await session.get(Dataset, fx.datasets["D2"])
    await session.refresh(dataset)
    assert dataset.summary_status == "failed"
    assert "missing columns" in dataset.summary_error
    empty = tmp_path / "empty.csv"
    empty.write_text(",".join(CSV_COLUMNS) + "\n")
    with pytest.raises(ValueError, match="no row loaded"):
        await service.load(fx.datasets["D2"], [empty])
    dataset = await session.get(Dataset, fx.datasets["D2"])
    await session.refresh(dataset)
    assert dataset.summary_status == "failed"
    assert dataset.summary_error == "no row loaded"
    assert dataset.load_started_at <= dataset.load_finished_at
    n = (
        await session.exec(
            text("SELECT count(*) FROM measurement WHERE dataset_id = :id").bindparams(
                id=dataset.id
            )
        )
    ).scalar()
    assert n == 0


async def test_quoted_field_past_the_sniffed_rows(session, clean_db, tmp_path):
    """DuckDB sniffs the quote from the first 20,480 rows: a quoted
    context_json further down, with commas in it, is still one field."""
    fx = await make_fixture(session, tmp_path)
    rows = [
        Row(
            "D2",
            "B2",
            "S3",
            "pm2_5",
            "10",
            "µg/m³",
            timestamp=(START + timedelta(seconds=20 * i)).isoformat(),
        )
        for i in range(21_001)
    ]
    path = write_csv(tmp_path / "late_quote.csv", rows[:-1])
    with path.open("a", newline="", encoding="utf-8") as stream:
        context = json.dumps({"chemical_name": "formic_acid", "replicate": "1"})
        csv.DictWriter(stream, fieldnames=CSV_COLUMNS).writerow(
            {
                **{c: "" for c in CSV_COLUMNS},
                **rows[-1].as_csv(),
                "context_json": context,
            }
        )
    report = await MeasurementService(clean_db).load(fx.datasets["D2"], [path])
    assert report.loaded == len(rows)


async def test_time_series_falls_back_to_start_timestamp(session, clean_db, tmp_path):
    fx = await make_fixture(session, tmp_path)
    row = Row("D2", "B2", "S3", "pm2_5", "10", "µg/m³", start=START.isoformat())
    path = write_csv(tmp_path / "start_only.csv", [row])
    report = await MeasurementService(clean_db).load(fx.datasets["D2"], [path])
    assert report.loaded == 1 and report.unparseable_timestamp == 0


async def test_each_particle_size_is_a_parameter(session, clean_db, tmp_path):
    """A particle count under one slug, with its size in `context_json`, loads
    under the parameter of its size (docs/236-particle-number-size-bins.md).
    A size with no parameter, a size the load cannot read, and a fluorescent
    count, is an unknown parameter: no size is mixed with another."""
    fx = await make_fixture(session, tmp_path)
    slug = "particle_number_concentration"

    def count(value, unit="#/cm³", parameter=slug, **context):
        return Row(
            "D2",
            "B2",
            "S3",
            parameter,
            value,
            unit,
            timestamp=START.isoformat(),
            context=json.dumps(context) if context else "",
        )

    rows = [
        count("100", particle_size_threshold_um="1", original_parameter="pn1"),
        count("200", "#/L", particle_size_threshold_um="2.5"),
        count("30", particle_size_bin="0.3-0.5 µm"),
        count("41", particle_size_bin="0.5–1 µm"),
        count("40", particle_size_bin_lower_um="0.5", particle_size_bin_upper_um="1.0"),
        count("5000", particle_size_fraction="ultrafine particles"),
        # no size: the count of every size the instrument sees
        count("700"),
        count("800", measurement_state="raw"),
        # the size key of another parameter changes nothing
        count("12", "µg/m³", "pm2_5", particle_size_threshold_um="1"),
        # unknown parameters
        count("50", particle_size_bin="0.3-1 µm"),
        count("70", particle_size_bin="> 10 µm"),
        count("80", particle_size_threshold_um="PM1"),
        count("90", particle_size_bin_lower_um="0.3"),
        count(
            "60",
            fluorescence_class="FL1",
            particle_size_bin_lower_um="0.5",
            particle_size_bin_upper_um="0.6",
        ),
    ]
    path = write_csv(tmp_path / "sizes.csv", rows)
    report = await MeasurementService(clean_db).load(fx.datasets["D2"], [path])
    assert report.unknown_parameter == {
        f"{slug} [0.3-1.0 µm]": 1,
        f"{slug} [> 10 µm]": 1,
        f"{slug} [PM1]": 1,
        f"{slug} [0.3]": 1,
        f"{slug} [FL1 0.5-0.6 µm]": 1,
    }
    loaded = (
        await session.execute(
            text(
                "SELECT parameter, value FROM measurement"
                " WHERE dataset_id = :id AND ts = :ts"
            ).bindparams(id=fx.datasets["D2"], ts=START)
        )
    ).all()
    assert sorted(loaded) == sorted(
        [
            ("pn1", 100.0),
            ("pn25", 0.2),
            ("pn_0_3_0_5", 30.0),
            ("pn_0_5_1", 40.0),
            ("pn_0_5_1", 41.0),
            ("total_ufp", 5000.0),
            (slug, 700.0),
            (slug, 800.0),
            ("pm2_5", 12.0),
        ]
    )


def write_columns(path, columns, rows):
    """A CSV with only `columns`, from `rows` (dicts of as_csv())."""
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


async def test_optional_columns_may_be_absent(session, clean_db, tmp_path):
    """#197: a time_series file needs no statistic, start/end timestamp,
    inferred_unit or value_qualifier column; they read as empty."""
    fx = await make_fixture(session, tmp_path)
    series = Row("D2", "B2", "S3", "pm2_5", "10", "µg/m³", timestamp=START.isoformat())
    stat = Row(
        "D2",
        "B2",
        "S3",
        "pm2_5",
        "12",
        "µg/m³",
        start=START.isoformat(),
        data_type="statistical",
        statistic="mean",
    )
    core = [
        "data_type",
        "building_id",
        "space_id",
        "instrument_id",
        "timestamp",
        "parameter",
        "value",
        "real_unit",
    ]
    path = write_columns(tmp_path / "core.csv", core, [series.as_csv()])
    report = await MeasurementService(clean_db).load(fx.datasets["D2"], [path])
    assert report.loaded == 1 and report.rejected == 0
    # a statistical row still needs its statistic and start_timestamp
    path = write_columns(
        tmp_path / "core_stat.csv", core, [series.as_csv(), stat.as_csv()]
    )
    report = await MeasurementService(clean_db).load(fx.datasets["D2"], [path])
    assert report.unknown_statistic == {"": 1}
    with_stat = [*core, "statistic", "start_timestamp"]
    path = write_columns(tmp_path / "stat.csv", with_stat, [stat.as_csv()])
    report = await MeasurementService(clean_db).load(fx.datasets["D2"], [path])
    assert report.statistical == 1 and report.rejected == 0


async def test_misspelled_optional_column_is_rejected(session, clean_db, tmp_path):
    fx = await make_fixture(session, tmp_path)
    row = Row("D2", "B2", "S3", "pm2_5", "10", "µg/m³", timestamp=START.isoformat())
    columns = [c if c != "value_qualifier" else "value_qualifer" for c in CSV_COLUMNS]
    values = {**{c: "" for c in columns}, **row.as_csv(), "value_qualifer": "<LOD"}
    path = write_columns(tmp_path / "typo.csv", columns, [values])
    with pytest.raises(ValueError, match="did you mean 'value_qualifier'"):
        await MeasurementService(clean_db).load(fx.datasets["D2"], [path])


async def test_statistical_only_dataset(session, clean_db, tmp_path):
    fx = await make_fixture(session, tmp_path)
    start, end = START.isoformat(), (START + timedelta(days=30)).isoformat()

    def stat(parameter, value, unit, statistic, start=start):
        return Row(
            "D2",
            "B2",
            "S3",
            parameter,
            value,
            unit,
            start=start,
            end=end,
            data_type="statistical",
            statistic=statistic,
        )

    rows = [
        stat("pm2_5", "0.012", "mg/m³", "mean"),
        stat("air_temperature", "68", "°F", "95th_percentile"),
        # a spread converts with the factor only
        stat("air_temperature", "9", "°F", "standard_deviation"),
        # rejected: not a statistic of the values, no period, unknown parameter
        stat("pm2_5", "12", "µg/m³", "count"),
        stat("pm2_5", "10", "µg/m³", "mean", start=""),
        stat("t", "20", "°C", "mean"),
    ]
    path = write_csv(tmp_path / "stat.csv", rows)
    report = await MeasurementService(clean_db).load(fx.datasets["D2"], [path])
    assert (report.loaded, report.statistical) == (0, 3)
    assert report.unknown_statistic == {"count": 1}
    assert report.unparseable_timestamp == 1
    assert report.unknown_parameter == {"t": 1}
    assert "statistical 3" in report.summary()
    dataset = await session.get(Dataset, fx.datasets["D2"])
    await session.refresh(dataset)
    assert dataset.summary_status == "ready"
    values = dict(
        (
            await session.exec(
                text("SELECT statistic, value FROM measurement_statistic")
            )
        ).all()
    )
    assert values["mean"] == pytest.approx(12.0)
    assert values["95th_percentile"] == pytest.approx(20.0, abs=1e-4)
    assert values["standard_deviation"] == pytest.approx(5.0, abs=1e-4)
    # a reload replaces them
    await MeasurementService(clean_db).load(fx.datasets["D2"], [path])
    n = (
        await session.exec(text("SELECT count(*) FROM measurement_statistic"))
    ).scalar()
    assert n == 3
    # and deleting the dataset cascades
    await session.delete(dataset)
    await session.commit()
    n = (
        await session.exec(text("SELECT count(*) FROM measurement_statistic"))
    ).scalar()
    assert n == 0


FK_COLUMNS = ("dataset_id", "study_id", "building_id", "space_id", "instrument_id")


async def index_names(session) -> set[str]:
    rows = await session.exec(
        text("SELECT indexname FROM pg_indexes WHERE tablename = 'measurement'")
    )
    return set(rows.scalars().all())


async def test_cascades_are_index_lookups_even_in_bulk_mode(
    session, clean_db, tmp_path
):
    """Recreating a study deletes its catalog rows one by one; each delete
    cascades into the hypertable and must hit an index, also while the data upload
    has the query index dropped."""
    # bulk mode as the data upload runs it: chunks stay uncompressed until the end,
    # so the cascades go through the btree indexes (compressed chunks are
    # pruned by segment-by metadata instead and never show an index scan)
    fx = await make_fixture(session, tmp_path)
    service = MeasurementService(clean_db)
    for name, paths in fx.files.items():
        await service.load(fx.datasets[name], paths, bulk=True)
    await service.drop_bulk_indexes()
    try:
        names = await index_names(session)
        assert "ix_measurement_parameter_ts" not in names
        # the planner prefers a scan on a 5 000-row table: force its hand
        await session.exec(text("SET enable_seqscan = off"))
        for column in FK_COLUMNS:
            plan = "\n".join(
                (
                    await session.exec(
                        text(f"EXPLAIN DELETE FROM measurement WHERE {column} = 1")
                    )
                ).scalars()
            )
            assert "Index Scan" in plan or "Bitmap Index Scan" in plan, (column, plan)
            assert "Seq Scan" not in plan, (column, plan)
    finally:
        await session.exec(text("SET enable_seqscan = on"))
        # release the planning locks before another connection rebuilds
        await session.rollback()
        await service.create_bulk_indexes()
    assert "ix_measurement_parameter_ts" in await index_names(session)


def test_parameter_names_are_slugs_and_unique_labels():
    """A template file writes `CO2` or `Carbon dioxide` for `co2`. A label two
    parameters share names neither, and a slug wins over a label."""

    def parameter(slug: str, label: str) -> Parameter:
        conversions = {"x": {"factor": 1}}
        return Parameter(
            slug=slug, label=label, reference="r", unit="x", conversions=conversions
        )

    names = parameter_names(
        [
            parameter("co2", "Carbon dioxide"),
            parameter("particle_number", "Particle number concentration"),
            parameter("particle_number_concentration", "Particle number concentration"),
            parameter("tvoc", "VOC"),
            parameter("voc", "Volatile organic compounds"),
        ]
    )
    assert names["co2"] == "co2"
    assert names["carbon dioxide"] == "co2"
    assert "particle number concentration" not in names
    assert names["particle_number_concentration"] == "particle_number_concentration"
    assert names["voc"] == "voc"
