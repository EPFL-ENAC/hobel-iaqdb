---
status: draft
issue: 199
last_updated: 2026-12-02
summary: The Explore page sends 60 requests on first load, and the slowest take 5 to 40 s. A shared cache that a warm-up job fills after each deploy and data upload serves the default page in about 300 ms. Exact shortcuts and small summary tables make most requests after a filter change take less than 300 ms. Rank correlation and hourly percentiles need a product decision.
---

# Explore page load time

Issue #199. This plan measures the requests of the Explore page, finds why some are slow, and gives a strategy in phases. The target is 300 ms for the page. Where 300 ms is not possible, the target is a large gain. No phase changes a result that the page shows, except where the section "Open decisions" says so.

## Problem

On first load, the Explore page sends 60 requests to `/stats/*` and `/catalog/*`. In the browser, many take 1 to 5 s. The correlation matrix takes 25 to 40 s. The relationships chapter is the last chapter of the page. But the database computes it at the same time as the first chapters, so it slows them all.

## Measurement

The measurements ran on 2026-12-02 on the local development stack:

- Data: `measurement` holds 246 million rows (20 GB) in 1011 compressed chunks of one month. `measurement_hour` holds 8.86 million rows and `measurement_day` holds 605 000 rows.
- Database: TimescaleDB 2.30.1 on PostgreSQL 18.6, `work_mem` 11 MB, 2 parallel workers for each query, 4 in total, JIT off.
- Backend: one uvicorn worker with the in-memory explore cache of #129.

A script sent the 60 requests of the default page. It added an unused key to the filter, so that each request missed the cache. The filter code drops empty keys, so the results stayed the same. The script ran the requests one after the other, to get the cost of each request alone. It then ran them in the three waves of the page, to get what the browser sees. All the requests of a wave ran at the same time.

The sandbox of this session blocked the browser. So the list of requests comes from the frontend code: `ExplorePage.vue`, its figures, `stores/explore.ts` and `composables/useExploreQuery.ts`. The page opens with these defaults:

- the parameter CO2, at hour grain
- a threshold of 1200 ppm
- the year 2022 for the patterns
- the Spearman method
- the pair CO2 and PM2.5
- the metric `space.occupancy_density`

### Waves

After the answers of a wave arrive, the next wave starts.

| Wave | Requests | Content | Time of the wave |
| --- | --- | --- | --- |
| 1 | 28 | schema, study names, collection charts, coverage, group counts, 7 metric partners | 4.4 to 6.8 s |
| 2 | 24 | 8 distribution contexts, pattern years, group statistics, CO2 partners, Spearman matrix, 7 metric pairs | 39.3 to 40.1 s |
| 3 | 8 | distribution statistics, pattern statistics, pair chart, PM2.5 partners | 9.8 to 10.0 s |
| Total | 60 | | 53.7 to 56.7 s |

### Requests

The 60 requests took 56.8 s one after the other. The column "In its wave" shows the time of the request beside the other requests of its wave.

| Request | Route and aggregate | Alone | In its wave |
| --- | --- | --- | --- |
| Spearman matrix of 5 parameters | relationships `matrix` | 25 to 36 s | 39.3 s |
| CO2 partners | relationships `partners` | 5.6 s | 12.3 s |
| PM2.5 partners | relationships `partners` | 3.5 s | 10.0 s |
| Pair chart, CO2 and PM2.5, Spearman | relationships `pairs` | 2.8 s | 5.8 s |
| 7 metric pairs | relationships `pairs`, x is a space metric | 0.8 to 2.1 s each | 4.5 to 5.2 s |
| 7 metric partners | relationships `partners`, x is a space metric | 0.6 to 1.5 s each | 2.7 to 4.4 s |
| 3 group statistics at hour grain | measurements `stats` | 0.6 to 1.9 s each | 2.7 to 5.1 s |
| Distribution statistics | measurements `stats` | 0.72 s | 1.9 s |
| Median of the database | measurements `stats` by space | 0.60 s | 1.6 s |
| Pattern years, monthly chart, period, exceedance | measurements | 0.19 to 0.33 s | 0.5 to 1.6 s |
| The 33 other requests | | 0.01 to 0.15 s | 0.07 to 1.6 s |

The relationships chapter sends 27 of the 60 requests. These 27 requests use 94 percent of the database time.

The monthly chart shows the effect of contention. It takes 0.28 s alone and 1.6 s beside the heavy requests.

### Warm cache

The explore cache of #129 keeps each answer in memory for 10 minutes. When the script sent the same 60 requests again within 10 minutes, the whole page took 360 ms. Of this time, 295 ms was `/catalog/study-summaries`, which the explore cache does not hold. So a warm cache already meets the target.

