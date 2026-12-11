"""Bulk-upload studies from UPLOAD_DATA, following the Contribute flow:
upload files to tmp -> create study draft -> publish.

Expected layout, one folder per study named by its identifier:

    UPLOAD_DATA/<identifier>/metadata.json          study draft (source of truth)
    UPLOAD_DATA/<identifier>/<type>/**/*.csv|*.zip  processed data files

where <type> is e.g. time_series, time_integrated, statistical or
source_packages. Only CSVs and zips of CSVs are read: other files (Excel,
PDF, notes) are skipped with a warning. Files are matched to the datasets of
metadata.json through the `source_outer_file` column of the processed CSV
(also inside zips), which names the file originally uploaded for that
dataset, or else through the name of the processed file itself. A CSV
without that column is in the format of the upload template: outside
source_packages, it is matched by its own name to the file of a dataset,
and its `parameter` cells may hold the dictionary labels (see
measurement.parameter_names). In source_packages, such a CSV is the original
the contributor sent, whose template copy is in a <type> folder: skipped with
a warning. A dataset with a processed file takes no template file. Datasets
that no file refers to are dropped from the import with a warning. A study
duration of a fraction of a month is rounded up, with a warning.

Files are uploaded straight to the study draft on S3, in concurrent parts. A
re-run only uploads what changed: the MD5 of each file is stored with the S3
object and cached locally (UPLOAD_DATA/.upload-cache.json, keyed by size and
mtime) so unchanged files are neither read nor uploaded again.

After publishing, the processed CSVs are loaded into the `measurement`
hypertable and their statistical rows into `measurement_statistic`
(MeasurementService), one dataset at a time, and every row that
could not be loaded is reported per dataset. Publishing recreates the study,
so measurements are always reloaded. The secondary indexes are dropped for
the bulk load and rebuilt at the end, when chunks are compressed and the
continuous aggregates refreshed once.

Usage:
    python -m api.scripts.data_upload                    upload all studies
    python -m api.scripts.data_upload <identifier>...    upload only these studies
    python -m api.scripts.data_upload --check            validate only, write nothing
"""

import argparse
import asyncio
import csv
import hashlib
import io
import json
import math
import re
import sys
import time
import traceback
import urllib.parse
import zipfile
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path

from api.config import config
from api.models.catalog import DatasetDraft, Study, StudyDraft
from api.models.measurement import Parameter
from api.services.catalog_version import CatalogVersionService
from api.services.measurement import (
    CatalogMaps,
    MeasurementReader,
    MeasurementService,
    measurement_write_lock,
    zip_csv_members,
)
from api.services.parameter import ParameterService, read_parameters
from api.services.s3 import head_object, s3_client
from api.services.study import StudyService
from api.services.study_draft import StudyDraftService
from enacit4r_files.models.files import FileRef
from sqlalchemy.ext.asyncio import create_async_engine
from sqlmodel.ext.asyncio.session import AsyncSession

UPLOAD_DATA = Path(__file__).resolve().parents[2] / "UPLOAD_DATA"
MD5_CACHE = UPLOAD_DATA / ".upload-cache.json"
# Object metadata key holding the MD5 of the uploaded content
MD5_METADATA = "upload-md5"
# Key written before the script was renamed from `seed`, still accepted so
# files already on S3 are not uploaded again
LEGACY_MD5_METADATA = "seed-md5"
# Files bigger than one part are uploaded in concurrent parts (min 5 MiB)
PART_SIZE = 32 << 20
# In-flight parts, all files together: bounds memory to CONCURRENCY x PART_SIZE
# and stays within the connection pool of the shared S3 client
UPLOAD_CONCURRENCY = 8
# The folder of the files a contributor sent, as sent: read only when processed
SOURCE_PACKAGES = "source_packages"
# The data files: every other file is skipped
DATA_SUFFIXES = (".csv", ".zip")
# ANSI color codes of the terminal output
RED = "31"
GREEN = "32"


