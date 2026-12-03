---
status: accepted
issue: 199
last_updated: 2026-12-02
summary: The Explore page sends 60 requests on first load, and the slowest took 5 to 40 s. Phases 0, 1, 2 and 5 are implemented. A shared cache in Postgres, which a warm-up job fills after each deploy and data upload, serves the default page in 219 ms after a restart and in 88 ms from memory. Summary tables for filter changes, rank correlation, percentiles and the timestamps of the data upload are still open.
---

# Explore page load time

Issue #199. This plan measures the requests of the Explore page, finds why some are slow, and gives a strategy in phases. The target is 300 ms for the page. Where 300 ms is not possible, the target is a large gain. No phase changes a result that the page shows, except where the section "Open decisions" says so.

## Status

On 2026-12-02, phases 0, 1, 2 and 5 are implemented. Where the code differs from the first version of this plan, the text of the phase now describes the code. The section "Measured results" gives the numbers before and after. These items are still open:

- Phase 3, the summary tables for filter changes.
- Phase 4, a decision on rank correlation and hourly percentiles.
- The cache of the `Parameter` rows (phase 1, small fixes).
- The check of HTTP/2 and of `--timeout-keep-alive=0` (phase 5, connections).
- Phase 6, the timestamps of the data upload. It is a separate issue.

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

The benchmark script is `backend/api/scripts/explore_bench.py`. The list of requests is `backend/api/scripts/explore_requests.txt`. `make explore-bench` runs the script against a running backend. By default, the script sends the requests as the page does: all figures at the same time, and the rounds of each figure one after the other. With `args="--mode seq"`, it sends them one after the other. With `args="--filter country"`, it sends the requests of a filter change. The other options are in the docstring of the script. With `args="--cold"`, it adds an unused filter key, so that each request misses every tier of the cache. The script connects without a proxy, because a proxy adds its own time to each connection.

The explore routes send a `Server-Timing` header. It gives the source of the answer (memory, table or computed), the time to serve it, and the time that the computation took. The browser developer tools then show where the time goes.

Run the script before and after each phase, and add the numbers to this file.

## Phase 1: quick wins

### Metric queries at day grain

`_per_space` in `relationships.py` reduces the data to one weighted mean for each space. `_metric_pairs` and `_metric_partners` use it. `measurement_day` holds the weighted mean and the count of the hours of each day. So the weighted mean of the day rows equals the weighted mean of the hour rows. The range filter takes whole dates (`from` and `to` in `ExploreQuery`), so the day rows cover the same hours.

The measurement shows it. For `space.floor_area` against CO2, the two grains give the same n of 789 spaces. The slope and r are equal to 15 digits. The 14 metric requests took 14.2 s at hour grain and 2.6 s at day grain, one after the other. Each request took 0.14 to 0.32 s.

If the grain is `hour` or `day`, `_per_space` reads `measurement_day`. The grain `raw` stays as it is, because `measurement_hour` leaves out the statistical rows. The answer keeps `grain: "space"`. A test compares the answer at the default grain with the answer at the grain `raw`.

### Limit on heavy queries

`heavy()` in `api/services/explore/load.py` holds an `asyncio.Semaphore` with 2 slots for each process. These queries take a slot:

- `matrix`, `pairs`, `partners` and `partnered`, if x is a parameter. If x is a space metric, the query reads `measurement_day` and is light, so it does not take a slot.
- `stats` and `exceedance` at hour or raw grain.

The light requests then get the CPU. The limit has a cost: in wave 2, the group statistics wait behind the matrix and the partners of CO2. They took 11.9 s in the wave, and about 1 s alone.

Before a request waits for a slot, `heavy()` commits its session, so that the connection goes back to the pool. Without this commit, each request in line keeps a connection open in an idle transaction. A burst of 30 heavy requests then takes the whole pool (20 connections and 10 overflow), and every other route waits. The queries in the slot start a new transaction.

The semaphore works in one process. The backend runs one worker today. If it runs more, use a Postgres advisory lock with a small number of slots.

### Sort memory for percentiles

Not done. With more sort memory, the group statistics took 0.89 s, and 0.88 s without it. So `stats` keeps the default `work_mem`. Only the Spearman ranks of `_rows` get `SORT_MEMORY`, through `sort_memory()` in `load.py`.

### Compression

`GZipMiddleware` is not used. It removed the `Content-Length` header of the file routes, and a test of the file downloads failed. The explore cache stores each answer compressed with gzip and sends it with `Content-Encoding: gzip` (phase 2). So the explore answers and the study summaries are compressed without the middleware. The other routes stay uncompressed. The default page now receives 217 KiB instead of 1086 KiB. The ingress in production must pass the compressed answers on as they are.

### Small fixes

