"""Load processed long-format CSVs into the `measurement` hypertable, and
their `statistical` rows into `measurement_statistic`.

Every row of every file goes to exactly one bin of the LoadReport: loaded,
statistical, missing, unknown parameter/statistic/unit, unparseable
value/timestamp. Nothing is guessed: a rejected row is counted and reported,
never fixed. The `parameter` column holds a dictionary slug (`co2`), or the
label of the upload template (`Carbon dioxide`, `CO2`): see parameter_names.

The CSV side is DuckDB (streaming, bounded memory); the database side is
asyncpg COPY, then compression, continuous aggregate refresh and the
`dataset_parameter` summary. `refresh_all` only recomputes the buckets that
TimescaleDB marked invalid, so it is the one refresh every load and delete
path calls (design §3, updated).
"""

import asyncio
import difflib
import shutil
import tempfile
import zipfile
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import duckdb
from api.models.catalog import Building, Dataset, Instrument, Space
from api.models.measurement import (
    MEASUREMENT_BULK_INDEXES,
    MEASUREMENT_COLUMNS,
    STATISTIC_COLUMNS,
    DatasetParameter,
    LoadReport,
    Parameter,
    measurement,
    measurement_statistic,
)
from api.services.explore.pair_moments import PairMomentService
from api.services.explore.tables import CONTINUOUS_AGGREGATES
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

BATCH_SIZE = 50_000
# The time a reading covers: the period of a sample with an end time, else the
# time to the next reading of its series. Read from `measurement` alone.
SPAN_SQL = """coalesce(end_ts - start_ts, lead(ts) OVER (
    PARTITION BY space_id, instrument_id, parameter ORDER BY ts) - ts)"""
# The time step of a dataset and parameter, in seconds: the median span of
# the subquery `m`, zero spans (repeated timestamps) left out.
TIME_STEP_SQL = """ceil(extract(epoch FROM
    percentile_disc(0.5) WITHIN GROUP (ORDER BY m.span)
    FILTER (WHERE m.span > interval '0')))::int"""
