"""`GET /stats/measurements`: group-by over `measurement_day` with the
samples of a day, `measurement_hour`, the raw hypertable or the long-term
mean of each space."""

import math

from api.models.catalog import Building, Dataset, Instrument, Space, Study
from api.models.explore import (
    Bucket,
    Coverage,
    Exceedance,
    ExploreQuery,
    ExploreResult,
    Meta,
    Stats,
)
from api.models.measurement import DatasetParameter
from api.services.explore import bins
from api.services.explore.dimensions import DimensionSpec, Frame, resolve
from api.services.explore.envelope import (
    check_parameters,
    common_unit,
    finish,
    key_text,
    number,
)
from api.services.explore.facts import BinFact, Fact, SpaceFact, check_raw_cap
from api.services.explore.filters import (
    apply_joined_filter,
    parse_filter,
    resolve_fact_filter,
)
from api.services.explore.load import heavy
from api.services.explore.tables import SAMPLE_AVERAGINGS, instrument_links
from fastapi import HTTPException
from sqlalchemy import and_, func, literal_column
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

AGGS = ("coverage", "count", "stats", "exceedance", "sample")
SHARES = (0.05, 0.25, 0.5, 0.75, 0.95)
PERCENTILES = literal_column(f"ARRAY{list(SHARES)}")
# below this a group is a room or two (#232): its bucket keeps its numbers
# but gets `enough` false, and the charts hide it
MIN_GROUP_SPACES = 3
# the aggregations whose buckets give the sample behind them (#232). `sample`
# gives it alone, from the rows that `stats` reads: the menus offer a choice
# only when a chart would show a group of it
SAMPLED = ("stats", "exceedance", "sample")
# the sample of a group without rows: no dataset, building or space (`_sample`)
NO_SAMPLE = (0, 0, 0)


def query_samples(agg: str, grain: str) -> tuple[str, ...]:
    """The averaging periods of the samples that a query reads. A sample
    longer than one hour is a daily value up to 25 hours, a long-term one
    above: the daily stats and exceedance read the daily samples. The daily
    counts, the space means, the coverage and the raw readings hold every
    sample, hour and month none (docs/236-non-continuous-samples.md)."""
    if agg == "coverage" or grain in ("space", "raw"):
        return SAMPLE_AVERAGINGS
    if grain != "day":
        return ()
    return SAMPLE_AVERAGINGS if agg == "count" else ("day",)


def day_fact(agg: str, grain: str) -> Fact:
    """The fact of a grain other than space, with the samples of
    `query_samples`."""
    if grain != "day":
        return Fact(grain)
    return Fact("day", samples=query_samples(agg, grain))


def _sample(fact: Fact) -> list:
    """The datasets, buildings and spaces behind a bucket, from its rows. A
    building whose readings in the bucket have no space counts as one space,
    so that a study with building-level monitors is a sample too. A reading
    with neither a building nor a space counts in no space."""
    buildings = func.count(fact.c.building_id.distinct())
    with_spaces = buildings.filter(fact.c.space_id.isnot(None))
    return [
        func.count(fact.c.dataset_id.distinct()),
        buildings,
        func.count(fact.c.space_id.distinct()) + buildings - with_spaces,
    ]


def _with_sample(bucket: Bucket, sample) -> None:
    """Set the counts of `_sample` on a bucket, and whether its spaces reach
    the minimum for a group."""
    n_datasets, n_buildings, n_spaces = sample
    bucket.n_datasets = int(n_datasets)
    bucket.n_buildings = int(n_buildings)
    bucket.n_spaces = int(n_spaces)
    bucket.enough = n_spaces >= MIN_GROUP_SPACES


def _merged(rows: list, groups: int, lows: bool) -> list[tuple]:
    """The rows of several bin facts as one row for each group: the first
    `groups` values give the group, the next ones are sums. With `lows`, the
    last two are the lowest and the highest mean. One fact gives its rows
    as they are."""
    by_group: dict[tuple, list] = {}
    for row in rows:
        group = tuple(row[:groups])
        merged = by_group.get(group)
        if merged is None:
            by_group[group] = list(row)
            continue
        sums = len(row) - 2 if lows else len(row)
        for i in range(groups, sums):
            merged[i] += row[i]
        if lows:
            merged[-2] = min(merged[-2], row[-2])
            merged[-1] = max(merged[-1], row[-1])
    return [tuple(row) for row in by_group.values()]


