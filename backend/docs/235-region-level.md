---
status: implemented
issue: 235
last_updated: 2026-12-10
summary: A building has a region, the first administrative level of its country (state, province, canton). Publishing a study finds it from the building coordinates in an offline boundary file, Natural Earth admin-1. The "Where" filters get a Regions group, and the country drill goes country, region, city, study. `make fill-locations` fills the region of the buildings published before.
---

# Region level between country and city

Issue #235. One survey participant asked for a state, province or county level between country and city.

## 1. Data

The region is the first administrative level (admin-1) of the country: a state in the United States, a canton in Switzerland, a department in France. The source is the Natural Earth admin-1 file ("States, Provinces") at 1:10m, which is public domain. It has 4,584 regions with a country code.

`api/scripts/make_admin1.py` makes `api/data/admin1.geojson.gz` from the Natural Earth GeoJSON. It keeps three properties per region: `cc` (ISO2 of the country), `name` and `code` (ISO 3166-2). It simplifies the shapes to about 200 m and rounds the coordinates to 4 decimals. The gzip file is near 5 MB. The script docstring gives the source URL and version.

The region name is the Natural Earth `name`, for example "Graubünden" and "Zürich". The `name_en` field gives odd names for some countries, for example "South West Community Development Council" for a region of Singapore.

## 2. Lookup

`GeoService.readRegion(lon, lat, country)` in `api/services/geo.py` finds the region. The first call loads the file into one spatial index (shapely `STRtree`) per country, in about 0.4 s.

1. The lookup uses only the regions of the building country. Thus a wrong coordinate gives no region, not the region of a neighbor country.
2. If a region contains the point, the lookup returns its name.
3. If a region of another country contains the point, the building has no region.
4. If no region of any country contains the point, the point is in the sea. The lookup takes the nearest region of the building country within 0.2° (about 20 km). This covers buildings on a coast and near the simplified edges. It also covers a city that the geocoding placed at the center of its box, in the sea. In the local data, San Francisco, Shanghai and Singapore are 0.08° to 0.17° off their coast.
5. Else the building has no region. The lookup does not guess.

## 3. Storage

Migration `5e8a1c3d9f27` adds the nullable column `building.region`. It has no index, because the Explore queries join `building` by id. The continuous aggregates carry no country or city, so they need no change.

When a study is published, `StudyService.save` sets the region of each building from its final coordinates. The data upload goes through the same method. The region of a draft is never kept, because a contributor can move a building in the contribute form after the parse.

For the buildings published before the migration, run this command once after the deploy:

```sh
make fill-locations
```

It fills the buildings without a region and raises the catalog version, so that Explore drops its cached answers. Then it prints the number of buildings left without a region per country. If `S3_PATH_PREFIX` is production, add `ALLOW_PROD=1`.

## 4. Explore

The `region` dimension has the filter path `$building.region`. The `country` dimension drills to `region`, and `region` drills to `city`.

The frontend keeps a region as "Region, CC", the same way as a city. The filter sends the bare name in `$building.region`. The "Where" section of the filter dialog has a Regions group between the countries and the cities. Its counts leave out the picked regions and cities. A region outside the picked countries is dropped with its country. The statistics charts do not offer the region as a context, because each context adds one request per chart on page load.

## 5. Limits

1. Natural Earth admin-1 is not the same level in every country. The United Kingdom has 232 counties and unitary authorities, and France has 101 departments, not its 13 regions.
2. A region name can occur in two countries, for example "Limburg" in Belgium and the Netherlands. The filter sends only the name, as it does for cities. Thus, if no country is picked, a picked "Limburg, NL" also keeps the Belgian Limburg.
3. A building without coordinates has no region. If the file does not give coordinates, the upload finds them from the city and country (`StudyParser.locate_buildings`).