# every file has these
REQUIRED_COLUMNS = (
    "data_type",
    "building_id",
    "space_id",
    "instrument_id",
    "parameter",
    "value",
    "real_unit",
)
# an absent one reads as empty. What a row needs is checked per row, since
# `data_type` is per row: a time_series row its `timestamp`, a statistical
# row its `statistic`, the others their `start_timestamp`
OPTIONAL_COLUMNS = (
    "timestamp",
    "start_timestamp",
    "end_timestamp",
    "statistic",
    "inferred_unit",
    "value_qualifier",
    "context_json",
)
# a header this close to an absent column is a misspelling of it, and its
# data would be silently dropped: rejected. Low enough for `value_qualifer`,
# high enough for the processed CSVs' extras (`source_space_id`, `record_id`)
MISSPELLING_CUTOFF = 0.85
MISSING_VALUES = ("", "NA", "N/A", "NAN", "NULL", "NONE")
# units the processed CSVs use to say "no unit"
NO_UNIT = ("", "not applicable", "unknown")
# trailing UTC offset or Z after a time of day: dropped, the wall clock is kept
TZ_SUFFIX = r"(\d{2}:\d{2}(:\d{2}(\.\d+)?)?)(Z|[+-]\d{2}:?\d{2})$"
DECIMAL_COMMA = r"^-?\d+,\d+$"
# statistics of the values, in the parameter's unit. Not `count`, `*_percent`
# or `reported_value` (a single reading labelled statistical): those are not
# in the parameter's unit, or not statistics
STATISTIC = (
    r"mean|arithmetic_mean|geometric_mean|median|minimum|maximum"
    r"|standard_deviation|\d+(st|nd|rd|th)_percentile(_median)?|p\d+(_\d+)?"
)
# spreads convert with the factor only: an offset cancels out
SPREADS = ("standard_deviation",)
# the quote is set, not sniffed: DuckDB guesses it from the first rows only, so
# a file whose first quoted field (e.g. a context_json) comes later is split
CSV_OPTIONS = (
    "header = true, all_varchar = true, union_by_name = true,"
    " quote = '\"', escape = '\"'"
)
# The processed CSVs put the size of a particle count in `context_json`, under
# the slug PARTICLE_NUMBER: a cumulative size (`particle_size_threshold_um`), a
# size bin (`particle_size_bin` "0.3-0.5 µm", or `particle_size_bin_lower_um`
# and `_upper_um`) or a size fraction (`particle_size_fraction`). Each size has
# a parameter of its own (docs/236-particle-number-size-bins.md), as (lower µm,
# upper µm, size fraction, slug): a cumulative size has no lower limit. A size
# not listed here, and a fluorescent particle count (`fluorescence_class`), is
# an unknown parameter: no size is mixed with another. So is a size that the
# load cannot read, e.g. "> 10 µm": it keeps its text in the slug.
PARTICLE_NUMBER = "particle_number_concentration"
PARTICLE_SIZES = (
    (None, 1.0, None, "pn1"),
    (None, 2.5, None, "pn25"),
    (None, 10.0, None, "pn10"),
    (0.3, 0.5, None, "pn_0_3_0_5"),
    (0.5, 1.0, None, "pn_0_5_1"),
    (1.0, 2.5, None, "pn_1_2_5"),
    (2.5, 5.0, None, "pn_2_5_5"),
    (5.0, 10.0, None, "pn_5_10"),
    (None, None, "ultrafine particles", "total_ufp"),
)
# "0.3-0.5 µm", with a hyphen, an en dash or a minus sign
SIZE_BIN = r"^\s*([0-9.]+)\s*[-–−]\s*([0-9.]+)"
SIZE_KEYS = (
    "fluorescence_class",
    "particle_size_fraction",
    "particle_size_threshold_um",
    "particle_size_bin",
    "particle_size_bin_lower_um",
    "particle_size_bin_upper_um",
)
# advisory lock (pg_advisory_lock(int)) serializing every measurement writer
WRITE_LOCK = 0x1A0F
_local_write_lock = asyncio.Lock()
BINS = (
    "unknown_statistic",
    "unknown_parameter",
    "unknown_unit",
    "missing",
    "unparseable_value",
    "unparseable_timestamp",
    "statistical",
    "loaded",
)


@dataclass
class CatalogMaps:
    """Identifier -> id of the study's catalog entities, for the CSV columns
    `building_id`, `space_id` (unique within a building), `instrument_id`."""

    buildings: dict[str, int] = field(default_factory=dict)
    spaces: dict[tuple[str, str], int] = field(default_factory=dict)
    instruments: dict[str, int] = field(default_factory=dict)


@dataclass
class Classification:
    report: LoadReport
    # per parameter slug: rows with a missing value (feeds n_missing)
    missing: dict[str, int]
    first_at: object = None
    last_at: object = None


def zip_csv_members(archive: zipfile.ZipFile) -> list[str]:
    """CSV members of a zip, without macOS metadata (`__MACOSX/`, `._*`)."""
    return [
        name
        for name in archive.namelist()
        if name.lower().endswith(".csv")
        and not any(part.startswith(("__MACOSX", ".")) for part in name.split("/"))
    ]


def _extract_csvs(paths: list[Path], folder: Path) -> list[str]:
    """The CSV files to read: plain CSVs as is, the CSV members of a zip
    extracted to `folder` (DuckDB cannot read inside a zip)."""
    files = []
    for path in paths:
        if path.suffix.lower() != ".zip":
            files.append(str(path))
            continue
        with zipfile.ZipFile(path) as archive:
            members = zip_csv_members(archive)
            if not members:
                raise ValueError(f"no CSV file in {path.name}")
            for member in members:
                # prefixed: members of different zips or folders may share a name
                target = folder / f"{len(files)}_{Path(member).name}"
                with archive.open(member) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                files.append(str(target))
    return files


def parameter_names(parameters: list[Parameter]) -> dict[str, str]:
    """Lowercase name -> slug of the names a `parameter` cell may hold: the
    slug (`co2`, also written `CO2`) and the label (`Carbon dioxide`), as the
    files of the upload template write them. A label that several parameters
    share names none of them, and a slug wins over the label of another."""
    by_label: dict[str, set[str]] = {}
    for p in parameters:
        by_label.setdefault(p.label.strip().lower(), set()).add(p.slug)
    names = {label: slugs.pop() for label, slugs in by_label.items() if len(slugs) == 1}
    names.update({p.slug.lower(): p.slug for p in parameters})
    return names