class MeasurementQueryService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def query(self, query: ExploreQuery, version: int) -> ExploreResult:
        agg = query.agg or "count"
        if agg not in AGGS:
            raise HTTPException(status_code=422, detail=f"agg must be one of {AGGS}")
        grain = query.grain or "day"
        filter = parse_filter(query.filter)
        parameters = await check_parameters(self.session, query.parameters)
        specs = resolve(query.by, grain)
        if agg == "coverage":
            buckets = await self._coverage(query, filter, specs)
        else:
            if grain == "raw":
                await check_raw_cap(self.session, filter, query.parameters)
            filter = await resolve_fact_filter(self.session, filter)
            buckets = await self._aggregate(agg, grain, query, filter, specs)
        meta = Meta(
            source="measurements",
            agg=agg,
            grain=grain,
            dimensions=[s.key for s in specs],
            parameters=query.parameters,
            unit=common_unit(parameters),
            **{"from": query.from_},
            to=query.to,
            n=0,
            version=version,
            min_spaces=MIN_GROUP_SPACES if agg in SAMPLED else None,
        )
        samples = query_samples(agg, grain)
        return await finish(self.session, query, filter, meta, buckets, specs, samples)

    async def _aggregate(self, agg, grain, query, filter, specs) -> list[Bucket]:
        if agg == "sample" and bins.month_sample_for(grain, query, specs):
            return await self._month_buckets(query, filter, specs)
        width = bins.width_for(agg, grain, query, specs)
        if width is not None:
            return await self._binned(agg, grain, width, query, filter, specs)
        fact = SpaceFact(query, filter) if grain == "space" else day_fact(agg, grain)
        frame = fact.frame()
        keys = [spec.column(frame) for spec in specs]
        measures = self._measures(agg, fact, query)
        statement = select(*keys, func.count(), fact.records(), *measures)
        statement = fact.where(statement, query, filter, query.parameters)
        statement = statement.select_from(frame.select_from).group_by(*keys)
        # hourly and raw rows are many: one heavy slot. More sort memory for
        # the percentiles gave no gain (0.89 s against 0.88 s, 2026-12-02).
        scan = agg in SAMPLED and grain in ("hour", "raw")
        async with heavy(self.session, scan):
            rows = (await self.session.exec(statement)).all()
        # without keys an empty scan still yields one row of count 0
        return [
            self._bucket(agg, query, len(keys), row) for row in rows if row[len(keys)]
        ]

    async def _binned(self, agg, grain, width, query, filter, specs) -> list[Bucket]:
        """`_aggregate` at grain=hour or day from the bins of the grain
        (`BinFact.sources`): rows in the layout of `_aggregate`, for
        `_bucket`. Exceedance reads one row for each group. Stats reads one
        row for each group and bin, and `_binned_stats` adds the bins up. The
        sample comes from `_month_sample`."""
        found = []
        for fact in BinFact.sources(grain):
            statement = self._bin_statement(fact, agg, width, query, filter, specs)
            found += (await self.session.exec(statement)).all()
        size = len(specs)
        # without keys an empty scan still yields one row, of null hours
        found = [row for row in found if row[size] or agg != "exceedance"]
        groups = size if agg == "exceedance" else size + 1
        found = _merged(found, groups, lows=agg != "exceedance")
        samples = await self._month_sample(
            query, filter, specs, query_samples(agg, grain)
        )

        def sample(key: tuple) -> tuple:
            # a group that a stale `measurement_month` lacks counts as no
            # sample: it gets `enough` false, and the charts hide it
            return samples.get(key, NO_SAMPLE)

        if agg == "exceedance":
            rows = [(*row, *sample(tuple(row[:size]))) for row in found]
        else:
            by_key: dict[tuple, list] = {}
            for row in found:
                by_key.setdefault(tuple(row[:size]), []).append(row[size:])
            rows = [
                self._binned_stats(key, found, sample(key))
                for key, found in by_key.items()
            ]
        return [self._bucket(agg, query, size, row) for row in rows]

    def _bin_statement(self, fact: BinFact, agg, width, query, filter, specs):
        """The statement of `_binned` on one bin fact."""
        c = fact.c
        frame = fact.frame()
        keys = [spec.column(frame) for spec in specs]
        if agg == "exceedance":
            above = bins.first_bin_above(query.threshold, width)
            measures = [func.coalesce(func.sum(fact.means).filter(c.bin >= above), 0)]
            groups = keys
        else:
            measures = [
                func.sum(c.weighted),
                func.sum(c.total),
                func.sum(c.squares),
                func.min(c.low),
                func.max(c.high),
            ]
            groups = [*keys, c.bin]
        statement = select(*groups, func.sum(fact.means), fact.records(), *measures)
        statement = fact.where(statement, query, filter, query.parameters)
        return statement.select_from(frame.select_from).group_by(*groups)

    async def _month_sample(
        self, query, filter, specs, samples: tuple[str, ...] = ()
    ) -> dict[tuple, tuple]:
        """`_sample` of each group from `measurement_month`, and the samples
        of these averaging periods (`month_rows`). It holds a row for each
        series and month that has readings, as the bin views do, in about 20
        times fewer rows: the distinct counts sort fewer rows."""
        fact = Fact("month", samples=samples)
        frame = fact.frame()
        keys = [spec.column(frame) for spec in specs]
        statement = select(*keys, *_sample(fact))
        statement = fact.where(statement, query, filter, query.parameters)
        statement = statement.select_from(frame.select_from).group_by(*keys)
        rows = (await self.session.exec(statement)).all()
        return {tuple(row[: len(keys)]): tuple(row[len(keys) :]) for row in rows}

    async def _month_buckets(self, query, filter, specs) -> list[Bucket]:
        """The buckets of `sample` at grain=hour, from `measurement_month`
        as `_month_sample`: n counts its rows, a series and month each."""
        fact = Fact("month")
        frame = fact.frame()
        keys = [spec.column(frame) for spec in specs]
        statement = select(*keys, func.count(), fact.records(), *_sample(fact))
        statement = fact.where(statement, query, filter, query.parameters)
        statement = statement.select_from(frame.select_from).group_by(*keys)
        rows = (await self.session.exec(statement)).all()
        return [
            self._bucket("sample", query, len(keys), row)
            for row in rows
            if row[len(keys)]
        ]

    def _binned_stats(self, key: tuple, found: list, sample: tuple) -> tuple:
        """The row of a group in the layout of `_aggregate`, from its bins:
        (bin, hours, records, weighted, total, squares, low, high) each."""
        found = sorted(found, key=lambda row: row[0])
        hours = sum(int(row[1]) for row in found)
        records = sum(int(row[2]) for row in found)
        mean = math.fsum(row[3] for row in found) / records
        total = math.fsum(row[4] for row in found)
        squares = math.fsum(row[5] for row in found)
        sd = bins.standard_deviation(hours, total, squares)
        lo = min(row[6] for row in found)
        hi = max(row[7] for row in found)
        spread = [(int(row[1]), row[6], row[7]) for row in found]
        percentiles = bins.percentiles(spread, SHARES)
        return (*key, hours, records, mean, sd, lo, hi, percentiles, *sample)

    def _measures(self, agg: str, fact: Fact, query: ExploreQuery) -> list:
        value = fact.value
        if agg == "count":
            return []
        if agg == "sample":
            return _sample(fact)
        if agg == "exceedance":
            if query.threshold is None:
                raise HTTPException(
                    status_code=422, detail="exceedance needs threshold"
                )
            return [func.count().filter(value > query.threshold), *_sample(fact)]
        # stats: at day/hour/space these are statistics of bucket means,
        # weighted mean excepted; at raw, of the readings themselves. Then
        # the sample behind them, from the same rows
        mean = (
            func.sum(value * fact.n) / func.sum(fact.n)
            if fact.n is not None
            else func.avg(value)
        )
        return [
            mean,
            func.stddev_samp(value),
            func.min(value),
            func.max(value),
            func.percentile_cont(PERCENTILES).within_group(value),
            *_sample(fact),
        ]

    def _bucket(self, agg: str, query: ExploreQuery, width: int, row) -> Bucket:
        key = [key_text(v) for v in row[:width]]
        n, n_records = int(row[width]), int(row[width + 1])
        bucket = Bucket(key=key, n=n, n_records=n_records)
        if agg == "sample":
            _with_sample(bucket, row[width + 2 : width + 5])
        if agg == "exceedance":
            n_above = int(row[width + 2])
            bucket.exceedance = Exceedance(
                threshold=query.threshold, n_above=n_above, share=n_above / n
            )
            _with_sample(bucket, row[width + 3 : width + 6])
        if agg == "stats":
            mean, sd, lo, hi, percentiles = row[width + 2 : width + 7]
            _with_sample(bucket, row[width + 7 : width + 10])
            bucket.stats = Stats(
                mean=number(mean),
                sd=number(sd),
                min=number(lo),
                p05=number(percentiles[0]),
                p25=number(percentiles[1]),
                p50=number(percentiles[2]),
                p75=number(percentiles[3]),
                p95=number(percentiles[4]),
                max=number(hi),
            )
        return bucket

    async def _coverage(
        self, query, filter, specs: list[DimensionSpec]
    ) -> list[Bucket]:
        """From `dataset_parameter` only, no fact scan. Datasets are
        deduplicated per key before summing, since a study's buildings and
        spaces fan out the join."""
        frame = coverage_frame()
        keys = [spec.column(frame).label(f"k{i}") for i, spec in enumerate(specs)]
        dp = DatasetParameter
        inner = select(
            *keys,
            col(dp.dataset_id).label("dataset_id"),
            col(dp.parameter).label("parameter"),
            col(dp.n_records).label("n_records"),
            col(dp.n_missing).label("n_missing"),
            col(dp.first_at).label("first_at"),
            col(dp.last_at).label("last_at"),
        ).distinct()
        inner = apply_joined_filter(frame, inner, filter)
        if query.parameters:
            inner = inner.where(col(dp.parameter).in_(query.parameters))
        if query.from_:
            inner = inner.where(col(dp.last_at) >= query.from_)
        if query.to:
            inner = inner.where(col(dp.first_at) < query.to)
        sub = inner.select_from(frame.select_from).subquery()
        group = [sub.c[f"k{i}"] for i in range(len(keys))]
        statement = (
            select(
                *group,
                func.count(),
                func.sum(sub.c.n_records),
                func.count(func.distinct(sub.c.dataset_id)),
                func.sum(sub.c.n_missing),
                func.min(sub.c.first_at),
                func.max(sub.c.last_at),
            )
            .select_from(sub)
            .group_by(*group)
        )
        rows = (await self.session.exec(statement)).all()
        width = len(keys)
        return [
            Bucket(
                key=[key_text(v) for v in row[:width]],
                n=int(row[width]),
                n_records=int(row[width + 1]),
                coverage=Coverage(
                    n_datasets=int(row[width + 2]),
                    n_missing=int(row[width + 3]),
                    first_at=row[width + 4],
                    last_at=row[width + 5],
                ),
            )
            for row in rows
            if row[width]
        ]


def coverage_frame() -> Frame:
    """A `dataset_parameter` row counts for an instrument if that instrument
    logged readings of the series. The row still sums every reading of the
    series, whatever instrument logged it."""
    dp = DatasetParameter
    links = instrument_links()
    available = {
        "dataset": (Dataset, col(Dataset.id) == col(dp.dataset_id), ()),
        "study": (Study, col(Study.id) == col(Dataset.study_id), ("dataset",)),
        "building": (
            Building,
            col(Building.study_id) == col(Dataset.study_id),
            ("dataset",),
        ),
        "space": (Space, col(Space.study_id) == col(Dataset.study_id), ("dataset",)),
        "instrument_link": (
            links,
            and_(
                links.c.dataset_id == col(dp.dataset_id),
                links.c.parameter == col(dp.parameter),
            ),
            (),
        ),
        "instrument": (
            Instrument,
            col(Instrument.id) == links.c.instrument_id,
            ("instrument_link",),
        ),
    }
    return Frame("parameter", dp, available, time=None, parameter=col(dp.parameter))
