---
status: implemented
issue: 233
last_updated: 2026-11-30
summary: Export preview with eligible and embargoed dataset lists, full archive metadata (README.md and metadata.json with catalog version, units and field definitions), and matched-observation downloads from relationship charts.
---

# Export preview, full download metadata and relationship chart exports

## Preview before download (`POST /downloads/estimate`)

`datasets_statement()` switches to the `measurement_day` continuous aggregate whenever date bounds (`from`/`to`) or `$building`, `$space` or `$instrument` criteria are present, so the preview matches the full Explore filter instead of returning a study-only upper bound.

`DownloadEstimate` now returns two per-dataset lists alongside the summary totals:

- `datasets`: eligible datasets (`dataset_id`, `dataset`, `study`, `study_name`, `n_records`)
- `embargoed_datasets`: datasets matching the selection that are excluded due to an active study data embargo

`DownloadDialog.vue` renders both lists before submission so users can inspect which datasets and record counts are included or left out by embargo.

## Full metadata in download archives

Inside the `repeatable_read` export snapshot, `build_archive()` reads the current `catalog_version` row and writes both:

- an enriched `README.md` containing the database version, active filters, a parameter/unit table, column field definitions, study licenses/citations/DOIs, and excluded embargoed studies;
- a machine-readable `metadata.json` at the root of the ZIP carrying the same structured metadata.

## Matched observations from relationship charts

`POST /downloads/relationships` exports the matched observations behind both relationship charts (`RelationshipFigure`: space-level metric × pollutant; `PairFigure`: hourly pollutant × pollutant pairs) as a direct ZIP containing `observations.csv`, `README.md` and `metadata.json`:

- Every row includes `study_id`, `dataset`, `building_id`, `space_id`, `x_variable`/`x_value`, `y_variable`/`y_value`/`y_unit`, plus all `Building` metadata columns derived dynamically from the SQLModel schema (`building_*`).
- Embargoed studies are excluded using the same `EMBARGOED_STUDIES` query as raw downloads.
- Direct downloads are capped at `500,000` rows (`RELATIONSHIP_DIRECT_LIMIT`). Selections above the cap return `413`, and `RelationshipDownload.vue` opens `DownloadDialog` prefilled with the chart's `(x, y)` selection so the same ZIP is built via the background email queue.

The matched-observation export is reached from the chart's unified download menu (`ImageMenu.vue`, under "Underlying data", with the observation count as its caption) rather than from the card footer.
