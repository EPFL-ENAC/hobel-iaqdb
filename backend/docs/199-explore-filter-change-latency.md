---
status: accepted
issue: 199
last_updated: 2026-12-16
summary: After a filter change, the Explore page sent 77 requests and some waited 5 to 21 s. Phases 0 to 4 shipped on 2026-12-03. The page reloads the chapter in view only, the server stops aborted work, and the hour-grain statistics and the metric pairs read two small views. Chapters 1 to 3 now compute each request in about 300 ms or less, with five sample requests as the exception. Chapter 4 waits for phase 5 and the instrument rule. Phase 7 (2026-12-16) adds day bins for PM2.5 and PM10: their day-grain statistics and exceedance take 40 to 190 ms instead of 0.8 to 2.1 s.
---

# Explore latency after a filter change

Issue #199, second part. The plan `199-explore-load-performance.md` made the default Explore page fast with a shared cache and a warm-up job. A filter change makes new cache keys, so each request computes again. This plan finds why these requests are slow and gives a strategy in phases. The target is 300 ms.

## Status on 2026-12-03

- Phases 0 to 4 shipped. Each phase section tells under "Delivered" where the code differs from the plan.
- Phase 5 is done by plan 266 (`266-correlation-matrix-pair-cells.md`), with stored sums, cells and pools in place of the rank bins. Open decision 3 is closed: the pair chart keeps the highest value of the instruments, as the matrix does.
- Phase 6 did not start. HTTP/2 is a change of the ingress, in the configuration repository of the cluster, not in this repository.
- The section "Measured results" gives the times after phase 4, and the section "Open items" lists the requests that still miss the target.

## Problem

On 2026-12-03, a filter change made the Explore page slow. In the browser, filtered requests took 5 to 21 s. One session sent 395 requests, and the last one finished after 42 s. The user had clicked Apply several times.

## Measurement

The measurements ran on 2026-12-03 on the local development stack of plan 199:

- Data: `measurement` holds 246 million rows. `measurement_hour` holds 8.86 million rows (3476 MB), and `measurement_day` holds 605 000 rows (234 MB).
- Backend: one uvicorn process. `HEAVY_QUERIES` is 2, so 2 heavy queries run at the same time. The others wait for a slot.
- Filter: the country GB, with an unused key that misses every cache.

A script sent the requests of one filter change, first one after the other, then all at the same time. The list of requests comes from the frontend code.

### Requests of one filter change

When all four chapters are on the page, one click on Apply sends 77 requests:

| Part of the page | Requests |
| --- | --- |
| Hero | 3 |
| Filter bar | 2 |
| Chapter 1, the data | 14 |
| Chapter 2 | 1 |
| Chapter 3, the reference | 25 |
| Chapter 4, the relationships | 32 |

Twelve of the 77 requests take a heavy slot. A figure sends its requests in up to four rounds, because each round needs the answer of the round before.

| Request | Heavy slot | Alone | All at the same time |
| --- | --- | --- | --- |
| Pair chart, CO2 and PM2.5, Spearman | yes | 7.7 s | |
| CO2 partners | yes | 1.9 to 3.7 s | 14.7 s |
| Spearman matrix of 5 parameters | yes | 3.4 s | |
| PM2.5 partners | yes | 1.9 s | |
| 8 statistics and exceedance requests at hour grain | yes | 0.16 to 0.7 s each | 5.6 to 12.8 s each |
| 8 metric pairs | no | up to 0.55 s each | |
| 8 metric partners | no | up to 0.37 s each | |
| Statistics at day grain | no | 130 to 166 ms | |
| The other requests | no | 25 to 170 ms | |
| All 77 requests | | | 21.5 s |

The light requests at hour grain take less than 0.7 s alone. In the burst they wait 5.6 to 12.8 s for a heavy slot, behind the pair chart and the partners.

### Aborted requests

When a figure sends a new request, the browser aborts its old request. The server does not stop. In a test, the client aborted a request, and its query ran on in Postgres for 4.5 s or more. If the client goes away, Starlette and uvicorn do not cancel the handler.

So each click on Apply adds a full set of work. Three clicks in a row give three sets of heavy queries on the same 2 slots. This explains the 395 requests and the 42 s.