The cache does not help the first visitor, for four reasons:

- It lives in the memory of one process. A restart or a second worker starts empty.
- Each entry expires after 10 minutes.
- A data upload bumps the catalog version, and all entries become stale.
- A filter change makes new keys.

## Causes

The relationships queries pair each row of `measurement_hour` with the rows of the other parameters in the same dataset, space and hour. The Spearman matrix builds a pivot of 1.85 million rows. It then computes 4 window ranks for each of its 10 pairs. The pivot spills to disk: a hash aggregate of 130 MB in 17 batches and a sort of 92 MB. With `work_mem` at 256 MB, the Pearson matrix went from 6.8 s to 5.9 s only. The cost comes from the number of rows, not from the memory.

The metric queries compare a property of a space, for example its floor area, with a parameter. They read `measurement_hour`, then reduce it to one weighted mean for each space. `measurement_day` gives the same weighted mean from 15 times fewer rows.

The group statistics compute `percentile_cont` over 1.5 million hourly means of CO2. The sort spills 46 MB to disk.

The heavy queries run at the same time. They share the 4 parallel workers and the CPU of the database, and the light requests wait behind them.

About 24 percent of the rows of `measurement_day` are in the future, up to the year 2104. Some datasets start in 1899 or in 1970. These rows come from wrong timestamps in the data upload. They add about 800 chunks to `measurement` and planning time to each query. The planner took 63 ms on the Pearson matrix.

The backend does not compress its answers. The schema answer is 512 KB, and 51 KB with gzip. The study summaries are 73 KB, and 26 KB with gzip.

`start.sh` runs uvicorn with `--timeout-keep-alive=0`, so each request opens a new connection. On HTTP/1.1, a browser opens at most 6 connections to one host. The 28 requests of wave 1 then wait in line.

## Targets

| Case | Target | Today |
| --- | --- | --- |
| Default page, first visit after a deploy or a data upload | all data in less than 300 ms | 54 s |
| Default page, later visits | less than 300 ms | 0.36 s within 10 minutes, else 54 s |
| A filter change | 95 percent of requests in less than 300 ms, none over 2 s | up to 40 s |

Without a change of method, the Spearman matrix, the Spearman pair chart and the hourly percentiles cannot reach 300 ms after a filter change. The section "Open decisions" gives the options.

## Strategy

The plan has two parts.

In the first part, the page reads answers that the backend computed before the visit. A shared cache in Postgres holds them. A warm-up job fills the cache after each deploy and each data upload. This part alone serves the default page in about 300 ms.

In the second part, the backend computes a new answer faster. Each query reads the smallest table that gives the same answer. A limit stops the heavy queries from taking all the CPU. This part serves the filter changes.

The phases go in order of gain for each day of work. Each phase can ship alone.

## Phase 0: measurement

Add the benchmark script to the repository as `backend/scripts/explore_bench.py`, with the list of requests in `backend/scripts/explore_requests.txt`. The script runs the requests one after the other, or in the waves of the page. A `--cold` flag adds the unused filter key, so that each request misses the cache.

Add a `Server-Timing` header to the explore routes. It gives the database time and the source of the answer: memory, table or computed. The browser developer tools then show where the time goes.

Run the script before and after each phase, and add the numbers to this file.

## Phase 1: quick wins

### Metric queries at day grain

`_per_space` in `relationships.py` reduces the data to one weighted mean for each space. `_metric_pairs` and `_metric_partners` use it. `measurement_day` holds the weighted mean and the count of the hours of each day. So the weighted mean of the day rows equals the weighted mean of the hour rows. The range filter takes whole dates (`from` and `to` in `ExploreQuery`), so the day rows cover the same hours.

The measurement shows it. For `space.floor_area` against CO2, the two grains give the same n of 789 spaces. The slope and r are equal to 15 digits. The 14 metric requests took 14.2 s at hour grain and 2.6 s at day grain, one after the other. Each request took 0.14 to 0.32 s.

If the grain is `hour` or `day`, change `_per_space` to read `Fact("day")`. `SpaceFact` in `facts.py` already reads `measurement_day` and can serve. Keep the grain `raw` as it is, because `measurement_hour` leaves out the statistical rows. The answer keeps `grain: "space"`.

### Limit on heavy queries

Add an `asyncio.Semaphore` in the explore services for the heavy aggregates: `matrix`, `pairs`, `partners`, `partnered`, and `stats` at hour or raw grain. Start with a limit of 2, and tune it with the benchmark. The light requests then get the CPU and return in their time alone, 0.01 to 0.3 s. The heavy requests take about the same total time as before.

