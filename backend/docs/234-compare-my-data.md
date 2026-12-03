---
status: accepted
issue: 234
last_updated: 2026-12-03
summary: A reader loads a CSV file of their own measurements on the Explore page. The browser maps its columns, computes the levels and keeps the file. Three charts show the reader's data next to the database. A new card ranks each space of the file among comparable spaces. A shared fixture keeps the browser formulas equal to the SQL.
---

# Compare my data

Issue #234, from the IAQ Database feedback survey of November 2026. Related to #219.

## Problem

Three respondents want to compare their own measurements with the database.

- R6 wants to compare their measurements with similar buildings, cities or countries.
- R4 asks for benchmarks among similar peers.
- R5 describes the workflow. The reader loads a CSV file and maps its parameters, units and timestamps. The reader selects comparable studies, and the charts overlay the measurements.

R5 adds a constraint: the data stays in the browser. Practitioners often cannot share the data of their clients.

## Decision

### The data stays in the browser

The file never leaves the browser. These rules apply:

1. The browser reads the file. No request carries the file, a reading or a value computed from the file.
2. The comparison requests carry only the Explore filters, the pollutants and the grain, as the charts send today. The backend cannot tell that a reader compares data.
3. The readings live in memory, in one Pinia store. Nothing goes to `localStorage`, to IndexedDB or to a cookie. A reload of the page discards the data.
4. The chart images include the reader's data, because the browser draws them. The data downloads of `DownloadDialog.vue` never include it.

The page says rule 1 in the dialog, in one sentence, before the reader picks a file.

### Exception to "the backend is the single source of truth"

The team rule puts every formula in the backend. Rule 1 above makes this impossible for the reader's own data: the backend cannot compute levels from readings it never receives. So the browser computes these values, and only for the reader's file:

- the hourly mean of each series and hour,
- the daily mean and the mean over the period, weighted by the readings,
- the percentiles, the mean, the standard deviation, the minimum and the maximum of these means,
- the share of means above a reference.

Each formula copies the SQL that computes the same value for the database:

| Value | SQL that the browser copies |
| --- | --- |
| hourly mean | `measurement_hour`: `avg(value)` by series and `time_bucket('1 hour', ts)` |
| daily mean | `measurement_day`: `sum(mean * n) / sum(n)` of the hours of the day |
| mean over the period | `SpaceFact` in `facts.py`: `sum(mean * n) / sum(n)` of the days |
| percentiles | `percentile_cont`: linear between the two ranks around `share * (count - 1)` |
| weighted mean | `_measures` in `measurements.py`: `sum(mean * n) / sum(n)` |
| standard deviation | `stddev_samp` of the means |
| share above | `count(*) filter (where mean > threshold) / count(*)`: strictly above |

The unit factors come from the backend. `/stats/schema` gives the conversions of `parameters.csv` for each parameter, and the browser applies `value * factor + offset` as the data upload does (`measurement.py`).

A shared fixture guards the copy. A test on each side computes the same values from the same file, and both compare them with one expected file (see Tests). If the SQL changes and the browser does not, one of the two tests fails.

At `grain=hour`, the database percentiles come from `measurement_hour_bin` and are within one bin width of the exact value (`bins.py`). The reader's percentiles are exact. The difference is smaller than one bin width, and the chart notes do not mention it.

### The file

The first version reads a wide CSV file: one timestamp column and one column per measured value. Most data loggers export this shape. The long format of the IAQ DB template is out of scope.

PapaParse reads the file in a Web Worker, in steps. The worker keeps only the hourly sums and counts of each series. A file of a year at one reading per minute holds 8,760 hours per series in memory. The dialog refuses a file above 500 MB.

The reader maps the columns in a table, one row per column of the file:

| Setting | Choices | Default |
| --- | --- | --- |
| Role | timestamp, pollutant, ignore | the first column that parses as a time is the timestamp. A column whose name matches a parameter is a pollutant. The others are ignored |
| Pollutant | the parameters of `/stats/schema` | the parameter whose slug or label matches the column name |
| Unit | the units of the parameter's conversions | the canonical unit, or the unit in the column name, for example `CO2 [ppb]` |
| Timestamp format | ISO 8601, `dd.MM.yyyy HH:mm`, `dd/MM/yyyy HH:mm`, `MM/dd/yyyy HH:mm`, Unix seconds | the first format that parses the first 100 rows |