@dataclass
class UploadStudy:
    folder: Path
    draft: StudyDraft
    dataset_files: list[tuple[DatasetDraft, list[Path]]]
    warnings: list[str]


@dataclass
class Outcome:
    skipped: int = 0
    # one line per dataset: where its rows went
    reports: list[str] = field(default_factory=list)
    # datasets whose load failed (the study counts as failed)
    errors: list[str] = field(default_factory=list)


def visible_entries(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if not p.name.startswith("."))


def data_files(folder: Path) -> list[Path]:
    """Every file below the study folder, except the ones at its root."""
    return sorted(
        p
        for p in folder.rglob("*")
        if p.is_file()
        and p.parent != folder
        and not any(part.startswith(".") for part in p.relative_to(folder).parts)
    )


def normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip()


class NotProcessed(ValueError):
    """The CSV has no `source_outer_file` column: not a processed file."""


def first_source_file(stream) -> str | None:
    """Read `source_outer_file` from the first data row of a processed CSV,
    None if the CSV has a header but no row."""
    reader = csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig"))
    if reader.fieldnames is None or "source_outer_file" not in reader.fieldnames:
        raise NotProcessed("no `source_outer_file` column")
    row = next(reader, None)
    return None if row is None else row["source_outer_file"]


def source_files(path: Path) -> set[str]:
    """Names of the originally uploaded files a processed file was built from."""
    names = set()
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            members = zip_csv_members(archive)
            if not members:
                raise NotProcessed("no CSV file in the zip")
            for member in members:
                with archive.open(member) as stream:
                    names.add(first_source_file(stream))
    else:
        with path.open("rb") as stream:
            names.add(first_source_file(stream))
    names.discard(None)  # header-only csv
    if not names:
        raise ValueError(f"{path.name} contains no data row")
    return names


def template_names(path: Path) -> set[str]:
    """Names of a file in the upload template format: its own, or the names
    of its CSVs for a zip."""
    if path.suffix.lower() != ".zip":
        return {path.name}
    with zipfile.ZipFile(path) as archive:
        return {Path(member).name for member in zip_csv_members(archive)}


def match_files_to_datasets(
    folder: Path, draft: StudyDraft, files: list[Path]
) -> tuple[list[tuple[DatasetDraft, list[Path]]], list[str]]:
    """Assign each data file to exactly one dataset of the draft: a processed
    file by its `source_outer_file`, a template file by its name."""
    datasets_by_source: dict[str, list[DatasetDraft]] = {}
    for dataset in draft.datasets:
        for child in (dataset.folder or {}).get("children") or []:
            datasets_by_source.setdefault(normalize_name(child["name"]), []).append(
                dataset
            )

    processed: dict[int, list[Path]] = {}
    templates: dict[int, list[Path]] = {}
    warnings = []
    not_data = []
    for path in files:
        rel = path.relative_to(folder)
        if path.suffix.lower() not in DATA_SUFFIXES:
            not_data.append(rel.as_posix())
            continue
        try:
            sources = source_files(path)
        except UnicodeDecodeError:
            warnings.append(f"{rel} skipped: not UTF-8 text")
            continue
        except NotProcessed as e:
            if rel.parts[0] == SOURCE_PACKAGES:
                warnings.append(f"{rel} skipped: {e}, an original file")
                continue
            names = template_names(path)
            candidates = {
                id(d): d
                for name in names
                for d in datasets_by_source.get(normalize_name(name), [])
            }
            if len(candidates) != 1:
                warnings.append(
                    f"{rel} skipped: {e}, and its name matches"
                    f" {len(candidates)} dataset(s), expected 1"
                )
                continue
            templates.setdefault(candidates.popitem()[0], []).append(path)
            continue
        candidates = {
            id(d): d
            for name in sources
            for d in datasets_by_source.get(normalize_name(name), [])
        }
        if not candidates:
            # the dataset may name the processed file instead of the original
            candidates = {
                id(d): d
                for name in template_names(path)
                for d in datasets_by_source.get(normalize_name(name), [])
            }
        if len(candidates) != 1:
            raise ValueError(
                f"{rel} built from {sorted(sources)} "
                f"matches {len(candidates)} dataset(s) "
                f"{sorted(d.name for d in candidates.values())}, expected 1"
            )
        processed.setdefault(candidates.popitem()[0], []).append(path)
    if not_data:
        shown = ", ".join(not_data[:3]) + (", ..." if len(not_data) > 3 else "")
        warnings.append(f"{len(not_data)} file(s) skipped, not CSV or zip: {shown}")

    matched = []
    for dataset in draft.datasets:
        paths = processed.get(id(dataset))
        template_paths = templates.get(id(dataset), [])
        if paths and template_paths:
            # the same rows, once processed: loading both would double them
            for path in template_paths:
                warnings.append(
                    f"{path.relative_to(folder)} skipped: dataset"
                    f" '{dataset.name}' has a processed file"
                )
        paths = paths or template_paths
        if paths:
            matched.append((dataset, paths))
        else:
            warnings.append(f"dataset '{dataset.name}' has no file, dropped")
    if not matched:
        raise ValueError("no dataset has a file")
    return matched, warnings