def _files_sql(files: list[str]) -> str:
    return "[" + ", ".join("'" + f.replace("'", "''") + "'" for f in files) + "]"


def _check_header(header: list[str]) -> set[str]:
    """The known columns `header` has (lowercase: DuckDB names are case
    insensitive). Raises on a missing required column, or on a header that
    looks like a misspelled absent optional column."""
    names = {name.strip().lower() for name in header}
    missing = sorted(set(REQUIRED_COLUMNS) - names)
    if missing:
        raise ValueError(f"missing columns {missing}")
    known = set(REQUIRED_COLUMNS) | set(OPTIONAL_COLUMNS)
    absent = [c for c in OPTIONAL_COLUMNS if c not in names]
    for name in sorted(names - known):
        close = difflib.get_close_matches(name, absent, 1, MISSPELLING_CUTOFF)
        if close:
            raise ValueError(f"unknown column '{name}', did you mean '{close[0]}'?")
    return names & known


def _classified_sql(files: list[str], columns: set[str]) -> str:
    files_sql = _files_sql(files)
    missing_sql = ", ".join(f"'{v}'" for v in MISSING_VALUES)
    no_unit_sql = ", ".join(f"'{v}'" for v in NO_UNIT)

    def c(name: str) -> str:
        return f'"{name}"' if name in columns else "NULL::VARCHAR"

    def size(key: str) -> str:
        return f"nullif(trim(json_extract_string(context, '$.{key}')), '')"

    def size_bin(group: int) -> str:
        bin_ = size("particle_size_bin")
        return f"try_cast(regexp_extract({bin_}, '{SIZE_BIN}', {group}) AS DOUBLE)"

    return f"""
    WITH source AS (
        SELECT
            coalesce(n.name_slug, trim(parameter), '') AS source_slug,
            {c("context_json")} AS context_text,
            coalesce(trim(data_type), '') AS data_type,
            coalesce(trim({c("statistic")}), '') AS statistic,
            nullif(trim(building_id), '') AS building_ident,
            nullif(trim(space_id), '') AS space_ident,
            nullif(trim(instrument_id), '') AS instrument_ident,
            nullif(trim({c("timestamp")}), '') AS timestamp_text,
            nullif(trim({c("start_timestamp")}), '') AS start_text,
            nullif(trim({c("end_timestamp")}), '') AS end_text,
            coalesce(trim(value), '') AS value_text,
            nullif(trim({c("value_qualifier")}), '') AS value_qualifier,
            coalesce(
                nullif(trim(real_unit), ''),
                CASE WHEN lower(coalesce(trim({c("inferred_unit")}), ''))
                          IN ({no_unit_sql})
                     THEN NULL ELSE trim({c("inferred_unit")}) END
            ) AS unit
        FROM read_csv({files_sql}, {CSV_OPTIONS})
        LEFT JOIN parameter_names n ON n.name = lower(trim(parameter))
    ),
    sized AS (
        SELECT *,
            concat_ws(' ', {", ".join(size(key) for key in SIZE_KEYS)}) AS size_text,
            {size("fluorescence_class")} AS fluorescence,
            {size("particle_size_fraction")} AS size_fraction,
            coalesce(
                try_cast({size("particle_size_bin_lower_um")} AS DOUBLE),
                {size_bin(1)}
            ) AS size_lower,
            coalesce(
                try_cast({size("particle_size_threshold_um")} AS DOUBLE),
                try_cast({size("particle_size_bin_upper_um")} AS DOUBLE),
                {size_bin(2)}
            ) AS size_upper
        FROM (
            SELECT *, CASE WHEN source_slug = '{PARTICLE_NUMBER}'
                                AND json_valid(context_text)
                           THEN context_text END AS context
            FROM source
        )
    ),
    raw AS (
        SELECT s.* EXCLUDE (source_slug, context_text, context, size_text,
                            fluorescence, size_fraction, size_lower, size_upper),
            CASE WHEN size_text = '' THEN source_slug
                 WHEN fluorescence IS NULL AND z.slug IS NOT NULL THEN z.slug
                 -- a size key the load cannot read: its text, as written
                 WHEN size_fraction IS NULL AND size_upper IS NULL
                 THEN source_slug || ' [' || size_text || ']'
                 ELSE source_slug || ' [' || concat_ws(' ', fluorescence,
                     size_fraction, coalesce(size_lower || '-', '≤')
                     || size_upper || ' µm') || ']' END AS slug
        FROM sized s
        LEFT JOIN particle_sizes z
            ON z.lower IS NOT DISTINCT FROM s.size_lower
           AND z.upper IS NOT DISTINCT FROM s.size_upper
           AND z.fraction IS NOT DISTINCT FROM s.size_fraction
    ),
    typed AS (
        SELECT r.*, d.factor, d.off, d.unit AS accepted_unit, k.slug AS known_slug,
            b.id AS building_id, s.id AS space_id, i.id AS instrument_id,
            CASE WHEN upper(value_text) IN ({missing_sql}) THEN NULL
                 WHEN regexp_matches(value_text, '{DECIMAL_COMMA}')
                 THEN try_cast(replace(value_text, ',', '.') AS DOUBLE)
                 ELSE try_cast(value_text AS DOUBLE) END AS value,
            try_cast(regexp_replace(
                CASE WHEN data_type IN ('time_integrated', 'statistical')
                     THEN coalesce(start_text, timestamp_text)
                     ELSE coalesce(timestamp_text, start_text) END,
                '{TZ_SUFFIX}', '\\1') AS TIMESTAMP) AS ts,
            try_cast(regexp_replace(start_text, '{TZ_SUFFIX}', '\\1') AS TIMESTAMP)
                AS start_ts,
            try_cast(regexp_replace(end_text, '{TZ_SUFFIX}', '\\1') AS TIMESTAMP)
                AS end_ts
        FROM raw r
        LEFT JOIN (SELECT DISTINCT slug FROM dictionary) k ON k.slug = r.slug
        LEFT JOIN dictionary d ON d.slug = r.slug AND d.unit = r.unit
        LEFT JOIN buildings b ON b.identifier = r.building_ident
        LEFT JOIN spaces s ON s.building = r.building_ident
                          AND s.identifier = r.space_ident
        LEFT JOIN instruments i ON i.identifier = r.instrument_ident
    ),
    classified AS (
        SELECT *,
            CASE WHEN data_type = 'statistical'
                      AND NOT regexp_full_match(statistic, '{STATISTIC}')
                 THEN 'unknown_statistic'
                 WHEN known_slug IS NULL THEN 'unknown_parameter'
                 WHEN accepted_unit IS NULL THEN 'unknown_unit'
                 WHEN upper(value_text) IN ({missing_sql}) THEN 'missing'
                 WHEN value IS NULL OR isnan(value) OR isinf(value)
                 THEN 'unparseable_value'
                 WHEN ts IS NULL THEN 'unparseable_timestamp'
                 WHEN data_type = 'statistical' THEN 'statistical'
                 ELSE 'loaded' END AS bin
        FROM typed
    )
    """


