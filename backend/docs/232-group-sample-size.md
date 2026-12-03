---
status: accepted
issue: 232
last_updated: 2026-12-02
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
| `n_spaces` | The spaces with readings in the group. A building whose readings in the group have no space counts as one space. |
| `enough` | `n_spaces` reaches `MIN_GROUP_SPACES`. |

`meta.min_spaces` gives the minimum, so that the charts can say it. It is there only for `agg=stats`.

The minimum lives in `api/services/explore/measurements.py`:

| Constant | Value | Applies to |
| --- | --- | --- |
| `MIN_GROUP_SPACES` | 3 | each `stats` bucket |

Some readings have no space: a monitor for the whole building, or a space name that the upload did not find in the catalog. A first version counted them in no space. Thus a group made only of such readings always had `enough` false, whatever its number of buildings (review of PR #256). Now, if none of the readings of a building in the group has a space, the building counts as one space. The SQL is `count(distinct space_id) + count(distinct building_id) - count(distinct building_id) filter (where space_id is not null)`.

A building that also has readings with a space does not get one more space. Thus one reading of an unknown space in such a building does not lift a group above the minimum. A reading with neither a building nor a space counts in no space, because nothing tells where it was taken.

On the local database of 2026-12-02, 1,383 of 605,582 daily rows have no space, in two datasets. Dataset 991 has 23 buildings with readings of no space. Dataset 1005 has readings with neither a building nor a space.

The value is the `MIN_SPACES` of #226. The team can change it without other code changes. The rule counts spaces, not datasets: one dataset with 50 spaces is a real sample. The chart shows the datasets. Thus the reader sees a group that comes from a single study.

Below the minimum, the bucket keeps all its numbers. The backend does not drop it, because a chart that lists every dataset of a group needs them all.

The counts come from the rows of the statistics, so they agree with them. `count(distinct dataset_id)` and `count(distinct space_id)` sort the rows of each group once more. Cost on the dev database (87 studies), local, median of three runs, CO2 by building type:

| Grain | Before | After |
| --- | --- | --- |
| `day` | 76 ms | 88 ms |
| `hour` | 0.72 s | 0.90 s |

The rule for readings with no space adds one more distinct count. It was measured with `EXPLAIN ANALYZE` on the local database of 2026-12-02. The `day` query went from 95 ms to 103 ms. The `hour` query went from 1.43 s to 1.53 s.

A separate count query on `measurement_day` takes 66 ms at every grain, which is less at `hour`. But at `grain=raw` with a `qualifier`, its datasets differ from those of the statistics. The `count` buckets do not get the counts: they feed the menus, which need no sample size. The `exceedance` buckets got the counts later, with `n_buildings`, for the exceedance chart (`232-exceedance-by-segment.md`).

On the dev database, for PM2.5, a minimum of 3 spaces hides 5 of 24 countries and about 35 cities, and no building type.

## Frontend

- Each group row gives its datasets and spaces under its name, for example "4 datasets · 12 spaces".
- The two charts hide the groups with `enough` false, in the card and in the "Show all" dialog. The note under the title then ends with "Not shown: 5 countries, each with fewer than 3 spaces. A building whose readings have no space counts as one space." The note is also on the image download.
- If every group is hidden, the chart shows this sentence in place of the figure.
- The note counts only the known groups. The group with no known value is not a country or a type. The Distribution chart shows it as a row when it has enough spaces. Below the minimum, the note does not count it. The range charts never show it.
- The scale covers the groups shown, so a hidden group no longer stretches it.
- The datasets level of the range charts hides nothing. A click on a group lists all its datasets. Each row gives the spaces of the dataset, then its study.
- The two charts no longer send their second request for the datasets. `GroupFigure.vue` sent `agg=count` by group and dataset. `DistributionFigure.vue` sent `/stats/metadata` by group.

## Tests

`tests/test_stats_measurements.py` checks `n_datasets`, `n_spaces`, `enough` and `meta.min_spaces` at every grain. It also checks a group of one space, a group of readings with no space, and the cutoff with a patched minimum. The `count` buckets must have no counts.
