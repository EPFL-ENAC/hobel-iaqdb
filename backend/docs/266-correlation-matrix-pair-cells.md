---
status: accepted
issue: 266
last_updated: 2026-12-16
summary: The multi-pollutant correlation matrix took about 30 s for 5 parameters with Spearman, because each new selection computed every pair again. The server now stores per-month sums for Pearson and exact cells for Spearman, by pair. A Pearson matrix comes from the sums for any filter. A Spearman matrix reads its stored cells and computes only the new pairs. A background job fills the unfiltered Spearman cells after each data change. The Custom Pair chart uses the same rows as the matrix. Its fit and its partners come from the sums, and its dots come from a stored sample of each pair. A background job builds these samples, so a change of a menu of the chart does not wait for one.
---

# Fast multi-pollutant correlation matrix

Issue #266. The Explore page shows a matrix of the correlation (r) of each pair of the selected parameters. The user picks Pearson or Spearman, a correlation of ranks. This plan makes the matrix fast, and then the Custom Pair chart (`agg=pairs` and `agg=partners`). Pearson is the faster method, so the matrix and the Custom Pair chart open on Pearson. Before this change, they opened on Spearman.

## Problem

On the local database, a matrix of 5 parameters with Spearman took about 30 s. The request did two things:

1. It pivoted `measurement_hour` to one column per parameter, per dataset, space and hour: 4.4 s for 5 parameters.
2. It ranked each pair of parameters with window sorts: 3 to 4 s per pair, and 10 pairs for 5 parameters.

The response cache (`explore_cache`) is keyed by the full list of parameters. When the user added a sixth parameter, the server computed all 15 pairs again, not the 5 new ones.

## Decision

The user chose exact values, stored per pair.

Pearson's r is a function of five sums: n, Σx, Σy, Σx², Σy² and Σxy. Sums add up, so stored sums per pair, dataset, space and month give the Pearson r of any union of rows. A filter on study, building, space, dataset or a period of whole months is such a union.

Spearman's r depends on the ranks of the rows inside the filtered data. A sum cannot give it. The server stores exact Spearman cells per scope. A scope is the filter, the period, the qualifier and the grain of a request, without its parameters. A matrix with one more parameter then reads the cells it shares with the last one and computes the new pairs only.

## Tables

The migration `5e1c9a7d3b20` creates three tables.

1. `explore_pair_month` holds one row per pair of parameters (a < b in code-point order), dataset, study, building, space and month. The row holds the count of co-timed hours and the five sums, as NUMERIC. NUMERIC is exact, so a constant variable gives no r, as `corr()` does. On the local data the table has about 100,000 rows.
2. `explore_pair_build` holds the datasets that `explore_pair_month` covers, with their `load_finished_at` at the build.
3. `explore_matrix_cell` holds one cell per scope, method and pair: n, the number of spaces, r, and the same values for each study. A cell is valid at one catalog version and one code version, as a row of `explore_cache`.

A cell stores r below the minimum sample size too. On each read, the route applies `MIN_PAIRS` and `MIN_SPACES`.

## Pair rule

The matrix keeps one value per dataset, building, space, hour and parameter. If several instruments measure it, the value is their highest mean. Before this plan, the pivot grouped by dataset, space and hour only. Rows with no space in two buildings of one dataset were then paired. The pivot now groups by building too, as the sums do. This changes some cells of datasets that have readings with no space.

## Flow of a request

1. A Pearson matrix at hour grain can use the sums. The period must start and end on a month, and the filter must have no instrument criteria. If so, the route adds the sums in one statement (`pair_moments.pearson_cells`), with no heavy slot.
2. Else the route reads the cells of the scope from `explore_matrix_cell`. For a Spearman matrix of one study over the whole period, it reads the study entries of the unfiltered cells.
3. A pair with no row in `explore_pair_month` is measured together nowhere. Its cell is empty at once.
4. The route computes the other missing pairs in one heavy slot (`RelationshipService.compute_cells`), stores them and commits. The scan reads only the parameters of these pairs and only the datasets that measure them together.

