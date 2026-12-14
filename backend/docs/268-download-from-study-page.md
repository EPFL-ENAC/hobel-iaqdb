---
status: implemented
issue: 268
last_updated: 2026-12-10
summary: The study page has a "Download data" button. It opens the Explore download dialog on all the measurements of the study, through a filter on the study identifier.
---

# Download from the study page

Issue #268.

## What changed

The header of the study page has a "Download data" button next to the title. All users see it. The admin edit and delete buttons stay after it, for admins only.

The button opens `DownloadDialog.vue`, the dialog of the Explore filter bar. The page gives the dialog three properties:

- `customSelection`: the filter `{"identifier": ["<study identifier>"]}`, no parameters and no years. Thus the selection holds all the datasets and all the parameters of the study.
- `defaultTitle`: the study name, as the title of the download.
- `intro`: a text about this study (`explore_download.study_intro`), in place of the text about the Explore filters.

The button is disabled until the study is loaded, because the selection needs the study identifier.

## Why the email queue

The download uses the existing request flow: `POST /downloads/estimate`, then `POST /downloads`. The archive is built in the background and a link is sent by email.

The study files in S3 are not a choice for this download. `GET /files/{path}` serves them to admins only, because they include studies under data embargo. The queue already applies the embargo, writes the README and `metadata.json`, and keeps the rate limits.

If the study is under data embargo, the dialog shows its datasets in the "Excluded by embargo" list, with no record to download. The submit button is then disabled.

## Backend

No backend code changed. The estimate and the archive already read the top-level `identifier` criterion as a study criterion. `tests/test_download.py::test_estimate_of_one_study` covers it. The test compares the estimate of the study with the estimate of the whole fixture, which holds one study. It also checks that an unknown identifier gives no dataset.
