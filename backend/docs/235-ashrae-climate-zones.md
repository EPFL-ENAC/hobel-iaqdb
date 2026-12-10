---
status: implemented
issue: 235
last_updated: 2026-12-10
summary: A building has an ASHRAE 169 climate zone (0A to 8) next to its Köppen-Geiger zone. The zone comes from a 0.25 degree raster that we derive from open degree-day and monthly climate data with the ASHRAE 169 rules. One switch in the settings chooses Köppen-Geiger or ASHRAE 169 for the filters, the Explore charts, the study table and the map. `make fill-locations` fills the zone of the buildings published before.
---

# ASHRAE 169 climate zones as an option

Issue #235. One survey participant asked twice for ASHRAE 169 climate zones, with a switch between Köppen-Geiger and ASHRAE.

## 1. Why we derive the zones

ASHRAE 169 gives each place a zone code. The number goes from 0 (extremely hot) to 8 (subarctic), and the letter gives the moisture: A humid, B dry, C marine. Zones 7 and 8 have no letter.

No open world map of these zones exists:

- The ResearchGate figure (Standard 169-2013 world map) is a picture in a paper.
- The OpenEI page lists the codes and their names, not the places.
- The ASHRAE station table (about 8,000 places, Addendum a to 169-2013) is copyrighted, and its redistribution is not permitted.

Thus we apply the ASHRAE 169 rules to open gridded climate data. We use the station table only to measure the agreement, outside the repository.

## 2. Data

| Input | Source | License | Grid |
|---|---|---|---|
| Degree-days | Mistry 2019, PANGAEA 10.1594/PANGAEA.903123 | CC BY 4.0 | 0.25° |
| Monthly temperature and precipitation | CRU TS 4.10, Harris et al. 2020 | Open Database License | 0.5° |

The period is 1991 to 2018. Both sources cover these years, and the period is near the period of the Köppen-Geiger file (1991 to 2020).

ASHRAE 169 counts the heating degree-days at 18.3 °C (HDD18.3) and the cooling degree-days at 10 °C (CDD10). Mistry does not give these bases. Both follow from the annual sums of Mistry, because the sums add the same daily mean temperatures. N is the number of days in the year:

```
CDD10   = HDD10 + CDD18 - HDD18 + 8 N
HDD18.3 = HDD18 - CDD18 + CDD18.3 + 0.3 N
```

The CRU cells are resampled to 0.25° (nearest cell). A land cell of Mistry without a CRU value takes the mean of its neighbors.

## 3. Rules

The code is in `api/services/ashrae.py`.

Thermal number:

| Number | Rule |
|---|---|
| 0 | CDD10 > 6000 |
| 1 | 5000 < CDD10 ≤ 6000 |
| 2 | 3500 < CDD10 ≤ 5000 |
| 3 | CDD10 ≤ 3500 and HDD18.3 ≤ 2000 |
| 4 | 2000 < HDD18.3 ≤ 3000 |
| 5 | 3000 < HDD18.3 ≤ 4000 |
| 6 | 4000 < HDD18.3 ≤ 5000 |
| 7 | 5000 < HDD18.3 ≤ 7000 |
| 8 | HDD18.3 > 7000 |

Moisture letter, in this order:

1. Marine (C), only for the numbers 3 to 5. All of these conditions must be true:
   - The coldest month is between -3 and 18 °C.
   - The warmest month is below 22 °C.
   - At least four months are above 10 °C.
   - The summer is dry. The wettest month of the cold season has at least three times the rain of the driest warm month.

   The cold season is October to March in the north and April to September in the south.
2. Dry (B). The yearly precipitation in cm is below 2.0 × (T + 7), with T the yearly mean temperature in °C. The offset follows the season of the rain, as in the Köppen B group: +14 when 70 % of the rain falls in the warm season, +0 when 70 % falls in the cold season.
3. Humid (A) in all other cases.

The seasonal offset in rule 2 is not in the IECC text. It agrees better with the station table (section 4), so it is the default. `--plain-dry` builds with the IECC rule alone.