def load_study(folder: Path) -> UploadStudy:
    """Read and validate one study folder, without touching DB or S3."""
    metadata = json.loads((folder / "metadata.json").read_text())
    warnings = []
    duration = metadata.get("duration")
    if isinstance(duration, float) and not duration.is_integer():
        # stored in whole months: a campaign of a few days lasts one month
        metadata["duration"] = math.ceil(duration)
        warnings.append(
            f"duration {duration} months rounded up to {metadata['duration']}"
        )
    draft = StudyDraft.model_validate(metadata)
    if draft.identifier != folder.name:
        raise ValueError(
            f"folder name does not match metadata identifier '{draft.identifier}'"
        )

    files = data_files(folder)
    if not files:
        raise ValueError("no data file")
    dataset_files, file_warnings = match_files_to_datasets(folder, draft, files)
    warnings += file_warnings
    return UploadStudy(
        folder=folder, draft=draft, dataset_files=dataset_files, warnings=warnings
    )


def draft_file_key(identifier: str, dataset: DatasetDraft, path: Path) -> str:
    """S3 key of a dataset file in the study draft, where the Contribute flow
    moves uploaded files."""
    return s3_client.to_s3_key(f"draft/{identifier}/files/{dataset.name}/{path.name}")


class Md5Cache:
    """MD5 of local files, invalidated by size and mtime, so a re-run does not
    read UPLOAD_DATA again."""

    def __init__(self, file: Path):
        self.file = file
        self.entries: dict[str, dict] = (
            json.loads(file.read_text()) if file.exists() else {}
        )

    def get(self, path: Path) -> str:
        stat = path.stat()
        entry = self.entries.get(str(path))
        if entry and (entry["size"], entry["mtime_ns"]) == (
            stat.st_size,
            stat.st_mtime_ns,
        ):
            return entry["md5"]
        md5 = md5_of(path)
        self.entries[str(path)] = {
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "md5": md5,
        }
        return md5

    def save(self) -> None:
        self.file.write_text(json.dumps(self.entries, indent=1))


