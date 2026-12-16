---
status: accepted
issue: 234
last_updated: 2026-12-16
summary: A reader loads a CSV file of their own measurements on the Explore page. A file in the template layout reads at once; any other file goes through a short "Match your columns" step with guessed choices and a live preview. The browser reads it, computes the levels and keeps them in memory. Four charts show the reader's data in violet next to the database. A shared fixture keeps the browser formulas equal to the SQL.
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

The template is the easy path. A file in the template layout reads at once, with no question: the long layout of the data upload (`UPLOAD_DATA/*/time_series/*_long.csv`), cut to five columns, with ISO 8601 timestamps. Any other file goes through the "Match your columns" step (see below), so that the reader can load a logger export without editing it.

A first version (2026-12-04) mapped the columns in a table of abstract roles, and readers found it too hard to use. The step of 2026-12-16 differs in three ways: the choices are guessed, each column shows its first rows under its dropdown, and a line reads one row as the choices say.

| Column | Holds | Example |
| --- | --- | --- |
| `timestamp` | the date and time of the reading, in ISO 8601 | `2024-03-04T08:00:00` |
| `space_id` | the name of the room. Each name is one space in the charts | `Classroom A` |
| `parameter` | the pollutant, by its slug in `/stats/schema` | `co2` |
| `value` | the reading | `480` |
| `unit` | the unit of the value, one of the keys of the parameter's conversions | `ppm` |

The names match the data upload. `unit` takes the place of `real_unit`. The header names are read without case and spaces. Other columns are ignored, so a long file of the data upload reads once its unit column is named `unit`.

The dialog shows a "Download CSV template" button first, then the drop zone, then the layout in a folded panel. It shows the five columns with an example, the first rows of the template, the rules for missing values and time zones, and the list of the pollutants with their units. A button downloads the template, `compare-my-data-template.csv`, which `utils/compare/template.ts` writes in the browser: two rooms, CO2 and air temperature, every hour of one morning. The template reads as it is.

The parameter and the unit are matched without case and special signs: `CO2` is `co2`, `PM2.5` is `pm2_5`, `ug/m3` is `µg/m³` and `C` is `°C`.

PapaParse reads the file in a Web Worker, in steps. The worker keeps only the hourly sums and counts of each space and pollutant. A file of a year at one reading per minute holds 8,760 hours per series in memory. The dialog refuses a file above 500 MB, and a file with more than 10 pollutants.

### Match your columns

`previewFile` reads the first 50 rows with PapaParse, which finds the delimiter. `guessMapping` (`utils/compare/guess.ts`) then gives each column a role:

- a time column: "Date and time", or "Date" and "Time of day" in two columns. The formats are ISO 8601, `DD.MM.YYYY`, `DD/MM/YYYY`, `MM/DD/YYYY` and `YYYY/MM/DD`, each with or without a clock, and Excel serial numbers under a time header (`utils/compare/dates.ts`).
- "Room name", "Pollutant name", "Value" and "Unit", by their header names, for a long file.
- a pollutant with its unit, for a wide file with one column per pollutant. The header is read loosely: `CO2 (ppm)`, `co2_ppm`, `CO₂ [ppm]`, `Temp`, `RH`, `PM2.5` (`utils/compare/names.ts`). A header without a unit gives the usual unit of the pollutant.
- "Ignore this column" for the rest.

`CompareMatch.vue` shows the first five rows, with one dropdown above each column and a unit dropdown under each pollutant column. Two questions show only when needed: the name of the room, when no column holds one (the file name by default), and the day order, when the dates read both ways. A violet line reads one row as the choices say, for example "Row 2 reads as: 4 March 2024 08:00 · office · CO2 480 ppm". "Compare" stays disabled until the mapping has a time and a pollutant, and a line names what is missing. "Replace file" keeps the last choices when the new file has the same header.

The mapping lives in memory with the data. Nothing is saved.

### Errors

The worker stops at the first row it cannot place, and the dialog names the row as a spreadsheet numbers it, the header being row 1:

- a header without one of the five columns, for a file read as the template,
- an empty `space_id`,
- a `parameter` that is not a slug of `/stats/schema`,
- a `unit` that the parameter does not accept. The message lists the units it accepts.

The timestamps are wall-clock times, as in the database. A trailing UTC offset or `Z` is dropped and the clock time is kept, as `measurement.py` does. A value accepts `.` as the decimal mark. A value with one comma between digits and no dot, for example `70,5`, reads as a decimal comma, whatever the delimiter. In a comma-delimited file such a cell is quoted.