## 4. Agreement with the ASHRAE stations

We compared the raster with the 6,059 stations outside the United States in the station table of ASHRAE 169-2013. 395 stations are outside the land of the raster (small islands, coasts). For the other 5,664 stations:

| Measure | Plain dry rule | Seasonal dry rule |
|---|---|---|
| Same number | 73.3 % | 73.3 % |
| Number within one | 98.6 % | 98.6 % |
| Same letter, where the number is the same | 92.8 % | 95.1 % |
| Same zone | 69.5 % | 70.7 % |

Most of the differences are one number warmer than the table: 5A found as 4A (281 stations), 6A as 5A (175), 7 as 6A (129). Two reasons explain this:

- The table uses older and colder years than 1991 to 2018. The number agrees more with an older period: 77.5 % for 1971 to 2000, and 73.1 % for 1991 to 2018.
- A 0.25° cell is about 25 km wide. A station on a hill or in a valley can differ from the mean of its cell.

For example, the table gives Zürich 5A and Geneva 4A. The raster gives both 4A, because Zürich has about 2,820 HDD18.3 in 1991 to 2018, under the bound of 3,000.

To repeat the check, put the station rows in a CSV with the columns name, lat, lon and zone, outside the repository:

```
python -m api.scripts.make_ashrae_zones MISTRY_DIR CRU_DIR --out $TMPDIR/ashrae --check stations.csv
```

## 5. Building zone

`Building.ashrae_zone` holds the code (migration `a3c9e5b71d42`). `GeoService.readAshraeZone` reads it from `api/data/ashrae_169_0p25.tif`. Some points lie in a cell without land, for example on a coast or in an estuary. Such a point takes the zone of the nearest land cell within two cells (about 50 km). Otherwise the zone is empty. Malta, for example, is too small for the grid.

Publishing a study (`StudyService.save`) sets the zone from the coordinates, next to the region. The data upload goes through the same step.

To fill the buildings published before this change, run this command in `backend` after the migrations:

```
make fill-locations
```

It fills the region and the ASHRAE zone of the buildings that have coordinates and lack them, and raises the catalog version. On the local data, 1,070 buildings with coordinates got a zone. One building in Malta has none.

## 6. Explore and the map

Explore has two dimensions:

- `ashrae_group`: the number, "0" to "8". It drills to `ashrae_zone`.
- `ashrae_zone`: the code. It drills to `country`, and its filter path is `$building.ashrae_zone`.

The switch is `climateScheme` in the settings store, saved in the browser (LocalStorage). The default is Köppen-Geiger. The switch appears in the map legend and in the climate part of the filter dialog. It changes:

- the climate chips in the filter dialog. A zone picked in the other scheme still applies, and the filter summary lists it.
- the climate contexts, drill paths and splits of the Explore charts.
- the climate column of the study building table.
- the map layer and its legend. The ASHRAE layer is a GeoJSON file served by `GET /map/ashrae-zones` (229 KB, gzip).

## 7. Limits

- The zones come from gridded reanalysis data, not from stations. For a place that the ASHRAE table lists, the table value takes precedence.
- The zones are one number warmer than the 2013 table for about one station in five (section 4).
- The raster has no value for small islands.

## 8. How to rebuild the files

1. Download `HDD_GeoTIFF.tar.gz` and `CDD_GeoTIFF.tar.gz` from https://hs.pangaea.de/model/MistryM_2019a/ (3.7 GB). Keep the four files that the script docstring names.
2. Download the CRU TS 4.10 `tmp` and `pre` files for 1991 to 2020 from https://crudata.uea.ac.uk/cru/data/hrg/cru_ts_4.10/, and gunzip them.
3. In `backend`, run `python -m api.scripts.make_ashrae_zones MISTRY_DIR CRU_DIR`. It writes `api/data/ashrae_169_0p25.tif` (Git LFS) and `api/data/ashrae_169.geojson.gz`.