## Upkeep

`MeasurementService.refresh_all()` refreshes the continuous aggregates, then calls `PairMomentService.sync()`. The sync builds the sums again for each dataset that has no build row, that is still in a load, or whose `load_finished_at` changed. Each dataset builds in its own transaction. A single load, `refresh_and_bump` and the bulk data upload all call `refresh_all()`.

The warm-up job (`warmup.py`) runs three fills after the response cache, with the rest of its budget: `fill_pools`, then `fill_matrix_cells`, then `fill_split_cells`. The pools go first, because every Custom Pair chart reads the pool of its pair, with either method. `fill_matrix_cells` drops the stale cells. Then it computes the missing unfiltered Spearman cells, one pair per transaction. The pairs measured in the most spaces go first. The next check of the job goes on where the last one stopped. If the catalog version changes, the job stops.

The code version of a cell or a pool is a hash of the files that compute it (`matrix_cells.CELL_FILES`). A deploy that does not change them keeps the cells and the pools. A deploy that changes one of them makes them all stale, and the job computes them again.

## Measured results

See the table below, measured on the local data of 2026-12-10 (213 datasets). Each time is one call of `RelationshipService.query`, without the response cache. Before this change, 5 pollutants with Spearman took about 30 s for every new selection.

The migration builds the sums of the 213 datasets in 1 min 43 s. The sums table then holds 99,687 rows.

| Request | Pollutants | Filter | Time |
| --- | --- | --- | --- |
| Pearson | 5 | none | 0.05 s |
| Pearson | 10 | none | 0.06 s |
| Pearson | 5 | country US | 0.02 s |
| Pearson | 10 | country US | 0.02 s |
| Pearson | 5 or 10 | one study | 0.02 s |
| Spearman, first time | 5 | none | 27.65 s |
| Spearman, one pollutant added | 6 | none | 6.75 s |
| Spearman, stored | 6 | none | 0.04 s |
| Spearman, first time | 5 | country US | 7.34 s |
| Spearman, one pollutant added | 6 | country US | 2.86 s |
| Spearman, stored | 6 | country US | 0.01 s |
| Spearman, unfiltered cells stored | 5 or 6 | one study | 0.01 to 0.22 s |

The first unfiltered Spearman time is the cost that the fill job pays in the background, one pair at a time. After the fill, an unfiltered or one-study Spearman matrix is read from stored cells.

In one timing run, the 5-pollutant country Spearman request lost its database connection. The same request alone then passed in 9.0 s. The cause is not known. The live path for missing pairs keeps the statement shape of the code before this change: one statement for all missing pairs.

## Tests

`tests/test_matrix_cells.py` covers these cases:

1. The Pearson sums give the same cells as the live computation. The test uses six filters: none, a country, one study, a space type, a time resolution and whole months.
2. A constant variable gives no r.
3. A new parameter computes its new pairs only, and a data change computes them again.
4. A Pearson matrix reads the sums, but an instrument filter or a period of whole days computes the cells.
5. After the fill job, a Spearman matrix of one study and the unfiltered matrix compute nothing.
6. A load builds the sums of its dataset only, and a deleted space takes its sums with it.

`tests/test_pair_points.py` covers the Custom Pair chart:

1. The fit and the partners from the sums equal those from the measurements. The test uses no split, the reversed pair, two splits, a country, a period of whole months and a study.
2. A Spearman chart with no split reads the matrix cell of the pair.
3. A pool is built once, serves splits, filters and the reversed pair, and is built again after a data change.
4. A sampled pool gives the same dots on each request.
5. A thin pool, for one bucket or for all, gives the dots of the measurements, from the datasets of the thin buckets only.
6. An instrument filter reads the measurements, and an instrument split returns 422.
7. The fill job builds the pool of each pair once. A chart then builds no pool and reads no measurement for its dots. A data change makes the job build the pools again.
8. One Spearman split stores the cells of the other splits of the menu and the cell of the pair. Over the row bound, it stores only its own cells.
9. The row bound counts the rows of the filter.