### Filter in the query

The filter goes into the query as `building_id IN (SELECT id FROM building WHERE ...)`. With this form, Postgres reads every CO2 row and does not use the index on `building_id`. With a literal list of ids, the same statistics query took 130 ms instead of 259 ms.

### Prototypes of summary tables

Three prototypes ran on the same data, with the filter GB:

| Prototype | Today | With the summary |
| --- | --- | --- |
| Hour-grain statistics and exceedance from bin counts, CO2 bins of 10 ppm | 157 to 706 ms | 20 to 58 ms, percentiles within 7 ppm |
| Spearman r from binned ranks, 64 bins for each parameter | 3.4 s for 10 pairs | 2 to 64 ms for each pair, r within 0.007 |
| Partners and Pearson from a pair table, plan 199 | 1.9 to 3.7 s | 72 ms for partners, 14 ms for the Pearson matrix |

## Causes

1. The server computes aborted requests to the end. Several clicks on Apply pile up work.
2. Every figure that the page mounted reloads after a filter change, also off screen. If a chapter comes near the view, the page mounts it. The chapter then stays mounted.
3. Twelve requests share 2 heavy slots. Light requests at hour grain wait behind the pair chart and the partners.
4. The browser opens at most 6 HTTP/1.1 connections to one host. A slow request holds one of them. The figures that send in rounds wait for each round.
5. The queries read too many rows. The filter subquery blocks the index. Partners sort 1 million rows. The percentiles at hour grain sort all hourly rows of the filter.

## Targets

These targets are for a cold cache after one filter change, on the local stack of the section "Measurement":

- Each request alone takes less than 300 ms of server time. The `compute` value of the `Server-Timing` header gives this time.
- In the burst of the visible chapter, 95 percent of the requests finish in less than 300 ms, and none takes more than 1 s.
- A second click on Apply adds no server work for the requests of the first click.

Some requests keep the live query after phase 5: raw grain, a threshold that is not on a bin edge, and dimensions that need hours, such as `hour_of_day`. For these, the target is 2 s.

## Strategy

The plan uses four means, in this order:

1. The frontend sends fewer requests. Only the visible chapter reloads.
2. The server stops work that no client waits for.
3. The heavy requests read summary rows instead of hourly rows.
4. Production uses HTTP/2, so the 6-connection limit goes away.

Phases 1 and 2 change no result. Phases 3 and 5 give approximate results for percentiles and for Spearman r. The section "Open decisions" lists what the team must decide.

## Phases

### Phase 0, the benchmark

1. Update `api/scripts/explore_requests.txt` to the 77 requests of today.
2. Add a `--filter` option to `api/scripts/explore_bench.py`. It takes a set of filters: one country, two countries, a space type, a year range and an instrument filter.
3. Add a mode that clicks Apply three times, 300 ms apart, and aborts the requests of the earlier clicks.
4. Report the 50th percentile, the 95th percentile and the maximum. Report the `compute` time of `Server-Timing` for each request.

Delivered. `explore_bench.py` has the options `--filter` (none, country, countries, space-type, years, instrument), `--chapter`, `--clicks` with `--gap`, `--mode page` or `--mode seq`, `--cold` and `--connections`. The requests file holds 3 boot lines and 77 lines for a filter change. Two pairs of these lines are alternates: a run sends the `[coverage]` line or the `[daycount]` line of a pair, depending on the filter. So one run of the whole page sends 75 requests.

### Phase 1, the frontend sends fewer requests

- A figure off screen does not reload on `notifyUpdate`. It marks itself as stale. When its chapter comes into view, the figure reloads. `ExploreChapter.vue` keeps the visible state of the chapter, not only `shown`.
- The figures that send in rounds get a generation number. If a newer refresh started, the round stops after its next `await`. The places are `GroupFigure.vue:204-205`, `DistributionFigure.vue:145-147` and `PatternFigure.vue:263-264`.
- The live count of the filter dialog waits 300 ms after the last change of the draft before it sends a request (`FilterDialog.vue:144-158`).

Expected result: one click on Apply sends the 5 requests of the hero and the filter bar, plus the requests of the visible chapter. This gives 6 to 37 requests instead of 77.