class MeasurementReader:
    """DuckDB view of a dataset's files, classified against the dictionary
    and the study's catalog. `paths` are CSVs or zips of CSVs.
    Blocking: call it from a thread."""

    def __init__(
        self, paths: list[Path], parameters: list[Parameter], maps: CatalogMaps
    ):
        self._tmp = tempfile.TemporaryDirectory()
        self.con = duckdb.connect()
        try:
            self.files = _extract_csvs(paths, Path(self._tmp.name))
            self._check_columns()
            self._register(parameters, maps)
        except Exception:
            self.close()
            raise

    def _check_columns(self) -> None:
        files_sql = _files_sql(self.files)
        rows = self.con.execute(
            f"DESCRIBE SELECT * FROM read_csv({files_sql}, {CSV_OPTIONS})"
        ).fetchall()
        try:
            self.columns = _check_header([r[0] for r in rows])
        except ValueError as error:
            raise ValueError(f"{error} in {self.files}") from None

    def _register(self, parameters: list[Parameter], maps: CatalogMaps) -> None:
        con = self.con
        con.execute(
            "CREATE TABLE dictionary"
            " (slug VARCHAR, unit VARCHAR, factor DOUBLE, off DOUBLE)"
        )
        con.executemany(
            "INSERT INTO dictionary VALUES (?, ?, ?, ?)",
            [
                (p.slug, unit, conv["factor"], conv.get("offset", 0.0))
                for p in parameters
                for unit, conv in p.conversions.items()
            ],
        )
        con.execute(
            "CREATE TABLE particle_sizes"
            " (lower DOUBLE, upper DOUBLE, fraction VARCHAR, slug VARCHAR)"
        )
        con.executemany(
            "INSERT INTO particle_sizes VALUES (?, ?, ?, ?)", PARTICLE_SIZES
        )
        # named apart from any CSV column: the join leaves the columns unqualified
        con.execute("CREATE TABLE parameter_names (name VARCHAR, name_slug VARCHAR)")
        con.executemany(
            "INSERT INTO parameter_names VALUES (?, ?)",
            list(parameter_names(parameters).items()),
        )
        con.execute("CREATE TABLE buildings (identifier VARCHAR, id INTEGER)")
        con.executemany(
            "INSERT INTO buildings VALUES (?, ?)", list(maps.buildings.items())
        )
        con.execute(
            "CREATE TABLE spaces (building VARCHAR, identifier VARCHAR, id INTEGER)"
        )
        con.executemany(
            "INSERT INTO spaces VALUES (?, ?, ?)",
            [(b, s, i) for (b, s), i in maps.spaces.items()],
        )
        con.execute("CREATE TABLE instruments (identifier VARCHAR, id INTEGER)")
        con.executemany(
            "INSERT INTO instruments VALUES (?, ?)", list(maps.instruments.items())
        )

    def classify(self) -> Classification:
        rows = self.con.execute(
            _classified_sql(self.files, self.columns)
            + """
            SELECT bin, slug, unit, statistic, data_type = 'statistical', count(*),
                   count(*) FILTER (WHERE building_id IS NULL),
                   count(*) FILTER (WHERE space_id IS NULL),
                   count(*) FILTER (WHERE instrument_id IS NULL),
                   min(ts), max(ts)
            FROM classified GROUP BY 1, 2, 3, 4, 5
            """
        ).fetchall()
        return _summarize(rows)

    def loaded(self, dataset_id: int, study_id: int) -> Iterator[list[tuple]]:
        """Batches of `measurement` rows (MEASUREMENT_COLUMNS order),
        values converted to the canonical unit."""
        cursor = self.con.execute(
            _classified_sql(self.files, self.columns)
            + f"""
            SELECT {dataset_id}, {study_id}, building_id, space_id, instrument_id,
                   slug, data_type, ts, start_ts, end_ts,
                   value * factor + off, value_qualifier
            FROM classified WHERE bin = 'loaded'
            """
        )
        yield from _batches(cursor)

    def statistics(self, dataset_id: int, study_id: int) -> Iterator[list[tuple]]:
        """Batches of `measurement_statistic` rows (STATISTIC_COLUMNS order),
        values converted to the canonical unit."""
        spreads_sql = ", ".join(f"'{s}'" for s in SPREADS)
        cursor = self.con.execute(
            _classified_sql(self.files, self.columns)
            + f"""
            SELECT {dataset_id}, {study_id}, building_id, space_id, instrument_id,
                   slug, statistic, ts, end_ts,
                   CASE WHEN statistic IN ({spreads_sql}) THEN value * factor
                        ELSE value * factor + off END,
                   value_qualifier
            FROM classified WHERE bin = 'statistical'
            """
        )
        yield from _batches(cursor)

    def close(self) -> None:
        self.con.close()
        self._tmp.cleanup()


