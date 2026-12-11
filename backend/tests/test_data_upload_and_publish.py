"""The data upload's dry run and the publish background load, on the fixture files."""

import asyncio
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pytest
from api.models.catalog import Dataset, StudyDraft
from api.scripts import data_upload
from api.services import publish
from api.services.catalog_version import CatalogVersionService
from api.services.parameter import read_parameters
from api.services.s3 import s3_client
from sqlalchemy import text
from tests.fixtures import D1_REPORT, d1_rows, make_catalog, write_csv


def upload_folder(tmp_path: Path, rows) -> Path:
    """An UPLOAD_DATA study folder: metadata.json plus one processed CSV whose
    `source_outer_file` names the dataset's uploaded file."""
    folder = tmp_path / "study-a"
    (folder / "time_series").mkdir(parents=True)
    draft = StudyDraft(
        identifier="study-a",
        name="Study A",
        buildings=[
            {"identifier": "B1", "spaces": [{"identifier": "S1"}, {"identifier": "S2"}]}
        ],
        instruments=[{"identifier": "I1"}],
        datasets=[
            {
                "name": "D1",
                "description": "d1",
                "folder": {
                    "name": "D1",
                    "path": "x",
                    "is_file": False,
                    "children": [{"name": "d1.csv", "path": "x/d1.csv"}],
                },
            }
        ],
    )
    (folder / "metadata.json").write_text(draft.model_dump_json())
    path = write_csv(folder / "time_series" / "d1_long.csv", rows)
    content = path.read_text().splitlines()
    header = content[0].split(",")
    index = header.index("source_outer_file")
    fixed = [content[0]] + [
        ",".join(v if i != index else "d1.csv" for i, v in enumerate(line.split(",")))
        for line in content[1:]
    ]
    path.write_text("\n".join(fixed) + "\n")
    return folder


def test_data_upload_check_reports_every_bin(tmp_path: Path):
    from tests.fixtures import Fixture

    fx = Fixture(study_id=0, buildings={}, spaces={}, datasets={}, files={})
    folder = upload_folder(tmp_path, d1_rows(fx))
    study = data_upload.load_study(folder)
    lines = data_upload.check_measurements(study, read_parameters())
    assert len(lines) == 1
    line = lines[0]
    assert line.startswith("D1: loaded ")
    assert f"missing {D1_REPORT['missing']}" in line
    assert "unknown parameter 1 (1 slugs)" in line
    assert "unknown unit 1 (co2|mg/m³)" in line
    assert "unparseable timestamp 2" in line
    assert "unlinked space 1" in line


def test_data_upload_skips_csv_that_is_not_processed(tmp_path: Path):
    from tests.fixtures import Fixture

    fx = Fixture(study_id=0, buildings={}, spaces={}, datasets={}, files={})
    folder = upload_folder(tmp_path, d1_rows(fx))
    (folder / "META").mkdir()
    (folder / "META" / "home.csv").write_text("ID,Country\nH01,Ireland\n")
    study = data_upload.load_study(folder)
    assert [d.name for d, _ in study.dataset_files] == ["D1"]
    assert study.warnings == [
        "META/home.csv skipped: no `source_outer_file` column,"
        " and its name matches 0 dataset(s), expected 1"
    ]


TEMPLATE_COLUMNS = (
    "parameter,value,real_unit,timestamp,building_id,space_id,instrument_id,"
    "data_type,start_timestamp,end_timestamp"
)


