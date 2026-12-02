---
status: implemented
issue: 238
last_updated: 2026-12-02
summary: Data Hub and Explore linked in both directions — "Explore these datasets" from the filtered study list, and the datasets behind a chart, a bar or a study list opened in the Data Hub with the same filters.
---

# Connecting Data Hub and Explore

Both pages already read one filter model: `stores/filters.ts` (geography, buildings, spaces, instruments, measurement years and `study_ids`, holding study **identifiers**) and `stores/explore.ts` (`parameters`). Neither page ever needed a backend change: `/stats/*` and `/map/buildings` bucket studies by the same `identifier`, so a selection written into the store is exactly what the other page already queries with.

`api/explore.ts` holds both directions of the translation, beside the request builder they mirror. `exploreFilter()` and `exploreRange()` write the stores into a request; `applyExploreParams(params)` is their inverse, reading a request's `filter`, `parameters`, `from` and `to` back into `stores/filters.ts` and `stores/explore.ts`, then calling `notifyUpdate()` once. The string-array criteria live in one table, `ARRAY_CRITERIA` (`$building`, `$space`, `$instrument` → filter key → store field), which `exploreFilter()` and `applyExploreParams()` both read, so the two cannot drift.

`composables/useHubNavigation.ts` is the thin navigation on top: `useHubNavigation().openInDataHub(target)` applies a selection (`filter`, `parameters`, `from`, `to`, and `studyIds`, which becomes `filter.identifier`) and opens `/data-hub` on the Studies list.

## Explore → Data Hub

- `ImageMenu.vue` (every figure card's download menu): "View datasets in Data Hub" opens the datasets behind the chart — its pollutants, under the filters of the card. The trigger reads "Image" or "Image & data" on every card, with its dropdown arrow, whether or not the figure attaches a data export.
- `StudiesDialog.vue` (correlation, pair and relationship figures): "Open in Data Hub" on the footer, keeping the studies the figure fits.
- `charts.ts` bucket clicks (`BucketDetails`, metadata breakdowns): `onBucketClick()` passes the refined bucket straight to `applyExploreParams()` — its criteria, its pollutants and its years — opens the Data Hub on the Studies list, and pushes `/data-hub`. The bucket's scope travels through the store rather than a `?filter=` query, so nothing has to be parsed back on arrival.
- Clicking a `study` bucket still goes straight to the study page, which lists its datasets.

## Data Hub → Explore

`StudyList.vue`: "Explore these datasets", a text action beside the study count, opens Explore on the studies the list shows. The local text search narrows the list beyond the applied filters, so it is written into `study_ids` only when the search is in use — otherwise the filter pills stay as the user set them. The search field keeps the right end of the toolbar on desktop and wraps under the count on narrow lists.

## Known limits

- Embargoed studies are selectable here as anywhere else in the catalogue: the Data Hub lists them with their license, and the download preview (`POST /downloads/estimate`) remains the place where embargoed datasets are named and excluded.
- The selection travels through the shared stores, not the URL: a link copied from either page carries no filters, and the Data Hub's own search, sort and pagination stay out of the URL too.
- A criterion the request does not name leaves the corresponding store field as the user set it; only the fields a chart or a list actually refines are overwritten.
