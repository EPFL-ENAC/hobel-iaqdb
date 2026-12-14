---
status: accepted
issue: 236
last_updated: 2026-12-10
summary: The menus, the reference pill and the drill path of the Explore charts get larger. The line under each chart that names the reference starts with a red key, "Red line: reference", in each chart that draws the reference as a red line.
---

# Larger controls and a legend for the reference

Task of the IAQ Database feedback survey of November 2026, tracked with issue #236. Two participants raised it.

## Problem

Respondent R8 did not see the grouping option and the reference value at first, because they are too small. R8 also found the dot plots "quite overwhelming" at first. Respondent R6 asks for a legend entry that says that the red bar is the reference level.

The controls of a chart card are these:

| Control | Component | Size before |
| --- | --- | --- |
| A menu, for example "Pollutant" or "Context" (the grouping) | `FigureMenu.vue` | text 0.875rem, dense field |
| The reference pill, which picks another reference | `ReferenceMenu.vue` | 20 px high, text 0.75rem |
| The line that names the reference and its source | `ReferenceSource.vue` | text 0.75rem, grey |
| The drill path of the group charts: back arrow and one dot for each level | `DrillPath.vue` | arrow 14 px, dots 7 px |

Four charts draw the reference as a red line: the group ranges (`GroupFigure.vue`), the distribution (`DistributionFigure.vue`), the pattern (`PatternFigure.vue`) and the relationship (`RelationshipFigure.vue`). Only the distribution chart says what the red line is, in its footer. The group chart says it in its note, "The red line is the reference.", above the chart. The exceedance chart (`ExceedanceFigure.vue`) draws no red line. The downloaded image already writes "Red line: the reference of …" in its footer.

## Design

### Larger controls

| Control | Size after |
| --- | --- |
| Menu | text 0.9375rem, choice in medium weight |
| Reference pill | 28 px high, text 0.875rem, arrow 20 px |
| Reference line | text 0.875rem, label in dark grey and medium weight |
| Drill path | arrow 16 px, dots 8 px |

The menus stay dense, so that the cards keep their height and the charts side by side keep their alignment.

### Legend entry for the reference

`ReferenceSource.vue` gets the property `line`. If a chart draws the reference as a red line, the chart sets it. The label "Reference" then becomes a legend entry: a red key of the same color and thickness as the line, then "Red line: reference". The pill with the value follows, as before. The exceedance chart does not set `line` and keeps the label "Reference".

The legend entry replaces two texts that said the same thing:

- the sentence "The red line is the reference." in the note of the group chart,
- the part "Red: reference …" of the distribution footer. The footer keeps the median of the database.

The downloaded image does not change. It keeps its footer line "Red line: the reference of …".

## Out of scope

The dot plots of the relationship chapter stay as they are. R8 found them overwhelming only at first, and the larger controls and the legend entry make the charts easier to read.

## Tests

The type check (`npm run type-check`) and the linter (`npm run lint`) run on the changed components. A person opens Explore and makes sure that the menus, the pill and the drill path are larger. Each chart with a red line must show the legend entry.
