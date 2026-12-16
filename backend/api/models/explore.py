"""Contract of the explore routes (`/stats/*`), see docs/129-explore-charts-api.md."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Entity = Literal["studies", "buildings", "spaces", "datasets", "instruments"]
# space: one long-term mean per (dataset, space) over the query period
Grain = Literal["day", "hour", "raw", "space"]
Source = Literal["metadata", "measurements", "relationships"]
MetadataAgg = Literal["count", "availability"]
MeasurementAgg = Literal["coverage", "count", "stats", "exceedance", "sample"]
RelationshipAgg = Literal["pairs", "matrix", "partners", "partnered"]
Method = Literal["pearson", "spearman"]
Agg = MetadataAgg | MeasurementAgg | RelationshipAgg

MAX_PARAMETERS = 10
MAX_DIMENSIONS = 2


def _split(value: str | list[str]) -> list[str]:
    """FastAPI hands a list with one entry per repeated query parameter;
    each entry may itself be comma-separated."""
    items = [value] if isinstance(value, str) else list(value)
    return [v.strip() for item in items for v in item.split(",") if v.strip()]


# ---- /stats/schema -------------------------------------------------------


class Dimension(BaseModel):
    key: str
    label: str
    entity: Literal[
        "study", "building", "space", "dataset", "instrument", "parameter", "time"
    ]
    filter_path: str | None
    drill_to: str | None
    kind: Literal["category", "time"]


class Benchmark(BaseModel):
    """A reference value, see api.models.measurement.Benchmark. `grain` is the
    query grain whose values compare with it."""

    id: str
    parameter: str
    is_default: bool
    source: str
    institution: str
    year: int | None = None
    region: str
    limit_type: str
    legal_status: str | None = None
    setting: str | None = None
    averaging: Literal["hour", "day", "long_term"]
    grain: Literal["hour", "day", "space"]
    period: str
    value: float
    unit: str
    qualifier: str | None = None
    url: str | None = None
    note: str | None = None


class Conversion(BaseModel):
    """A unit to the canonical unit: value * factor + offset."""

    factor: float
    offset: float = 0.0


class Parameter(BaseModel):
    slug: str
    label: str
    reference: str
    unit: str
    # unit -> conversion, for a reader's own file in the browser (#234)
    conversions: dict[str, Conversion]
    benchmarks: list[Benchmark] = Field(default_factory=list)


class ExploreSchema(BaseModel):
    dimensions: list[Dimension]
    parameters: list[Parameter]
    metrics: list[str]
    version: int


# ---- query ---------------------------------------------------------------


class ExploreQuery(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    filter: str | None = None
    from_: date | None = Field(default=None, alias="from")
    to: date | None = None
    parameters: list[str] = Field(default_factory=list, max_length=MAX_PARAMETERS)
    by: list[str] = Field(default_factory=list, max_length=MAX_DIMENSIONS)
    grain: Grain | None = Field(
        default=None,
        description=(
            "The time step of the values, `day` by default. A sample with an end"
            " time (a passive sampler, a 24-hour filter) is in a grain by its"
            " length (docs/236-non-continuous-samples.md). At `hour`, a sample"
            " longer than one hour is left out. At `day`, `count` counts every"
            " sample on the day it starts, and `stats` and `exceedance` read the"
            " samples of up to 25 hours. So the record counts of one filter can"
            " differ between `hour` and `day`."
        ),
    )
    qualifier: list[str] = Field(default_factory=list)
    threshold: float | None = None
    entity: Entity | None = None
    fields: list[str] = Field(default_factory=list)
    x: str | None = None
    y: str | None = None
    method: Method = "pearson"
    agg: str | None = None

    @field_validator("parameters", "fields", "qualifier", mode="before")
    @classmethod
    def split_sorted(cls, value: str | list[str]) -> list[str]:
        return sorted(set(_split(value)))

    @field_validator("by", mode="before")
    @classmethod
    def split_ordered(cls, value: str | list[str]) -> list[str]:
        # order matters: it is the order of entries in bucket.key
        return list(dict.fromkeys(_split(value)))


# ---- envelope ------------------------------------------------------------


class Stats(BaseModel):
    mean: float
    sd: float | None
    min: float
    p05: float
    p25: float
    p50: float
    p75: float
    p95: float
    max: float


class Exceedance(BaseModel):
    threshold: float
    n_above: int
    share: float


class Coverage(BaseModel):
    n_datasets: int
    n_missing: int
    first_at: datetime | None
    last_at: datetime | None


class Availability(BaseModel):
    present: int
    total: int


class Fit(BaseModel):
    slope: float | None
    intercept: float | None
    r2: float | None
    r: float | None


class StudyFit(BaseModel):
    """One study behind a relationship bucket (#229), its pairs alone."""

    # the identifier, as the `study` dimension keys a study
    study: str
    n: int
    n_spaces: int
    # whether the study reaches the minimum sample size by itself
    enough: bool
    # only if enough, and if neither variable is constant in the study
    r: float | None = None


class Within(BaseModel):
    """The studies behind a relationship bucket (#229): the ones with an r
    first, by r ascending, then the others by n descending; and the median
    of their r, with no median without one."""

    median: float | None = None
    studies: list[StudyFit]


class Bucket(BaseModel):
    key: list[str | None]
    n: int
    n_records: int | None = None
    stats: Stats | None = None
    exceedance: Exceedance | None = None
    coverage: Coverage | None = None
    availability: Availability | None = None
    fit: Fit | None = None
    points: list[tuple[float, float]] | None = None
    sampled: bool | None = None
    # stats and exceedance (#232): the datasets and buildings behind n
    n_datasets: int | None = None
    n_buildings: int | None = None
    # relationships: the spaces behind n, and whether n and n_spaces reach the
    # minimum sample size for a correlation; below it there is no r and no fit.
    # stats and exceedance (#232): the spaces behind n, and whether they reach
    # the minimum for a group; below it the bucket keeps its numbers
    n_spaces: int | None = None
    enough: bool | None = None
    # relationships (#229): the studies behind n, and the r within each study,
    # as a pooled r can come from the differences between studies
    n_studies: int | None = None
    within: Within | None = None


class Meta(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    source: Source
    agg: Agg
    grain: Grain | Literal["entity"]
    dimensions: list[str]
    parameters: list[str]
    unit: str | None
    from_: date | None = Field(default=None, alias="from")
    to: date | None
    n: int
    n_records: int | None = None
    version: int
    available_parameters: list[str] | None = None
    # stats and exceedance (#232): the spaces a bucket needs for `enough`
    min_spaces: int | None = None


class ExploreResult(BaseModel):
    meta: Meta
    buckets: list[Bucket]