def template_csv(path: Path, lines: list[str]) -> Path:
    """A CSV in the upload template format: no `source_outer_file`, the
    parameters as their labels."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([TEMPLATE_COLUMNS, *lines]) + "\n", encoding="utf-8")
    return path


def template_folder(tmp_path: Path) -> Path:
    """A study folder whose dataset file is in the template format, next to
    the originals the contributor sent in source_packages."""
    folder = upload_folder(tmp_path, [])
    (folder / "time_series" / "d1_long.csv").unlink()
    template_csv(
        folder / "time_series" / "d1.csv",
        [
            "CO2,400,ppm,2024-01-01 10:00:00,B1,S1,I1,time_series,,",
            "Carbon dioxide,410,ppm,2024-01-01 10:05:00,B1,S1,I1,time_series,,",
            "Air temperature,21.5,°C,2024-01-01 10:00:00,B1,S1,I1,time_series,,",
            "Occupancy,2,,2024-01-01 10:00:00,B1,S1,I1,time_series,,",
        ],
    )
    sources = folder / "source_packages"
    # the original of d1.csv: the same rows, read only through its copy
    template_csv(
        sources / "d1.csv", ["CO2,400,ppm,1/1/2024 10:00,B1,S1,I1,time_series,,"]
    )
    # an Excel file is a zip, not UTF-8: byte 14 is not text
    (sources / "metadata.xlsm").write_bytes(b"PK\x03\x04" + b"\x00" * 10 + b"\xbc")
    (sources / "raw").mkdir()
    with zipfile.ZipFile(sources / "raw" / "sent.zip", "w") as archive:
        archive.writestr("sent/data.zip", b"")
        archive.writestr("sent/metadata.xlsx", b"")
    return folder


def test_data_upload_reads_template_files(tmp_path: Path):
    """A study without processed files: the template CSV of the type folder
    is matched by name, its labels read as slugs, the originals skipped."""
    folder = template_folder(tmp_path)
    study = data_upload.load_study(folder)
    assert [
        (d.name, [p.relative_to(folder).as_posix() for p in paths])
        for d, paths in study.dataset_files
    ] == [("D1", ["time_series/d1.csv"])]
    assert study.warnings == [
        "source_packages/d1.csv skipped: no `source_outer_file` column,"
        " an original file",
        "source_packages/raw/sent.zip skipped: no CSV file in the zip,"
        " an original file",
        "1 file(s) skipped, not CSV or zip: source_packages/metadata.xlsm",
    ]
    [line] = data_upload.check_measurements(study, read_parameters())
    assert line.startswith("D1: loaded 3,"), line
    assert "unknown parameter 1 (1 slugs)" in line


def test_data_upload_matches_a_processed_file_by_its_name(tmp_path: Path):
    """The dataset names the processed file, not the original it was built
    from."""
    from tests.fixtures import Fixture

    fx = Fixture(study_id=0, buildings={}, spaces={}, datasets={}, files={})
    folder = upload_folder(tmp_path, d1_rows(fx))
    processed = folder / "time_series" / "d1_long.csv"
    lines = processed.read_text().splitlines()
    index = lines[0].split(",").index("source_outer_file")
    renamed = [lines[0]]
    for line in lines[1:]:
        cells = line.split(",")
        cells[index] = "original upload.csv"
        renamed.append(",".join(cells))
    (folder / "time_series" / "d1.csv").write_text("\n".join(renamed) + "\n")
    processed.unlink()
    study = data_upload.load_study(folder)
    assert [[p.name for p in paths] for _, paths in study.dataset_files] == [["d1.csv"]]
    assert study.warnings == []


def test_data_upload_rounds_a_duration_up_to_months(tmp_path: Path):
    """A campaign of a few days lasts one month: duration is whole months."""
    folder = template_folder(tmp_path)
    metadata = json.loads((folder / "metadata.json").read_text())
    metadata["duration"] = 0.085
    (folder / "metadata.json").write_text(json.dumps(metadata))
    study = data_upload.load_study(folder)
    assert study.draft.duration == 1
    assert study.warnings[0] == "duration 0.085 months rounded up to 1"


def test_data_upload_prefers_the_processed_file(tmp_path: Path):
    """A dataset with a processed file takes no template file: both hold the
    same rows."""
    from tests.fixtures import Fixture

    fx = Fixture(study_id=0, buildings={}, spaces={}, datasets={}, files={})
    folder = upload_folder(tmp_path, d1_rows(fx))
    template_csv(
        folder / "time_series" / "d1.csv",
        ["CO2,400,ppm,2024-01-01 10:00:00,B1,S1,I1,time_series,,"],
    )
    study = data_upload.load_study(folder)
    assert [[p.name for p in paths] for _, paths in study.dataset_files] == [
        ["d1_long.csv"]
    ]
    assert study.warnings == [
        "time_series/d1.csv skipped: dataset 'D1' has a processed file"
    ]


def test_report_study_colors_only_on_a_terminal(tmp_path: Path, capsys, monkeypatch):
    from tests.fixtures import Fixture

    fx = Fixture(study_id=0, buildings={}, spaces={}, datasets={}, files={})
    study = data_upload.load_study(upload_folder(tmp_path, d1_rows(fx)))

    data_upload.report_study(study, data_upload.Outcome())
    assert capsys.readouterr().out.startswith("    ok: ")

    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    data_upload.report_study(study, data_upload.Outcome())
    assert capsys.readouterr().out.startswith("\033[32m    ok: ")


def test_report_study_failed_dataset_is_red_and_not_ok(
    tmp_path: Path, capsys, monkeypatch
):
    from tests.fixtures import Fixture

    fx = Fixture(study_id=0, buildings={}, spaces={}, datasets={}, files={})
    study = data_upload.load_study(upload_folder(tmp_path, d1_rows(fx)))

    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    data_upload.report_study(study, data_upload.Outcome(errors=["D1: boom"]))
    out = capsys.readouterr().out
    assert out == "\033[31m    FAILED D1: boom\033[0m\n"


def pub_key(name: str) -> str:
    """Key of a published file of the study of `make_catalog`."""
    return s3_client.to_s3_key("pub/study-a/") + name


def zip_csv(csv: Path, path: Path) -> Path:
    """A zip as macOS Finder makes it: the CSV in a sub-folder, plus
    `__MACOSX/` metadata entries that are not CSVs despite their name."""
    with zipfile.ZipFile(path, "w") as archive:
        archive.write(csv, f"series/{csv.name}")
        archive.writestr(f"__MACOSX/series/._{csv.name}", b"\x00\x05\x16\x07")
    return path


def test_data_upload_check_reads_zips(tmp_path: Path):
    from tests.fixtures import Fixture

    fx = Fixture(study_id=0, buildings={}, spaces={}, datasets={}, files={})
    folder = upload_folder(tmp_path, d1_rows(fx))
    csv = folder / "time_series" / "d1_long.csv"
    expected = data_upload.check_measurements(
        data_upload.load_study(folder), read_parameters()
    )
    zip_csv(csv, folder / "time_series" / "d1_long.zip")
    csv.unlink()
    study = data_upload.load_study(folder)
    assert data_upload.check_measurements(study, read_parameters()) == expected


async def test_publish_loads_zipped_csvs(session, clean_db, tmp_path, monkeypatch):
    fx = await make_catalog(session)
    local = zip_csv(
        write_csv(tmp_path / "d1_long.csv", d1_rows(fx)), tmp_path / "d1.zip"
    )
    empty = tmp_path / "empty.zip"
    zipfile.ZipFile(empty, "w").close()
    files = {"D1": local, "D2": empty}
    for name, path in files.items():
        dataset = await session.get(Dataset, fx.datasets[name])
        dataset.folder = {
            "children": [{"name": path.name, "path": pub_key(f"{name}.zip")}]
        }
        session.add(dataset)
    await session.commit()

    async def fake_download(key: str, path: Path) -> Path:
        shutil.copy(files[Path(key).stem], path)
        return path

    monkeypatch.setattr(publish, "download_object", fake_download)
    with pytest.raises(RuntimeError, match="1 dataset\\(s\\) failed"):
        await publish.load_published_study(clean_db, fx.study_id)
    d1 = await session.get(Dataset, fx.datasets["D1"])
    await session.refresh(d1)
    assert d1.summary_status == "ready", d1.summary_error
    assert d1.load_report["loaded"] > 0
    assert d1.load_report["unlinked_space"] == D1_REPORT["unlinked_space"]
    d2 = await session.get(Dataset, fx.datasets["D2"])
    await session.refresh(d2)
    assert d2.summary_status == "failed"
    assert d2.summary_error == "ValueError: no CSV file in empty.zip"


async def test_publish_loads_from_s3_and_refreshes(
    session, clean_db, tmp_path, monkeypatch
):
    fx = await make_catalog(session)
    rows = d1_rows(fx)
    local = write_csv(tmp_path / "d1_long.csv", rows)
    dataset = await session.get(Dataset, fx.datasets["D1"])
    dataset.folder = {
        "name": "D1",
        "path": pub_key("files/D1"),
        "is_file": False,
        "children": [
            {
                "name": "d1_long.csv",
                "path": pub_key("files/D1/d1_long.csv"),
            },
            {"name": "raw.xlsx", "path": pub_key("files/D1/raw.xlsx")},
        ],
    }
    session.add(dataset)
    await session.commit()
    downloaded = []

    async def fake_download(key: str, path: Path) -> Path:
        downloaded.append(key)
        shutil.copy(local, path)
        return path

    monkeypatch.setattr(publish, "download_object", fake_download)
    # D2 has no CSV: it fails visibly, D1 still loads
    with pytest.raises(RuntimeError, match="1 dataset\\(s\\) failed"):
        await publish.load_published_study(clean_db, fx.study_id)
    assert downloaded == [pub_key("files/D1/d1_long.csv")]
    await session.refresh(dataset)
    assert dataset.summary_status == "ready"
    assert dataset.load_report["unlinked_space"] == 1
    d2 = await session.get(Dataset, fx.datasets["D2"])
    await session.refresh(d2)
    assert d2.summary_status == "failed"
    assert d2.summary_error == "no CSV file in the dataset folder"
    assert d2.load_started_at == d2.load_finished_at is not None
    hours = (await session.exec(text("SELECT count(*) FROM measurement_hour"))).scalar()
    assert hours > 0
    # the version is bumped once the aggregates are refreshed, even on failure
    assert await CatalogVersionService(session).get() == 2
    # the delete path leaves no stale aggregate rows behind
    await session.delete(dataset)
    await session.commit()
    await publish.refresh_after_delete(clean_db)
    hours = (await session.exec(text("SELECT count(*) FROM measurement_hour"))).scalar()
    assert hours == 0
    assert await CatalogVersionService(session).get() == 3


async def test_concurrent_publish_loads_are_serialized(
    session, clean_db, tmp_path, monkeypatch
):
    """Several publishes at once: their background loads must not interleave
    (DELETE/COPY/refresh/compress of one racing another's)."""
    fx = await make_catalog(session)
    local = write_csv(tmp_path / "d1_long.csv", d1_rows(fx))
    for name in ("D1", "D2"):
        dataset = await session.get(Dataset, fx.datasets[name])
        dataset.folder = {
            "children": [{"name": "d.csv", "path": pub_key(f"{name}.csv")}]
        }
        session.add(dataset)
    await session.commit()

    async def fake_download(key: str, path: Path) -> Path:
        await asyncio.sleep(0)
        shutil.copy(local, path)
        return path

    monkeypatch.setattr(publish, "download_object", fake_download)
    await asyncio.gather(
        *(publish.load_published_study(clean_db, fx.study_id) for _ in range(4))
    )
    count = "SELECT count(*) FROM measurement WHERE dataset_id = :id"
    for name in ("D1", "D2"):
        dataset = await session.get(Dataset, fx.datasets[name])
        await session.refresh(dataset)
        assert dataset.summary_status == "ready", dataset.summary_error
        n = (await session.exec(text(count).bindparams(id=dataset.id))).scalar()
        assert n == dataset.load_report["loaded"] > 0


async def test_files_with_the_same_name_are_all_loaded(monkeypatch):
    dataset = csv_dataset(
        ("a/data.csv", pub_key("a/data.csv")), ("b/data.csv", pub_key("b/data.csv"))
    )
    loaded = []

    async def download(key: str, path: Path) -> Path:
        path.write_text(key)
        return path

    class Service:
        async def load(self, _, paths):
            loaded.extend(path.read_text() for path in paths)

    monkeypatch.setattr(publish, "download_object", download)
    await publish.load_dataset(Service(), dataset, "study-a")
    assert loaded == [pub_key("a/data.csv"), pub_key("b/data.csv")]


def csv_dataset(*files: tuple[str, str]) -> Dataset:
    children = [{"name": name, "path": path} for name, path in files]
    return Dataset(name="D", description="d", folder={"children": children})


def test_csv_keys_unquote_and_filter():
    dataset = csv_dataset(
        ("a b.csv", pub_key("a%20b.csv")),
        ("x.zip", pub_key("x.zip")),
        ("raw.xlsx", pub_key("raw.xlsx")),
    )
    assert publish.csv_keys(dataset, "study-a") == [
        (pub_key("a b.csv"), "a b.csv"),
        (pub_key("x.zip"), "x.zip"),
    ]
    empty = Dataset(name="D", description="d", folder=None)
    assert publish.csv_keys(empty, "study-a") == []
    assert json.dumps(D1_REPORT)  # the report is JSON serialisable


@pytest.mark.parametrize(
    "name", ["../../app/api/data/parameters.csv", "/app/api/data/parameters.csv"]
)
def test_csv_keys_names_have_no_folder(name):
    keys = publish.csv_keys(csv_dataset((name, pub_key("a.csv"))), "study-a")
    assert keys == [(pub_key("a.csv"), "parameters.csv")]


@pytest.mark.parametrize(
    "path",
    [
        s3_client.to_s3_key("downloads/1.zip"),
        s3_client.to_s3_key("pub/study-b/a.csv"),
        s3_client.to_s3_key("pub/study-a-b/a.csv"),
        s3_client.to_s3_key("draft/study-a/a.csv"),
        s3_client.to_s3_key("pub/study-a/%2E%2E/study-b/a.csv"),
    ],
)
async def test_publish_only_reads_files_of_the_study(
    session, clean_db, monkeypatch, path
):
    fx = await make_catalog(session)
    dataset = await session.get(Dataset, fx.datasets["D1"])
    dataset.folder = csv_dataset(("a.csv", path)).folder
    session.add(dataset)
    await session.commit()

    async def download(*_):
        raise AssertionError("S3 was read")

    monkeypatch.setattr(publish, "download_object", download)
    with pytest.raises(RuntimeError):
        await publish.load_published_study(clean_db, fx.study_id)
    await session.refresh(dataset)
    assert dataset.summary_error == "a.csv is not a published file of the study"
