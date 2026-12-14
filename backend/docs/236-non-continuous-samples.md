---
status: accepted
issue: 236
last_updated: 2026-12-14
summary: A sample with a start and an end time (a passive sampler, a 24-h filter) gets an averaging period from its length. It shows in the charts of that period only. The hourly view drops the samples longer than one hour, and a new view `measurement_sample` keeps them.
---

# Non-continuous measurements in the charts

Task of issue #236, from the IAQ Database feedback survey of November 2026. Related to #174.

## Problem

One respondent notes that the charts show continuous measurements only. Formaldehyde from passive samplers over five days does not appear.

A passive sampler gives one value for its whole exposure. The data upload stores it in `measurement` as a `time_integrated` row, with `ts` at the start and `end_ts` at the end. The view `measurement_hour` puts every row in the hour of its `ts`. So a five-day sample became one hourly mean at the start hour:

- An hourly chart compared a five-day mean with a 30-minute guideline.
- A daily chart put five days of exposure into one day.
- A long-term chart weighted the sample as one reading next to the 288 readings of a day of a continuous logger.

On the dev data of 2026-12-03, `measurement` holds these rows with an end time:

| length | rows | parameters | datasets |
| --- | --- | --- | --- |
| up to 1 hour (most of length 0) | 6 | 2 | 1 |
| 23 to 25 hours | 26,385 | 8 | 3 |
| 25 hours to 8 days | 124,229 | 11 | 8 |
| above 8 days | 132,837 | 56 | 6 |

There is no sample between 1 and 23 hours. Formaldehyde has 908 daily samples, 65 samples of 6 to 8 days and 65 longer samples.

## Decision

### The averaging period of a row

The length of a row is `end_ts - coalesce(start_ts, ts)`, the same span as `SPAN_SQL` in `services/measurement.py`. The start time counts and not `ts`, because the data upload sets `ts` to the timestamp of a row that is not `time_integrated`. If that timestamp is at the end of the period, `end_ts - ts` is 0. A row gets one averaging period, the shortest one that holds its length:

| averaging period | length of the row | the row in the charts |
| --- | --- | --- |
| `hour` | no end time, or at most 1 hour | a reading, as before |
| `day` | above 1 hour, at most 25 hours | one daily value, on the day it starts |
| `long_term` | above 25 hours | one value in the long-term mean of its space |

The day limit is 25 hours and not 24, because a 24-hour sampler often stops some minutes late. The data has VOC samples of 24 h 52 min. The rule does not look at `data_type`. A `time_series` row with an end time is a sample too. `statistical` rows stay out, in `measurement_statistic` (#174).

A sample between 1 and 25 hours (an 8-hour workday sample) is a daily value. It is not an hourly value, and it is the closest period of the references. The data has no such sample today.

### The charts of each period

The reference levels have the same three averaging periods (`benchmark.averaging`). The charts take the grain from the reference (`hour`, `day`, `space`):

| grain of the query | continuous readings | `day` samples | `long_term` samples |
| --- | --- | --- | --- |
| `hour` (hourly references) | yes | no | no |
| `day`, agg `stats` or `exceedance` (daily references) | yes | yes | no |
| `day`, agg `count` | yes | yes | yes |
| `space` (long-term references) | yes | yes | yes |
| `month` (relationships) | yes | no | no |
| `raw` | yes | yes | yes |

The counts at `day` (the coverage and the years of the filter dialog) count every sample, as before: a sample is one record. The questions "which datasets, buildings, spaces and parameters have data" also see every sample: the own readings of `metadata.py`, the instrument links and the datasets of a download. The empty-state suggestion of `envelope.py` sees the samples that the query reads, as in the table above. Thus it does not suggest a parameter that the chart cannot show, for example a parameter with only long-term samples in an hourly or a daily chart of stats.

A long-term mean of a space weights each row by its readings. A sample is one reading. A space with both a logger and a sampler of the same parameter is rare. The data has none for formaldehyde.

### Storage

`measurement` does not change. The data upload does not change.

The migration creates `measurement_hour` again, with `end_ts IS NULL OR end_ts <= coalesce(start_ts, ts) + 1 hour` in its WHERE clause. `measurement_day`, `measurement_month` and `measurement_hour_bin` read it, so the migration drops them with it and creates them again, unchanged.

A new continuous aggregate `measurement_sample` keeps the samples longer than one hour. It has the shape of `measurement_day`, and a column `averaging` (`day` or `long_term`). It groups by day of `ts`, because a continuous aggregate buckets on the time column of its hypertable. Thus a sample with its timestamp at the end of its period goes on the day it ends. It has an index on `(parameter, day)` and no index per id column, as `measurement_month`. It is small: about 280,000 rows on the dev data.

`tables.day_rows(averagings)` gives `measurement_day` with the rows of `measurement_sample` of the given periods, in one UNION ALL. `Fact("day", samples=...)` reads it: `measurements.day_fact` gives the `day` samples to the stats and the exceedance, and every sample to the counts. `SpaceFact` and the download read it with every sample. `Fact("day")` without `samples` stays `measurement_day`.

The relationships chapter keeps `measurement_day` and `measurement_month` without samples. Its per-space path reads `measurement_month` for a period of whole months, and that view has no samples. With samples in `measurement_day` only, the same question gets two answers. A pair of a daily sample with a daily mean is a possible next step.

## Rollout

The migration rebuilds the four views and fills `measurement_sample`. On the local data of 2026-10-23, a refresh of the views took about 8 minutes. The Explore cache needs no step: a change of the code changes `CODE_VERSION`.

The migration drops the views first and fills the new ones last. Until the refresh ends, Explore reads empty views, so the charts, the record counts and the Context menu are blank. The full data takes longer than the local data. If the refresh stops, the old views are already gone. To deploy:

1. Run `alembic upgrade head` outside the hours of use, and before the new backend serves traffic.
2. Make sure that the migration ends without an error. Then make sure that `measurement_day` and `measurement_sample` have rows.
3. If the refresh stopped, run `CALL refresh_continuous_aggregate('<view>', NULL, NULL)` on the four views of `VIEWS` in the migration, in that order, and then on `measurement_sample`.

## Tests

`tests/test_stats_samples.py`:

- A sample of 1 hour or less stays an hourly reading.
- A daily sample is in the daily stats and not in the hourly stats.
- A five-day sample is in the long-term stats only, and in the counts.
- The sample of the fixture (24-hour PM2.5) is now a daily value, in `measurement_sample` and not in `measurement_day` (`tests/test_measurement_load.py`).