Delivered as planned, in `composables/useFilterUpdates.ts`:

- `onFiltersApplied` runs the reload of a figure after `notifyUpdate`. A figure can be in a chapter more than one screen away from the view. Then it marks itself stale. If the chapter comes back, the figure reloads. `ExploreChapter.vue` provides this visible state.
- `useLatestRun` gives each refresh a generation number. Seven figures send in rounds and use it: `GroupFigure`, `DistributionFigure`, `PatternFigure`, `ExceedanceFigure`, `CorrelationFigure`, `PairFigure` and `RelationshipFigure`.
- The live count of `FilterDialog.vue` waits 300 ms after the last edit of the draft. The applied filters count at once.

With the hero and the filter bar, one click on Apply now sends 6 requests for chapter 2 and 35 for chapter 4.

### Phase 2, the server stops work that no client waits for

- Cancel on disconnect. In `respond()` of `api/services/explore/cache.py`, the computation runs as a task. The route watches `request.is_disconnected()`. The route counts the waiters for each cache key. If no client waits, the route cancels the task. The cancel of an `await` in asyncpg sends a cancel request to Postgres. The session rolls back and goes back to the pool.
- If its client goes away, a request that waits for a heavy slot leaves the queue. This comes from the cancel of the task.
- The warm-up job of plan 199 does not go through `respond()`, so a cancel never stops it.
- Filter as id lists. `apply_fact_filter` in `api/services/explore/filters.py` first resolves the criteria of each entity to a list of ids. The query then uses `column = ANY(:ids)`. The id lists go into the memory cache, under the filter and the catalog version. If a list is empty, the route returns an empty result at once.

Expected result: a second click on Apply stops the work of the first click. Statistics queries take about half the time.

Delivered, with these differences:

- Cancel. `unless_gone()` in `cache.py` runs the computation as a task. A second task reads the messages of the request until `http.disconnect`. `cache.waiting` holds the tasks in line for the lock of each cache slot. If the client leaves, the route cancels the task and answers 499. Other requests can wait in line for the computation. Then the computation goes on until the last of them leaves the line. A request in line whose client leaves is cancelled at once.
- Literal ids. The ids go into the statement as a literal list, `IN (7, 8, ...)`, not as a bound array. With a bound array, the plan of a prepared statement does not see the ids.
- Large filters. If a block matches more than `MAX_LITERAL_IDS` (2000) rows, it stays a subquery. Such a filter keeps most rows, so the index does not help.
- No memory cache of the ids. The read of the ids takes 1 to 4 ms.
- No shortcut for an empty list. The statement with an empty list returns no rows.
- Tables without id indexes. Only `measurement`, `measurement_hour` and `measurement_day` have an index on the id columns. The views of phases 3 and 4 have none, so they get the subquery (`WITHOUT_ID_INDEXES` in `tables.py`). On these views, the 1822 ids of the US and CH filter added 40 to 70 ms of planning. The statement on `measurement_hour_bin` also ran slower, 52 ms against 30 ms.

On `measurement_day`, the two forms cost about the same: 190 to 240 ms for the literal list and 195 to 218 ms for the subquery, planning included.

### Phase 3, bin tables for statistics and exceedance at hour grain

Today, `stats` at hour grain sorts the hourly means of `measurement_hour` for its percentiles. `exceedance` counts the hourly means above the threshold. Two new tables give the same results from fewer rows:

- `measurement_hour_month`: for each dataset, space, building, parameter and month, the count, the sum, the sum of squares, the minimum and the maximum of the hourly means.
- `measurement_hour_bin`: for each dataset, space, building, parameter, month and bin, the count of hourly means in the bin. A bin is the half-open interval `(lower, upper]`.

Each parameter gets a bin width. The reference levels of `data/benchmarks.csv` are on bin edges. For CO2, the width is 10 ppm, and 1200 ppm is an edge. Values above the last edge go into one open bin.

A percentile comes from the bin that holds its rank, with linear interpolation inside the bin. An exceedance at a bin edge is exact, because it is a sum of bin counts.

If all of these are true, the route uses the bin tables:

- The grain is `hour`.
- Each dimension of `by` comes from the catalog or from the month. The month gives `year`, `month_of_year`, `season` and `season_year`.
- The threshold is on a bin edge.
- The filter does not cut a month.

In all other cases, the route uses the live query of today.

`MeasurementService.refresh_all()` refreshes the two tables after the continuous aggregates. Thus `refresh_and_bump` and the data upload refresh them. The size of the tables is an estimate of 1 to 2 million rows. The first step of this phase measures the size and the time of the refresh.

Expected result: 20 to 58 ms instead of 157 to 706 ms. These requests no longer take a heavy slot.

Delivered as one view, not two tables. `measurement_hour_bin` is a continuous aggregate, a view that TimescaleDB refreshes from `measurement_hour`. The code is in `api/services/explore/bins.py` and `measurements.py`.

- A row holds one series, month and bin. A series is a dataset, study, building, space, instrument and parameter. The row has the count of hourly means and the readings behind them. It also has three sums (mean times readings, mean, mean squared) and the lowest and the highest mean. The mean and the standard deviation come from the sums over the bins, so the second table of the plan is not necessary.
- The widths are 10 ppm for CO2 and 1 for TVOC (`BIN_WIDTHS` in `tables.py`, and a copy in the migration). The other parameters keep the live query.
- Bin k holds the means in `(k * width, (k + 1) * width]`, as `ceil(mean / width) - 1` in float8. The bins have no upper limit, so there is no open bin.
- `first_bin_above` takes the bin of the next float above the threshold, through `math.nextafter`. If this bin differs from the bin of the threshold, the threshold is on an edge.
- A percentile follows `percentile_cont`. Inside a bin, the rank goes on a straight line from the lowest to the highest mean. The result is exact at the ends of a bin and within one width inside it.
- The sample counts (datasets, buildings, spaces) come from `measurement_month` of phase 4. That view has the same series and months, and 54 268 rows against 404 755.
- The bin path takes no heavy slot.

If all of these are true, the route uses the view:

- The grain is `hour`, and the agg is `stats` or `exceedance`.
- All parameters of the query have the same width.
- The time dimensions of `by` are `year`, `month`, `month_of_year`, `season` or `season_year` only.
- `from` and `to` are on the first day of a month (`whole_months`). The frontend sends whole years, so the usual filters meet this.
- For `exceedance`, the threshold is on an edge.

The migration creates the view without data, then fills it outside the transaction. On the development database, the view holds 404 755 rows and 62 MB, and a full refresh takes 13 s. `refresh_all()` refreshes it after `measurement_hour`.

### Phase 4, a monthly table for the metric pairs and partners

This is phase 3 of plan 199. `measurement_month` holds the count and the sum for each dataset, space, parameter and month. The 8 metric pairs and the 8 metric partners read it instead of `measurement_day`. Today they take 0.37 to 0.55 s. The estimate is less than 50 ms.

Delivered. `measurement_month` is a continuous aggregate on `measurement_day`, with the same columns: the readings, the mean weighted by the readings, the minimum and the maximum. A row holds one series and month. If the grain is `hour` or `day`, and `from` and `to` are on the first day of a month, `relationships.space_grain` reads this view. Otherwise, it reads `measurement_day`. The bin path of phase 3 reads its sample counts here too. `refresh_all()` refreshes this view before `measurement_hour_bin`, so this view always has the series of the bin view. If a group still has no row here, its sample is empty and the charts hide it. On the development database, the view holds 54 268 rows and 12 MB, and a full refresh takes 3.7 s.

### Phase 5, a pair table and rank bins for the relationships chapter

- `explore_pair_month` has one row for each dataset, space, study, pair of parameters and month. The row holds the count of shared hours and the sums of x, y, x², y² and xy. Pearson r, the slope, the intercept and r² come from these sums. The partners of x come from the same table. This is the prototype of plan 199.
- `explore_pair_bin` holds, for each dataset, space, study, pair of parameters, month, x bin and y bin, the count of shared hours. The bins are 64 global quantiles of each parameter. Spearman r comes from the mid-ranks of the bins under the filter, with a weighted Pearson of the ranks. The matrix and the pair chart use it, pooled and for each study.
- The dots of the pair chart come from a stored sample of shared hours, with their dataset, space, building and study. If the filter leaves fewer dots than the quota of the chart and more rows exist, the route uses the live query.