Each column with the pollutant role is one series. Two or more columns can map to the same pollutant, for example `CO2 room 1` and `CO2 room 2`. They are two spaces of the reader's building.

The table shows the first five values of each mapped column after the conversion, so the reader can see a wrong unit.

The timestamps are wall-clock times, as in the database. A trailing UTC offset or `Z` is dropped and the clock time is kept, as `measurement.py` does. A value accepts `.` as the decimal mark. A value with one comma between digits and no dot, for example `70,5`, reads as a decimal comma, whatever the delimiter. In a comma-delimited file such a cell is quoted.

### No silent drops

Each row of a mapped column goes to one bin, as in the `load_report` of a dataset:

- `loaded`,
- `missing`: an empty cell or `NA`,
- `unparseable_value`,
- `unparseable_timestamp`: the whole row.

The summary step shows these counts for each series. If no value loads, the dialog shows an error and the comparison does not start.

### About the reader's building

The summary step asks for the hemisphere of the building: north or south, north by default. The season grouping of the monthly pattern needs it (`232-monthly-pattern.md`).

### Comparable studies

The comparison uses the Explore filters, as every chart does. The reader selects comparable buildings with the filters they already know: country, city, climate zone, building type, ventilation and the period.

The bar of the reader's data (see below) has a link "Choose comparable buildings". It opens the filter drawer.

The reader's data does not follow the filters: it is the whole file, every time.

### Where the reader's data shows

#### The entry and the bar

`ExploreHero.vue` gets a "Compare my data" button. It opens `CompareDialog.vue`, with three steps: the file, the columns, the summary.

When the data is loaded, a bar under the hero names the file, the pollutants, the spaces and the period. It has three actions: "Choose comparable buildings", "Edit the columns" and "Remove my data".

#### How levels spread (`DistributionFigure.vue`)

The table gets a first row, "Your data", in the color of the reader's data. It has the same box as the other rows, at the grain of the reference (hour, day or space). Its share column gives the reader's share of periods at or below the reference.

If the file does not map the pollutant of the figure, the row does not show. Its sublabel gives the spaces and the periods of the file. The row is always first, and the database groups keep their order below it. The scale includes the row.

#### Share above the reference (`ExceedanceFigure.vue`)

Each segment of the chart gets a first bar, "Your data", in the color of the reader's data, at the grain of the reference. If the file does not map the pollutant of the figure, the bar does not show.

#### How levels move through the year (`PatternFigure.vue`)

The chart gets one more line, "Your data", in the color of the reader's data. Its points are the medians of the daily means, with no band. The tooltip gives the median, the middle half and the days behind the point.

The line follows the views of the chart:

| View | The reader's points |
| --- | --- |
| All years, by month | each calendar month of the file |
| All years, by season | each season of the file, with the hemisphere of the summary step |
| One year, by month or by season | the months or seasons of the file in that year |
| One month, by day | the days of the file in that month |

If the file has no data in the view, the note says so. The minimum of 3 spaces does not apply to the reader's line: the line shows the spaces of the file, and its tooltip says how many.

`PatternFigure.vue` has 523 lines, above the limit of 500. The reader's line goes into a new composable, `useMyPatternLine.ts`, and the request code of the figure moves into a second one, `usePatternRequests.ts`.

#### Rank among comparable spaces (new, `RankFigure.vue`)

If the reader's data is loaded, a new card opens the reference chapter. It has one row per series of the file:

> Room 1, CO2: a mean of 845 ppm over the file. This is higher than in 72% of the 1,234 comparable spaces.

The mean of the series is its mean over the period of the file, as `grain=space` computes it for a database space. The rank comes from the database quantiles of the space means (see below): the browser reads the share of spaces below the reader's mean on a straight line between the two quantiles around it.

The note of the card says that each database space has its own period and season. A file of two winter weeks compares with spaces measured over other months.

If a pollutant has fewer than `min_spaces` comparable spaces, its rows say so in place of a rank, with the count.

### Backend changes

The backend never sees the reader's data. It changes in two places, both of which serve every reader.

1. `GET /stats/schema`: each parameter gets `conversions`, the map of `parameters.csv` from a unit to `{factor, offset}`.
2. `GET /stats/measurements`: a new aggregation, `agg=quantiles`. Each bucket gets `quantiles`, a list of 101 values: the `percentile_cont` of the shares 0, 0.01, … 1. It also gets the sample and `enough`, as `stats` does. It accepts `grain=space` only and answers 422 for another grain, because the rank card is its only user.

