"""Measurements and their dictionary.

`measurement` is a TimescaleDB hypertable (no primary key: the time column
partitions it), so it is declared as a Core table on the shared metadata
rather than a mapped model. `measurement_hour` and `measurement_day` are
continuous aggregates created by the migration; the query side declares them
in `api/services/explore/tables.py`.

`measurement_statistic` holds the `statistical` rows: summary statistics
(mean, percentiles…) over a period, not readings. They are kept apart so that
no aggregate or Explore query over `measurement` can mix them with readings.
"""

from datetime import datetime
from typing import Dict, Optional

from pydantic import BaseModel
from sqlalchemy import (
    TIMESTAMP,
    BigInteger,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Table,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


class Parameter(SQLModel, table=True):
    """Dictionary of measured parameters, seeded from api/data/parameters.csv."""

    slug: str = Field(primary_key=True)
    label: str
    # ref in the taxonomy of variables (Variable.reference)
    reference: str
    # canonical unit, the one `measurement.value` is stored in
    unit: str
    # accepted source unit -> {"factor": f, "offset": o}: canonical = v*f + o
    conversions: Dict = Field(sa_column=Column(JSONB, nullable=False))


class Benchmark(SQLModel, table=True):
    """A reference value (guideline, legal limit, design criterion) in the
    parameter's canonical unit. api/scripts/import_benchmarks.py fills the
    table from a benchmarks CSV; the backend only reads it."""

    # <sheet>-<row> in the workbook (co2-8, pm-2), or who-* for rows kept by hand
    id: str = Field(primary_key=True)
    parameter: str = Field(foreign_key="parameter.slug", ondelete="CASCADE")
    # the one reference Explore shows until the user picks another
    is_default: bool
    source: str  # the document, e.g. "EN 16798-1:2019 – Category II"
    institution: str
    year: Optional[int] = Field(default=None)
    region: str  # a country, a region or "Worldwide"
    limit_type: str  # guideline, legal limit, design criterion...
    legal_status: Optional[str] = Field(default=None)
    setting: Optional[str] = Field(default=None)  # building type or air environment
    averaging: str  # hour | day | long_term
    period: str  # the averaging period in the source's words
    value: float
    unit: str
    qualifier: Optional[str] = Field(default=None)  # maximum, target, action level...
    url: Optional[str] = Field(default=None)
    note: Optional[str] = Field(default=None)  # conversions and assumptions


class DatasetParameter(SQLModel, table=True):
    """Per dataset and parameter summary, derived from `measurement` at load."""

    __tablename__ = "dataset_parameter"

    dataset_id: int = Field(
        primary_key=True, foreign_key="dataset.id", ondelete="CASCADE"
    )
    parameter: str = Field(
        primary_key=True, foreign_key="parameter.slug", ondelete="CASCADE"
    )
    unit: str
    n_records: int = Field(sa_column=Column(BigInteger, nullable=False))
    n_missing: int = Field(sa_column=Column(BigInteger, nullable=False))
    first_at: datetime = Field(sa_column=Column(TIMESTAMP, nullable=False))
    last_at: datetime = Field(sa_column=Column(TIMESTAMP, nullable=False))
    n_buildings: int
    n_spaces: int
    # median seconds one reading covers: the period of a sample with an end
    # time, else the time to the next reading of the same space, instrument
    # and parameter; null when no reading has either (MeasurementService._summarize)
    time_step: Optional[int] = Field(default=None)


class CatalogVersion(SQLModel, table=True):
    """Single row bumped by publish, delete and data upload; keys every cache entry."""

    __tablename__ = "catalog_version"

    id: int = Field(primary_key=True)
    version: int


class ExploreCacheEntry(SQLModel, table=True):
    """One response of the Explore API, kept across restarts and pods
    (docs/199-explore-load-performance.md). The row of a route and its
    parameters stays when the data or the code changes: the versions tell
    that it is stale, the hits tell the warm-up job what to compute first."""

    __tablename__ = "explore_cache"

    # sha1 of the route and its canonical parameters
    key: str = Field(primary_key=True)
    route: str
    params: Dict = Field(sa_column=Column(JSONB, nullable=False))
    catalog_version: int
    code_version: str
    # the JSON body, gzip-compressed: served as is
    body: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    compute_ms: float
    hits: int = 0
    read_at: datetime = Field(
        sa_column=Column(TIMESTAMP(timezone=True), nullable=False)
    )
    updated_at: datetime = Field(
        sa_column=Column(TIMESTAMP(timezone=True), nullable=False)
    )


class ExploreMatrixCell(SQLModel, table=True):
    """One cell of the correlation matrix: the pair (a, b), a < b, by one
    method over one scope, the canonical filter and period of the request
    (docs/266-correlation-matrix-pair-cells.md). A matrix reads the cells it
    has and computes only the others, so a new pollutant costs its own
    pairs. The versions tell a stale cell, as in `explore_cache`."""

    __tablename__ = "explore_matrix_cell"

    # sha1 of the scope (matrix_cells.scope_of)
    scope: str = Field(primary_key=True)
    method: str = Field(primary_key=True)
    a: str = Field(primary_key=True)
    b: str = Field(primary_key=True)
    params: Dict = Field(sa_column=Column(JSONB, nullable=False))
    catalog_version: int
    code_version: str
    # co-timed hours, and the spaces behind them
    n: int = Field(sa_column=Column(BigInteger, nullable=False))
    n_spaces: int
    # stored below the minimum sample size too: `enough` is decided on read
    r: Optional[float] = Field(default=None, sa_column=Column(Float))
    # [study_id, n, n_spaces, r] of each study with co-timed hours
    studies: list = Field(sa_column=Column(JSONB, nullable=False))
    computed_at: datetime = Field(
        sa_column=Column(TIMESTAMP(timezone=True), nullable=False)
    )


measurement = Table(
    "measurement",
    SQLModel.metadata,
    Column(
        "dataset_id",
        Integer,
        ForeignKey("dataset.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "study_id", Integer, ForeignKey("study.id", ondelete="CASCADE"), nullable=False
    ),
    Column("building_id", Integer, ForeignKey("building.id", ondelete="CASCADE")),
    Column("space_id", Integer, ForeignKey("space.id", ondelete="CASCADE")),
    Column("instrument_id", Integer, ForeignKey("instrument.id", ondelete="CASCADE")),
    Column(
        "parameter",
        String,
        ForeignKey("parameter.slug", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("data_type", String, nullable=False),
    # local wall-clock time, as the CSV contains it
    Column("ts", TIMESTAMP, nullable=False),
    Column("start_ts", TIMESTAMP),
    Column("end_ts", TIMESTAMP),
    Column("value", Float, nullable=False),
    Column("value_qualifier", String),
    Index("ix_measurement_parameter_ts", "parameter", "ts"),
    Index("ix_measurement_dataset_parameter_ts", "dataset_id", "parameter", "ts"),
    Index("ix_measurement_space_ts", "space_id", "ts"),
    # every cascading FK needs an index on its column: deleting a catalog row
    # runs `DELETE FROM measurement WHERE <fk> = $1`, and without one that is
    # a scan of the whole hypertable per deleted building, space, instrument
    Index("ix_measurement_building_id", "building_id"),
    Index("ix_measurement_instrument_id", "instrument_id"),
    Index("ix_measurement_study_id", "study_id"),
)

# Columns copied in, in this order (see MeasurementService.load)
MEASUREMENT_COLUMNS = [
    "dataset_id",
    "study_id",
    "building_id",
    "space_id",
    "instrument_id",
    "parameter",
    "data_type",
    "ts",
    "start_ts",
    "end_ts",
    "value",
    "value_qualifier",
]

# A plain table: 26 M rows in UPLOAD_DATA, small next to `measurement`.
# ponytail: hypertable + compression if it grows past a few hundred million rows
measurement_statistic = Table(
    "measurement_statistic",
    SQLModel.metadata,
    Column(
        "dataset_id",
        Integer,
        ForeignKey("dataset.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "study_id", Integer, ForeignKey("study.id", ondelete="CASCADE"), nullable=False
    ),
    Column("building_id", Integer, ForeignKey("building.id", ondelete="CASCADE")),
    Column("space_id", Integer, ForeignKey("space.id", ondelete="CASCADE")),
    Column("instrument_id", Integer, ForeignKey("instrument.id", ondelete="CASCADE")),
    Column(
        "parameter",
        String,
        ForeignKey("parameter.slug", ondelete="CASCADE"),
        nullable=False,
    ),
    # as the CSV names it (`mean`, `95th_percentile`, `p02_5`…)
    Column("statistic", String, nullable=False),
    # the period the statistic covers, local wall-clock time
    Column("start_ts", TIMESTAMP, nullable=False),
    Column("end_ts", TIMESTAMP),
    Column("value", Float, nullable=False),
    Column("value_qualifier", String),
    Index("ix_measurement_statistic_parameter_start", "parameter", "start_ts"),
    # every cascading FK has an index on its column, as on `measurement`
    Index("ix_measurement_statistic_dataset_id", "dataset_id"),
    Index("ix_measurement_statistic_study_id", "study_id"),
    Index("ix_measurement_statistic_building_id", "building_id"),
    Index("ix_measurement_statistic_space_id", "space_id"),
    Index("ix_measurement_statistic_instrument_id", "instrument_id"),
)

# Columns copied in, in this order (see MeasurementService.load)
STATISTIC_COLUMNS = [
    "dataset_id",
    "study_id",
    "building_id",
    "space_id",
    "instrument_id",
    "parameter",
    "statistic",
    "start_ts",
    "end_ts",
    "value",
    "value_qualifier",
]

# Indexes dropped for the bulk data upload and rebuilt after it: only the query
# indexes whose leading column is not a foreign key. The FK-leading indexes stay
# so that recreating a study (the data upload deletes and re-inserts its catalog
# rows) keeps every cascade an index lookup instead of a table scan.
MEASUREMENT_BULK_INDEXES = {
    "ix_measurement_parameter_ts": "parameter, ts",
    "ix_measurement_statistic_parameter_start": "parameter, start_ts",
}


# The sums of each pair of parameters measured together, by dataset, space
# and month: the Pearson r of a matrix cell for any filter of these keys and
# any period of whole months, without a scan of the hourly means
# (docs/266-correlation-matrix-pair-cells.md). One row holds the co-timed
# hours of the pair: per (dataset, building, space, hour) the highest hourly
# mean over the instruments, as the matrix pivots them. Exact sums (NUMERIC):
# a constant variable gives no r, as corr() does.
explore_pair_month = Table(
    "explore_pair_month",
    SQLModel.metadata,
    Column(
        "dataset_id",
        Integer,
        ForeignKey("dataset.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "study_id", Integer, ForeignKey("study.id", ondelete="CASCADE"), nullable=False
    ),
    Column("building_id", Integer, ForeignKey("building.id", ondelete="CASCADE")),
    Column("space_id", Integer, ForeignKey("space.id", ondelete="CASCADE")),
    # the pair, a < b
    Column("a", String, nullable=False),
    Column("b", String, nullable=False),
    Column("month", TIMESTAMP, nullable=False),
    Column("n", BigInteger, nullable=False),
    Column("sx", Numeric, nullable=False),
    Column("sy", Numeric, nullable=False),
    Column("sxx", Numeric, nullable=False),
    Column("syy", Numeric, nullable=False),
    Column("sxy", Numeric, nullable=False),
    Index("ix_explore_pair_month_a_b", "a", "b"),
    # every cascading FK has an index on its column, as on `measurement`
    Index("ix_explore_pair_month_dataset_id", "dataset_id"),
    Index("ix_explore_pair_month_study_id", "study_id"),
    Index("ix_explore_pair_month_building_id", "building_id"),
    Index("ix_explore_pair_month_space_id", "space_id"),
)

# The datasets `explore_pair_month` holds, at the load they were built from:
# a dataset is built again when its `load_finished_at` differs.
explore_pair_build = Table(
    "explore_pair_build",
    SQLModel.metadata,
    Column(
        "dataset_id",
        Integer,
        ForeignKey("dataset.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("loaded_at", TIMESTAMP(timezone=True)),
)

# The dots of the Custom Pair chart (docs/266-correlation-matrix-pair
# -cells.md): per pair a < b, a sample of its hourly rows under the matrix
# rule, about POOL rows, x the value of a and y the value of b. A pairs chart
# picks its dots from them, whatever its filter or split. Built the first
# time a chart shows the pair, and again at a new catalog or code version.
explore_pair_pool = Table(
    "explore_pair_pool",
    SQLModel.metadata,
    Column("a", String, primary_key=True),
    Column("b", String, primary_key=True),
    Column("catalog_version", Integer, nullable=False),
    Column("code_version", String, nullable=False),
    # the pool keeps one row in `step`: 1 when it holds every row
    Column("step", BigInteger, nullable=False),
    Column("built_at", TIMESTAMP(timezone=True), nullable=False),
)

explore_pair_point = Table(
    "explore_pair_point",
    SQLModel.metadata,
    Column(
        "dataset_id",
        Integer,
        ForeignKey("dataset.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "study_id", Integer, ForeignKey("study.id", ondelete="CASCADE"), nullable=False
    ),
    Column("building_id", Integer, ForeignKey("building.id", ondelete="CASCADE")),
    Column("space_id", Integer, ForeignKey("space.id", ondelete="CASCADE")),
    Column("a", String, nullable=False),
    Column("b", String, nullable=False),
    Column("hour", TIMESTAMP, nullable=False),
    Column("x", Float, nullable=False),
    Column("y", Float, nullable=False),
    Index("ix_explore_pair_point_a_b", "a", "b"),
    Index("ix_explore_pair_point_dataset_id", "dataset_id"),
    Index("ix_explore_pair_point_study_id", "study_id"),
    Index("ix_explore_pair_point_building_id", "building_id"),
    Index("ix_explore_pair_point_space_id", "space_id"),
)


class LoadReport(BaseModel):
    """Where every row of a dataset's files went. Stored on the dataset and
    printed by the data upload, so a rejected row is never silent. `loaded` rows
    went to `measurement`, `statistical` rows to `measurement_statistic`."""

    loaded: int = 0
    missing: int = 0
    statistical: int = 0
    unknown_parameter: Dict[str, int] = {}
    unknown_statistic: Dict[str, int] = {}
    unknown_unit: Dict[str, int] = {}
    unparseable_value: Dict[str, int] = {}
    unparseable_timestamp: int = 0
    unlinked_building: int = 0
    unlinked_space: int = 0
    unlinked_instrument: int = 0

    @property
    def rejected(self) -> int:
        return (
            sum(self.unknown_parameter.values())
            + sum(self.unknown_statistic.values())
            + sum(self.unknown_unit.values())
            + sum(self.unparseable_value.values())
            + self.unparseable_timestamp
        )

    def summary(self) -> str:
        parts = [f"loaded {self.loaded}"]
        if self.missing:
            parts.append(f"missing {self.missing}")
        if self.statistical:
            parts.append(f"statistical {self.statistical}")
        if self.unknown_parameter:
            parts.append(
                f"unknown parameter {sum(self.unknown_parameter.values())} "
                f"({len(self.unknown_parameter)} slugs)"
            )
        if self.unknown_statistic:
            parts.append(
                f"unknown statistic {sum(self.unknown_statistic.values())} "
                f"({', '.join(sorted(self.unknown_statistic))})"
            )
        if self.unknown_unit:
            parts.append(
                f"unknown unit {sum(self.unknown_unit.values())} "
                f"({', '.join(sorted(self.unknown_unit))})"
            )
        if self.unparseable_value:
            parts.append(f"unparseable value {sum(self.unparseable_value.values())}")
        if self.unparseable_timestamp:
            parts.append(f"unparseable timestamp {self.unparseable_timestamp}")
        unlinked = [
            f"{name} {n}"
            for name, n in (
                ("building", self.unlinked_building),
                ("space", self.unlinked_space),
                ("instrument", self.unlinked_instrument),
            )
            if n
        ]
        if unlinked:
            parts.append("unlinked " + ", ".join(unlinked))
        return ", ".join(parts)
