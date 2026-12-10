## Climate zones

The Köppen climate classification divides climates into five main climate groups, with each group being divided based on patterns of seasonal precipitation and temperature. The five main groups are A (tropical), B (arid), C (temperate), D (continental), and E (polar). Each group and subgroup is represented by a letter. All climates are assigned a main group (the first letter). All climates except for those in the E group are assigned a seasonal precipitation subgroup (the second letter). For example, Af indicates a tropical rainforest climate. The system assigns a temperature subgroup for all groups other than those in the A group, indicated by the third letter for climates in B, C, D, and the second letter for climates in E. For example, Cfb indicates an oceanic climate with warm summers as indicated by the ending b. Climates are classified based on specific criteria unique to each climate type.

#### Köppen climate classification scheme symbols

| 1st             | 2nd                                                                                                                  | 3rd                                                                                                           |
| --------------- | -------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| A (Tropical)    | <ul><li>f (Rainforest)</li><li>m (Monsoon)</li><li>w (Savanna, dry winter)</li><li>s (Savanna, dry summer)</li></ul> |                                                                                                               |
| B (Dry)         | <ul><li>W (Arid Desert)</li><li>S (Semi-Arid Steppe)</li></ul>                                                       | <ul><li>h (Hot)</li><li>k (Cold)</li></ul>                                                                    |
| C (Temperate)   | <ul><li>w (Dry winter)</li><li>f (No dry season)</li><li>s (Dry summer)</li></ul>                                    | <ul><li>a (Hot summer)</li><li>b (Warm summer)</li><li>c (Cold summer)</li></ul>                              |
| D (Continental) | <ul><li>w (Dry winter)</li><li>f (No dry season)</li><li>s (Dry summer)</li></ul>                                    | <ul><li>a (Hot summer)</li><li>c (Cold summer)</li><li>b (Warm summer)</li><li>d (Very cold winter)</li></ul> |
| E (Polar)       |                                                                                                                      | <ul><li>T (Tundra)</li><li>F (Ice cap)</li></ul>                                                              |

Source [Wikipedia](https://en.wikipedia.org/wiki/K%C3%B6ppen_climate_classification)

#### Data

The climate zones data are the ones provided by the [Köppen-Geiger
Global 1‑km climate classification maps](https://www.gloh2o.org/koppen/) for the 1991-2020 period.

> Beck, H.E., T.R. McVicar, N. Vergopolan, A. Berg, N.J. Lutsko, A. Dufour, Z. Zeng, X. Jiang, A.I.J.M. van Dijk, D.G. Miralles
> [High-resolution (1 km) Köppen-Geiger maps for 1901–2099 based on constrained CMIP6 projections](https://doi.org/10.1038/s41597-023-02549-6)
> Scientific Data 10, 724, doi:10.1038/s41597-023–02549‑6 (2023)

## ASHRAE 169 climate zones

ASHRAE Standard 169 sorts climates by how much heating and cooling a building needs. A zone has a number and, for the numbers 0 to 6, a letter. The number goes from 0 (extremely hot) to 8 (subarctic). It comes from the degree-days of the place. A degree-day is one day at one degree above or below a base temperature. The letter tells the moisture: A (moist), B (dry) or C (marine). For example, 4A is a mixed, humid climate, and 5C is a cool, marine climate. The zones 7 and 8 have no letter.

| Number | Name          | Rule                                  |
| ------ | ------------- | ------------------------------------- |
| 0      | Extremely hot | CDD10 above 6000                      |
| 1      | Very hot      | CDD10 from 5000 to 6000               |
| 2      | Hot           | CDD10 from 3500 to 5000               |
| 3      | Warm          | CDD10 up to 3500 and HDD18 up to 2000 |
| 4      | Mixed         | HDD18 from 2000 to 3000               |
| 5      | Cool          | HDD18 from 3000 to 4000               |
| 6      | Cold          | HDD18 from 4000 to 5000               |
| 7      | Very cold     | HDD18 from 5000 to 7000               |
| 8      | Subarctic     | HDD18 above 7000                      |

CDD10 is the yearly cooling degree-days at a base of 10 °C. HDD18 is the yearly heating degree-days at a base of 18.3 °C.

#### Data

ASHRAE gives the zone of about 8,000 weather stations, but that table is not free to share. The zones on this site come from open climate data instead. We apply the rules of the standard to each cell of a grid of 0.25° (about 25 km), with the means of 1991 to 2018. Thus a zone here can differ from the official zone of a nearby station. We compared the grid with 5,664 stations of the 2013 table: 71% get the same zone, and 99% get a number within one. Most differences are one number warmer, because the table uses older and colder years. If ASHRAE lists your place, its table takes precedence.

The degree-days come from:

> Mistry, M.N.
> [Historical global gridded degree-days: A high-spatial resolution database of CDD and HDD](https://doi.org/10.1594/PANGAEA.903123)
> PANGAEA (2019), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

The monthly temperature and precipitation for the letter come from:

> Harris, I., T.J. Osborn, P. Jones, D. Lister
> [Version 4 of the CRU TS monthly high-resolution gridded multivariate climate dataset](https://doi.org/10.1038/s41597-020-0453-3)
> Scientific Data 7, 109 (2020). CRU TS v4.10, University of East Anglia Climatic Research Unit, licensed under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/)