The semaphore works in one process. The backend runs one worker today. If it runs more, use a Postgres advisory lock with a small number of slots.

### Sort memory for percentiles

`_rows` already sets `SET LOCAL work_mem` for Spearman ranks (`SORT_MEMORY`). Do the same for `stats` at hour and raw grain, so that the 46 MB sort of `percentile_cont` stays in memory. The gain is small, about 10 to 30 percent (estimate). With the limit of 2 heavy queries and 2 workers each, the extra memory stays under about 400 MB.

### Compression

Add `GZipMiddleware` with a minimum size of 1 KB in `api/main.py`. Make sure that the ingress in production does not compress the answers a second time.

### Small fixes

- Cache `/catalog/study-summaries` with the explore cache, under the catalog version. It is the slowest request of the warm page: 295 ms of 360 ms.
- Add `pool_pre_ping=True` to `create_async_engine` in `api/db.py`. During the measurement, the database closed a connection, and the next request returned an error 500.
- Keep the `Parameter` rows of `check_parameters` (`envelope.py`) in memory for each catalog version. Today each request loads them all.

### Gain of phase 1

Wave 1 goes from 4.4 s to about 1 s (estimate). Waves 2 and 3 stay slow, because of the Spearman matrix and the partners of CO2 and PM2.5.

## Phase 2: shared cache and warm-up

### Cache table

Add a table `explore_cache` with an Alembic migration:

| Column | Type | Content |
| --- | --- | --- |
| `key` | text, primary key | the canonical key of the request, without the versions |
| `route` | text | for example `relationships` |
| `params` | jsonb | the canonical query, to compute the answer again |
| `catalog_version` | integer | the catalog version of the answer |
| `code_version` | text | the version of the code that made the answer |
| `etag` | text | a hash of the body |
| `body` | bytea | the JSON answer, compressed with gzip |
| `compute_ms` | integer | the time to compute the answer |
| `hits` | integer | the number of reads |
| `updated_at` | timestamptz | the time of the last write |

`respond()` in `cache.py` looks for the answer in this order:

1. The in-memory `ExploreCache` of today.
2. The row of `explore_cache` with this key and the current catalog and code versions.
3. The service. `respond()` then writes the row with `INSERT ... ON CONFLICT (key) DO UPDATE`.

The ETag comes from the row, so a 304 works across processes and restarts. If the browser accepts gzip, `respond()` sends the stored gzip body with `Content-Encoding: gzip`. Make sure that `GZipMiddleware` does not compress it again.

The code version replaces `STARTED` in the key. In production, it is the image tag, from an environment variable. In development, it stays the start time of the process, so a reload empties the cache as today.

Two processes can compute the same key at the same time. The answer stays correct, but the work is done twice. If this happens often, take `pg_advisory_xact_lock(hashtext(key))` before the computation.

### Warm-up job

A warm-up job computes the answers before the first visit:

1. The job starts in a FastAPI lifespan task at startup. It also reads the catalog version every minute. If the version changes, the job starts again. So it covers each way that the data changes.
2. A Postgres advisory lock makes sure that only one process runs the job.
3. The job reads the rows of `explore_cache` whose versions are not current, from most hits to least.
4. It computes each answer again, one request at a time, and writes the row with the current versions.
5. It stops after a time budget, for example 15 minutes.
6. It deletes the rows that nobody read in the last 30 days.

The cache learns the requests that users send. No list of requests must stay in step with the frontend. When the table is empty, the job reads `backend/scripts/explore_requests.txt`, the list of the benchmark script. If the defaults of the page change, the first visitor computes the new requests, and the next warm-up keeps them.

Today the 60 default requests take 57 s one after the other. After phase 1, they take about 45 s (estimate). The job sends one request at a time, so it does not overload the database.

Between a data upload and the end of the warm-up, a visitor gets live answers as today. This plan does not serve the answers of the previous catalog version during that time.

### Browser cache

`respond()` sends `Cache-Control: private, max-age=300` with the ETag today. Keep it. After 5 minutes, the browser asks again with the ETag, and the backend answers 304 from the table.

### Gain of phase 2

The warm test of 2026-12-02 gives the gain: 360 ms for the 60 requests, of which 295 ms for the study summaries. With the study summaries in the cache, the page takes about 100 ms (estimate). It stays fast after a restart, on each process, and after a data upload once the warm-up is done.

## Phase 3: summary tables

A filter change makes keys that the cache does not hold. These requests must be fast without the cache. Each query reads the smallest table that gives the same answer. If the request uses a filter that the summary cannot apply, the query reads the live tables as today. Each summary has a test that compares its answer with the live query.