def _batches(cursor) -> Iterator[list[tuple]]:
    while True:
        batch = cursor.fetchmany(BATCH_SIZE)
        if not batch:
            return
        yield batch


def _summarize(rows: list[tuple]) -> Classification:
    report = LoadReport()
    missing: dict[str, int] = {}
    first_at = last_at = None
    for row in rows:
        bin_, slug, unit, statistic, is_statistic, n = row[:6]
        no_building, no_space, no_instrument, lo, hi = row[6:]
        if bin_ in ("loaded", "statistical"):
            report.unlinked_building += no_building
            report.unlinked_space += no_space
            report.unlinked_instrument += no_instrument
        if bin_ == "loaded":
            report.loaded += n
            first_at = lo if first_at is None else min(first_at, lo)
            last_at = hi if last_at is None else max(last_at, hi)
        elif bin_ == "statistical":
            report.statistical += n
        elif bin_ == "missing":
            report.missing += n
            # n_missing of `dataset_parameter`, which only covers `measurement`
            if not is_statistic:
                missing[slug] = missing.get(slug, 0) + n
        elif bin_ == "unknown_statistic":
            report.unknown_statistic[statistic] = (
                report.unknown_statistic.get(statistic, 0) + n
            )
        elif bin_ == "unparseable_timestamp":
            report.unparseable_timestamp += n
        elif bin_ == "unknown_unit":
            key = f"{slug}|{unit or ''}"
            report.unknown_unit[key] = report.unknown_unit.get(key, 0) + n
        else:
            counter = getattr(report, bin_)
            counter[slug] = counter.get(slug, 0) + n
    return Classification(report, missing, first_at, last_at)


