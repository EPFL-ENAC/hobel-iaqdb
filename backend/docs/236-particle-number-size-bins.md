---
status: accepted
issue: 236
last_updated: 2026-12-10
summary: A particle count gets the parameter of its size. The data upload reads the size from `context_json`. It loads a size limit under pn1, pn25 or pn10, and a size bin under a new bin parameter. A size with no parameter, and a fluorescent count, is an unknown parameter.
---

# Particle number concentration with size bins

Task of the IAQ Database feedback survey of November 2026, tracked with issue #236. One participant prefers particle number concentration to particle mass, mainly the submicron bins (particles under 1 µm), because mass gives more weight to large particles. The task: find the datasets with particle counts. If there is enough data, add the counts as parameters with their size bins.

## Problem

The dictionary (`api/data/parameters.csv`) already holds particle number parameters: `particle_number_concentration`, `particle_number`, `total_ufp` (ultrafine particles), and the size limits `pn1`, `pn25` and `pn10`. A size limit counts every particle up to that size. But most studies send their counts under the one slug `particle_number_concentration` and write the size in `context_json`, a free-text JSON column. The data upload did not read that column. Explore then put the counts of different sizes in one series and took their mean. The eCOMBINE study has 3 sizes for each time stamp, PurpleAir has 5, and Li 2022 has 208.

## Data

A scan of the processed files in `UPLOAD_DATA` on 2026-12-03 found these particle counts. Rows are the rows of each size.

| Study | Datasets | Size in `context_json` | Sizes | Rows |
| --- | --- | --- | --- | --- |
| CH-residences | D0218 | none, slugs `pn1`, `pn25`, `pn10` | ≤1, ≤2.5, ≤10 µm | about 470,000 |
| eCOMBINE | D0133 | `particle_size_threshold_um` | ≤1, ≤2.5, ≤10 µm | 41,304 |
| WELL certification study | D0221 to D0233 | `particle_size_threshold_um` | ≤1, ≤2.5, ≤10 µm | 2,384 to 5,471 a dataset |
| Study 77a23476 | D0241 to D0244 | `particle_size_threshold_um` | ≤2.5 µm | about 4,000 a dataset |
| California PurpleAir | D0216 | `particle_size_bin` | 0.3 to 0.5, 0.5 to 1, 1 to 2.5, 2.5 to 5, 5 to 10 µm | about 18,000 |
| Study 38cca540 | D0047 | `particle_size_fraction` | ultrafine particles | 5,752 |
| HTMS study | D1091 | none, slug `total_ufp` | ultrafine particles | 85,780 |
| CISBO dk, Ice arena, Zhao | D1053, D1126 and others | none | the range of the instrument | up to 574,852 |
| Li 2022 | D1267 | `fluorescence_class`, `particle_size_bin_lower_um`, `particle_size_bin_upper_um` | 13 fluorescence classes in 16 bins from 0.5 to 20 µm | 2,596 |

The submicron data is the ≤1 µm count of three studies (CH-residences, eCOMBINE, WELL) and the two submicron bins of PurpleAir (349 spaces). That is enough data for parameters of their own.

## Design

The data upload (`api/services/measurement.py`) reads the optional column `context_json`. For a row with the slug `particle_number_concentration`, it reads the size keys of the JSON:

- `particle_size_threshold_um` gives a size limit.
- `particle_size_bin` ("0.3-0.5 µm"), or `particle_size_bin_lower_um` and `particle_size_bin_upper_um`, gives a size bin.
- `particle_size_fraction` gives a size fraction.

The table `PARTICLE_SIZES` gives the parameter of each size:

| Size | Parameter |
| --- | --- |
| ≤1 µm, ≤2.5 µm, ≤10 µm | `pn1`, `pn25`, `pn10` |
| 0.3 to 0.5 µm | `pn_0_3_0_5` |
| 0.5 to 1 µm | `pn_0_5_1` |
| 1 to 2.5 µm | `pn_1_2_5` |
| 2.5 to 5 µm | `pn_2_5_5` |
| 5 to 10 µm | `pn_5_10` |
| ultrafine particles | `total_ufp` |

The five bin parameters are new in `parameters.csv`. The size limits get the #/m³ conversion of `particle_number_concentration`. A row with no size key keeps its slug.

A size that is not in the table gets a slug with its size in brackets. A size that the load cannot read, for example "> 10 µm" or a bin with one bound, gets a slug with its text in brackets. A bin can use a hyphen, an en dash or a minus sign. A row with a `fluorescence_class` gets one too, for example `particle_number_concentration [FL1 0.5-0.6 µm]`. The dictionary does not know this slug, so the row goes to the unknown parameters of the load report. No size is mixed with another size. The fluorescent counts of Li 2022 count only the biological particles of each class, so they are not plain particle counts. If a participant asks for them, they get parameters of their own.

The Explore glossary lists the bin slugs under particle number concentration and explains a size limit and a size bin.

## Data to fix in the processed files

The WELL certification files give the counts in #/m³ (the source columns are `pn1_m3` and `pn2_5_m3`), with an empty `real_unit`. The processing inferred #/cm³, so the daily means in Explore are 10 to 31 million #/cm³. The processed files need `real_unit` #/m³. The data upload then converts the values with the factor of #/m³.

## Rollout

The `measurement` table does not keep `context_json`. After this change, run a new data upload, for example `make data-upload <identifier>`, of each study with sizes in `context_json`. These studies are eCOMBINE, the WELL certification study, California PurpleAir, study 77a23476, study 38cca540 and Li 2022. The parameter table takes the new rows of `parameters.csv` at the next start of the backend.

## Tests

`tests/test_measurement_load.py::test_each_particle_size_is_a_parameter` loads one count for each way to write a size. It makes sure that each count loads under the parameter of its size, and that a count with no size keeps its slug. It also makes sure that the size key of another parameter changes nothing. An unknown size and a fluorescent count must be unknown parameters.