### No silent drops

Each row with a known space, pollutant and unit goes to one bin of its series, as in the `load_report` of a dataset:

- `loaded`,
- `missing`: an empty cell or `NA`,
- `unparseable_value`,
- `unparseable_timestamp`: a time that does not read. In the template layout this is ISO 8601 only; in a matched file, the format of the matching.

"Details" in the bar shows these counts for each series. If no value loads, the dialog shows an error and the comparison does not start.

### About the reader's building

The bar has a North and South toggle for the hemisphere of the building, north by default. The season grouping of the monthly pattern needs it (`232-monthly-pattern.md`).

### Comparable studies

The comparison uses the Explore filters, as every chart does. The reader selects comparable buildings with the filters they already know: country, city, climate zone, building type, ventilation and the period.

The reader's data does not follow the filters: it is the whole file, every time.

### Where the reader's data shows

#### The entry and the bar

The upload lives only in the hero, not in the charts. `ExploreHero.vue` gets a framed panel, "Compare your own data", with one line on what it does, a note that the file stays in the browser, and a violet "Upload my data" button. The template is offered in the dialog, not in the hero. The upload button opens `CompareDialog.vue`. A file dragged anywhere over the page shows a violet overlay (`CompareDropOverlay.vue`) and opens the dialog on that file.

A file in the template layout reads at once, and the dialog closes when it is read. Any other file opens the "Match your columns" step first. On an error the dialog stays open, names the row and links to the template.

When the data is loaded, a bar takes the place of the panel, above the counts of the hero. It names the file, the pollutants, the spaces and the period. Its actions are "Details" (the counts of each series), the hemisphere toggle, "Replace file" and "Remove". The filter bar above it chooses the comparable spaces.

The color of the reader's data is violet, `#6b4bb8`, with the tint `#e4dcf3`. The database keeps its teal. The reader's rows also carry the label "Your data", a person icon and the first place, so that the color is not the only sign.

#### How levels spread (`DistributionFigure.vue`)

The table gets a first row, "Your data", in the color of the reader's data. It has the same box as the other rows, at the grain of the reference (hour, day or space). Its share column gives the reader's share of periods at or below the reference.

If the file has no reading of the pollutant of the figure, the row does not show. Its sublabel gives the spaces and the periods of the file. The row is always first, and the database groups keep their order below it. The scale includes the row.

#### Share above the reference (`ExceedanceFigure.vue`)

Each segment of the chart gets a first bar, "Your data", in the color of the reader's data, at the grain of the reference. If the file has no reading of the pollutant of the figure, the bar does not show.

#### Groups (`GroupFigure.vue`, `RangeList.vue`)

The list gets a first row, "Your data", with the middle half and the median at the grain of the reference. It is not clickable and stays at every drill level. The scale includes it. `RangeRow` gets a `mine` flag for the violet style, and the chart image draws it in violet too.

When a file is loaded but has no reading of the pollutant of a figure, the footer of the four figures says so (`CompareNote.vue`).

#### How levels move through the year (`PatternFigure.vue`)

The chart gets one more line, "Your data", in the color of the reader's data. Its points are the medians of the daily means, with no band. The tooltip gives the median, the middle half and the days behind the point.

The line follows the views of the chart:

| View | The reader's points |
| --- | --- |
| All years, by month | each calendar month of the file |
| All years, by season | each season of the file, with the hemisphere of the bar |
| One year, by month or by season | the months or seasons of the file in that year |
| One month, by day | the days of the file in that month |

If the file has no data in the view, the note says so. The minimum of 3 spaces does not apply to the reader's line: the line shows the spaces of the file, and its tooltip says how many.

`PatternFigure.vue` has 523 lines, above the limit of 500. The reader's line goes into a new composable, `useMyPatternLine.ts`, and the request code of the figure moves into a second one, `usePatternRequests.ts`.

### Backend changes

The backend never sees the reader's data. It changes in one place, which serves every reader: `GET /stats/schema` gives each parameter `conversions`, the map of `parameters.csv` from a unit to `{factor, offset}`.

### Files

