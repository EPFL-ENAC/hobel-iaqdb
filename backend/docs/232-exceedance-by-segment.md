---
status: accepted
issue: 232
last_updated: 2026-12-02
summary: A new Explore chart gives the share of periods above the reference for each group of a building segment, picked in a menu. Each bar gives the buildings behind it. The exceedance buckets now give their datasets, buildings and spaces.
---

# Exceedance by building segment

Fourth task of issue #232, from the IAQ Database feedback survey of November 2026. A building segment is a group of buildings with one shared property, for example "school" or "1970s".

## Problem

Four of the eight respondents raised this point. Respondent R3 writes that the Explore page shows how much data there is, but not the results. R4 wants to find the building segments with poorer indoor air, and how often each segment exceeds a guideline. R6 wants medians and the 5th to 95th percentiles to compare their own measurements. R1 names the analysis page of indoorco2map as a model.

## Decision

One new chart, "Where levels exceed the reference most" (`ExceedanceFigure.vue`), goes in the reference chapter, after "How each group compares to the reference". A menu picks the segment: building type, construction period, ventilation type or climate group. Each bar is the share of periods above the reference for one group. The period is the averaging period of the reference: hours, days, or spaces for a long-term reference.

### The query

The chart uses the exceedance query of the distribution chart: `agg=exceedance`, with `threshold` and `grain` from the reference. For the pollutant shown, it sends two requests in parallel. The first has no `by` and gives the bar of all the data. The second is by the segment of the menu. A new segment reloads the second request only. The construction period is the existing `construction_decade` dimension.

The `exceedance` buckets now give the sample behind each group, as the `stats` buckets do since `232-group-sample-size.md`:

| Field | Content |
| --- | --- |
| `n_datasets` | The datasets with readings in the group. |
| `n_buildings` | The buildings with readings in the group. This field is new, for both aggregations. |
| `n_spaces` | The spaces with readings in the group. A building whose readings in the group have no space counts as one space. |
| `enough` | `n_spaces` reaches `MIN_GROUP_SPACES`, which is 3. |

`meta.min_spaces` is now there for `exceedance` too. The counts come from the same rows as the share.

Before that, the chart sends four `stats` requests in parallel, `by=[segment, parameter]` at `day` grain. They tell which pollutants have a known group with `enough` true in one segment at least. The pollutant menu offers only these pollutants. For the pollutant shown, the segment menu offers only the segments with such a group. The spaces behind a group are the same at every grain, so `day` is enough.

The share pools all the periods of a group. Thus a large study weighs more than a small one. The bar of all the data is the same pooled share.

### Cost

The three distinct counts sort the rows of each group. Cost on the dev database, local, median of three runs, CO2 above 1,200 ppm by building type:

| Grain | Before | After |
| --- | --- | --- |
| `day` | 34 ms | 53 ms |
| `hour` | 0.18 s | 0.75 s |

The four requests for the menus cost about 0.4 s each, for all the pollutants, and run at the same time. At `hour`, the exceedance query now costs about as much as the `stats` query of the distribution chart (0.9 s). The two run at the same time. The count of buildings adds 6 to 8 percent to both aggregations.

A query in two steps, by space first and then by group, was slower (1.2 s). The planner expects one group per row in the first step, so it sorts on disk. More sort memory did not help. The server cache keeps each result until the catalog version changes or the server restarts.

### The chart

- The chart is a column chart: one vertical bar per group. It has two menus: the pollutant, then the segment. A menu with one choice is not shown.
- If the segment has no group to show for a new pollutant, the chart takes the first segment that has one.
- The first column, "All", is all the data under the filters, the unknown groups included. It has the summary color of the availability chart. The groups follow, worst first. The chart shows every group with enough spaces.
- The share of each column is on top of it. The y axis goes from 0 to 100%. Its title gives the periods, for example "Hours above".
- Under each column, the label gives the group, then its buildings on a second line, for example "1910s" and "2 buildings".
- A label breaks into lines as wide as its column. The labels are aligned at the bottom, so the building counts form one line. The chart measures each label with `graphic.Text` of ECharts, and ends every label as low as the tallest one.
- If a column is narrower than 84 px, the labels turn by 35 degrees, so that a word such as "Single-family" does not break. A turned label longer than 160 px is cut short.
- The tooltip gives the share, the periods, the reference, the datasets and the spaces.
- The group with no known value gets no column. The footer gives its share, for example "No construction period for 71% of the hours". The downloaded image gives it too.
- The groups with `enough` false get no column. The note counts them, for example "Not shown, each with fewer than 3 spaces: 2 construction periods. A building whose readings have no space counts as one space."
- The note also says what one bar is, and that a gap between groups can have other causes than the segment.
- If the filters leave no pollutant with a reference and a group to show, the chart says so in place of the columns. The message is "Under these filters, no group has 3 spaces or more for a pollutant with a reference."
- The reference choice works as in the distribution chart. A new reference reloads the chart, because its periods can change.

This chart replaces two earlier versions. The first showed the four segments side by side, in four panels, and took too much room. The second was one ranked list of horizontal bars, with six groups and a "Show all" dialog.

### Menus and download button

The menus of every chart card are now under its title and its note, at the left. Before, the menus of five cards stood at the right of the title, and their download button stood under the menus. Now the download button is at the top right of every card, at the end of the eyebrow line.

`ChartCard.vue` had two slots for menus: `actions`, at the right of the title, and `controls`, under it. Only the correlation matrix used `controls`. The `actions` slot and the `dropdowns` prop are removed. The five other figures now use `controls`: distribution, groups, exceedance, monthly pattern and pair.

### Files

- Backend: `api/services/explore/measurements.py`, `api/models/explore.py`.
- Frontend, new: `components/explore/ExceedanceFigure.vue`.
- Frontend, changed: `ExplorePage.vue`, `models.ts`, `i18n/en/index.ts`.
- Frontend, changed for the menus of the monthly pattern: `PatternFigure.vue`. See `232-monthly-pattern.md`.
- Frontend, changed for the menus of every card: `ChartCard.vue`, `ImageMenu.vue`, and the five figures with menus. See "Menus and download button" below.

## Tests

`test_groups_give_their_sample` in `tests/test_stats_measurements.py` covers `stats` and `exceedance` at every grain. It tests `n_datasets`, `n_buildings`, `n_spaces`, `enough` and `meta.min_spaces`. The `count` buckets must have no counts.

## Data on the dev database

These numbers are for CO2 above 1,200 ppm, by the hour.

- Building type: 15 groups, 13 with enough spaces. Schools give 45% of the hours.
- Construction period: no period for 71% of the hours.
- Ventilation type: no type for 37% of the hours.
- Climate group: no group for 59% of the hours. The four groups A to D all have enough spaces.

Of the 38 pollutants with a reference, 26 have no group with 3 spaces or more. These are volatile organic compounds, each measured in one space. The pollutant menu does not offer them.

Many groups come from one dataset only. The tooltip gives the datasets, so the reader sees this.

## Out of scope

- The raw values of building type and ventilation type are not uniform. For example, "singlefamily residential" is next to "single_family_residential", and "na" and "yes" are ventilation types. The chart shows the values as they are. A clean-up belongs to the data upload or the vocabulary.
- R6: the distribution chart already gives the medians and the 5th to 95th percentiles, for these groups and more.
- R4 also wants a ranking of the factors that explain the most. That comes later.
- R1: this plan did not study the indoorco2map page in detail.
