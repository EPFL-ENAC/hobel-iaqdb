"""`GET /stats/relationships`: pairwise queries over co-located, co-timed
measurements (same dataset, space and time bucket)."""

import asyncio
import math
import statistics
from collections import defaultdict
from itertools import combinations

from api.models.catalog import Building, Space, Study
from api.models.explore import (
    Bucket,
    ExploreQuery,
    ExploreResult,
    Fit,
    Meta,
    StudyFit,
    Within,
)
from api.models.measurement import explore_pair_month
from api.services.explore.dimensions import Frame, resolve
from api.services.explore.envelope import (
    check_parameters,
    common_unit,
    finish,
    key_text,
    number,
)
from api.services.explore.facts import Fact, check_raw_cap, whole_months
from api.services.explore.filters import criteria_of, parse_filter, resolve_fact_filter
from api.services.explore.load import heavy, sort_memory
from api.services.explore.matrix_cells import (
    EMPTY_CELL,
    Cell,
    CellStore,
    Pair,
    cell_code,
    scope_of,
    single_study,
    split_scope,
    unfiltered_scope,
)
from api.services.explore.pair_moments import (
    answers_pearson,
    fit_rows,
    fit_rows_statement,
    in_scope,
    partner_rows,
    pearson_cells,
)
from api.services.explore.pair_points import (
    POOL_MIN,
    build_pool,
    id_frame,
    numbered,
    numbered_points,
    pool_step,
    splits_by_ids,
    thin_datasets,
)
from api.services.explore.ranks import COLUMNS, bucket_keys, copy_frame
from api.services.explore.ranks import fit_rows as ranked_fit_rows
from api.services.explore.schema import METRICS
from api.services.explore.tables import SAMPLE_AVERAGINGS
from fastapi import HTTPException
from sqlalchemy import and_, bindparam, case, func, literal, tuple_, union_all
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

AGGS = ("pairs", "matrix", "partners", "partnered")
# the grains whose Spearman fit ranks in the backend (ranks.py): raw rows
# can reach RAW_CAP, too many to hold in memory
RANKED_GRAINS = ("hour", "day")
# paired rows pandas ranks at most; Postgres ranks larger pairs. The largest
# pair (1.9 million hourly rows) peaked at 835 MB of memory, over the
# 512 MiB of a pod, which v1.8.2 lost to the OOM killer. About 360 bytes a
# row at the peak: two heavy queries at this bound stay near 220 MB
MAX_RANKED_ROWS = 300_000
# the grains whose co-timed rows are co-timed hours too: a pair with no sums
# (`explore_pair_month`) has none. At day, two readings of one day can pair
# without sharing an hour
HOURLY_PAIRS = ("hour", "raw")
# points a pairs chart gets at most; the fit is always over every row
SAMPLE = 2000
METRIC_MODELS = {"space": Space, "building": Building}
# below these a correlation is noise (r = 0.00 from one point, #226): the
# bucket keeps its counts and points but gets no r and no fit
MIN_SPACES = 3
MIN_PAIRS = 30
# the splits of the Custom Pair chart (SPLIT_DIMENSIONS of
# frontend/src/components/plots/charts.ts)
SPLIT_DIMENSIONS = ("building_type", "ventilation", "ventilation_type")


def enough(n_pairs: int, n_spaces: int) -> bool:
    """Paired readings: enough pairs, over enough spaces."""
    return n_pairs >= MIN_PAIRS and n_spaces >= MIN_SPACES


def fit_bucket(row, width: int, n_spaces: int, reached: bool) -> Bucket:
    """A pairs bucket from (*keys, n, slope, intercept, r2, r, ...)."""
    slope, intercept, r2, r = (
        number(v) if reached else None for v in row[width + 1 : width + 5]
    )
    return Bucket(
        key=[key_text(v) for v in row[:width]],
        n=int(row[width]),
        n_spaces=n_spaces,
        enough=reached,
        fit=Fit(slope=slope, intercept=intercept, r2=r2, r=r),
        points=[],
    )


def by_study(group, study):
    """GROUP BY the keys, then the keys and the study: one scan gives the
    pooled row of each key and one row per study under it, told apart by
    `grouping(study)` (1 on the pooled row, where the study is not grouped)."""
    return func.grouping_sets(tuple_(*group), tuple_(*group, study))


def within(cells: list[tuple], reached, identifiers: dict[int, str]) -> Within:
    """`within` from the (study_id, n, n_spaces, r) row of each study with
    pairs. A study has an r if it reaches the minimum sample size alone,
    `reached(n, n_spaces)`, and if neither variable is constant in it."""
    studies = []
    for study, n, n_spaces, r in cells:
        alone = reached(int(n), int(n_spaces))
        studies.append(
            StudyFit(
                study=identifiers[study],
                n=int(n),
                n_spaces=int(n_spaces),
                enough=alone,
                r=number(r) if alone else None,
            )
        )
    studies.sort(key=lambda s: (0, s.r) if s.r is not None else (1, -s.n))
    rs = [s.r for s in studies if s.r is not None]
    return Within(median=statistics.median(rs) if rs else None, studies=studies)