- Backend: `api/models/explore.py`, `api/services/explore/schema.py` and `129-explore-charts-api.md`.
- Backend tests, new: `tests/test_compare_parity.py`, and `tests/compare_parity/` with the fixture file and the expected values.
- Backend tests, changed: `tests/test_stats_schema.py`.
- Frontend, new state and logic: `stores/compare.ts`, and `parse.ts`, `dates.ts`, `names.ts`, `guess.ts`, `preview.ts`, `levels.ts`, `template.ts` and `compare.worker.ts` in `utils/compare/`.
- Frontend, new views: `CompareDialog.vue`, `CompareMatch.vue`, `CompareFormat.vue`, `CompareBar.vue`, `CompareDropOverlay.vue`, `CompareNote.vue` and `downloadTemplate.ts` in `components/compare/`.
- Frontend, new composables: `useMyPatternLine.ts` and `usePatternRequests.ts`.
- Frontend, new tests: `levels.spec.ts`, `parse.spec.ts`, `dates.spec.ts` and `guess.spec.ts` in `utils/compare/`, with `testParameters.ts`, which reads `parameters.csv` for them.
- Frontend, changed pages and charts: `ExplorePage.vue`, `ExploreHero.vue`, and the figure files `DistributionFigure.vue`, `DistributionTable.vue`, `ExceedanceFigure.vue`, `PatternFigure.vue`, `GroupFigure.vue` and `RangeList.vue`.
- Frontend, changed chart helpers: `patternChart.ts`, `figureDrawings.ts` and `figureImage.ts`.
- Frontend, changed shared files: `models.ts`, `charts.ts`, `quasar.variables.scss` and `app.scss` (`.text-mine`, `.bg-mine`) for the color of the reader's data, and the English strings.
- Tooling: Vitest as a dev dependency, and `npm test` runs it. The path filters of `frontend.yml` include `backend/tests/compare_parity/` and `backend/api/data/parameters.csv`. Those of `backend.yml` already cover it.

## Tests

### The parity fixture

`backend/tests/compare_parity/readings.csv` is a file in the layout of the dialog, as a reader loads it. It has three series: two CO2 spaces in ppb and one air temperature in °F. It covers four days in three months and three seasons: 28 and 29 February, 1 March and 1 June 2024. Room 1 and the temperature have a reading every 5 minutes, room 2 every 10 minutes. The file also has an hour with one reading, a day with no data for room 2, `NA` cells, a value that does not parse, a decimal comma and one bad timestamp.

`backend/tests/compare_parity/settings.json` gives the thresholds, the hemisphere and the period of the requests.

`backend/tests/compare_parity/expected.json` holds the values for each pollutant. `make_expected.py`, in the same folder, computes them in plain Python with the rules of the data upload and of the explore SQL, not with the backend. The file holds:

- the `stats` at the grains `hour`, `day` and `space`,
- the `exceedance` at a threshold, at the same grains,
- the `stats` at `grain=day` by `month_of_year`, by `month` and by `season`,
- the counts of each bin, for each space and pollutant: loaded, missing, unparseable.

Run `make_expected.py` again only on purpose, from `backend/`: `.venv/bin/python -m tests.compare_parity.make_expected`.

`test_compare_parity.py` loads the file as a dataset of one building, through the data upload path, and queries `/stats/measurements`. It compares every value with `expected.json` within a relative 1e-9. The test refuses the binned path: it queries a period that cuts a month, so that `width_for` returns None.

`levels.spec.ts` reads the same files from `../backend/tests/compare_parity/`, and the units from `backend/api/data/parameters.csv`. It runs the parse, the conversion and the levels of the browser, and compares every value with `expected.json` within the same tolerance.

### Other tests

- `parse.spec.ts`: ISO 8601 with a trailing offset, the decimal comma, the missing header columns, the spelling of a pollutant and of a unit, each row error, the limit of 10 pollutants, and the template.
- `dates.spec.ts`: each date format, Excel serial numbers, the time of day, and the day-order question only when both orders read.
- `guess.spec.ts`: the header guesses, a wide logger export, separate date and time columns, a long file with other names, and a wide file and a long file of the same readings that give the same levels.
- `test_stats_schema.py`: a parameter gives its conversions.
- A check in the browser: load a file, read the network panel, and see no request with a value of the file.

## Out of scope

- Layouts other than long and wide, for example several header rows or one sheet per room.
- An upload link in each chart. The upload lives only in the hero.
- One file with several buildings.
- A comparison with the same months as the file. The reader can set the period filter.
- The reader's data in the relationship charts.
- Keeping the reader's data between visits.
- Sending the reader's data to the backend, in any form.
