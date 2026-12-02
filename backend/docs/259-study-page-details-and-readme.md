---
status: in_progress
issue: 259
last_updated: 2026-12-02
summary: The expanded rows of the study page tabs show cards, tables and label and value pairs in place of raw JSON. The Files tab lists only the files that exist, without a filter, and shows a README that the backend builds from the catalog.
---

# Study page details and README

Issue #259. The Home and Contribute layout (section 4 of the issue) is left for later.

## 1. Readable expanded rows

The Buildings, Instruments and Datasets tabs of the study page each have a row expander. Before this change, the expanded row printed the raw JSON of the nested records in a `<pre>` block.

`StudyItemDetail.vue` replaces the three blocks. The expanded row is a grey panel with three optional parts, in this order:

- A text: the full dataset description, which the Datasets column cuts at 100 characters.
- Label and value pairs: the building fields that are not table columns.
- The nested records: the spaces, the instrument parameters, or the dataset variables.

Each tab gives its own fields and columns (`DetailField`, `DetailColumn` in `components/models.ts`). The labels come from the contribute forms (`study.space.*`, `study.parameter.*`), and the new `study.variable.*` keys. Coded values show their labels through `optionLabel()` in `utils/options.ts`. If a value is empty, the panel hides its label and value pair.

A space has 23 fields. In a table, the spaces needed a sideways scroll in the narrow tab column. Thus each space is a white card. The cards and the building fields sit in two columns at most, and in one column on a phone. The card title is the space identifier, and the card lists only the fields that have a value. In the upload data, a building holds 1 space at the median and 27 at most, so the cards stay short.

The instrument parameters (4 columns) and the dataset variables (5 columns) fit the panel, so they stay in a table. The table shows all its columns, and an empty cell holds a dash. The table does not use the `data-table` class. Its header is not in capitals and has a light rule, so it looks different from the tab table around it.

The panel has a width of 0 and a minimum width of 100%. Thus an open row does not make the tab table wider, and the tab columns keep their widths. The three tab tables also wrap the text of their cells. Before, the Datasets table printed up to 100 characters of description on one line, and the tab scrolled sideways. The `.data-table__detail` style of the old `<pre>` block is removed.

The frontend has no test runner, so this section has no automated test. `vue-tsc` and `eslint` pass.

## 2. Files tab

`StudyFiles.vue` lost three parts:

- The filter input above the tree.
- The fixed `README.md` and `LICENSE.md` nodes. These files did not exist in S3. A publish writes only `study.json` at the study root and the dataset files. The details panel already shows the license.
- The admin "Download" button, which had no click handler.

The tree nodes now use a key of their own (the file path, or the dataset id) in place of their label. Two datasets can hold files with the same name and size, and the label then is not unique.

The folder of the dataset files is now `files`, its name in S3 (`pub/<identifier>/files/<dataset>/`). Before, the tree called it `datasets`.

## 3. README in the Files tab

The Files tab shows a README card under the file tree, as GitHub does under the file list of a repository.

No upload package holds a README. A README field in Contribute is left for later, with section 4. Thus the backend builds the README from the catalog. `study_readme()` in `api/services/study_readme.py` writes Markdown with these sections, in this order:

- The study name, description and website.
- The files: `study.json` and the `files/<dataset>/` folders.
- The name and description of each dataset.
- Data processing, how to cite (citation and DOI), license, funding and ethics.
- The contributors, with the email only if the contributor made it public.

If a section has no value, the README leaves it out.

`GET /catalog/study/{id}/readme` returns the README as `text/markdown`. The id is the study id or its identifier, as for `GET /catalog/study/{id}`. The route is public, like the study route, because the README holds only public study metadata.

The README is not a file in S3. A publish does not write it, so the tree does not list it, and it shows the catalog at each request. If a later change writes it at publish, the tree can list it next to `study.json`.

`api/study.ts` makes the request. The card renders the Markdown with `q-markdown no-html`, so HTML in a description does not run. It has no heading anchor links, does not turn bare URLs into links, and draws no rule under the headings. If the request fails, the page shows the error notification.

`tests/test_study_readme.py` tests the sections, the order of the datasets and the hidden private email. It also tests the empty sections, the identifier form of the route and the 404 of an unknown study.