The data upload makes the summaries after the refresh of the continuous aggregates and before the version bump.

### Monthly aggregate

Add `measurement_month`, a continuous aggregate on `measurement_day`, with the same columns: dataset, study, building, space, instrument, parameter, month, weighted mean, n, minimum and maximum. TimescaleDB builds a continuous aggregate on another one, as `measurement_day` does on `measurement_hour`. The data holds 15 872 months of a space (counted on 2026-12-02), so the aggregate stays small.

The year range of the page always holds whole years (`exploreRange` in `frontend/src/api/explore.ts`). So the months cover the same days. If `from` or `to` is not the first day of a month, the query reads `measurement_day`.

If the range holds whole months, `_per_space` and `SpaceFact` read `measurement_month`. The metric requests then take less than 50 ms each (estimate).

### Pair table

Add a table `explore_pair_month`. It holds one row for each dataset, space, month and pair of parameters that share hours:

`dataset_id, study_id, building_id, space_id, month, x, y, n, sum_x, sum_y, sum_xx, sum_yy, sum_xy`

`n` is the number of shared hours. The sums give the Pearson r, the slope and the intercept of any group of rows:

```text
r     = (n·Σxy − Σx·Σy) / sqrt((n·Σxx − (Σx)²) · (n·Σyy − (Σy)²))
slope = (n·Σxy − Σx·Σy) / (n·Σxx − (Σx)²)
```

A prototype on 2026-12-02 used the 5 parameters of the matrix:

| Result | Prototype | Live query |
| --- | --- | --- |
| Build | 34 s, 68 374 rows, 8.7 MB | |
| Partners of CO2 | 72 ms, same n and same number of spaces | 5.6 s |
| 10 cells of the Pearson matrix | 14 ms | 5.9 to 6.8 s |

For all parameters, the table holds about 90 000 rows (counted on 2026-12-02).

The r of the prototype differed from the live matrix. For CO2 and PM2.5, it gave 0.19, and the live matrix gives 0.13. The live queries apply rules that the prototype did not apply:

- `_matrix` keeps the maximum value of the instruments of a space for each hour. It also pairs rows that have no space.
- `_pairs` (`_paired`) pairs each instrument of x with each instrument of y in the same space and hour.
- `_partners` counts the distinct dataset, space and hour.

So the live queries do not agree on one rule. The table must store what each reader needs, or the readers must first agree on one rule. A common rule changes some results, so it is an open decision.

The pair table serves `_partners`, `_partnered`, the Pearson fit of `_pairs` and the Pearson matrix, pooled and by study. The table has the study, building and space, so the `$study`, `$building` and `$space` filters apply through `apply_fact_filter` as today. The minimum sample of #226 and the studies of #229 also work, because they read n, the spaces and the studies.

The query reads the live tables in these cases:

- The `$instrument` filter is not empty. The table has no instrument.
- The range does not start on the first day of a month.
- The grain is `day` or `raw`. The table holds hours only.
- The method is Spearman, except for `partners` and `partnered`, which only count.

The dots of the pair chart (`_sample`) still need the live join. The pair table serves the fit only.

Store the sums as double precision. If a parity test shows a loss of digits, store the sums as numeric, or store the moments about a fixed center.

The data upload builds the table one dataset at a time, and only for the datasets that it changed. During the prototype, one statement for all parameters used too much memory, and the database closed the connection.

## Phase 4: rank correlation and percentiles

### Rank correlation

Rank correlation (Spearman) needs the rank of each value among all the values under the filters. A table of sums cannot give it.

| Option | Matrix after a filter change | Result |
| --- | --- | --- |
| A. Live query, served by the warm cache only | 25 to 40 s | exact |
| B. Ranks in Python with numpy, on the pivot | 6 to 8 s (estimate) | exact |
| C. Ranks on a sample of the pivot, about 50 000 rows | 1 to 2 s (estimate) | r within about 0.01 |
| D. Ranks at day grain | 1 to 2 s (estimate) | another value, the rank of daily means |
| E. Pearson by default, Spearman on request | 14 ms, from the pair table | another method by default |

Option C keeps the rows whose dataset, space and hour give a hash under a threshold. The filter applies before the pivot, so all the parameters of an hour stay together. The same filters always give the same sample, and so the same r. For 50 000 pairs, the standard error of r is less than 0.005. The answer gives the size of the sample in `meta`. The pair chart can use the same sample for its fit and its dots.

The recommendation is option A for the default page, through phase 2, and option C after a filter change.

### Hourly percentiles

`percentile_cont` needs all the values, so a table of sums cannot give it either. The group statistics and the distribution statistics read 1.5 million hourly means.

