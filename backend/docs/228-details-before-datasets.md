---
status: accepted
issue: 228
last_updated: 2026-11-30
summary: In the overview charts of Explore, a click on a study opens a small panel before the study page. The study is the last level of every drill. The panel gives the datasets, buildings, spaces and records in the bar, the period, the parameters with their units and the main countries. Its button opens the study and its datasets. The records come from the measured days, so they follow every filter.
---

# 228: On a bar click, show details before the datasets

From the IAQ Database feedback survey of November 2026. Seven of 8 participants preferred to see details before the datasets.

## Problem

In the overview charts, a click on a bar goes down one level of the drill. On the last level, a click on a study opened the study page at once. The user left Explore before they saw what the study holds within the chart.

## Decision

1. A click on a bar of the last level opens a small panel. The last level of every overview chart is the study.
2. The panel shows the facts of the bar in the table below.
3. The button "Open the study and its datasets" opens the study page. If the last level is not a study, the button opens the datasets.
4. A click on the other levels still drills down at once. Seven of 8 participants found the drill useful.

| Fact | Request |
| --- | --- |
| Studies, datasets | `GET /stats/metadata`, `entity=datasets`, `by=study` |
| Buildings | `GET /stats/metadata`, `entity=buildings`, `by=study` |
| Spaces | `GET /stats/metadata`, `entity=spaces`, `by=study` |
| Main countries | `GET /stats/metadata`, `entity=datasets`, `by=country` |
| Records, period, parameters | `GET /stats/measurements`, `agg=count`, `by=parameter,month` |

Each request takes the filter of the bar. That filter holds the filters of Explore, the levels above the bar and the bar itself. In "What is measured", it also holds the pollutant.

A building and a space lie in one study. Thus the sum of the study buckets is the count of distinct buildings and spaces. The summary at the top of Explore uses the same rule for datasets.

If the bar is a study, the panel does not show the count of studies. If the bar is a country, the panel does not show the countries. The main countries are the three with the most datasets, each with its count of datasets.

`BucketDetails.vue` draws the panel. `useMetadataDrill` opens it from the last level, so `MetadataFigure` and `CoverageFigure` get it from the same code.

### Records and period

The records come from the measured days (`agg=count`), not from the coverage of whole datasets (`agg=coverage`). A dataset can hold readings of buildings and spaces outside the bar. For example, a local study in London has 16,915,583 records in its datasets. Its 3 living rooms with the ventilation type "other" hold 1,240,061 of them. The day count gives the second number.

Without a building, space, instrument or year filter, the two counts agree. A local study in Portland has 10,347,924 records in both counts. Each request takes less than 0.1 s locally, because the bar holds one study.

The period is the first and the last month with readings.

### Units

The data upload converts each reading to the unit of its parameter. Thus each parameter has one unit. The panel writes the unit after the name of the parameter, for example "CO₂ (ppm)". It names the four parameters with the most records and gives the count of the others.

## Not in this change

1. A click on a bar of the other levels does not open the panel. There, the panel needs a second click to drill down, or a link to the datasets in the Data Hub. The Data Hub does not read a filter from its URL. The survey item "Connect Data Hub and Explore in both directions" asks for that link.
2. In the relationship charts, a click on a dataset row still opens its study at once. These rows are ranges, not bars.

## Tests

The frontend has no unit tests. A script sent the five requests in process for a study under each of the eight overview paths. Each one returned the status 200.