## Custom Pair chart

The Custom Pair chart draws y against x as dots, with a fit line, n and r. Its Y menu lists the partners of x: the parameters measured at the same time and place as x. Before this change, each request scanned the measurements. On the local data, a partners request took 5 to 7 s, a fit 0.8 to 2.2 s with Pearson and up to 8 s with Spearman, and the sample of dots 0.6 to 2.5 s.

### Pair rule of the chart

The user chose the rows of the matrix for the chart too. The chart used to pair each instrument with each instrument in a space. It now keeps one value per dataset, building, space, hour and parameter, the highest of the instruments, and it includes rows with no space. A pair then has the n and r of its matrix cell. This changes some values: for air temperature and relative humidity, r went from −0.112 to −0.058. The `partners` and `partnered` counts follow the same rule.

These requests changed with the rule:

1. A split of the pair chart by an instrument dimension (`instrument_grade`, `placement`) returns 422, because the rows have no instrument.
2. At the raw grain, two readings pair when they share the dataset, building, space and time. The instrument does not have to match.

The download of pairs (`api/services/download_relationships.py`) still pairs each instrument with each instrument. It did not change.

### Fit and partners from the sums

The least-squares line of y on x is also a function of the five sums (`pair_moments.least_squares`). The route reads the fit from `explore_pair_month` when all these conditions are true:

1. The grain is hour, and x and y are two different parameters.
2. The period starts and ends on a month, and the filter has no instrument criteria.
3. Each split is a catalog dimension: study, building, space or dataset.
4. The method is Pearson, or the chart has no split.

A Spearman chart with no split takes the r of the matrix cell of the pair, stored or computed and stored. A Spearman chart with a split ranks inside each bucket, so it reads the measurements. The partners of x come from the sums in one statement (`pair_moments.partner_rows`) under conditions 1 and 2.

### Pool of dots

A chart shows at most 2,000 dots (SAMPLE). The migration `b1b61b1a7b08` creates two tables for them:

1. `explore_pair_point` holds the pool of each pair: about 20,000 hourly rows (POOL) with their dataset, study, building, space, hour, x and y. A row is in the pool when a hash of its dataset, building, space and hour is a multiple of `step`. Any filter or split then keeps the same share of its rows.
2. `explore_pair_pool` holds the step of each pool and the catalog and code versions it is valid for.

A pool is built from the measurements, in one heavy slot. The warm-up job builds the pool of each pair (`warmup.fill_pools`) and deletes the pools of an old catalog or code version. A chart that finds no pool builds it first (`RelationshipService.ensure_pool`). Each chart of the pair picks its dots from the pool, whatever its filter or split.

A small bucket has few rows in the pool. If the pool holds fewer than 500 rows of a bucket (POOL_MIN), or fewer than the bucket's own count, that bucket reads its dots from the measurements. The other buckets keep the dots of the pool. The scan for the thin buckets reads only their datasets (`pair_points.thin_datasets`).

### Measured results of the chart

See the table below, measured on the local data of 2026-12-10. Each time is one call of `RelationshipService.query`, without the response cache.

| Request | Pair | Time |
| --- | --- | --- |
| partners of x | co2 | 0.03 s |
| partners of x, country US | co2 | 0.02 s |
| Pearson, first view of the pair | co2, pm2_5 | 0.97 s |
| Pearson, first view of the pair | temperature, humidity | 1.78 s |
| Pearson, pool stored | either | 0.02 s |
| Pearson, country US | either | 0.02 to 0.03 s |
| Pearson, split by building type | co2, pm2_5 | 0.08 s |
| Pearson, split by building type | temperature, humidity | 0.12 s |
| Spearman, cell not stored | temperature, humidity | 7.61 s |
| Spearman, cell stored | either | 0.02 s |
| Spearman, split by building type | temperature, humidity | 8.45 s |

