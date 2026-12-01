---
status: accepted
issue: 232
last_updated: 2026-11-30
summary: Each stats bucket of /stats/measurements gives its datasets and spaces, and enough false below 3 spaces. The group charts show the two counts on each row, hide the groups below the minimum and say how many they hide.
---

# Sample size of each group

Second task of issue #232, from the IAQ Database feedback survey of November 2026. It applies the idea of #226 (`226-correlation-minimum-sample.md`) to the group charts.

## Problem

Respondent R3 sees the most extreme studies at the top of the group charts, whatever their sample size. A country or a city with one room can have the highest median. Respondent R2 wants the number of datasets behind each point.

Two charts compare groups:

- "How each group compares to the reference" (`DistributionFigure.vue`) gives one row per country, city, climate, building type, ventilation or space type.
- The three range charts of the relationships chapter (`GroupFigure.vue`) give one row per ventilation type, climate or building type. A click on a row lists the datasets of that group.

Both showed the number of datasets of each group. Each chart got it from a second request, and the two requests counted in different ways. Neither showed the spaces.

## Decision

The `stats` buckets of `/stats/measurements` get three fields, at every grain:

| Field | Content |
| --- | --- |
| `n_datasets` | The datasets with readings in the group, under the filters and the period. |
| `n_spaces` | The spaces with readings in the group. A reading without a known space does not count. |
| `enough` | `n_spaces` reaches `MIN_GROUP_SPACES`. |

`meta.min_spaces` gives the minimum, so that the charts can say it. It is there only for `agg=stats`.

The minimum lives in `api/services/explore/measurements.py`:

| Constant | Value | Applies to |
| --- | --- | --- |
| `MIN_GROUP_SPACES` | 3 | each `stats` bucket |

The value is the `MIN_SPACES` of #226. The team can change it without other code changes. The rule counts spaces, not datasets: one dataset with 50 spaces is a real sample. The chart shows the datasets. Thus the reader sees a group that comes from a single study.

Below the minimum, the bucket keeps all its numbers. The backend does not drop it, because a chart that lists every dataset of a group needs them all.

The counts come from the rows of the statistics, so they agree with them. `count(distinct dataset_id)` and `count(distinct space_id)` sort the rows of each group once more. Cost on the dev database (87 studies), local, median of three runs, CO2 by building type:

| Grain | Before | After |
| --- | --- | --- |
| `day` | 76 ms | 88 ms |
| `hour` | 0.72 s | 0.90 s |

A separate count query on `measurement_day` takes 66 ms at every grain, which is less at `hour`. But at `grain=raw` with a `qualifier`, its datasets differ from those of the statistics. The `count` buckets do not get the counts: they feed the menus, which need no sample size. The `exceedance` buckets got the counts later, with `n_buildings`, for the exceedance chart (`232-exceedance-by-segment.md`).

On the dev database, for PM2.5, a minimum of 3 spaces hides 5 of 24 countries and about 35 cities, and no building type.

## Frontend

- Each group row gives its datasets and spaces under its name, for example "4 datasets · 12 spaces".
- The two charts hide the groups with `enough` false, in the card and in the "Show all" dialog. The note under the title then ends with "Not shown: 5 countries, each with fewer than 3 spaces." The note is also on the image download.
- If every group is hidden, the chart shows this sentence in place of the figure.
- The scale covers the groups shown, so a hidden group no longer stretches it.
- The datasets level of the range charts hides nothing. A click on a group lists all its datasets. Each row gives the spaces of the dataset, then its study.
- The two charts no longer send their second request for the datasets. `GroupFigure.vue` sent `agg=count` by group and dataset. `DistributionFigure.vue` sent `/stats/metadata` by group.

## Tests

`tests/test_stats_measurements.py` checks `n_datasets`, `n_spaces`, `enough` and `meta.min_spaces` at every grain. It also checks a group of one space and the cutoff with a patched minimum. The `count` buckets must have no counts.
