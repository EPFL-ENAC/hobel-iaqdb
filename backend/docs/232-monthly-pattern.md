---
status: accepted
issue: 232
last_updated: 2026-12-02
summary: Two new dimensions, hemisphere and season. The monthly pattern chart gets an "All years" view, a season grouping and an optional split by climate group or hemisphere. It gives the datasets behind each point and notes the lines that mix climates or hemispheres.
---

# Monthly pattern by climate and hemisphere

Third task of issue #232, from the IAQ Database feedback survey of November 2026.

## Problem

The chart "How levels move through the year" (`PatternFigure.vue`) shows one year at a time. It puts all the data on one line.

Respondent R8 notes that not all climates have four seasons. A calendar month plot without a climate filter tells little. The seasons also flip between the hemispheres: January is winter in Zurich and summer in Sydney.

Respondent R2 wants the number of datasets behind each point, and a season grouping that respects the hemisphere.

## Decision

### Two new dimensions

`/stats/measurements` gets two dimensions in `api/services/explore/dimensions.py`. The SQL lives in `api/services/explore/seasons.py`.

| key | source | `filter_path` | `drill_to` |
| --- | --- | --- | --- |
| `hemisphere` | `north` or `south`, from `building.lat`, else from `building.country` | none | none |
| `season` | `winter`, `spring`, `summer` or `autumn`, from the month and the hemisphere | none | none |

The hemisphere of a building follows these rules, in this order:

1. If the building has a latitude, the hemisphere is `south` below 0 and `north` from 0 up.
2. If the building has a country, the hemisphere is `south` for a country of `SOUTHERN_COUNTRIES` and `north` for the others.
3. If the building has neither, the hemisphere is null.

`SOUTHERN_COUNTRIES` lists the ISO codes of the countries with their capital south of the equator. On the dev data of 2026-11-30, 1,075 of 5,175 buildings have a latitude. All buildings but 2 have a country. Without the second rule, 40% of the CO2 data has no hemisphere.

The seasons are meteorological seasons of three calendar months. In the north, winter is months 12, 1 and 2, and spring is months 3 to 5. Summer is months 6 to 8, and autumn is months 9 to 11. The south swaps winter with summer and spring with autumn. A building without a hemisphere has a null season.

Neither dimension has a filter path, because no chart filters or drills by them. Tropical climates (group A) have no four seasons. The season dimension still gives them one, and the split by climate group shows how flat their line is.

### The chart

The chart gets two more menus. The menus are now these:

| Menu | Choices | Default |
| --- | --- | --- |
| Pollutant | the pollutants with a reference, measured in 3 spaces or more | as before |
| Year | "All years", then each year with 3 spaces or more | "All years" |
| Group by | months, seasons | months |
| Split by | none, climate group, hemisphere | none |

"All years" groups the days by `month_of_year` or by `season`, over the whole period of the filters. A single year groups them by `month` or by `season`. A click on a month of a single year shows its days, as before. The other views have no drill.

A single year by season runs from 1 December of the year before to 30 November. December, January and February are one season in both hemispheres: winter in the north, summer in the south. With a calendar year, January and February of one winter and December of the next winter fell in the same point (review of PR #256).

If the filters start the period later than that December, the year starts with the filters. The note then has no sentence about December. Otherwise the note gives the dates of the year, from `explore_figures.pattern.season_year`. The year menu still offers calendar years.

"All years" is the default because a single year shows only the datasets of that year. The busiest year of CO2 holds less than half of the datasets.

The chart starts with one line, with no split. The reader picks the split by climate group for R8, or by hemisphere. The first version split by climate group by default. The team found one line easier to read first.

Each line is one group of the split, with one color per key. The unknown group is grey. With one line, the chart keeps the middle-half band. With more than one line, it shows the medians only. The share bars under the lines stand side by side, one per line.

The tooltip gives, for each line, the median, the middle half, the datasets and spaces behind the point, and the share above the reference.

### Small samples

A point with fewer than 3 spaces is not shown. The chart uses the `enough` flag of the stats buckets (`232-group-sample-size.md`). The note tells how many points are hidden. A line without a point left is not shown.

The menus leave out the choices with no point to show:

- A `stats` request by `parameter` at `day` grain gives the spaces of each pollutant under the filters. The pollutant menu offers only the pollutants with `enough` true.
- The year request is now `stats` by `year`, not `count`. The year menu offers only the years with `enough` true.
- If the filters leave no pollutant with a reference and enough spaces, the chart says so in place of the lines. The message is "Under these filters, no pollutant with a reference is measured in 3 spaces or more."

A test by season or by month offers the same pollutants on the dev data, but it costs more. On the dev data of 2026-12-01, 12 of the 38 pollutants with a reference have enough spaces. The request for all pollutants takes 0.3 s. The year request takes 10 to 64 ms, against 8 to 33 ms for the count. The dev data has years up to 2093, from wrong dates. These years have too few spaces, so the year menu no longer offers them.

A view can still have no point left, for example a split by climate group where each group has fewer than 3 spaces. Then the chart shows the count of hidden points in place of the lines, as before.

### Mixed lines

A second request counts the readings by `climate_group,hemisphere`, under the same filters and period. From it, the chart finds the lines that mix:

- If a line holds data from the north and from the south, it mixes the hemispheres. This applies only to the months, because the season dimension already aligns the hemispheres.
- If a line holds data from two or more climate groups, it mixes the climates.

An unknown climate group or hemisphere does not count as a second group. The note names the lines that mix, and suggests the season grouping for the hemispheres.

### Files

- Backend: `seasons.py` (new), `dimensions.py`, `tests/test_stats_measurements.py`, and the dimension table of `129-explore-charts-api.md`.
- Frontend: `PatternFigure.vue`, `charts.ts` for the line colors, and the English strings.
- Frontend, new: `patternLines.ts` for the slots, lines and mixed lines, and `patternChart.ts` for the ECharts option.

## Tests

`test_stats_measurements.py` gets one test with four buildings. It covers a hemisphere from a latitude, from a country and from neither. It also covers the season of the same month in the north and in the south.

## Out of scope

- A filter by hemisphere or by season.
- The wet and dry seasons of the tropics.
