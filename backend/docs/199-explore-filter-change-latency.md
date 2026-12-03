---
status: draft
issue: 199
last_updated: 2026-12-03
summary: After a filter change, the Explore page sends 77 requests and some wait 5 to 21 s. The server computes aborted requests, and figures reload off screen. Twelve heavy queries share 2 slots, and the queries read every hourly row. The plan cuts the requests in the frontend, stops aborted work, and moves stats, exceedance and correlation to summary tables. The target is 300 ms for each request.
---

# Explore latency after a filter change

Issue #199, second part. The plan `199-explore-load-performance.md` made the default Explore page fast with a shared cache and a warm-up job. A filter change makes new cache keys, so each request computes again. This plan finds why these requests are slow and gives a strategy in phases. The target is 300 ms.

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

### Phase 1, the frontend sends fewer requests

- A figure off screen does not reload on `notifyUpdate`. It marks itself as stale. When its chapter comes into view, the figure reloads. `ExploreChapter.vue` keeps the visible state of the chapter, not only `shown`.
- The figures that send in rounds get a generation number. If a newer refresh started, the round stops after its next `await`. The places are `GroupFigure.vue:204-205`, `DistributionFigure.vue:145-147` and `PatternFigure.vue:263-264`.
- The live count of the filter dialog waits 300 ms after the last change of the draft before it sends a request (`FilterDialog.vue:144-158`).

Expected result: one click on Apply sends the 5 requests of the hero and the filter bar, plus the requests of the visible chapter. This gives 6 to 37 requests instead of 77.

### Phase 2, the server stops work that no client waits for

- Cancel on disconnect. In `respond()` of `api/services/explore/cache.py`, the computation runs as a task. The route watches `request.is_disconnected()`. The route counts the waiters for each cache key. If no client waits, the route cancels the task. The cancel of an `await` in asyncpg sends a cancel request to Postgres. The session rolls back and goes back to the pool.
- If its client goes away, a request that waits for a heavy slot leaves the queue. This comes from the cancel of the task.
- The warm-up job of plan 199 does not go through `respond()`, so a cancel never stops it.
- Filter as id lists. `apply_fact_filter` in `api/services/explore/filters.py` first resolves the criteria of each entity to a list of ids. The query then uses `column = ANY(:ids)`. The id lists go into the memory cache, under the filter and the catalog version. If a list is empty, the route returns an empty result at once.

Expected result: a second click on Apply stops the work of the first click. Statistics queries take about half the time.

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

### Phase 4, a monthly table for the metric pairs and partners

This is phase 3 of plan 199. `measurement_month` holds the count and the sum for each dataset, space, parameter and month. The 8 metric pairs and the 8 metric partners read it instead of `measurement_day`. Today they take 0.37 to 0.55 s. The estimate is less than 50 ms.

### Phase 5, a pair table and rank bins for the relationships chapter

- `explore_pair_month` has one row for each dataset, space, study, pair of parameters and month. The row holds the count of shared hours and the sums of x, y, x², y² and xy. Pearson r, the slope, the intercept and r² come from these sums. The partners of x come from the same table. This is the prototype of plan 199.
- `explore_pair_bin` holds, for each dataset, space, study, pair of parameters, month, x bin and y bin, the count of shared hours. The bins are 64 global quantiles of each parameter. Spearman r comes from the mid-ranks of the bins under the filter, with a weighted Pearson of the ranks. The matrix and the pair chart use it, pooled and for each study.
- The dots of the pair chart come from a stored sample of shared hours, with their dataset, space, building and study. If the filter leaves fewer dots than the quota of the chart and more rows exist, the route uses the live query.

Before this phase, the team must take open decision 3 of plan 199. Today `_matrix` keeps the maximum of several instruments in one space and hour, and `_pairs` pairs each instrument with each instrument. A table can hold one rule only.

The first step of this phase measures the size of the tables for all pairs of parameters that share a dataset.

Expected result, an estimate: 50 to 300 ms for the 10 pairs of the Spearman matrix, and less than 100 ms for the partners and the pair chart. No relationship request then takes a heavy slot, except the live fallbacks.

### Phase 6, connections and guards

- HTTP/2 at the ingress of the cluster. The browser then sends all requests on one connection. In development, the frontend calls uvicorn directly, and uvicorn has no HTTP/2. So the local benchmark stays on HTTP/1.1.
- The test of `--timeout-keep-alive=0` that plan 199 left open in phase 5.
- A `statement_timeout` on the request path, not on the warm-up. A query over the limit returns an error, and the figure says that the chart takes too long under these filters. This guard comes after phase 5 only. Before that, a cold Spearman matrix on all data takes 36 s, and the guard breaks the page before the warm-up ends.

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

## Tests

- Bin tables: a test on the test database (TimescaleDB on port 5433) runs the bin path and the live path. The counts and the exceedance at bin edges must be equal. The percentiles must agree within one bin width. A threshold off the edges must give the live result.
- Pair table: Pearson r, the slope and the intercept must agree with the live path to a relative 1e-9. Spearman r from the rank bins must agree within 0.01.
- Cancel: a client that disconnects stops its query within 1 s. `pg_stat_activity` shows it. If two clients wait on one key and one leaves, the computation goes on for the other.
- Id lists: for each kind of filter, the id-list query and the subquery give the same result.
- Frontend: a figure off screen sends no request on `notifyUpdate`. If its chapter comes into view, it sends its requests. If a newer refresh starts, a refresh in rounds stops.
- Benchmark: the script of phase 0 runs before and after each phase.

## Open decisions

1. The bin width of each parameter. A width that is too wide gives a visible error in the percentiles. A width that is too narrow makes the table large. The proposal is the display precision of each parameter.
2. A custom threshold off the bin edges. The proposal is the live query, which is exact but slow. The other choice is the nearest edge, which is fast but approximate.
3. The instrument rule of plan 199, open decision 3. It must be taken before phase 5.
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

- Backend: `api/services/explore/cache.py`, `filters.py`, `measurements.py`, `relationships.py`, `load.py`, `api/services/measurement.py` for `refresh_all()`, a migration for the new tables, `api/scripts/explore_bench.py` and `explore_requests.txt`.
- Frontend: `components/explore/ExploreChapter.vue`, `composables/useExploreQuery.ts`, `GroupFigure.vue`, `DistributionFigure.vue`, `PatternFigure.vue`, `FilterDialog.vue`.