Before this phase, the team must take open decision 3 of plan 199. Today `_matrix` keeps the maximum of several instruments in one space and hour, and `_pairs` pairs each instrument with each instrument. A table can hold one rule only.

The first step of this phase measures the size of the tables for all pairs of parameters that share a dataset.

Expected result, an estimate: 50 to 300 ms for the 10 pairs of the Spearman matrix, and less than 100 ms for the partners and the pair chart. No relationship request then takes a heavy slot, except the live fallbacks.

Not started on 2026-12-03. It waits for open decision 3.

On 2026-12-10, plan `266-correlation-matrix-pair-cells.md` took the matrix part of this phase. It stores `explore_pair_month` for Pearson and exact Spearman cells by scope, in place of the rank bins. The same plan then took the pair chart and the partners: they use the rows of the matrix, read the fit and the partners from the sums, and pick their dots from a stored pool of each pair. Open decision 3 is closed: the pair chart keeps the highest value of the instruments.

### Phase 6, connections and guards

- HTTP/2 at the ingress of the cluster. The browser then sends all requests on one connection. In development, the frontend calls uvicorn directly, and uvicorn has no HTTP/2. So the local benchmark stays on HTTP/1.1.
- The test of `--timeout-keep-alive=0` that plan 199 left open in phase 5.
- A `statement_timeout` on the request path, not on the warm-up. A query over the limit returns an error, and the figure says that the chart takes too long under these filters. This guard comes after phase 5 only. Before that, a cold Spearman matrix on all data takes 36 s, and the guard breaks the page before the warm-up ends.

Not started on 2026-12-03. The ingress is in the configuration repository of the cluster, so the HTTP/2 change needs the agreement of the team that runs the cluster.

### Phase 7, day bins for the particles

A filter change in the air quality chapter sent PM2.5 requests that took about 3 s on a deployed server. The figures are the monthly pattern, the exceedance by building segment and the distribution by group. They ask for `stats` or `exceedance` at day grain. On the development database, with the US and CH filter, these requests took 0.8 to 2.1 s. The other parameters took 50 to 210 ms at day grain, because they have fewer days.

PM2.5 has 790 081 rows in `measurement_day`, against 81 736 for CO2. The live query sorts all of them for the percentiles. It sorts them again on disk for the distinct counts of the sample.

Delivered on 2026-12-16. `measurement_day_bin` is a continuous aggregate on `measurement_day`, with the layout of `measurement_hour_bin`. A row holds one series, month and bin, with the count of daily means in the column `days`.

- The widths are 1 µg/m³ for PM2.5 and PM10 (`DAY_BIN_WIDTHS` in `tables.py`, and a copy in the migration). The other parameters keep the live query at day grain.
- The view holds 262 188 rows for PM2.5 and 7 496 rows for PM10, 39 MB in all. The view is in `CONTINUOUS_AGGREGATES` after `measurement_hour_bin`, so `refresh_all()` refreshes it.
- `measurement_day` has no samples (docs/236-non-continuous-samples.md). The live query at day grain adds the daily samples (averaging `day`). The bin path reads them in a second statement, `BinFact("day", samples=True)`, which bins them at query time. There are 3 115 daily samples of PM2.5, so this statement is fast. `_merged` adds the rows of the two statements.
- One statement on a UNION ALL of the view and the samples took 750 ms: the planner did not see the size of the view, and it chose a nested loop to `building` and a sort on disk. Two statements take 40 to 100 ms each, with a hash join.
- The sample counts come from `measurement_month` and the daily samples by month (`month_rows`), as at hour grain.
- `bins.width_for` takes the widths of the grain from `widths_of`. The other rules of phase 3 stay: whole months, month dimensions only, and a threshold on a bin edge.

Measured on the development database, one request at a time, in ms:

| Filter | PM2.5 before | PM2.5 after | PM10 after |
|---|---|---|---|
| US and CH | 850 to 2126 | 77 to 184 | 26 to 34 |
| GB | about 100 | 37 to 45 | 20 to 32 |
| None | not measured | 46 to 102 | 16 to 28 |