- Done: `/catalog/study-summaries` uses the explore cache, under the catalog version. It was the slowest request of the warm page: 295 ms of 360 ms.
- Done: `create_async_engine` in `api/db.py` has `pool_pre_ping=True`. During the measurement, the database closed a connection, and the next request returned an error 500.
- Not done: keep the `Parameter` rows of `check_parameters` (`envelope.py`) in memory for each catalog version. Each computation loads them all. A cached answer does not load them, so the gain is now small.

### Gain of phase 1

Wave 1 went from 4.2 s to 0.99 s on a cold cache. Waves 2 and 3 stay slow, at 37.7 s and 7.4 s, because of the Spearman matrix and the partners of CO2 and PM2.5.

## Phase 2: shared cache and warm-up

### Cache table

The migration `7d2f4b8c1e95` adds the table `explore_cache`:

| Column | Type | Content |
| --- | --- | --- |
| `key` | text, primary key | the sha1 of the route and its canonical parameters, without the versions |
| `route` | text | for example `relationships` |
| `params` | jsonb | the canonical query, to compute the answer again |
| `catalog_version` | integer | the catalog version of the answer |
| `code_version` | text | the version of the code that made the answer |
| `body` | bytea | the JSON answer, compressed with gzip |
| `compute_ms` | double precision | the time to compute the answer |
| `hits` | integer | the number of reads |
| `read_at` | timestamptz | the time of the last read |
| `updated_at` | timestamptz | the time of the last write |

The canonical parameters are the parameters in one fixed form: the keys are sorted, and the filter has no empty entity block. The page sends `"$space": {}` and a script leaves it out. Both filter nothing, so both read the same row.

`respond()` in `cache.py` looks for the answer in this order:

1. The in-memory `ExploreCache` of today.
2. The row of `explore_cache` with this key and the current catalog and code versions.
3. The service. `respond()` then writes the row with `INSERT ... ON CONFLICT (key) DO UPDATE`.

A read from memory does not write to the table. The cache counts these reads in memory, and each process adds them to `hits` and `read_at` once a minute (`flush_reads`). So the most read answers, which memory serves most of the time, keep the highest hit counts.

The ETag is a hash of the key, the catalog version and the code version. So `respond()` answers 304 without a read of the table, across processes and restarts. If the browser accepts gzip, `respond()` sends the stored gzip body with `Content-Encoding: gzip`. If not, it sends the body uncompressed.

The code version replaces `STARTED` of #129. It is the sha1 of the Python files under `backend/api`, without `api/scripts`, which the server does not import. A deploy or a reload that changes no Python file keeps the rows. `cache.clear()` adds a generation number to the code version, so each test starts with no valid row.

In one process, identical requests at the same time wait for one computation. Two processes can compute the same key at the same time. The answer stays correct, but the work is done twice. If this happens often, take `pg_advisory_xact_lock(hashtext(key))` before the computation.

During a rolling deploy, the old and the new pods run at the same time with different code versions. Each writes its own version into the row of a key, so each finds the row of the other stale. The memory holds each answer for 10 minutes, so each pod computes each key at most once in that time. The cost stops when the old pods stop.

### Warm-up job

A warm-up job computes the answers before the first visit:

1. The job (`api/services/explore/warmup.py`) starts in a FastAPI lifespan task, if `EXPLORE_WARMUP` is true. It is true by default.
2. Every minute, each process adds the reads that its memory served to the table. The job then reads the catalog version. A data upload bumps the version many times, so the job waits until the version stays the same for 5 minutes. The first check comes one minute after the start and does not wait, because a deploy changes the code version and not the catalog version.
3. A Postgres advisory lock lets only one process run the job.
4. The job deletes the rows that nobody read in the last 30 days.
5. It reads the rows whose versions are not current and that have at least 2 reads (`MIN_HITS`): most hits first, then the most recent read. A row with 1 read is often a one-off filter. It stays stale until its next request.
6. It computes each answer again, one request at a time, and writes the row with the current versions. These computations do not count as reads.
7. It deletes a row if its route is gone, if its parameters no longer make a valid request, or if its parameters are not in the canonical form of today. No request reads such a row again.
8. It stops after `EXPLORE_WARMUP_BUDGET` seconds, 900 by default. It also stops if the catalog version changes, and the next check starts again.

The cache learns the requests that users send. No list of requests must stay in step with the frontend. The job does not read the list of the benchmark script. On a new database, the table is empty, so the first visitor computes the answers, and the next warm-ups keep them.

On 2026-12-02, the warm-up of the 59 distinct answers of the default page took 62.1 s, one request at a time. The Spearman matrix took 34.6 s of it.

Between a data upload and the end of the warm-up, a visitor gets live answers as today. This plan does not serve the answers of the previous catalog version during that time.

### Browser cache

The explore routes keep `Cache-Control: private, max-age=300` with the ETag. After 5 minutes, the browser asks again with the ETag, and the backend answers 304. The study summaries send `Cache-Control: no-cache`, because an administrator who changes a study must see the change at once. The browser asks each time, and the backend answers 304 if nothing changed.

