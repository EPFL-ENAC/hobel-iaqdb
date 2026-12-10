"""Make api/data/admin1.geojson.gz, the regions of the buildings
(see docs/235-region-level.md).

    python -m api.scripts.make_admin1 ne_10m_admin_1_states_provinces.geojson

The input is Natural Earth "Admin 1 – States, Provinces" at 1:10m, version
5.2.0-pre, public domain, from
https://github.com/nvkelso/natural-earth-vector/tree/master/geojson.
The output keeps three properties per region: `cc` (ISO2 of the country),
`name` and `code` (ISO 3166-2). The geometry is simplified to about 200 m,
the coordinates are rounded to 4 decimals (about 11 m) and the file is
gzip-compressed, so it stays near 5 MB.
Areas without a country code ("-1": disputed areas, sovereign bases) are
left out, because a building country can not name them."""

import argparse
import gzip
import json

from shapely.geometry import mapping, shape

TOLERANCE = 0.002  # degrees, about 200 m
DECIMALS = 4


def _round(coords):
    if isinstance(coords[0], (int, float)):
        return [round(c, DECIMALS) for c in coords]
    return [_round(c) for c in coords]


def convert(source: dict) -> dict:
    features = []
    for feature in source["features"]:
        props = feature["properties"]
        cc = props["iso_a2"]
        if not cc or cc == "-1":
            continue
        geometry = shape(feature["geometry"]).simplify(
            TOLERANCE, preserve_topology=True
        )
        if geometry.is_empty:
            continue
        geojson = mapping(geometry)
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "cc": cc,
                    "name": props["name"] or props["name_en"],
                    "code": props["iso_3166_2"],
                },
                "geometry": {
                    "type": geojson["type"],
                    "coordinates": _round(geojson["coordinates"]),
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", help="ne_10m_admin_1_states_provinces.geojson")
    parser.add_argument("--out", default="api/data/admin1.geojson.gz")
    args = parser.parse_args()
    with open(args.source, encoding="utf-8") as f:
        source = json.load(f)
    result = convert(source)
    text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    # mtime=0: the same source gives the same bytes, so git sees no change
    with gzip.GzipFile(args.out, "wb", mtime=0) as f:
        f.write(text.encode("utf-8"))
    print(f"{len(result['features'])} regions written to {args.out}")


if __name__ == "__main__":
    main()