def md5_of(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_part(path: Path, start: int) -> bytes:
    with path.open("rb") as stream:
        stream.seek(start)
        return stream.read(PART_SIZE)


async def is_uploaded(key: str, path: Path, md5: str) -> bool:
    """Whether the draft file in S3 already holds the content of `path`."""
    head = await head_object(key)
    if head is None or head["ContentLength"] != path.stat().st_size:
        return False
    metadata = head["Metadata"]
    return md5 in (metadata.get(MD5_METADATA), metadata.get(LEGACY_MD5_METADATA))


async def upload_parts(
    client, key: str, path: Path, upload_id: str, semaphore: asyncio.Semaphore
) -> list[dict]:
    async def upload_part(number: int, start: int) -> dict:
        async with semaphore:
            data = await asyncio.to_thread(read_part, path, start)
            part = await client.upload_part(
                Bucket=s3_client.bucket,
                Key=key,
                UploadId=upload_id,
                PartNumber=number,
                Body=data,
            )
        return {"PartNumber": number, "ETag": part["ETag"]}

    starts = range(0, path.stat().st_size, PART_SIZE)
    return await asyncio.gather(
        *(upload_part(number, start) for number, start in enumerate(starts, start=1))
    )


async def upload_file(
    key: str, path: Path, md5: str, semaphore: asyncio.Semaphore
) -> None:
    """Upload `path` to `key`, in concurrent parts when bigger than one part,
    with its MD5 as object metadata."""
    kwargs = {
        "Bucket": s3_client.bucket,
        "Key": key,
        "ContentType": s3_client._get_mime_type(path.name),
        "Metadata": {MD5_METADATA: md5},
    }
    async with s3_client._client() as client:
        if path.stat().st_size <= PART_SIZE:
            async with semaphore:
                await client.put_object(Body=path.read_bytes(), **kwargs)
            return
        upload_id = (await client.create_multipart_upload(**kwargs))["UploadId"]
        try:
            parts = await upload_parts(client, key, path, upload_id, semaphore)
            await client.complete_multipart_upload(
                Bucket=s3_client.bucket,
                Key=key,
                UploadId=upload_id,
                MultipartUpload={"Parts": parts},
            )
        except BaseException:
            await client.abort_multipart_upload(
                Bucket=s3_client.bucket, Key=key, UploadId=upload_id
            )
            raise


async def dataset_file(
    identifier: str,
    dataset: DatasetDraft,
    path: Path,
    cache: Md5Cache,
    semaphore: asyncio.Semaphore,
) -> tuple[dict, bool]:
    """FileRef of a dataset file in the study draft, uploading it unless the
    draft already holds the same content. Returns (ref, skipped)."""
    key = draft_file_key(identifier, dataset, path)
    md5 = await asyncio.to_thread(cache.get, path)
    skipped = await is_uploaded(key, path, md5)
    if not skipped:
        started = time.perf_counter()
        await upload_file(key, path, md5, semaphore)
        size = path.stat().st_size
        if size > PART_SIZE:
            elapsed = time.perf_counter() - started
            print(
                f"    uploaded {path.name}: {size / 1e6:.0f} MB "
                f"in {elapsed:.0f}s ({size / elapsed / 1e6:.1f} MB/s)",
                flush=True,
            )
    ref = FileRef(
        name=path.name,
        path=urllib.parse.quote(key),
        size=path.stat().st_size,
        mime_type=s3_client._get_mime_type(path.name),
    )
    return ref.model_dump(), skipped


async def dataset_folders(
    identifier: str, upload: UploadStudy, cache: Md5Cache
) -> tuple[dict[int, dict], int]:
    """Folder of every dataset draft, all files uploaded concurrently.
    Returns folders by dataset id and the number of skipped uploads."""
    semaphore = asyncio.Semaphore(UPLOAD_CONCURRENCY)
    jobs = [
        (dataset, path) for dataset, files in upload.dataset_files for path in files
    ]
    results = await asyncio.gather(
        *(dataset_file(identifier, d, p, cache, semaphore) for d, p in jobs)
    )
    folders: dict[int, dict] = {}
    skipped = 0
    for (dataset, _), (ref, was_skipped) in zip(jobs, results):
        folder = folders.setdefault(
            id(dataset),
            {
                "name": dataset.name,
                "path": s3_client.to_s3_path(
                    f"draft/{identifier}/files/{dataset.name}"
                ),
                "is_file": False,
                "children": [],
            },
        )
        folder["children"].append(ref)
        skipped += was_skipped
    return folders, skipped


def draft_maps(draft: StudyDraft) -> CatalogMaps:
    """Catalog maps of a draft, with positional ids: enough to count the
    rows that would not link, without a database."""
    maps = CatalogMaps()
    for i, building in enumerate(draft.buildings, start=1):
        maps.buildings[building.identifier] = i
        for j, space in enumerate(building.spaces, start=1):
            maps.spaces[(building.identifier, space.identifier)] = j
    for i, instrument in enumerate(draft.instruments, start=1):
        maps.instruments[instrument.identifier] = i
    return maps


def check_measurements(upload: UploadStudy, parameters: list[Parameter]) -> list[str]:
    """Classify every dataset file against the dictionary and the draft."""
    maps = draft_maps(upload.draft)
    lines = []
    for dataset, paths in upload.dataset_files:
        reader = MeasurementReader(paths, parameters, maps)
        try:
            report = reader.classify().report
        finally:
            reader.close()
        lines.append(f"{dataset.name}: {report.summary()}")
    return lines


async def load_measurements(engine, upload: UploadStudy, study: Study) -> Outcome:
    """Load every dataset of the published study, bulk mode."""
    service = MeasurementService(engine)
    ids = {dataset.name: dataset.id for dataset in study.datasets}
    outcome = Outcome()
    for dataset, paths in upload.dataset_files:
        try:
            report = await service.load(ids[dataset.name], paths, bulk=True)
            outcome.reports.append(f"{dataset.name}: {report.summary()}")
        except Exception as e:
            outcome.errors.append(f"{dataset.name}: {type(e).__name__}: {e}")
    return outcome


async def publish(engine, upload: UploadStudy, cache: Md5Cache) -> Outcome:
    """Replace the study draft with UPLOAD_DATA content, publish it and load
    its measurements."""
    identifier = upload.draft.identifier
    async with AsyncSession(engine, expire_on_commit=False) as session:
        # Only datasets with a matched file are published, with the processed files
        folders, skipped = await dataset_folders(identifier, upload, cache)
        upload.draft.datasets = []
        for dataset, _ in upload.dataset_files:
            dataset.folder = folders[id(dataset)]
            upload.draft.datasets.append(dataset)

        # also deletes the draft files of a previous run, so they are not published
        document = await StudyDraftService(session).createOrUpdate(
            upload.draft.model_dump(mode="json")
        )
        study = await StudyService(session).save(StudyDraft.model_validate(document))
    outcome = await load_measurements(engine, upload, study)
    outcome.skipped = skipped
    return outcome


def study_folders(identifiers: list[str]) -> list[tuple[int, Path]]:
    """(position, folder) of the selected UPLOAD_DATA study folders, positions
    1-based in sorted order: all of them when `identifiers` is empty, positions
    FIRST..LAST (or FIRST to the end) when they are one or two numbers,
    otherwise the folders with those names."""
    if not UPLOAD_DATA.is_dir():
        raise FileNotFoundError(f"{UPLOAD_DATA} does not exist")
    folders = [p for p in visible_entries(UPLOAD_DATA) if p.is_dir()]
    numbered = list(enumerate(folders, start=1))
    if not identifiers:
        return numbered
    if all(i.isdigit() for i in identifiers):
        if len(identifiers) > 2:
            raise ValueError("a position range is FIRST [LAST]")
        first = int(identifiers[0])
        last = int(identifiers[1]) if len(identifiers) == 2 else len(folders)
        if not 1 <= first <= last <= len(folders):
            raise ValueError(f"positions {first}..{last} are outside 1..{len(folders)}")
        return numbered[first - 1 : last]
    missing = set(identifiers) - {p.name for p in folders}
    if missing:
        raise FileNotFoundError(
            f"no study folder in {UPLOAD_DATA} for {sorted(missing)}"
        )
    return [(n, p) for n, p in numbered if p.name in identifiers]


async def run(
    check_only: bool, identifiers: list[str], allow_prod: bool = False
) -> list[tuple[str, str]]:
    """Process the selected study folders (all when `identifiers` is empty),
    returning (folder, error) for failures."""
    if not check_only and not allow_prod and "prod" in config.S3_PATH_PREFIX:
        raise RuntimeError(
            f"Refusing to upload into S3_PATH_PREFIX={config.S3_PATH_PREFIX}"
            " (pass --allow-prod to upload to production on purpose)"
        )

    engine = create_async_engine(config.DB_URL)
    cache = Md5Cache(MD5_CACHE)
    parameters = read_parameters()
    failures = []
    # the API's publish loads wait meanwhile (indexes dropped, chunks recompressed)
    async with nullcontext() if check_only else measurement_write_lock(engine):
        if not check_only:
            await begin_bulk(engine)
        folders = study_folders(identifiers)
        # positions in the whole of UPLOAD_DATA, so a range resumes where a run stopped
        total = sum(1 for p in visible_entries(UPLOAD_DATA) if p.is_dir())
        for i, folder in folders:
            print(f"[{i}/{total}] {folder.name} ...", flush=True)
            try:
                upload = load_study(folder)
                if check_only:
                    outcome = Outcome(reports=check_measurements(upload, parameters))
                else:
                    outcome = await publish(engine, upload, cache)
                report_study(upload, outcome)
                if outcome.errors:
                    raise RuntimeError(f"{len(outcome.errors)} dataset load(s) failed")
            except Exception as e:
                traceback.print_exc()
                failures.append((folder.name, f"{type(e).__name__}: {e}"))
                print(colored(f"    FAILED: {failures[-1][1]}", RED))
            finally:
                if not check_only:
                    cache.save()
        if not check_only:
            await end_bulk(engine)
    await engine.dispose()
    await s3_client.close()
    return failures


def colored(text: str, color: str) -> str:
    """`text` in color, plain when the output is not a terminal (a log file)."""
    return f"\033[{color}m{text}\033[0m" if sys.stdout.isatty() else text


def report_study(upload: UploadStudy, outcome: Outcome) -> None:
    for warning in upload.warnings:
        print(f"    WARNING: {warning}")
    for line in outcome.reports:
        print(f"    {line}")
    for line in outcome.errors:
        print(colored(f"    FAILED {line}", RED))
    if outcome.errors:
        return
    total_files = sum(len(f) for _, f in upload.dataset_files)
    print(
        colored(
            f"    ok: {upload.draft.name} "
            f"({len(upload.dataset_files)} dataset(s), {total_files} file(s)"
            + (f", {outcome.skipped} already in S3" if outcome.skipped else "")
            + ")",
            GREEN,
        )
    )


async def begin_bulk(engine) -> None:
    """Mirror the dictionary, then drop the secondary indexes of the
    hypertable: the bulk COPY is twice as fast without them."""
    async with AsyncSession(engine, expire_on_commit=False) as session:
        await ParameterService(session).sync()
        await session.commit()
    await MeasurementService(engine).drop_bulk_indexes()


async def end_bulk(engine) -> None:
    """Rebuild indexes, compress every chunk, refresh the aggregates once and
    invalidate the explore caches."""
    service = MeasurementService(engine)
    for step, action in (
        ("rebuilding indexes", service.create_bulk_indexes),
        ("compressing chunks", service.compress_all),
        ("refreshing continuous aggregates", service.refresh_all),
    ):
        started = time.perf_counter()
        print(f"{step} ...", flush=True)
        await action()
        print(f"    done in {time.perf_counter() - started:.0f}s", flush=True)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        await CatalogVersionService(session).bump()
        await session.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check", action="store_true", help="validate only, write nothing"
    )
    parser.add_argument(
        "--allow-prod",
        action="store_true",
        help="upload even when S3_PATH_PREFIX points at production",
    )
    parser.add_argument(
        "identifiers",
        nargs="*",
        metavar="identifier",
        help="only upload these studies, or FIRST [LAST] positions as printed"
        " in [n/total] (default: all of UPLOAD_DATA)",
    )
    args = parser.parse_args()

    failures = asyncio.run(run(args.check, args.identifiers, args.allow_prod))
    total = len(study_folders(args.identifiers))
    action = "valid" if args.check else "imported"
    print(f"\n{total - len(failures)}/{total} studies {action}")
    for name, error in failures:
        print(colored(f"  FAILED {name}: {error}", RED))
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