### Gain of phase 2

After a restart, the 60 requests of the default page took 219 ms, with the answers from the table. With the answers in memory, they took 88 ms. Before, the page took 360 ms within 10 minutes of a visit, and 53 s after a restart. The page stays fast on each process, and after a data upload once the warm-up is done.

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

`ExplorePage.vue` mounted the figures of the 4 chapters at once. Now `ExploreChapter.vue` mounts the figures of a chapter only after the chapter comes within one screen height of the viewport. An `IntersectionObserver` gives this moment. The relationships chapter then waits until the user scrolls to it. On a cold cache, the first chapters no longer share the database with its 27 requests.

Until its figures mount, a chapter holds one screen of height, so the next chapters stay out of range. The chapters after the first get `ready` when the schema request answers or fails (`schemaSettled` in the store). If the request fails, the chapters do not stay as blank screens. `AvailabilityFigure` shows, as before this change, and the figures that need the schema (`v-if` on it) stay hidden. Before that, the figures of the first chapter are not laid out, and the position of the next chapters is not final.

The benchmark script sends all 60 requests, so it does not show this gain. A test in a browser is still to do.

### Connections

Not done. Make sure that the production ingress serves HTTP/2 to the browser. On HTTP/1.1, the browser opens at most 6 connections to one host, so the 28 requests of wave 1 run in 5 rounds.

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

## Measured results

The measurements ran on 2026-12-02 on the local stack of the section "Measurement", with `make explore-bench`. The page sends 60 requests. A cold run uses `--cold`.

The first measurements of this plan went through a network proxy of the sandbox. With a warm cache, the proxy alone made wave 1 take about 3 s. The numbers below ran without the proxy. The column "Before" ran on the code before this change.

| Case | Before | After phases 1 and 2 |
| --- | --- | --- |
| Default page, cold, in waves | 53.4 s | 46.0 s |
| Wave 1, cold | 4.2 s | 0.99 s |
| Wave 2, cold | 39.0 s | 37.7 s |
| Wave 3, cold | 10.2 s | 7.4 s |
| Default page, after a restart | 53.4 s, the memory is empty | 219 ms, from the table |
| Default page, answers in memory | 360 ms | 88 ms, or 71 ms on 6 connections |
| Data received | 1086 KiB | 217 KiB |

One after the other on a cold cache, the Spearman matrix took 36.5 s and the partners of CO2 took 7.8 s. The changes do not touch these two queries. Each metric pair and metric partner took 0.15 to 0.5 s, and 0.6 to 2.1 s before.

So the default page meets the target once the warm-up is done. The first visit after a data upload, before the warm-up ends, and a filter change still wait for the Spearman matrix. Phases 3 and 4 address them.

## Tests

- Parity: each summary gets a test. The summaries are the day grain of the metrics, `measurement_month`, `explore_pair_month` and the sample of option C. The test runs the summary path and the live path on the test database (TimescaleDB on port 5433). It compares the buckets: the counts must be equal, and the floats must agree to a relative 1e-9. For option C, r must stay within the stated bound.
- Cache: a new process reads an answer from the table. The ETag of the table gives a 304. A version bump gives a miss. The warm-up computes the rows in the order of their hits.
- Benchmark: the script of phase 0, before and after each phase.

`backend/tests/test_explore_cache.py` holds the cache tests, the warm-up tests and the parity test of the metric queries at day grain.

## Open decisions

1. Rank correlation after a filter change: option A, B, C, D or E of phase 4. The recommendation is C.
2. Hourly percentiles: option A, B or C of phase 4. The recommendation is A.
3. One rule for several instruments in one space and hour. Today `_pairs` pairs each instrument of x with each instrument of y, and `_matrix` keeps the maximum. One rule makes the pair table simpler, but it changes some results.
4. The time budget of the warm-up job. It is 900 s by default (`EXPLORE_WARMUP_BUDGET`). The default page needs about 62 s.
5. The limit of 2 heavy queries. It makes the group statistics wait behind the matrix (phase 1). A third slot, or a separate slot for the matrix, lets them pass.

## Risks

- If the code version does not change with the code, the cache table serves answers of the old code. The code version is a hash of the Python files under `backend/api`, so a change of these files is safe. A new version of a library does not change the hash. If such an update changes an answer, delete the rows of `explore_cache`.
- The warm-up job runs in the backend process. After each deploy and data upload, it uses the database for about one minute, one request at a time.
- The summaries add time to the data upload. The build runs one dataset at a time, and only for the datasets that changed.
- If a change touches a summary path and not its live path, the two can drift apart. The parity tests catch it.
- The limit on heavy queries makes a heavy request wait in line. The warm cache serves most heavy requests, so few wait.

## Out of scope

- A change of the explore API of #129. The routes and the fields stay. Option C of phase 4 adds the size of the sample to `meta`.
- The other pages.