The percentiles are within 1 µg/m³. The exceedance is exact for a threshold on a whole number, which includes the reference levels (15 and 45 µg/m³).

A deployed server must run the migration `2026_12_16_1000-11cdc3d977f4_measurement_day_bin.py`. The new code version also clears the cache entries, so the warm-up computes them again.

## Expected results

All values with "estimate" come from the measurements and prototypes above, not from a test of the change.

| After | Requests for one Apply | Slowest request alone | All requests of the visible chapter |
| --- | --- | --- | --- |
| Today | 77 | 7.7 s | 21.5 s for the whole page |
| Phase 1 | 6 to 37 | 7.7 s | about 1 s for chapters 1 to 3, about 10 s for chapter 4, estimate |
| Phase 2 | same | 7.7 s, and a second Apply adds no work | same |
| Phase 3 | same | 7.7 s | less than 300 ms for chapters 1 to 3, estimate |
| Phase 4 | same | 7.7 s | same |
| Phase 5 | same | about 300 ms, estimate | less than 300 ms for each chapter, estimate |

## Measured results

The benchmark of phase 0 ran on 2026-12-03 after phase 4, on the stack of the section "Measurement", with a cold cache. The filters are GB, US and CH, and the years 2019 to 2021. Each run sends the requests of one chapter as the figures send them, round after round. The times are the `compute` values of `Server-Timing`, for the requests that computed.

| Filter | Chapter | Requests | Compute p95 | Compute max | Last answer |
| --- | --- | --- | --- | --- | --- |
| GB | 1 | 19 | 120 ms | 200 ms | 275 ms |
| GB | 2 | 6 | 16 ms | 16 ms | 36 ms |
| GB | 3 | 30 | 208 ms | 223 ms | 411 ms |
| GB | 4 | 35 | 2667 ms | 4626 ms | 4701 ms |
| US, CH | 1 | 19 | 109 ms | 172 ms | 208 ms |
| US, CH | 2 | 6 | 12 ms | 12 ms | 34 ms |
| US, CH | 3 | 30 | 519 ms | 608 ms | 861 ms |
| US, CH | 4 | 35 | 6718 ms | 14267 ms | 14427 ms |
| 2019 to 2021 | 1 | 19 | 127 ms | 131 ms | 174 ms |
| 2019 to 2021 | 2 | 6 | 50 ms | 50 ms | 72 ms |
| 2019 to 2021 | 3 | 30 | 267 ms | 306 ms | 386 ms |
| 2019 to 2021 | 4 | 35 | 1866 ms | 6665 ms | 6789 ms |

Other runs on the same day:

- GB, chapter 3, one request at a time: the slowest request computed in 157 ms.
- US and CH, chapter 3, one request at a time: five sample requests took 272 to 565 ms, and `dist-stats` took 226 ms. All other requests took less than 150 ms.
- US and CH, chapter 3, three clicks on Apply 300 ms apart: the server aborted 12 requests of the first clicks. The requests of the last click computed in 991 ms at p95 and 1009 ms at most.
- GB, the whole page with 6 connections: 75 requests in 5.4 s. The requests of chapter 4 took up to 5.0 s.

Before phase 4, one statement of the US and CH statistics on the bin path took 229 ms. Now the sample comes from `measurement_month`, and the views get the subquery. The statement takes 41 ms with a cached plan, and 120 to 150 ms on a new connection.

## Open items

- Sample requests. `ExceedanceFigure` sends four `exc-sample-*` requests, and `PatternFigure` sends `pattern-sample`. Each asks for `agg=stats` at day grain for all parameters, but the figures read only the key, `enough` and `meta.min_spaces`. The percentiles make these requests take 270 to 565 ms with the US and CH filter. A proposal: an agg that gives the sample only, read from `measurement_month` for whole months. For the CO2 statistics by country with the US and CH filter, the sample statement on that view takes 6 to 22 ms.
- Chapter 4. The relationship requests take up to 14.3 s. Phase 5 covers them.
- Statistics by a time dimension on the bin path. With no filter, `stats` by space type and month gives 1485 buckets. The statement takes 190 to 220 ms, and the work in Python about 170 ms. No request of the page asks for this today.

