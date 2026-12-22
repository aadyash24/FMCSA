"""
Download Tennessee's HPMS road inventory from FHWA's public ArcGIS service.

HPMS (Highway Performance Monitoring System) is what TDOT reports to FHWA each
year. It gives, per road section: AADT, single-unit and combination truck AADT,
through lanes, speed limit, urban/rural, access control, median, shoulders and
more. That fills the gaps in TITAN (no traffic, no lane counts).

    python3 data/hpms/download_hpms.py "f_system<=4" data/raw_geo/hpms_tn_2024_fsys1to4.geojson
    python3 data/hpms/download_hpms.py "f_system=5"  data/raw_geo/hpms_tn_2024_fsys5.geojson

f_system (functional class): 1 interstate, 2 other freeway/expressway,
3 other principal arterial, 4 minor arterial, 5 major collector.
Service: https://geo.dot.gov/server/rest/services/Hosted/HPMS_FULL_TN_2024/FeatureServer/0
The files are large and stay out of git (data/raw_geo/ is gitignored).
"""

import json
import sys
import time
import urllib.parse
import urllib.request

B = "https://geo.dot.gov/server/rest/services/Hosted/HPMS_FULL_TN_2024/FeatureServer/0/query"
F = ("objectid,route_id,begin_point,end_point,f_system,routenumber,routesigning,urban_id,facility_type,"
     "county_id,through_lanes,aadt,aadt_single_unit,aadt_combination,speed_limit,access_control,"
     "median_type,shoulder_type,shoulder_width_r,lane_width,terrain_type,nhs,nn")


def main(where, dest):
    feats, off = [], 0
    while True:
        q = urllib.parse.urlencode({"where": where, "outFields": F, "orderByFields": "objectid",
                                    "resultOffset": off, "resultRecordCount": 2000, "outSR": 4326,
                                    "maxAllowableOffset": 0.0002, "geometryPrecision": 5, "f": "geojson"})
        req = urllib.request.Request(B + "?" + q, headers={"User-Agent": "UTK-CTR-research"})
        for attempt in range(4):
            try:
                d = json.load(urllib.request.urlopen(req, timeout=120))
                break
            except Exception as e:  # network hiccup: wait and retry the same page
                print("retry", off, e)
                time.sleep(5)
        else:
            raise SystemExit(f"gave up at offset {off}")
        got = d.get("features", [])
        feats += got
        off += len(got)
        print(off, flush=True)
        if len(got) < 2000:
            break
    with open(dest, "w") as fh:
        json.dump({"type": "FeatureCollection", "features": feats}, fh)
    print("done", len(feats))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
