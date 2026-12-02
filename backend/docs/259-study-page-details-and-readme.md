---
status: in_progress
issue: 259
last_updated: 2026-12-02
summary: The expanded rows of the study page tabs show tables and label and value pairs in place of raw JSON.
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
