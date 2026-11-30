---
status: accepted
issue: 228
last_updated: 2026-11-30
summary: The Collection chapter of Explore gets three coverage charts, by space type, by time resolution and by study duration. The time resolution is a new column of `dataset_parameter`: the median time step per dataset and pollutant. A migration adds it empty. Data upload fills it, and `make fill-time-steps` fills it for the data loaded before. Time resolution and study duration are new dimensions in bands, which keep their order and drill like the other dimensions. Instrument grade, calibration and filtration wait for #235. The count of paired indoor and outdoor data waits for #236. The measurement period chart counts the datasets with readings in each year, in place of a running total. In "What is measured", a click on a pollutant drills down to its countries, cities and studies.
---

# 228: Coverage by space type, time resolution and study duration

From the IAQ Database feedback survey of November 2026, raised by three participants. Only 3 of 8 participants said that no coverage information was missing.

## Problem

The overview of Explore shows the coverage by country, building type, climate and ventilation. Participants also asked for these views:

1. Space type, with outdoor air and HVAC air.
2. Time resolution of the measurements.
3. Study duration, because some users look for long datasets.
4. Instrument grade, calibration and filtration.
5. The number of projects with paired indoor and outdoor data.

The database stores the space type and the study duration. It does not store the time resolution, but it can derive it from the readings.

## Decision

The Collection chapter gets a third row of three charts. Each chart counts entities per category and drills down on a click, like the other coverage charts.

| Chart | Counts at first | Drill path |
| --- | --- | --- |
| Space type | spaces | space type, country, city, study |
| Time resolution | datasets | time resolution, pollutant, study |
| Study duration | studies | study duration, study |

The menu of each chart can count the other entities. A sentence under each chart title defines its aspect.

### Time resolution

The time step of a reading is the time that it covers:

1. For a sample with an end time, the time step is the period of the sample.
2. For other readings, the time step is the time to the next reading of the same space, instrument and pollutant.

The time resolution of a dataset and pollutant is the median of these time steps. Repeated timestamps give a time step of zero, and the median leaves them out. A pollutant with a single reading and no period has no time resolution.

The column `dataset_parameter.time_step` stores the median in seconds. `MeasurementService._summarize` fills it at data upload, in the statement that makes the other summary columns. The migration `5c1e7a9b3f20` adds the column, empty. The backend runs the migrations before it starts, so the migration does not read the readings. After the deploy, you run `make fill-time-steps` once. It fills the time step of the data loaded before, one dataset per transaction. If you stop it, run it again: it continues with the datasets that have no time step. A dataset without the readings to compute one stays empty, and each run reads it again, which is fast.

A dataset has one time resolution per pollutant. The `time_resolution` dimension reads the joined `dataset_parameter` row, so a count with selected pollutants uses the time resolution of these pollutants only. A dataset with pollutants in several bands counts in each band, and the chart says so.

### Bands

The time resolution and the study duration are numbers. The charts group them in bands. A band includes its upper limit, and its key is the limit below it. The first band has the key "0".

| Time resolution key | Band | Dataset and pollutant pairs, local data |
| --- | --- | --- |
| 0 | 1 min or less | 165 |
| 60 | 1–5 min | 444 |
| 300 | 5–15 min | 57 |
| 900 | 15 min–1 h | 60 |
| 3600 | 1 h–1 day | 23 |
| 86400 | 1 day–2 weeks | 43 |
| 1209600 | Over 2 weeks | 83 |

117 local pairs have no time step. Their summary rows have no readings in `measurement`, for example after a partial data upload. A full data upload gives them a time step.

Loggers use exact time steps, for example 300 s. Because a band includes its upper limit, a 5-minute logger is in the band "1–5 min". The band over 2 weeks holds monthly and yearly samples.

| Study duration key | Band | Studies, local data |
| --- | --- | --- |
| 0 | 1 month or less | 7 |
| 1 | 2–3 months | 14 |
| 3 | 4–6 months | 12 |
| 6 | 7–12 months | 16 |
| 12 | 1–2 years | 16 |
| 24 | Over 2 years | 12 |