async def add_studies(session: AsyncSession, buckets: dict, studies: dict, reached):
    """Set `n_studies` and `within` on each bucket from the (study_id, n,
    n_spaces, r) rows of its studies, both by the same key. A study with
    pairs counts: counting its rows costs no count(distinct), which sorts
    every row again. One lookup names the studies."""
    studies = {key: [c for c in cells if c[1]] for key, cells in studies.items()}
    ids = {cell[0] for cells in studies.values() for cell in cells}
    named = select(Study.id, Study.identifier).where(col(Study.id).in_(ids))
    identifiers = dict((await session.exec(named)).all()) if ids else {}
    for key, bucket in buckets.items():
        cells = studies.get(key, [])
        bucket.n_studies = len(cells)
        bucket.within = within(cells, reached, identifiers)


def fit_buckets(rows, width: int, reached) -> tuple[dict, dict]:
    """Pairs buckets from `by_study` rows (*keys, n, slope, intercept, r2, r,
    n_spaces, study_id, grouping): the pooled rows are the buckets, by key;
    the study rows are their (study_id, n, n_spaces, r), by the same key,
    for `add_studies`. `reached` is the minimum sample size."""
    buckets: dict[tuple, Bucket] = {}
    studies: dict[tuple, list[tuple]] = defaultdict(list)
    for row in rows:
        n, r, n_spaces = int(row[width]), row[width + 4], int(row[width + 5])
        # no group by: the pooled row of an empty scan counts 0
        if not n:
            continue
        key = tuple(key_text(v) for v in row[:width])
        if row[width + 7]:
            buckets[key] = fit_bucket(row, width, n_spaces, reached(n, n_spaces))
        else:
            studies[key].append((row[width + 6], n, n_spaces, r))
    return buckets, studies


def average_rank(value, *partition):
    """Spearman's rank of `value` inside `partition` (all rows without one).
    Ties get their average rank, as Spearman's rho requires: rank() is the
    lowest rank of a tie and cume_dist() times the row count its highest,
    both on the same sort."""
    over = {"partition_by": partition or None, "order_by": value}
    lowest = func.rank().over(**over)
    highest = func.cume_dist().over(**over) * func.count().over(
        partition_by=partition or None
    )
    return (lowest + highest) / 2.0


def paired_rows(keys: list, x, y, space, study, method: str):
    """The rows a fit reads: the keys as k0, k1…, x, y, the space and the
    study. Spearman also ranks x and y inside the bucket (rx, ry), and inside
    the bucket and the study (study_rx, study_ry)."""
    columns = [
        *(key.label(f"k{i}") for i, key in enumerate(keys)),
        x.label("x"),
        y.label("y"),
        space.label("space_id"),
        study.label("study_id"),
    ]
    if method == "spearman":
        columns += [
            average_rank(x, *keys).label("rx"),
            average_rank(y, *keys).label("ry"),
            average_rank(x, *keys, study).label("study_rx"),
            average_rank(y, *keys, study).label("study_ry"),
        ]
    return select(*columns)


def fit_statement(rows, width: int, method: str):
    """`by_study` rows (*keys, n, slope, intercept, r2, r, n_spaces, study_id,
    grouping) from a `paired_rows` subquery. The least-squares fit is over
    the values whatever the method: the trend line stays the same."""
    keys = [rows.c[f"k{i}"] for i in range(width)]
    x, y, study = rows.c.x, rows.c.y, rows.c.study_id
    pooled = func.grouping(study)
    r = func.corr(y, x)
    if method == "spearman":
        r = case(
            (pooled == 1, func.corr(rows.c.ry, rows.c.rx)),
            else_=func.corr(rows.c.study_ry, rows.c.study_rx),
        )
    return select(
        *keys,
        func.count(),
        func.regr_slope(y, x),
        func.regr_intercept(y, x),
        func.regr_r2(y, x),
        r,
        func.count(rows.c.space_id.distinct()),
        study,
        pooled,
    ).group_by(by_study(keys, study))