@asynccontextmanager
async def measurement_write_lock(engine: AsyncEngine):
    """One measurement writer at a time, cluster-wide (pods, data upload): TimescaleDB
    rejects a concurrent aggregate refresh, and concurrent DELETE/COPY/compress
    on shared chunks deadlock. The local lock keeps queued writers from each
    holding a pool connection while they wait.
    ponytail: one global writer, per-chunk locking if publish throughput matters"""
    async with _local_write_lock, engine.connect() as conn:
        pg = (await conn.get_raw_connection()).driver_connection
        await pg.execute(f"SELECT pg_advisory_lock({WRITE_LOCK})")
        try:
            yield
        finally:
            await pg.execute(f"SELECT pg_advisory_unlock({WRITE_LOCK})")


class MeasurementService:
    """Owns the measurement side of a dataset: load, refresh, compress."""

    def __init__(self, engine: AsyncEngine):
        self.engine = engine

    async def load(
        self, dataset_id: int, paths: list[Path], bulk: bool = False
    ) -> LoadReport:
        """Replace the dataset's measurements with the content of `paths`.
        Idempotent. Marks the dataset ready or failed; a failure is raised.
        `bulk` (data upload) skips compression and the aggregate refresh and turns
        synchronous commits off: the data upload does them once at the end."""
        async with AsyncSession(self.engine, expire_on_commit=False) as session:
            dataset = await session.get(Dataset, dataset_id)
            if dataset is None:
                raise ValueError(f"dataset {dataset_id} not found")
            parameters = list((await session.exec(select(Parameter))).all())
            maps = await self._catalog_maps(session, dataset.study_id)
            await self._begin(session, dataset)
        try:
            classification = await self._copy(dataset, paths, parameters, maps, bulk)
        except Exception as e:
            await self._finish(dataset_id, None, "failed", f"{type(e).__name__}: {e}")
            raise
        report = classification.report
        if report.loaded == 0 and report.statistical == 0:
            await self._finish(dataset_id, report, "failed", "no row loaded")
            raise ValueError(f"no row loaded: {report.summary()}")
        await self._finish(dataset_id, report, "ready", None)
        return report

    async def fail(self, dataset_id: int, error: str) -> None:
        """Record a failure that happened before or outside `load`: the
        attempt starts and finishes now."""
        await self._finish(dataset_id, None, "failed", error, started=True)

    async def _catalog_maps(self, session: AsyncSession, study_id: int) -> CatalogMaps:
        maps = CatalogMaps()
        buildings = (
            await session.exec(select(Building).where(Building.study_id == study_id))
        ).all()
        by_id = {b.id: b.identifier for b in buildings}
        maps.buildings = {b.identifier: b.id for b in buildings}
        spaces = (
            await session.exec(select(Space).where(Space.study_id == study_id))
        ).all()
        maps.spaces = {
            (by_id[s.building_id], s.identifier): s.id
            for s in spaces
            if s.building_id in by_id
        }
        instruments = (
            await session.exec(
                select(Instrument).where(Instrument.study_id == study_id)
            )
        ).all()
        maps.instruments = {i.identifier: i.id for i in instruments}
        return maps

    async def _begin(self, session: AsyncSession, dataset: Dataset) -> None:
        dataset.summary_status = "pending"
        dataset.summary_error = None
        dataset.load_report = None
        dataset.load_started_at = datetime.now(timezone.utc)
        dataset.load_finished_at = None
        session.add(dataset)
        await session.exec(
            delete(DatasetParameter).where(
                col(DatasetParameter.dataset_id) == dataset.id
            )
        )
        for table in ("measurement", "measurement_statistic"):
            await session.exec(
                text(f"DELETE FROM {table} WHERE dataset_id = :id").bindparams(
                    id=dataset.id
                )
            )
        await session.commit()

    async def _copy(
        self,
        dataset: Dataset,
        paths: list[Path],
        parameters: list[Parameter],
        maps: CatalogMaps,
        bulk: bool,
    ) -> Classification:
        reader = await asyncio.to_thread(MeasurementReader, paths, parameters, maps)
        try:
            classification = await asyncio.to_thread(reader.classify)
            report = classification.report
            if report.loaded:
                batches = reader.loaded(dataset.id, dataset.study_id)
                await self._copy_batches(
                    "measurement", MEASUREMENT_COLUMNS, batches, bulk
                )
            if report.statistical:
                batches = reader.statistics(dataset.id, dataset.study_id)
                await self._copy_batches(
                    "measurement_statistic", STATISTIC_COLUMNS, batches, bulk
                )
        finally:
            reader.close()
        if not classification.report.loaded:
            return classification
        if not bulk:
            await self.refresh_all()
            await self.compress(classification.first_at, classification.last_at)
        await self._summarize(dataset.id, classification.missing)
        return classification

    async def _copy_batches(
        self, table: str, columns: list[str], batches: Iterator, bulk: bool
    ) -> None:
        async with self.engine.connect() as conn:
            raw = await conn.get_raw_connection()
            pg = raw.driver_connection
            if bulk:
                await pg.execute("SET synchronous_commit = off")
            while True:
                batch = await asyncio.to_thread(next, batches, None)
                if batch is None:
                    break
                await pg.copy_records_to_table(table, records=batch, columns=columns)

    async def _summarize(self, dataset_id: int, missing: dict[str, int]) -> None:
        """Derive `dataset_parameter` from the loaded rows, in one statement,
        with the time step of SPAN_SQL and TIME_STEP_SQL."""
        async with AsyncSession(self.engine) as session:
            await session.exec(
                text(
                    f"""
                    INSERT INTO dataset_parameter
                        (dataset_id, parameter, unit, n_records, n_missing,
                         first_at, last_at, n_buildings, n_spaces, time_step)
                    SELECT m.dataset_id, m.parameter, p.unit, count(*), 0,
                           min(m.ts), max(m.ts),
                           count(DISTINCT m.building_id), count(DISTINCT m.space_id),
                           {TIME_STEP_SQL}
                    FROM (
                        SELECT dataset_id, parameter, ts, building_id, space_id,
                               {SPAN_SQL} AS span
                        FROM measurement
                        WHERE dataset_id = :id
                    ) m JOIN parameter p ON p.slug = m.parameter
                    GROUP BY m.dataset_id, m.parameter, p.unit
                    """
                ).bindparams(id=dataset_id)
            )
            for slug, n in missing.items():
                await session.exec(
                    text(
                        "UPDATE dataset_parameter SET n_missing = :n"
                        " WHERE dataset_id = :id AND parameter = :slug"
                    ).bindparams(n=n, id=dataset_id, slug=slug)
                )
            await session.commit()

    async def datasets_without_time_step(self) -> list[int]:
        """The datasets with a `dataset_parameter` row and no time step: those
        loaded before the column existed, and those without the readings to
        compute one (a single reading, or none in `measurement`)."""
        async with AsyncSession(self.engine) as session:
            rows = await session.exec(
                text(
                    "SELECT DISTINCT dataset_id FROM dataset_parameter"
                    " WHERE time_step IS NULL ORDER BY 1"
                )
            )
            return list(rows.scalars())

    async def fill_time_steps(self, dataset_id: int) -> None:
        """Set the time steps of a dataset from its readings, as `_summarize`
        does at data upload, in one transaction (scripts/fill_time_steps.py)."""
        async with AsyncSession(self.engine) as session:
            await session.exec(
                text(
                    f"""
                    UPDATE dataset_parameter dp SET time_step = s.time_step
                    FROM (
                        SELECT m.parameter, {TIME_STEP_SQL} AS time_step
                        FROM (
                            SELECT parameter, {SPAN_SQL} AS span
                            FROM measurement
                            WHERE dataset_id = :id
                        ) m
                        GROUP BY m.parameter
                    ) s
                    WHERE dp.dataset_id = :id AND dp.parameter = s.parameter
                    """
                ).bindparams(id=dataset_id)
            )
            await session.commit()

    async def _finish(
        self,
        dataset_id: int,
        report: LoadReport | None,
        status: str,
        error: str | None,
        started: bool = False,
    ) -> None:
        async with AsyncSession(self.engine) as session:
            dataset = await session.get(Dataset, dataset_id)
            dataset.load_finished_at = datetime.now(timezone.utc)
            if started:
                dataset.load_started_at = dataset.load_finished_at
            dataset.summary_status = status
            dataset.summary_error = error
            dataset.load_report = report.model_dump() if report else None
            session.add(dataset)
            await session.commit()

    async def refresh_all(self) -> None:
        """Bring the continuous aggregates up to date with `measurement`.
        Only invalidated buckets are recomputed. Runs outside a transaction,
        as TimescaleDB requires. Then build the matrix sums of the datasets
        loaded since (pair_moments.py)."""
        async with self.engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            for view in CONTINUOUS_AGGREGATES:
                await conn.execute(
                    text(f"CALL refresh_continuous_aggregate('{view}', NULL, NULL)")
                )
        # the matrix sums read `measurement_hour`: after its refresh
        await PairMomentService(self.engine).sync()

    async def compress(self, first_at, last_at) -> int:
        """Compress (or recompress) every chunk overlapping [first_at, last_at].
        Returns the number of chunks."""
        async with self.engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            result = await conn.execute(
                text(
                    """
                    SELECT count(compress_chunk(c, if_not_compressed => true))
                    FROM show_chunks('measurement',
                        older_than => CAST(:last AS TIMESTAMP) + INTERVAL '2 month',
                        newer_than => CAST(:first AS TIMESTAMP) - INTERVAL '2 month') c
                    """
                ).bindparams(first=first_at, last=last_at)
            )
            return result.scalar_one()

    async def compress_all(self) -> int:
        async with self.engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            result = await conn.execute(
                text(
                    "SELECT count(compress_chunk(c, if_not_compressed => true))"
                    " FROM show_chunks('measurement') c"
                )
            )
            return result.scalar_one()

    async def drop_bulk_indexes(self) -> None:
        """Data upload only: the bulk COPY is faster without the query index. The
        FK-leading indexes are kept (see MEASUREMENT_BULK_INDEXES)."""
        async with self.engine.begin() as conn:
            for name in MEASUREMENT_BULK_INDEXES:
                await conn.execute(text(f"DROP INDEX IF EXISTS {name}"))

    async def create_bulk_indexes(self) -> None:
        """Recreate every secondary index of the model, not only the ones this
        version drops: a run aborted under an older data upload may have left more
        of them missing."""
        async with self.engine.begin() as conn:
            for table in (measurement, measurement_statistic):
                for index in table.indexes:
                    columns = ", ".join(c.name for c in index.columns)
                    await conn.execute(
                        text(
                            f"CREATE INDEX IF NOT EXISTS {index.name}"
                            f" ON {table.name} ({columns})"
                        )
                    )
