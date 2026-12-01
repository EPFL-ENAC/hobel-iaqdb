---
status: accepted
issue: 228
last_updated: 2026-11-30
summary: Every completeness percentage of Explore now shows its count, "X of Y buildings". The completeness card and the filter dialog get the count from the same request, so they agree. If a field holds a value, it is filled in. An empty text or "unknown" does not count. Instruments are a new entity of the availability count. "What is measured" counts studies and spaces per pollutant and keeps the share in the tooltip. The unit field is mostly empty because the upload form never asks for it and most columns have no unit.
---

# 228: Show the counts behind every completeness percentage

From the IAQ Database feedback survey of November 2026, raised by three participants. Five of 8 participants said that the completeness percentage is useful.

## Problem

Participants saw these problems:

1. In "What is measured", the share is above 99% for nearly every pollutant. It does not help to compare them.
2. On the Buildings tab, the completeness card shows 90% for socioeconomic status. The filter dialog shows 36% for the same field.
3. The definition of "complete" is not clear.
4. Only 4% of the datasets have a unit.

## Cause of the two percentages

The two places counted different things.

| Place | What it counted | Local result |
| --- | --- | --- |
| Completeness card | Buildings with any text in the field, "unknown" included | 4,692 of 5,175 (90%) |
| Filter dialog | Datasets per value, summed over the values, "unknown" left out | 87 of 235 (36%) |

The two rules were both wrong. If a study did not know a value, the catalog writes "unknown". Thus "unknown" is no value. The sum of the dialog counted a dataset once for each building value that it holds, so its total was not a count of datasets.

## Decision

### Definition of filled in

If a field holds a value, it is filled in. NULL, an empty text and the text "unknown" are no value. The comparison ignores case and the spaces around the text. `is_filled` in `api/services/explore/metadata.py` applies this rule in the availability count. If a number column is not NULL, it is filled in.

The completeness card and the filter dialog show this one-line definition: "If a field holds a value, it is filled in. An empty field and the value "unknown" do not count."

### One count for both places

The completeness card and the filter dialog both call `GET /stats/metadata` with `agg=availability`. The count is of the entity that holds the field:

| Field | Entity |
| --- | --- |
| Socioeconomic status, age group, outdoor environment, construction year | buildings |
| Occupancy, air filtration | spaces |
| Instrument grade, placement | instruments |

Both places write the count as "X of Y". The card shows it in a column next to the share. The dialog shows "filled in for 1,234 of 5,175 buildings" after the heading of the field.

Both counts follow the filters. The card uses the applied filters. The dialog uses the draft and leaves out the criteria of the field itself, as its value counts do. Thus the two counts are equal until you filter on that field.

### Instruments

The instrument fields have no other count that follows the filters, so `instruments` is a new entity of the metadata count. If an instrument holds readings in scope, it is in scope. The join goes through `instrument_links`, so a filter on a building, a space or a pollutant keeps only the instruments with readings there.

### What is measured

The bars stay as they are. The share column changes into two count columns:

| Bars count | Columns |
| --- | --- |
| Datasets | Studies, spaces |
| Spaces | Studies, datasets |
| Records | Studies, spaces |

The tooltip of a row keeps the share, for example "Measured in 120 of 235 datasets in scope (51%)". The "Other" row shows no count in the columns. A study or a space with several of its pollutants is in each count, so the sum is not a count. The counts follow the filters, as the bars do.

## The unit field

The unit is a field of `variable`, the column dictionary of a contributed data file. Locally, 232 of 2,910 variables have a unit, in 55 of 213 datasets. The unit is mostly empty for these reasons:

1. The upload form in `DataFileDialog.vue` makes each variable with a name, a type and a reference. It never asks for a unit and never guesses one.
2. Identifier columns and time columns have no unit.
3. In 69 datasets, the data is in long format with a "Unit" column. The unit is a value of the rows, not a field of the variable.
4. The data upload converts every reading to the canonical unit of its parameter. The unit of the source column does not change the stored values.

The completeness card stopped scoring variables in 096ebbe (#208, 2026-11-06). The 4% that participants saw came from that earlier card. The card now scores studies, buildings and spaces only. A unit question in the upload form is a separate change.

## Not in this change

1. 134 spaces have the occupancy "NA". The rule does not treat "NA" as no value, because the catalog uses "unknown" for that. A data clean-up can change them to "unknown".
2. "Other" is a real choice of the forms, so it counts as a value.

## Tests

1. `test_availability_counts_unknown_as_no_value` covers "unknown" with other case and spaces, an empty text and a number column.
2. `test_instrument_availability_follows_the_filters` covers the instrument count with no filter, with a building filter and with a space filter. It also covers a time range after every reading, and the count of instruments per placement.