## Tests

- Bin tables: a test on the test database (TimescaleDB on port 5433) runs the bin path and the live path. The counts and the exceedance at bin edges must be equal. The percentiles must agree within one bin width. A threshold off the edges must give the live result.
- Pair table: Pearson r, the slope and the intercept must agree with the live path to a relative 1e-9. Spearman r from the rank bins must agree within 0.01.
- Cancel: a client that disconnects stops its query within 1 s. `pg_stat_activity` shows it. If two clients wait on one key and one leaves, the computation goes on for the other.
- Id lists: for each kind of filter, the id-list query and the subquery give the same result.
- Frontend: a figure off screen sends no request on `notifyUpdate`. If its chapter comes into view, it sends its requests. If a newer refresh starts, a refresh in rounds stops.
- Benchmark: the script of phase 0 runs before and after each phase.

Delivered on 2026-12-03, with 236 backend tests that pass:

- `tests/test_explore_bins.py`: the bin path against the live path on the test database, for statistics, exceedance and the sample counts. It also covers the widths of the view, the edge rule and the percentiles.
- `tests/test_explore_cache.py`: a client that leaves stops its query. A request that waits for the same slot keeps the computation, and the computation stops once every client left.
- `tests/test_stats_measurements.py`: the literal ids give the subquery result, and only the tables with id indexes get the literal list.
- `tests/test_stats_relationships.py`: the metric pairs and partners from `measurement_month` against `measurement_day`.
- Phase 7: `tests/test_explore_bins.py` runs the day bins against the live day path for PM2.5, with the daily sample of the fixture on a bin edge. It also covers the widths of `measurement_day_bin` and the day cases of `width_for`.
- The frontend tests of phase 1 are not written.

## Open decisions

1. The bin width of each parameter. A width that is too wide gives a visible error in the percentiles. A width that is too narrow makes the table large. The proposal is the display precision of each parameter. Phase 3 shipped 10 ppm for CO2 and 1 for TVOC. The other parameters keep the live query.
2. A custom threshold off the bin edges. The proposal is the live query, which is exact but slow. The other choice is the nearest edge, which is fast but approximate. Phase 3 shipped the live query.
3. The instrument rule of plan 199, open decision 3. Closed on 2026-12-10: the matrix and the pair chart keep the highest value of the instruments (plan 266).
4. A note on approximate values. Percentiles are within one bin width, and Spearman r is within 0.01. The proposal is no note, because the errors are below what the charts show. The team must make sure that this is true for each parameter.
5. The limit of the `statement_timeout` guard of phase 6.

## Risks

- Size and build time. The new tables add time to each data upload and each delete. Phases 3 and 5 measure this first.
- Drift. If the live query changes and the table does not, the two paths give different results. The parity tests catch this.
- Stale tables. The tables refresh in `refresh_all()`, before the catalog version goes up. If a refresh fails, the charts show old values until the next refresh.
- Slots. A cancelled query must free its heavy slot and its connection. The cancel test covers this.
- Old data on screen. A stale figure that comes into view shows its old chart until the reload ends. It shows the loading state of today.

## Out of scope

- The default page with an empty cache. Plan 199 covers it with the warm-up.
- Charts at raw grain. They keep the live query.
- The timestamps of the data upload, phase 6 of plan 199.

## Files

- Backend: `api/services/explore/cache.py`, `filters.py`, `facts.py`, `tables.py`, `bins.py`, `measurements.py`, `relationships.py`, `api/services/measurement.py` for `refresh_all()`, `api/scripts/explore_bench.py` and `explore_requests.txt`.
- Migrations: `2026_12_03_1200-b3e9d27a4c61_measurement_hour_bin.py`, `2026_12_03_1300-84758ea77961_measurement_month.py` and, for phase 7, `2026_12_16_1000-11cdc3d977f4_measurement_day_bin.py`.
- Frontend: `composables/useFilterUpdates.ts`, `components/explore/ExploreChapter.vue`, the figures of `components/explore/`, `components/filters/FilterDialog.vue` and `composables/useMetadataDrill.ts`.