The first view of a pair pays for its pool once per data version. A Spearman chart with no split is fast once the fill job stored the unfiltered cell of the pair. A Spearman chart with a split still ranks the measurements. Before the per-bucket fallback, a split by building type sent every bucket to the measurements because of its smallest bucket: 1.5 s and 4.5 s for the two Pearson rows above.

The `partnered` request still scans the measurements: 5.4 s. The chart sends it only when the first x parameter has no partner.

### Menu changes of the chart

Added on 2026-12-16. The chart was slow when the user changed one of its menus. There were three causes:

1. A change of the X or Y menu shows a new pair. The first chart of each pair built the pool of the pair: 0.5 to 5.0 s.
2. A Spearman chart with a filter scanned the measurements again for each choice of the Split menu: 1.3 to 8.4 s for each choice.
3. The chart waited 300 ms before each request. After a change of X, it also waited for the partners of x.

These changes remove the waits:

1. The warm-up job builds the pools (`warmup.fill_pools`), one pair per transaction. The pairs measured in the most spaces go first. On the local data, the job built 454 pools in 151 s.
2. A Spearman chart with a split reads the stored cell of each bucket (`RelationshipService._split_r`). The fill job stores these cells for the unfiltered pairs (`warmup.fill_split_cells`). If a split has no stored cells, the request scans the pair once. That scan now also gives the cells of the other splits of the menu and the cell of the pair with no split. The request stores them all, so the next choice of the Split menu reads its cells.
3. The extra cells cost no scan only when pandas ranks the rows. Over 300,000 rows (`MAX_RANKED_ROWS`), Postgres ranks them with one scan for each split, so the request computes only its own split. The bound now counts the rows of the filter (`RelationshipService._pair_frame`). Before this change, it counted all the rows of the pair, so the 21 largest pairs always ranked in Postgres.
4. `PairFigure.vue` sends its request at once after one change. A change that follows another within 300 ms waits for 300 ms of quiet. After a change of X, the chart request and the partners request start together, because the X menu lists only the partners of y.

See the table below, measured on the local data of 2026-12-16 with all pools built. Each time is one call of `RelationshipService.query`, without the response cache. The Spearman rows show four choices of the Split menu in sequence, with a filter on two countries: building type, ventilation, ventilation type, then no split.

| Request | Pair | Before | After |
| --- | --- | --- | --- |
| Pearson, first view of the pair | co2, pm2_5 | 2.80 s | 0.02 to 0.41 s |
| Pearson, first view of the pair | co2, humidity | 4.73 s | 0.02 to 0.06 s |
| Pearson, first view of the pair | temperature, humidity | 5.02 s | 0.02 s |
| Spearman, four splits, filter | co2, pm2_5 | a scan for each choice | 1.86 s, then 0.02 to 0.04 s |
| Spearman, four splits, filter | pm10, humidity | a scan for each choice | 1.33 s, then 0.01 to 0.04 s |
| Spearman, four splits, filter, over the row bound | co2, humidity | 1.7 to 2.4 s for each choice | no change |

Two cases still wait. The first Spearman chart of a filter scans the pair once. A pair with more than 300,000 rows in the filter scans for each choice of the Split menu.

## Files

- `api/models/measurement.py`: the five tables.
- `migrations/versions/2026_12_10_1200-5e1c9a7d3b20_explore_pair_tables.py`
- `migrations/versions/2026_12_10_1600-b1b61b1a7b08_explore_pair_points.py`
- `api/services/explore/pair_moments.py`: the sums, the Pearson cells, and the fit and partners of the pair chart.
- `api/services/explore/pair_points.py`: the pools of dots.
- `api/services/explore/matrix_cells.py`: the stored cells and their scope.
- `api/services/explore/relationships.py`: the matrix, pairs and partners routes.
- `api/services/explore/warmup.py`: the fill job.
- `api/services/explore/filters.py`: `canonical_filter` and `apply_id_filter`.
- `api/services/measurement.py`: the sync after the refresh.