class RelationshipService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def query(self, query: ExploreQuery, version: int) -> ExploreResult:
        agg = query.agg or "pairs"
        if agg not in AGGS:
            raise HTTPException(status_code=422, detail=f"agg must be one of {AGGS}")
        grain = query.grain or "hour"
        if grain == "space":
            raise HTTPException(
                status_code=422, detail="relationships need grain day, hour or raw"
            )
        filter = parse_filter(query.filter)
        if agg == "matrix":
            slugs = query.parameters
            if len(slugs) < 2:
                raise HTTPException(
                    status_code=422, detail="matrix needs 2+ parameters"
                )
        elif agg == "partners":
            if not query.x:
                raise HTTPException(
                    status_code=422, detail="partners needs a parameter or metric x"
                )
            slugs = [] if query.x in METRICS else [query.x]
        elif agg == "partnered":
            slugs = []
        else:
            if not query.x or not query.y:
                raise HTTPException(status_code=422, detail="pairs needs x and y")
            if query.y in METRICS:
                raise HTTPException(
                    status_code=422,
                    detail="a metric goes in x: y is fitted as a function of x",
                )
            slugs = ([] if query.x in METRICS else [query.x]) + [query.y]
        parameters = await check_parameters(self.session, sorted(set(slugs)))
        specs = resolve(query.by, grain)
        if grain == "raw":
            # partners scans every parameter, not only x
            scanned = [] if agg in ("partners", "partnered") else slugs
            await check_raw_cap(self.session, filter, scanned)
        filter = await resolve_fact_filter(self.session, filter)
        # the metric routes read one row per space and day: light. The
        # matrix, the pairs and the partners read stored rows, and take a
        # slot only for what they scan
        gated = query.x not in METRICS and agg == "partnered"
        async with heavy(self.session, gated):
            buckets, grain_label = await self._dispatch(
                agg, grain, query, filter, slugs, specs, version
            )
        meta = Meta(
            source="relationships",
            agg=agg,
            grain=grain_label,
            dimensions=[s.key for s in specs],
            parameters=slugs,
            unit=common_unit(parameters),
            **{"from": query.from_},
            to=query.to,
            n=0,
            version=version,
        )
        # `Fact(grain)`: the raw readings hold every sample, the day and
        # the hour none
        samples = SAMPLE_AVERAGINGS if grain == "raw" else ()
        return await finish(self.session, query, filter, meta, buckets, specs, samples)

    async def _dispatch(self, agg, grain, query, filter, slugs, specs, version):
        """The buckets of the route and the grain its meta reports."""
        if agg == "matrix":
            return await self._matrix(grain, query, filter, slugs, version), grain
        if agg == "partners" and query.x in METRICS:
            return await self._metric_partners(grain, query, filter), "space"
        if agg == "partners":
            return await self._partners(grain, query, filter), grain
        if agg == "partnered":
            return await self._partnered(grain, query, filter), grain
        if query.x in METRICS:
            return await self._metric_pairs(grain, query, filter, specs), "space"
        return await self._pairs(grain, query, filter, specs, version), grain

    async def _pairs(self, grain, query, filter, specs, version) -> list[Bucket]:
        """y against x (docs/266-correlation-matrix-pair-cells.md). The rows
        are those of the matrix: one value per parameter per (dataset,
        building, space, time), the highest when several instruments measure
        it, so a pair has the n and r of its matrix cell. The fit comes from
        the sums of the pair when they answer the query, else from the
        measurements. The dots come from the pool of the pair when it holds
        enough of each bucket, else from the measurements."""
        x, y = query.x, query.y
        pair: Pair = (x, y) if x < y else (y, x)
        flip = x > y
        by_ids = grain == "hour" and x != y and "instrument" not in criteria_of(filter)
        # a Spearman r ranks inside each bucket: the sums give the rest, the
        # r comes from the cell of the pair, or of each bucket of a split
        sums = by_ids and whole_months(query) and splits_by_ids(specs, time=False)
        if sums:
            frame = id_frame(explore_pair_month)
            keys = [spec.column(frame) for spec in specs]
            statement = fit_rows_statement(
                pair, flip, keys, frame.select_from, query, filter
            )
            rows = fit_rows((await self.session.exec(statement)).all(), len(keys))
            buckets, studies = fit_buckets(rows, len(keys), enough)
            if query.method == "spearman" and buckets and specs:
                await self._split_r(
                    grain, query, filter, pair, specs, version, buckets, studies
                )
            elif query.method == "spearman" and buckets:
                await self._cell_r(
                    grain, query, filter, pair, version, buckets, studies
                )
        else:
            async with heavy(self.session):
                buckets, studies = await self._fit(grain, query, filter, specs)
        await add_studies(self.session, buckets, studies, enough)
        if not buckets:
            return []
        # the buckets share SAMPLE dots, so a small one keeps its dots
        quota = math.ceil(SAMPLE / len(buckets))
        live, datasets = buckets, None
        if by_ids and splits_by_ids(specs, time=True):
            thin = await self._pool_dots(
                buckets, quota, pair, flip, specs, query, filter, version
            )
            live = {key: buckets[key] for key in thin}
            if live:
                datasets = await thin_datasets(
                    self.session, pair, specs, query, filter, thin
                )
        if live:
            async with heavy(self.session):
                await self._dots(live, quota, grain, query, filter, specs, datasets)
        return list(buckets.values())

    async def _cell_r(self, grain, query, filter, pair, version, buckets, studies):
        """The Spearman r of the one bucket and of its studies: those of the
        matrix cell of the pair, stored or computed and stored."""
        cell = (await self._stored_cells(grain, query, filter, [pair], version))[pair]
        bucket = buckets[()]
        bucket.fit.r = number(cell.r) if bucket.enough else None
        studies[()] = list(cell.studies)

    async def _split_r(
        self, grain, query, filter, pair, specs, version, buckets, studies
    ):
        """The Spearman r of each bucket of a split and of its studies: those
        of its split cell, stored or computed and stored. All the cells of a
        split are computed and stored together: one missing bucket computes
        the split again. The scan gives the other choices of the Split menu
        too, when they cost no scan of their own (`split_cells`): the next
        choice then reads its cells."""
        store, code = CellStore(self.session), cell_code()
        by = [spec.key for spec in specs]
        scopes = {key: split_scope(query, grain, by, key) for key in buckets}
        stored = await store.read_scopes(
            [scope for scope, _ in scopes.values()], "spearman", pair, version, code
        )
        cells = {key: stored.get(scope) for key, (scope, _) in scopes.items()}
        if any(cell is None for cell in cells.values()):
            others = [[d] for d in SPLIT_DIMENSIONS if [d] != by]
            # the last one is no split, a choice of the menu too
            more = [*(resolve(other, grain) for other in others), []]
            async with heavy(self.session):
                computed, *extra = await self.split_cells(
                    grain, query, filter, pair, [specs], more
                )
            entries = [
                (*split_scope(query, grain, other, key), pair, cell)
                for other, cells in zip([by, *others], [computed, *extra])
                for key, cell in cells.items()
            ]
            if extra and () in extra[-1]:
                # no split: the matrix cell of the pair in this scope
                entries.append((*scope_of(query, grain), pair, extra[-1][()]))
            await store.write_many("spearman", entries, version, code)
            await self.session.commit()
            cells = {key: computed.get(key, EMPTY_CELL()) for key in buckets}
        for key, bucket in buckets.items():
            cell = cells[key]
            bucket.fit.r = number(cell.r) if bucket.enough else None
            studies[key] = list(cell.studies)

    async def split_cells(
        self, grain, query, filter, pair: Pair, splits: list[list], more=()
    ) -> list[dict[tuple, Cell]]:
        """The Spearman cells of each bucket of each split of `splits` (lists
        of dimension specs over catalog entities), by bucket key, from one
        scan of the rows of `pair`. The cells are of the pair as stored, a
        before b: an r and its n are the same either way. A pair over
        MAX_RANKED_ROWS ranks in Postgres, one statement per split. The
        splits of `more` follow those of `splits` when pandas ranks: one
        scan serves them all. In Postgres each costs a scan: left out."""
        frame = await self._pair_frame(grain, query, filter, pair)
        if frame is not None:
            splits = [*splits, *more]
        if frame is None:
            sql = query.model_copy(update={"x": pair[0], "y": pair[1]})
            per_split = [
                await self._fit_rows(grain, sql, filter, specs) for specs in splits
            ]
        else:
            per_split = [
                await asyncio.to_thread(ranked_fit_rows, frame, codes, keys)
                for codes, keys in await bucket_keys(self.session, frame, splits)
            ]
        result = []
        for rows, specs in zip(per_split, splits):
            width = len(specs)
            cells: dict[tuple, Cell] = {}
            for row in rows:
                n, r = int(row[width]), number(row[width + 4])
                n_spaces = int(row[width + 5])
                # no group by: the pooled row of an empty scan counts 0
                if not n:
                    continue
                key = tuple(key_text(v) for v in row[:width])
                cell = cells.setdefault(key, EMPTY_CELL())
                if row[width + 7]:
                    cell.n, cell.n_spaces, cell.r = n, n_spaces, r
                else:
                    cell.studies.append((int(row[width + 6]), n, n_spaces, r))
            for cell in cells.values():
                cell.studies.sort()
            result.append(cells)
        return result

    async def _pair_frame(self, grain, query, filter, pair: Pair):
        """The paired rows of `pair` as a DataFrame (ranks.COLUMNS): the ids
        of each row, x the first parameter of the pair, y the second. None
        over MAX_RANKED_ROWS: the hourly rows of the pair
        (`explore_pair_month`) tell first, without a scan. They count the
        rows of the filter, in the months that hold the period: a large pair
        with a filter that keeps few of its rows ranks in pandas. The sums
        have no instrument: such a filter counts every row. A day row can
        pair two readings of different hours, so the COPY bounds the rest."""
        t = explore_pair_month
        hourly = select(func.coalesce(func.sum(t.c.n), 0)).where(
            t.c.a == pair[0], t.c.b == pair[1]
        )
        if "instrument" not in criteria_of(filter):
            start = query.from_ and query.from_.replace(day=1)
            months = query.model_copy(update={"from_": start})
            hourly = in_scope(hourly, months, filter)
        if (await self.session.exec(hourly)).one() > MAX_RANKED_ROWS:
            return None
        pivot = (await self._pivot(grain, query, filter, list(pair))).subquery("pivot")
        a, b = pivot.c.p0, pivot.c.p1
        ids = [pivot.c[name] for name in COLUMNS[:4]]
        statement = select(*ids, a.label("x"), b.label("y")).where(
            a.isnot(None), b.isnot(None)
        )
        return await copy_frame(self.session, statement, MAX_RANKED_ROWS)

    async def _pivot_pair(self, grain, query, filter, datasets=None):
        """The matrix pivot of x and y, as a subquery, with its x and y
        columns: the rows where both are measured pair."""
        slugs = sorted({query.x, query.y})
        pivot = await self._pivot(grain, query, filter, slugs, datasets=datasets)
        pivot = pivot.subquery("pivot")
        x = pivot.c[f"p{slugs.index(query.x)}"]
        y = pivot.c[f"p{slugs.index(query.y)}"]
        return pivot, x, y

    async def _fit(self, grain, query, filter, specs) -> tuple[dict, dict]:
        """The buckets of a pairs fit from the measurements. A Spearman fit
        over catalog dimensions ranks in the backend (ranks.py)."""
        if (
            query.method == "spearman"
            and grain in RANKED_GRAINS
            and query.x != query.y
            and splits_by_ids(specs, time=False)
        ):
            ranked = await self._ranked_fit(grain, query, filter, specs)
            if ranked is not None:
                return ranked
        rows = await self._fit_rows(grain, query, filter, specs)
        return fit_buckets(rows, len(specs), enough)

    async def _fit_rows(self, grain, query, filter, specs) -> list:
        """The rows of the SQL fit of x and y (`fit_statement`)."""
        pivot, x, y = await self._pivot_pair(grain, query, filter)
        frame = id_frame(pivot, pivot.c.time)
        keys = [spec.column(frame) for spec in specs]
        rows = paired_rows(keys, x, y, pivot.c.space_id, pivot.c.study_id, query.method)
        rows = rows.select_from(frame.select_from).where(x.isnot(None), y.isnot(None))
        rows = rows.subquery("paired")
        fit = fit_statement(rows, len(keys), query.method)
        return await self._rows(fit, query.method)

    async def _ranked_fit(
        self, grain, query, filter, specs
    ) -> tuple[dict, dict] | None:
        """`_fit` for Spearman, ranked in pandas over the rows of one scan.
        None over MAX_RANKED_ROWS: Postgres ranks them."""
        x, y = query.x, query.y
        pair: Pair = (x, y) if x < y else (y, x)
        frame = await self._pair_frame(grain, query, filter, pair)
        if frame is None:
            return None
        if x > y:
            frame = frame.rename(columns={"x": "y", "y": "x"})
        ((codes, keys),) = await bucket_keys(self.session, frame, [specs])
        rows = await asyncio.to_thread(ranked_fit_rows, frame, codes, keys)
        return fit_buckets(rows, len(specs), enough)

    async def ensure_pool(self, pair: Pair, version: int) -> bool:
        """Build the pool of dots of `pair` if it has no valid one: a scan of
        every hourly row of the pair, in a heavy slot. Returns whether it
        built one. The warm-up job calls it for every pair
        (`warmup.fill_pools`), so a chart seldom waits for it."""
        code = cell_code()
        if await pool_step(self.session, pair, version, code) is not None:
            return False
        async with heavy(self.session):
            everything = await resolve_fact_filter(self.session, {})
            pivot = await self._pivot("hour", ExploreQuery(), everything, list(pair))
            pivot = pivot.subquery("pivot")
            rows = select(
                pivot.c.dataset_id,
                pivot.c.study_id,
                pivot.c.building_id,
                pivot.c.space_id,
                pivot.c.time,
                pivot.c.p0.label("x"),
                pivot.c.p1.label("y"),
            ).where(pivot.c.p0.isnot(None), pivot.c.p1.isnot(None))
            await build_pool(self.session, pair, rows, version, code)
        return True

    async def _pool_dots(
        self, buckets, quota, pair, flip, specs, query, filter, version
    ) -> list[tuple]:
        """The dots from the pool of the pair, built first if it has none.
        Returns the keys of the buckets it holds too few rows of, with no dot
        set: below POOL_MIN, or below the bucket's own count if smaller."""
        await self.ensure_pool(pair, version)
        statement = numbered_points(pair, flip, specs, query, filter)
        picked = await self._picked(statement, len(specs), quota)
        thin = []
        for key, bucket in buckets.items():
            count, dots = picked.get(key, (0, []))
            if count < min(quota, bucket.n, POOL_MIN):
                thin.append(key)
                continue
            bucket.points = dots
            bucket.sampled = len(dots) < bucket.n
        return thin

    async def _dots(
        self, buckets: dict, quota: int, grain, query, filter, specs, datasets=None
    ):
        """The dots of `buckets` from the measurements: per bucket, every
        `ceil(n / quota)`-th row in a stable order. `datasets`, when given,
        are the only ones the scan reads: those of the buckets."""
        pivot, x, y = await self._pivot_pair(grain, query, filter, datasets)
        frame = id_frame(pivot, pivot.c.time)
        keys = [spec.column(frame) for spec in specs]
        order = [pivot.c.dataset_id, pivot.c.space_id, pivot.c.time]
        statement = numbered(keys, x, y, order).select_from(frame.select_from)
        statement = statement.where(x.isnot(None), y.isnot(None))
        picked = await self._picked(statement, len(keys), quota)
        for key, bucket in buckets.items():
            bucket.points = picked.get(key, (0, []))[1]
            bucket.sampled = bucket.n > quota

    async def _picked(self, statement, width: int, quota: int) -> dict:
        """Every `ceil(n / quota)`-th row of each bucket of a `numbered`
        statement: by key, the bucket's count and its (x, y) dots."""
        sub = statement.subquery()
        step = (sub.c.n + quota - 1) // quota
        points = select(*sub.c).where((sub.c.rn - 1) % step == 0)
        picked: dict[tuple, tuple[int, list]] = {}
        for row in (await self.session.exec(points)).all():
            key = tuple(key_text(v) for v in row[:width])
            count, dots = picked.setdefault(key, (int(row[width + 3]), []))
            dots.append((float(row[width]), float(row[width + 1])))
        return picked

    async def _rows(self, statement, method: str) -> list:
        """The rows of a fit. Spearman ranks sort every row and spill to disk
        at the default work_mem: they get SORT_MEMORY, for this statement only."""
        async with sort_memory(self.session, method == "spearman"):
            return (await self.session.exec(statement)).all()

    async def _metric_pairs(self, grain, query, filter, specs) -> list[Bucket]:
        """The catalog column named by x against y aggregated per (dataset,
        space): one point per space, y fitted on x over all spaces."""
        entity, attr = query.x.split(".")
        sub = self._per_space(grain, query, filter)
        # x and the dimensions on the point's own space and building, built as
        # on a fact: derived ones (hemisphere, bands, climate group) too
        frame = Frame(
            "per_space",
            sub,
            {
                "space": (Space, col(Space.id) == sub.c.space_id, ()),
                "building": (Building, col(Building.id) == sub.c.building_id, ()),
            },
        )
        for spec in specs:
            if spec.entity not in METRIC_MODELS:
                raise HTTPException(
                    status_code=422, detail=f"'{spec.key}' cannot group metric pairs"
                )
        keys = [spec.column(frame) for spec in specs]
        x, y = col(getattr(frame.use(entity), attr)), sub.c.y
        joined = frame.select_from
        rows = paired_rows(keys, x, y, sub.c.space_id, sub.c.study_id, query.method)
        rows = rows.select_from(joined).where(x.isnot(None)).subquery("paired")
        width = len(keys)
        fit = fit_statement(rows, width, query.method)

        def reached(n: int, n_spaces: int) -> bool:
            # one point per space: the spaces are the sample
            return n_spaces >= MIN_SPACES

        buckets, studies = fit_buckets(
            await self._rows(fit, query.method), width, reached
        )
        await add_studies(self.session, buckets, studies, reached)
        points = select(*keys, x, y).select_from(joined).where(x.isnot(None))
        points = points.order_by(sub.c.dataset_id, sub.c.space_id)
        for row in (await self.session.exec(points)).all():
            key = tuple(key_text(v) for v in row[:width])
            buckets[key].points.append((float(row[width]), float(row[width + 1])))
        for bucket in buckets.values():
            bucket.sampled = False
        return list(buckets.values())

    def _per_space(self, grain, query, filter):
        """y per (dataset, space): the mean of its readings, weighted by the
        readings behind each aggregate row."""
        fact = Fact(space_grain(grain, query))
        inner = select(
            fact.c.dataset_id.label("dataset_id"),
            fact.c.space_id.label("space_id"),
            fact.c.building_id.label("building_id"),
            # a dataset is in one study: grouping by it splits no point
            fact.c.study_id.label("study_id"),
            (
                func.sum(fact.value * fact.n) / func.sum(fact.n)
                if fact.n is not None
                else func.avg(fact.value)
            ).label("y"),
        )
        inner = fact.where(inner, query, filter, [query.y])
        inner = inner.where(fact.c.space_id.isnot(None))
        return inner.group_by(
            fact.c.dataset_id, fact.c.space_id, fact.c.building_id, fact.c.study_id
        ).subquery()

    async def _matrix(self, grain, query, filter, slugs, version) -> list[Bucket]:
        """One cell per pair of parameters (docs/266-correlation-matrix-pair
        -cells.md). Pearson over hourly means and whole months adds the
        stored sums. Otherwise the cells come from `explore_matrix_cell`, and
        the pairs it does not hold yet are computed and stored: a matrix with
        one more parameter computes its new pairs only."""
        if query.by:
            raise HTTPException(status_code=422, detail="matrix takes no `by`")
        # the parameters are sorted: each pair is (a, b) with a < b
        pairs = list(combinations(slugs, 2))
        if query.method == "pearson" and answers_pearson(grain, query, filter):
            cells = await pearson_cells(self.session, pairs, query, filter)
        else:
            cells = await self._stored_cells(grain, query, filter, pairs, version)
        return await self._buckets(pairs, cells)

    async def _stored_cells(self, grain, query, filter, pairs, version):
        """The cells of the scope of the query, the missing ones computed and
        stored. A Spearman matrix of one study reads the study entries of
        the unfiltered cells, which the fill job computes (warmup.py)."""
        store, code, method = CellStore(self.session), cell_code(), query.method
        cells: dict[Pair, Cell] = {}
        study = single_study(grain, query, filter)
        if study is not None and method == "spearman":
            scope, _ = unfiltered_scope()
            stored = await store.read(scope, method, pairs, version, code)
            cells = {pair: cell.of_study(study) for pair, cell in stored.items()}
        scope, params = scope_of(query, grain)
        rest = [pair for pair in pairs if pair not in cells]
        cells.update(await store.read(scope, method, rest, version, code))
        missing = [pair for pair in pairs if pair not in cells]
        # a pair with no sums is measured together nowhere: empty, no scan
        if grain in HOURLY_PAIRS:
            measured = await self._measured(missing)
            for pair in missing:
                if pair not in measured:
                    cells[pair] = EMPTY_CELL()
            missing = [pair for pair in missing if pair in measured]
        if missing:
            async with heavy(self.session):
                computed = await self.compute_cells(grain, query, filter, missing)
            await store.write(scope, params, method, computed, version, code)
            await self.session.commit()
            cells.update(computed)
        return cells

    async def compute_cells(
        self, grain, query, filter, pairs: list[Pair]
    ) -> dict[Pair, Cell]:
        """The cells of `pairs` from the measurements: pivot the filtered
        rows to one column per parameter per (dataset, building, space,
        time), then correlate each pair. The scan reads the datasets that
        measure one of the pairs (`explore_pair_month`) and the parameters
        of the pairs only."""
        slugs = sorted({slug for pair in pairs for slug in pair})
        index = {slug: i for i, slug in enumerate(slugs)}
        pivot = (await self._pivot(grain, query, filter, slugs, pairs)).cte("pivot")
        indexed = [(index[a], index[b]) for a, b in pairs]
        # per pair, (n, n_spaces, r) of the pool, (study_id, n, n_spaces, r)
        # of each study
        pooled: dict[tuple[int, int], tuple] = {}
        studies: dict[tuple[int, int], list[tuple]] = defaultdict(list)

        def add(pair, pooled_row, study, n, n_spaces, r):
            cell = (int(n), int(n_spaces), number(r))
            if pooled_row:
                pooled[pair] = cell
            elif cell[0]:
                studies[pair].append((study, *cell))

        if query.method == "spearman":
            rows = await self._rows(self._ranked(pivot, indexed), "spearman")
            for i, j, pooled_row, study, *cell in rows:
                add((i, j), pooled_row, study, *cell)
        else:
            stats = []
            for i, j in indexed:
                a, b = pivot.c[f"p{i}"], pivot.c[f"p{j}"]
                both = and_(a.isnot(None), b.isnot(None))
                stats.append(func.count(a).filter(b.isnot(None)))
                stats.append(func.count(pivot.c.space_id.distinct()).filter(both))
                stats.append(func.corr(a, b))
            study = pivot.c.study_id
            statement = (
                select(*stats, study, func.grouping(study))
                .select_from(pivot)
                .group_by(by_study([], study))
            )
            for row in (await self.session.exec(statement)).all():
                for k, pair in enumerate(indexed):
                    add(pair, row[-1], row[-2], *row[3 * k : 3 * k + 3])
        cells = {}
        for pair, (i, j) in zip(pairs, indexed):
            n, n_spaces, r = pooled.get((i, j), (0, 0, None))
            cells[pair] = Cell(n, n_spaces, r, sorted(studies[(i, j)]))
        return cells

    async def _pivot(
        self, grain, query, filter, slugs: list[str], pairs=None, datasets=None
    ):
        """The rows of the matrix: one column p0, p1… per parameter of
        `slugs`, the highest value of each per (dataset, building, space,
        study, time). A dataset is in one study: grouping by it splits no
        row. A row with no space is one of its building: two buildings do
        not pair. At an hourly grain, the scan reads only the datasets that
        measure one of `pairs` (all pairs of `slugs` by default) together,
        and of those only `datasets` if given."""
        fact = Fact(grain)
        columns = [
            func.max(fact.value).filter(fact.c.parameter == slug).label(f"p{i}")
            for i, slug in enumerate(slugs)
        ]
        keys = (
            fact.c.dataset_id,
            fact.c.building_id,
            fact.c.space_id,
            fact.c.study_id,
            fact.time,
        )
        pivot = select(*keys[:4], fact.time.label("time"), *columns)
        pivot = fact.where(pivot, query, filter, slugs)
        if grain in HOURLY_PAIRS and len(slugs) > 1:
            pairs = pairs if pairs is not None else list(combinations(slugs, 2))
            measured = set().union(*(await self._measured(pairs)).values())
            if datasets is not None:
                measured &= set(datasets)
            datasets = sorted(measured)
            match = bindparam("matrix_datasets", datasets, expanding=True, unique=True)
            pivot = pivot.where(fact.c.dataset_id.in_(match.render_literal_execute()))
        return pivot.group_by(*keys)

    async def _measured(self, pairs: list[Pair]) -> dict[Pair, set[int]]:
        """The pairs with sums in `explore_pair_month`, each with the
        datasets that measure it."""
        measured: dict[Pair, set[int]] = defaultdict(set)
        if not pairs:
            return measured
        t = explore_pair_month
        statement = (
            select(t.c.a, t.c.b, t.c.dataset_id)
            .where(tuple_(t.c.a, t.c.b).in_(pairs))
            .distinct()
        )
        for a, b, dataset in (await self.session.exec(statement)).all():
            measured[(a, b)].add(dataset)
        return measured

    async def _buckets(self, pairs: list[Pair], cells: dict[Pair, Cell]):
        """The buckets of the matrix, in the order of the pairs. A cell keeps
        its r below the minimum sample size: the minimum applies here."""
        buckets = {}
        studies = {}
        for pair in pairs:
            cell = cells[pair]
            reached = enough(cell.n, cell.n_spaces)
            buckets[pair] = Bucket(
                key=list(pair),
                n=cell.n,
                n_spaces=cell.n_spaces,
                enough=reached,
                fit=Fit(
                    slope=None,
                    intercept=None,
                    r2=None,
                    r=cell.r if reached else None,
                ),
            )
            studies[pair] = list(cell.studies)
        # a cell with no co-timed rows stays in a partial matrix (the grid
        # must be complete), but a matrix with no data at all is the empty
        # state of D3: no buckets, `available_parameters` filled
        if all(bucket.n == 0 for bucket in buckets.values()):
            return []
        await add_studies(self.session, buckets, studies, enough)
        return list(buckets.values())

    async def _partners(self, grain, query, filter) -> list[Bucket]:
        """The parameters measured with x: per parameter, the n and n_spaces
        of its matrix cell with x. The sums answer at the hourly grain over
        whole months; else one statement over the measurements, whatever the
        number of parameters."""
        if query.by:
            raise HTTPException(status_code=422, detail="partners takes no `by`")
        if answers_pearson(grain, query, filter):
            rows = await partner_rows(self.session, query.x, query, filter)
        else:
            async with heavy(self.session):
                rows = await self._partner_rows(grain, query, filter)
        return [
            Bucket(key=[slug], n=int(n), n_spaces=int(s), enough=enough(n, s))
            for slug, n, s in rows
        ]

    async def _partner_rows(self, grain, query, filter) -> list[tuple]:
        """(parameter, rows shared with x, spaces) from the measurements:
        the rows of the matrix, one per (dataset, building, space, time)."""
        x, other = Fact(grain, "x"), Fact(grain, "other")
        with_x = x.where(
            select(x.c.dataset_id, x.c.building_id, x.c.space_id, x.time.label("time")),
            query,
            filter,
            [query.x],
        )
        with_x = with_x.distinct().subquery("with_x")

        def place(table) -> list:
            # a row with no space is one of its building, as in the pivot:
            # -1 stands for none, so that the join can hash
            return [
                func.coalesce(table.c.building_id, -1),
                func.coalesce(table.c.space_id, -1),
            ]

        shared = select(
            other.c.parameter,
            other.c.dataset_id,
            other.c.building_id,
            other.c.space_id,
            other.time,
        ).join(
            with_x,
            and_(
                other.c.dataset_id == with_x.c.dataset_id,
                *(a == b for a, b in zip(place(other), place(with_x))),
                other.time == with_x.c.time,
            ),
        )
        shared = other.where(shared, query, filter, [])
        shared = shared.where(other.c.parameter != query.x).distinct().subquery()
        counts = select(
            shared.c.parameter, func.count(), func.count(shared.c.space_id.distinct())
        ).group_by(shared.c.parameter)
        return (await self.session.exec(counts)).all()

    async def _partnered(self, grain, query, filter) -> list[Bucket]:
        """The parameters measured with any other: per parameter, the rows
        of the matrix, one per (dataset, building, space, time), it shares
        with at least one. One scan for every parameter, where `partners`
        answers for one x."""
        if query.by:
            raise HTTPException(status_code=422, detail="partnered takes no `by`")
        fact = Fact(grain)
        distinct = fact.c.parameter.distinct()
        # per row measuring two parameters or more, one line per parameter
        shared = (
            select(func.unnest(func.array_agg(distinct)).label("slug"))
            .group_by(fact.c.dataset_id, fact.c.building_id, fact.c.space_id, fact.time)
            .having(func.count(distinct) > 1)
        )
        shared = fact.where(shared, query, filter, []).subquery("shared")
        counts = select(shared.c.slug, func.count()).group_by(shared.c.slug)
        rows = (await self.session.exec(counts)).all()
        return [Bucket(key=[slug], n=int(n)) for slug, n in rows]

    async def _metric_partners(self, grain, query, filter) -> list[Bucket]:
        """The parameters measured with the catalog column x: per parameter,
        the spaces with x set it was measured in, the points of its metric
        pairs. One statement, whatever the number of parameters."""
        if query.by:
            raise HTTPException(status_code=422, detail="partners takes no `by`")
        entity, attr = query.x.split(".")
        fact = Fact(space_grain(grain, query))
        spaces = select(
            fact.c.parameter, fact.c.dataset_id, fact.c.space_id, fact.c.building_id
        )
        spaces = fact.where(spaces, query, filter, [])
        spaces = spaces.where(fact.c.space_id.isnot(None)).distinct().subquery()
        metric = getattr(METRIC_MODELS[entity], attr)
        joined = spaces.join(Space, col(Space.id) == spaces.c.space_id).outerjoin(
            Building, col(Building.id) == spaces.c.building_id
        )
        counts = (
            select(
                spaces.c.parameter,
                func.count(),
                func.count(spaces.c.space_id.distinct()),
            )
            .select_from(joined)
            .where(col(metric).isnot(None))
            .group_by(spaces.c.parameter)
        )
        rows = (await self.session.exec(counts)).all()
        # one point per space, as in the metric pairs
        return [
            Bucket(key=[slug], n=int(n), n_spaces=int(s), enough=s >= MIN_SPACES)
            for slug, n, s in rows
        ]

    def _ranked(self, pivot, pairs: list[tuple[int, int]]):
        """Spearman: per pair, rank both parameters within the rows where
        both are present (`average_rank`) and correlate the ranks. The pool
        ranks over every row of the pair, a study over its own rows: four
        sorts per pair. Per pair, one (i, j, grouping, study_id, n, n_spaces,
        r) row for the pool (grouping 1, no study), then one per study."""
        study = pivot.c.study_id
        cells = []
        for i, j in pairs:
            a, b = pivot.c[f"p{i}"], pivot.c[f"p{j}"]
            ranked = (
                select(
                    pivot.c.space_id,
                    study,
                    average_rank(a).label("a"),
                    average_rank(b).label("b"),
                    average_rank(a, study).label("study_a"),
                    average_rank(b, study).label("study_b"),
                )
                .where(a.isnot(None), b.isnot(None))
                .subquery()
            )
            pooled_row = func.grouping(ranked.c.study_id)
            cells.append(
                select(
                    literal(i),
                    literal(j),
                    pooled_row,
                    ranked.c.study_id,
                    func.count(),
                    func.count(ranked.c.space_id.distinct()),
                    case(
                        (pooled_row == 1, func.corr(ranked.c.a, ranked.c.b)),
                        else_=func.corr(ranked.c.study_a, ranked.c.study_b),
                    ),
                )
                .select_from(ranked)
                .group_by(by_study([], ranked.c.study_id))
            )
        return union_all(*cells)


def space_grain(grain: str, query: ExploreQuery) -> str:
    """The table a per-space query reads. The weighted mean of the daily rows
    equals the one of the hourly rows, and a range of whole days selects the
    same readings in both: hour reads day, 24 times fewer rows. In the same
    way, a range of whole months reads month, about 30 times fewer rows than
    day. Raw stays raw, as its qualifier filter has no aggregate."""
    if grain not in ("hour", "day"):
        return grain
    return "month" if whole_months(query) else "day"


def attr_of(spec) -> str:
    """Catalog column behind a space/building dimension (its filter path)."""
    return spec.filter_path.split(".", 1)[1]