10 local studies have no duration.

The bounds are in `TIME_RESOLUTION` and `STUDY_DURATION` in `api/services/explore/dimensions.py`. The labels are in `KEY_OPTIONS` in `frontend/src/components/plots/charts.ts`. If you change the bounds, change the labels too.

The buckets of a band dimension come in the order of their keys, as numbers. The other category dimensions come by count. An entity with no value is in the null bucket, which the chart shows as "Unknown".

### Filters

A click on a band adds a filter criterion with its key. A list of keys matches each band in it, and `null` matches no value. An unknown key gives an error 422.

1. `study_duration` is a top-level criterion on the study.
2. `$dataset.time_resolution` keeps the `dataset_parameter` rows in the band. A metadata count applies it to the joined row. A measurement query keeps the readings of the dataset and pollutant pairs in the band. The raw readings cap and the download sum the rows in the band (`apply_dataset_criteria`).

## Measurement period

The chart "When were datasets measured" showed the running total of datasets by the year of their first reading. Only 4 of 8 participants found the date that a dataset was added useful. The chart now shows the years that each dataset covers.

1. One bar is one year. It counts the datasets with readings in that year. A dataset that covers several years counts in each of them.
2. The request is `agg=count` by `year` and `dataset` over `measurement_day`. It always sends the selected years as `from` and `to`.
3. The tooltip also gives the datasets that started in that year. If a dataset began before the selected years, it counts as started in the first of them.

The chart "How long the studies ran" gives the study duration that R3 asked for.

The range is always explicit because some readings have wrong dates. Locally, datasets 1040, 1041 and 1047 have readings on 1970-01-01, the zero of Unix time. Dataset 1089 has readings in every year from 2027 to 2093. A data clean-up must correct these dates.

## Drill from a pollutant

Seven of 8 participants found a drill from a pollutant useful. Six of 8 agreed with the order pollutant, country, city, study. In "What is measured", a click on a pollutant now goes down that path. A click on a study opens its details, then its page, as `228-details-before-datasets.md` describes.

1. The chart keeps its own first level: the pollutants with their count columns and the search. The levels below it are the metadata drill of the other overview charts. `ownFirst` in `useMetadataDrill` tells the drill that the figure draws the first level, so the drill loads only the levels below it.
2. The levels below count datasets. If the menu counts spaces, they count spaces. Records are not an entity, so in the records mode the levels below count datasets. The bar header and the eyebrow say so.
3. The metadata count of datasets per pollutant is equal to the coverage count of the first level for every local pollutant. Thus the two levels agree.
4. If you pick another count in the menu, the chart goes back to the pollutants, as the other overview charts do.

The path is the `path` of `CoverageFigure` in `ExplorePage.vue`, as for the other overview charts.

## Cost

The time step needs a window function over the readings of a dataset. It takes about 1.2 s per million readings. `make fill-time-steps` read the 268 million local readings in about 5 minutes. A data upload takes the same time per dataset, in addition to the load.

## Not in this change

1. Instrument grade, calibration and filtration need new metadata from #235.
2. The count of projects with paired indoor and outdoor data waits for #236.
3. The space type vocabulary has no HVAC air type, and no data uses one.
4. The data spells outdoor air in three ways: "outdoor", "ambient/outdoor" and "outdoor air". The chart shows three bars until a data clean-up joins them.

## Tests

1. `test_dataset_parameter_summary` and `test_time_step_takes_the_period_of_a_sample` cover the time step at data upload.
2. `test_time_resolution_counts_and_drills` covers the counts, the drill, the order of the bands and the empty state.
3. `test_study_duration_counts_and_drills` covers the counts, the drill, the null band and the refused keys.
4. `test_fill_time_steps_of_data_loaded_before` covers the fill after the migration, and that a second run continues where the first stopped.
5. `test_raw_cap_reads_the_time_resolution` and `test_estimate_reads_the_time_resolution` cover the time resolution in the raw readings cap and in the download.