The rank card sends one request: `agg=quantiles&by=parameter&grain=space` with the pollutants of the file (10 at most), the Explore filters and the period. Its cost is the cost of `agg=stats` at `grain=space`.

`129-explore-charts-api.md` gets the new aggregation in §4 and §7.

### Files

- Backend: `api/models/explore.py`, `schema.py` and `measurements.py` of `api/services/explore/`, and `129-explore-charts-api.md`.
- Backend tests, new: `tests/test_compare_parity.py`, and `tests/compare_parity/` with the fixture file and the expected values.
- Backend tests, changed: `tests/test_stats_measurements.py` and `tests/test_stats_schema.py`.
- Frontend, new state and logic: `stores/compare.ts`, and `parse.ts`, `levels.ts` and `compare.worker.ts` in `utils/compare/`.
- Frontend, new views: `CompareDialog.vue`, `CompareColumns.vue` and `CompareBar.vue` in `components/compare/`, and `components/explore/RankFigure.vue`.
- Frontend, new composables: `useMyPatternLine.ts`, `usePatternRequests.ts`, and `useFilterDialog.ts`, which lets the bar of the reader's data open the filters on the buildings.
- Frontend, new tests: `levels.spec.ts` and `parse.spec.ts` in `utils/compare/`.
- Frontend, changed pages and charts: `ExplorePage.vue`, `ExploreHero.vue`, and the four figure files `DistributionFigure.vue`, `DistributionTable.vue`, `ExceedanceFigure.vue` and `PatternFigure.vue`.
- Frontend, changed chart helpers: `patternChart.ts`, `figureDrawings.ts` and `figureImage.ts`, and `FilterBar.vue`.
- Frontend, changed shared files: `models.ts`, `charts.ts` and `quasar.variables.scss` for the color of the reader's data, and the English strings.
- Tooling: Vitest as a dev dependency, and `npm test` runs it. The path filters of `frontend.yml` include `backend/tests/compare_parity/`. Those of `backend.yml` already cover it.

## Tests

### The parity fixture

`backend/tests/compare_parity/readings.csv` is a wide file, as a reader loads it. It has a timestamp column and three value columns: two CO2 spaces in ppb and one air temperature in °F. It covers four days in three months and three seasons: 28 and 29 February, 1 March and 1 June 2024. Room 1 and the temperature have a reading every 5 minutes, room 2 every 10 minutes. The file also has an hour with one reading, a day with no data for room 2, `NA` cells, a value that does not parse, a decimal comma and one bad timestamp.

`backend/tests/compare_parity/mapping.json` maps the columns as a reader would. It also gives the thresholds, the hemisphere and the period of the requests.

`backend/tests/compare_parity/expected.json` holds the values for each pollutant. `make_expected.py`, in the same folder, computes them in plain Python with the rules of the data upload and of the explore SQL, not with the backend. The file holds:

- the `stats` at the grains `hour`, `day` and `space`,
- the `exceedance` at a threshold, at the same grains,
- the `stats` at `grain=day` by `month_of_year`, by `month` and by `season`,
- the counts of each bin: loaded, missing, unparseable.

Run `make_expected.py` again only on purpose, from `backend/`: `.venv/bin/python -m tests.compare_parity.make_expected`.

`test_compare_parity.py` loads the fixture as a dataset of one building, through the data upload path, and queries `/stats/measurements`. It compares every value with `expected.json` within a relative 1e-9. The test refuses the binned path: it queries a period that cuts a month, so that `width_for` returns None.

`levels.spec.ts` reads the same two files from `../backend/tests/compare_parity/`. It runs the parse, the conversion and the levels of the browser, and compares every value with `expected.json` within the same tolerance.

### Other tests

- `parse.spec.ts`: each timestamp format, a trailing offset, the decimal comma, the unit in a column name.
- `test_stats_measurements.py`: `agg=quantiles` at `grain=space` gives 101 values, its first and last are the minimum and the maximum, and another grain gives 422.
- `test_stats_schema.py`: a parameter gives its conversions.
- A check in the browser: load a file, read the network panel, and see no request with a value of the file.

## Out of scope

- The long format of the IAQ DB template, and one file with several buildings.
- A comparison with the same months as the file. The reader can set the period filter.
- The reader's data in the relationship charts.
- Keeping the reader's data between visits.
- Sending the reader's data to the backend, in any form.
