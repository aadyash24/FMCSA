"""
Pull Tennessee's major roads out of an OpenStreetMap extract, keeping the
road attributes the TDOT data does not give us (lanes, speed limit, surface,
one-way, lighting, bridges, truck restrictions).

Why OpenStreetMap: the TITAN crash records and the TDOT files we have do not
say how many lanes a road has, and Tennessee publishes less highway inventory
detail than many states. OpenStreetMap covers every Tennessee interstate, US
route and state route, and most of those roads carry lane and speed tags.

Input   tennessee-latest.osm.pbf from Geofabrik
        https://download.geofabrik.de/north-america/us/tennessee-latest.osm.pbf
Output  tn_osm_roads.geojson (one feature per OSM way)

Kept    highway = motorway, trunk, primary, secondary (interstates, US routes
        and state routes). Ramps (*_link) and local streets are left out.

Run (needs `pip install osmium`):
    python3 data/osm/extract_osm_roads.py tennessee-latest.osm.pbf data/raw_geo/tn_osm_roads.geojson

The PBF and the GeoJSON are large and stay out of git (data/raw_geo/ is
gitignored). Re-run this whenever you download a newer extract.
"""

import json
import sys

import osmium

KEEP = {"motorway", "trunk", "primary", "secondary"}
TAGS = [
    "highway", "ref", "name", "lanes", "lanes:forward", "lanes:backward",
    "maxspeed", "maxspeed:hgv", "surface", "oneway", "lit", "bridge", "tunnel",
    "hgv", "shoulder", "divided", "median", "toll", "access",
]


class Roads(osmium.SimpleHandler):
    def __init__(self, out):
        super().__init__()
        self.out = out
        self.n = 0

    def way(self, w):
        if w.tags.get("highway") not in KEEP:
            return
        try:
            coords = [[round(n.lon, 6), round(n.lat, 6)] for n in w.nodes]
        except osmium.InvalidLocationError:
            return
        if len(coords) < 2:
            return
        props = {"osm_id": w.id}
        for t in TAGS:
            v = w.tags.get(t)
            if v is not None:
                props[t] = v
        feat = {"type": "Feature", "properties": props,
                "geometry": {"type": "LineString", "coordinates": coords}}
        self.out.write(("," if self.n else "") + json.dumps(feat, separators=(",", ":")) + "\n")
        self.n += 1


def main(pbf, dest):
    with open(dest, "w") as out:
        out.write('{"type":"FeatureCollection","features":[\n')
        h = Roads(out)
        h.apply_file(pbf, locations=True, idx="flex_mem")
        out.write("]}\n")
    print(f"wrote {h.n} ways to {dest}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
