---
status: implemented
issue: 259
last_updated: 2026-12-02
summary: The expanded rows of the study page tabs show cards, tables and label and value pairs in place of raw JSON. The Files tab lists only the files that exist, without a filter, and shows a README that the backend builds from the catalog. Home and Contribute take the text, button and spacing styles of the other pages. On the data hub map, all markers are red, a building shows a card on hover, and its study link opens the study page in place of a sidebar.
---

# Study page details and README

Issue #259.

## 1. Readable expanded rows

The Buildings, Instruments and Datasets tabs of the study page each have a row expander. Before this change, the expanded row printed the raw JSON of the nested records in a `<pre>` block.

`StudyItemDetail.vue` replaces the three blocks. The expanded row is a grey panel with three optional parts, in this order:

- A text: the full dataset description, which the Datasets column cuts at 100 characters.
- Label and value pairs: the building fields that are not table columns.
- The nested records: the spaces, the instrument parameters, or the dataset variables.

Each tab gives its own fields and columns (`DetailField`, `DetailColumn` in `components/models.ts`). The labels come from the contribute forms (`study.space.*`, `study.parameter.*`), and the new `study.variable.*` keys. Coded values show their labels through `optionLabel()` in `utils/options.ts`. If a value is empty or unknown, the panel hides its label and value pair. An unknown value is the coded value `unknown`, its "Unknown" label, or a free text "unknown". It tells no more than an empty value.

A space has 23 fields. In a table, the spaces needed a sideways scroll in the narrow tab column. Thus each space is a white card. The building fields and the cards sit in one column, at most 70 characters wide, as the text above them. In a card, the value follows its label on the same line. The card title is the space identifier, and the card lists only the fields that have a value. In the upload data, a building holds 1 space at the median and 27 at most, so the cards stay short.

The instrument parameters (4 columns) and the dataset variables (5 columns) fit the panel, so they stay in a table. The table shows all its columns, and an empty or unknown cell holds a dash. The table does not use the `data-table` class. Its header is not in capitals and has a light rule, so it looks different from the tab table around it.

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

No upload package holds a README, and Contribute has no README field. Thus the backend builds the README from the catalog. `study_readme()` in `api/services/study_readme.py` writes Markdown with these sections, in this order:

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

## 4. Home and Contribute styles

Home and Contribute keep their parts in the same order. The text, the buttons and the space between the parts change, to match the Explore, Data hub and Study pages and the EPFL design rules (`EPFL-ENAC/epfl-design-skill`).

The text:

- The page titles have a normal weight and a tight letter spacing, as the Explore and Study titles. Before, they were thin or light.
- The Contribute title has the style of the study title: dark grey on white, with the same size and a line of 40 characters at most. Before, it was white on a teal band, with a rule under the band.
- The Home header panel keeps its see-through white, but the text on it keeps its full contrast. Before, the opacity of the panel also faded the text.
- The Markdown of Home, Contribute and the contribute steps uses the global `page-prose` class. The body text is dark grey, and the headings have a normal weight without a rule. A "Read more" line is grey and darkens on hover.
- A Markdown link has only the red underline. QMarkdown also drew a border under its links, so each link had two lines. This fix is in `app.scss`, so all Markdown links in the app change.

The buttons follow the pattern of the filter dialog and the study list. They are in sentence case, not in capitals:

- The main action is red and filled: Search catalog, Start, Continue, Submit, Add or Update a data file.
- A second action has a grey outline: Resume, Add building, Add instrument, Add dataset, Add space, Add parameter, Add contributor. Before, they were filled blue.
- A quiet action is grey text: Back, Pause, Cancel, Close.

The spacing:

- On a phone or a tablet, the page column takes the full width, with the side gutter of the other pages (24px, or 16px on a phone). Before, the column was 8 of 12 grid columns at all widths, so the text was narrow on a phone.
- A Markdown line holds 75 characters at most. A heading has more space above it than under it, because it belongs to the text that follows: 2.5rem above a section heading, 2rem above a subsection heading. Paragraphs, lists and "Read more" blocks have the same gap under them.
- On Home, the text starts 48px under the header (32px on a phone). A gap of 40px separates the text, the contacts and the Search catalog button. Before, the button touched the contacts, and the text had an indent that the button did not have.
- On Contribute, the title has 48px above it and 32px under it. The Start and Resume buttons are 40px under the text and 12px apart.
- The Home header panel has a padding on all sides. Before, its text touched the top and the bottom of the panel.
- Both pages end with 64px of space.

The English messages did not have the `start`, `resume`, `back`, `continue`, `submit`, `pause`, `cancel` and `close` keys. The buttons showed the key, and the capitals hid it. The messages now hold these labels.

The Markdown files keep their text. The frontend has no test runner, so this section has no automated test. `vue-tsc` and `eslint` pass.

## 5. Data hub map

The data hub map shows a dot for each building. If buildings are close together, a cluster replaces them. A cluster is a white disc that shows the number of its buildings.

### The study page in place of the sidebar

The study link of a building opens the study page (`/study?id=<identifier>`). Before, it opened a sidebar with the study details. The sidebar (`StudyDetailsDrawer.vue`), its `StudyDialog.vue` and the `showStudyDetails` state of the catalog store are removed. If the data hub search finds a study, it also opens the study page.

The link has the address of the study page. A plain click stays in the app. A click with a modifier key (Ctrl, Cmd or Shift) opens a new tab.

The study page shows the map of the study buildings. The map now opens on these buildings, with all of them in view. If they are at one point, the map is at its highest zoom (8). The study response holds the coordinates of its buildings, so the map opens there at once. It does not wait for the download of the map buildings. Before, the map opened at its default center (EPFL) at zoom 2, and the buildings of the study were often far from the center. Only the sidebar hid this map, so the `showMap` property of `StudyView`, `StudyTabs` and `StudyBuildings` is removed. On the study page, the IAQ ID is now text. Before, it was a link to the same page.

### Red markers

All dots, all cluster numbers and all spider leaves are EPFL red (`$primary`). Before, each study had a color that `string_to_color()` made from its name. The backend removes this function and the `color` field of `/map/buildings` and `/catalog/study-summaries`. The frontend did not read the field of the study summaries.

### The building card

A card replaces the popup with the grey table. The card shows:

- The study name, as a link, on two lines at most. The whole name shows when the pointer stays on it.
- The city and the country.
- The building properties, with the label and the value on one line. The labels are in sentence case. If a value is empty or unknown, its line does not show, as in the expanded rows of section 1.

On a computer, the pointer is a hand over a dot. The card opens when the pointer goes over the dot. It stays 300 ms after the pointer leaves the dot, so that the pointer can go into the card and reach the link. The card closes when the pointer leaves it. A click on the dot opens the study page, as the link does.

On a phone or a tablet, a tap on a dot opens the card. The card has a close button.

If a cluster splits at zoom level 8 or lower, a click on it zooms in to that level. Otherwise the click spreads its buildings around it in a circle or a spiral. This is the spider layout of `@nazka/map-gl-js-spiderfy`. Each building of the layout behaves as a dot. Its card opens at the pointer, because the building is not at its place on the map.

`tests/test_map_buildings.py` tests that `/map/buildings` gives the study identifier and name of each building, and no color. The frontend has no test runner, so the card has no automated test. `vue-tsc` and `eslint` pass.