| Option | Time after a filter change | Result |
| --- | --- | --- |
| A. Live query with more sort memory (phase 1) | 0.5 to 1.5 s (estimate) | exact |
| B. Histogram table: the count of hourly means in fixed bins, for each dataset, space, parameter and month | less than 100 ms (estimate) | percentiles within half a bin, for example 5 ppm of CO2 |
| C. `uddsketch` of `timescaledb_toolkit` in the continuous aggregates | less than 100 ms (estimate) | relative error set at build, for example 0.5 percent |

Option C needs the extension in the database image. It is not installed today.

The recommendation is option A now. If users need faster filter changes, add option B.

## Phase 5: frontend

### Chapters on scroll

`ExplorePage.vue` mounts the figures of the 4 chapters at once. Mount a chapter only after it comes near the screen. An `IntersectionObserver` with a margin of one screen height gives this moment. The relationships chapter then waits until the user scrolls to it. On a cold cache, the first chapters no longer share the database with its 27 requests.

### Connections

Make sure that the production ingress serves HTTP/2 to the browser. On HTTP/1.1, the browser opens at most 6 connections to one host, so the 28 requests of wave 1 run in 5 rounds.

Find out why `start.sh` sets `--timeout-keep-alive=0`. If nothing needs it, remove it, so that the ingress keeps its connections to the backend open.

## Phase 6: timestamps in the data upload

This phase is a separate issue. It fixes the data, and it also makes the queries faster.

| Dataset | Problem |
| --- | --- |
| 1089 | runs from 2025 to 2093, 6 parameters of 24 894 records each |
| 966 | radon, runs to 2104 |
| 1264 | starts on 1899-12-28 |
| 1040, 1041, 1047 | start on 1970-01-01 |

The date 1899-12-28 is close to day 0 of the spreadsheet date format (1899-12-30). The date 1970-01-01 is time 0 of Unix time. Both point to cells that the data upload read as a number or as empty.

1. Find the cause of each wrong timestamp in `data_upload.py`.
2. Add a guard to the data upload. It rejects a timestamp before a minimum year from the configuration, or after the day of the upload. It writes the count of rejected rows to `dataset.load_report`.
3. Load the 6 datasets again.
4. Drop the chunks that are then empty.

`measurement_day` then loses about 24 percent of its rows, and `measurement` about 800 chunks.

## Expected results

All values with "estimate" come from the measurements above, not from a test of the change.

| After | Default page, cold | Default page, warm | Slowest request after a filter change |
| --- | --- | --- | --- |
| Today | 54 s | 0.36 s within 10 minutes | 40 s |
| Phase 1 | about 40 s, set by the Spearman matrix | about 0.1 s | 40 s |
| Phase 2 | about 0.1 s once the warm-up is done | about 0.1 s | 40 s |
| Phase 3 | same | same | 40 s for Spearman, about 2 s for the others |
| Phase 4, option C | same | same | about 2 s |
| Phase 5 | the first chapters in about 1 s even on a cold cache | same | same |

## Tests

- Parity: each summary gets a test. The summaries are the day grain of the metrics, `measurement_month`, `explore_pair_month` and the sample of option C. The test runs the summary path and the live path on the test database (TimescaleDB on port 5433). It compares the buckets: the counts must be equal, and the floats must agree to a relative 1e-9. For option C, r must stay within the stated bound.
- Cache: a new process reads an answer from the table. The ETag of the table gives a 304. A version bump gives a miss. The warm-up computes the rows in the order of their hits.
- Benchmark: the script of phase 0, before and after each phase.

## Open decisions

1. Rank correlation after a filter change: option A, B, C, D or E of phase 4. The recommendation is C.
2. Hourly percentiles: option A, B or C of phase 4. The recommendation is A.
3. One rule for several instruments in one space and hour. Today `_pairs` pairs each instrument of x with each instrument of y, and `_matrix` keeps the maximum. One rule makes the pair table simpler, but it changes some results.
4. The time budget of the warm-up job.

## Risks

- If the code version does not change with the code, the cache table serves answers of the old code. The image tag changes with each deploy, so a deploy is safe. Development uses the start time of the process.
- The summaries add time to the data upload. The build runs one dataset at a time, and only for the datasets that changed.
- If a change touches a summary path and not its live path, the two can drift apart. The parity tests catch it.
- The limit on heavy queries makes a heavy request wait in line. The warm cache serves most heavy requests, so few wait.

## Out of scope

- A change of the explore API of #129. The routes and the fields stay. Option C of phase 4 adds the size of the sample to `meta`.
- The other pages.
