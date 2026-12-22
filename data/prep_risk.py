"""
Risk on Tennessee's interstates, US routes and state routes: a first,
documented method for measuring where CMV crashes are higher than expected.

PRELIMINARY. Traffic volumes come from FHWA's public HPMS release for
Tennessee (data year 2024, see data/hpms/download_hpms.py), which is what TDOT
reports to FHWA. One year of traffic is applied to the whole crash period.

Method (network screening in the style of the Highway Safety Manual)
  1. Roads. OpenStreetMap ways tagged motorway, trunk, primary or secondary
     that carry an I, US or SR/TN route number (data/osm/extract_osm_roads.py).
  1b. Traffic and road inventory. Each road piece takes AADT, truck AADT
     (single-unit + combination), through lanes, speed limit and urban/rural
     from the nearest HPMS section (same route number preferred) within
     HPMS_MI. OpenStreetMap lanes and speed fill gaps where HPMS has none.
  2. Sections. Each route is cut into about one-mile sections: road pieces of
     the same route that fall in the same 1 x 1 mile grid cell form a section.
     Section length counts a divided highway once (each one-way carriageway
     counts half). Lanes are both directions added together.
  3. Crashes. Each CMV crash coded on an interstate is placed on the nearest
     interstate piece; each one coded on a US or state route is placed on the
     nearest non-interstate route piece. Crashes farther than SNAP_MI from any
     piece, and crashes on county or city streets, are left out.
  4. Model (the predictive part). A negative binomial regression of crash
     counts per section, with log(length x years) as the offset and
     log(AADT), truck share, road class, lanes, speed limit and urban area as
     predictors (a safety performance function). It predicts how many CMV
     crashes a section like this one, carrying this traffic, would have.
     Sections HPMS gives no traffic for use a second model without traffic,
     and are flagged.
  5. Risk. Empirical Bayes combines each section's own count with the model's
     prediction (weight w = 1 / (1 + alpha x predicted)). Excess crashes =
     EB estimate - predicted. Sections are ranked by excess crashes per mile per
     year. Positive excess = more crashes than similar roads; these are the
     candidates to look at first.
  6. Severity. Fatal + incapacitating injury (K+A) crashes per mile per year
     are reported beside the total, not mixed into the ranking.

Inputs  data/raw_geo/tn_osm_roads.geojson, data/raw_geo/hpms_tn_2024_fsys*.geojson,
        app/public/data/crashes.json,
        app/public/data/tn_counties.geojson
Output  app/public/data/risk.json

Run from the repo root:
    python3 data/prep_risk.py
"""

import json
import math
import os
import re
from collections import Counter, defaultdict

import numpy as np
import pandas as pd
import statsmodels.api as sm
from shapely.geometry import LineString, Point, shape
from shapely.ops import linemerge, substring
from shapely.geometry import MultiLineString
from shapely.strtree import STRtree

ROOT = os.path.join(os.path.dirname(__file__), "..")
DATA = os.path.join(ROOT, "app", "public", "data")
OSM = os.path.join(ROOT, "data", "raw_geo", "tn_osm_roads.geojson")
HPMS = [os.path.join(ROOT, "data", "raw_geo", f) for f in ("hpms_tn_2024_fsys1to4.geojson", "hpms_tn_2024_fsys5.geojson")]
HPMS_MI = 0.08  # about 130 m: divided highways' carriageways sit off the HPMS centerline

SNAP_MI = 0.15  # about 240 m
CELL_MI = 1.0
PIECE_MI = 0.25
SIMPLIFY_MI = 0.04  # map display only (about 65 m)
MIN_RANK_MI = 0.25  # sections shorter than this are mapped but not ranked
LAT0 = 35.8
MI_LAT = 69.0
MI_LON = 69.17 * math.cos(math.radians(LAT0))
CLASS_ORDER = ["motorway", "trunk", "primary", "secondary"]
CLASS_LABEL = {"motorway": "Freeway", "trunk": "Expressway / major highway",
               "primary": "Primary highway", "secondary": "Secondary highway"}
METRO = {"Shelby", "Davidson", "Hamilton", "Knox", "Montgomery", "Madison",
         "Rutherford", "Sullivan", "Washington", "Putnam", "Williamson", "Sumner", "Wilson"}
KA = {"Fatal", "Injury - Incapacitating"}


def xy(lon, lat):
    return lon * MI_LON, lat * MI_LAT


def route_id(ref):
    """Main route of a way: an interstate first, then a US route, then a state route."""
    if not ref:
        return None
    ids = []
    for part in ref.split(";"):
        m = re.match(r"\s*(I|US|SR|TN)[\s-]*(\d+[A-Z]?)", part.strip(), re.I)
        if m:
            kind = m.group(1).upper()
            ids.append(("I" if kind == "I" else "US" if kind == "US" else "SR") + "-" + m.group(2).upper())
    for pref in ("I-", "US-", "SR-"):
        for i in ids:
            if i.startswith(pref):
                return i
    return None


def total_lanes(p):
    try:
        n = float(str(p.get("lanes", "")).split(";")[0])
    except ValueError:
        return None
    oneway = p.get("oneway") == "yes" or p.get("highway") == "motorway"
    return n * 2 if oneway else n


def speed(p):
    m = re.match(r"(\d+)", str(p.get("maxspeed", "")))
    return float(m.group(1)) if m else None


def main():
    crashes = json.load(open(os.path.join(DATA, "crashes.json")))
    cols, keys = crashes["cols"], crashes["keys"]
    last = crashes["lastDate"]  # e.g. 2025-03-31
    first_year = min(cols["year"])
    ly, lm = int(last[:4]), int(last[5:7])
    years = (ly - first_year) + lm / 12.0

    counties = [(f["properties"]["county"], shape(f["geometry"]))
                for f in json.load(open(os.path.join(DATA, "tn_counties.geojson")))["features"]]
    ctree = STRtree([g for _, g in counties])

    # 1b. HPMS traffic and inventory
    hp_geom, hp_attr = [], []
    for f in (f for path in HPMS if os.path.exists(path) for f in json.load(open(path))["features"]):
        a = f["properties"]
        if a.get("facility_type") not in (1, 2) or not f.get("geometry"):
            continue
        hp_geom.append(LineString([xy(*c) for c in f["geometry"]["coordinates"]]))
        su, cb = a.get("aadt_single_unit") or 0, a.get("aadt_combination") or 0
        hp_attr.append({"num": a.get("routenumber"), "aadt": a.get("aadt"),
                        "truck": (su + cb) if a.get("aadt") and (a.get("aadt_single_unit") is not None
                                                                or a.get("aadt_combination") is not None) else None,
                        "lanes": a.get("through_lanes"), "speed": a.get("speed_limit"),
                        "urban": a.get("urban_id") not in (None, 99999)})
    hp_tree = STRtree(hp_geom)

    def hpms_for(piece, rid):
        num = int(re.match(r"\D*-(\d+)", rid).group(1))
        mid = piece.interpolate(0.5, normalized=True)
        cand = [j for j in hp_tree.query(mid.buffer(HPMS_MI)) if hp_geom[j].distance(mid) <= HPMS_MI]
        if not cand:
            return None
        same = [j for j in cand if hp_attr[j]["num"] == num]
        pool = same or cand
        return hp_attr[min(pool, key=lambda j: hp_geom[j].distance(mid))]

    # 1-2. Pieces and sections
    pieces = []  # (segment key, projected LineString, lonlat coords, is_interstate)
    seg = defaultdict(lambda: {"len": 0.0, "laneLen": 0.0, "laneW": 0.0, "spdLen": 0.0, "spdW": 0.0,
                               "aadtLen": 0.0, "truckLen": 0.0, "aadtW": 0.0, "truckW": 0.0,
                               "urbanLen": 0.0, "cls": Counter(), "lines": []})
    for f in json.load(open(OSM))["features"]:
        p = f["properties"]
        rid = route_id(p.get("ref"))
        if not rid:
            continue
        coords = f["geometry"]["coordinates"]
        line = LineString([xy(*c) for c in coords])
        if line.length == 0:
            continue
        half = 0.5 if (p.get("oneway") == "yes" or p["highway"] == "motorway") else 1.0
        lanes, spd = total_lanes(p), speed(p)
        n = max(1, math.ceil(line.length / PIECE_MI))
        for k in range(n):
            piece = substring(line, k * line.length / n, (k + 1) * line.length / n)
            if piece.length == 0:
                continue
            mid = piece.interpolate(0.5, normalized=True)
            key = (rid, int(mid.x // CELL_MI), int(mid.y // CELL_MI))
            s = seg[key]
            L = piece.length * half
            s["len"] += L
            s["cls"][p["highway"]] += L
            h = hpms_for(piece, rid)
            pl = (h and h["lanes"]) or lanes
            ps = (h and h["speed"]) or spd
            if pl:
                s["laneLen"] += pl * L
                s["laneW"] += L
            if ps:
                s["spdLen"] += ps * L
                s["spdW"] += L
            if h and h["aadt"]:
                s["aadtLen"] += h["aadt"] * L
                s["aadtW"] += L
                if h["truck"] is not None:
                    s["truckLen"] += h["truck"] * L
                    s["truckW"] += L
            if h and h["urban"]:
                s["urbanLen"] += L
            s["lines"].append(piece)
            pieces.append((key, piece, rid.startswith("I-")))

    keys_list = list(seg)
    index = {k: i for i, k in enumerate(keys_list)}

    # 3. Crashes onto sections
    route_names = keys["route"]
    counts = np.zeros(len(keys_list))
    ka = np.zeros(len(keys_list))
    crash_seg = []
    for want_i in (True, False):
        sub = [(index[k], g) for k, g, is_i in pieces if is_i == want_i]
        tree = STRtree([g for _, g in sub])
        for i in range(crashes["n"]):
            if want_i is True:
                crash_seg.append(-1)
            r = route_names[cols["route"][i]]
            if (r == "Interstate") != want_i or r not in ("Interstate", "US Route", "State Route"):
                continue
            lat, lon = cols["lat"][i], cols["lon"][i]
            if lat is None or lon is None:
                continue
            pt = Point(*xy(lon, lat))
            j = tree.nearest(pt)
            if j is None or sub[j][1].distance(pt) > SNAP_MI:
                continue
            s = sub[j][0]
            crash_seg[i] = s
            counts[s] += 1
            if keys["severity"][cols["severity"][i]] in KA:
                ka[s] += 1

    # Section table
    rows = []
    for k in keys_list:
        s = seg[k]
        merged = linemerge(MultiLineString(s["lines"])).simplify(SIMPLIFY_MI)
        parts = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
        s["path"] = [[[round(y / MI_LAT, 4), round(x / MI_LON, 4)] for x, y in g.coords] for g in parts]
        c = merged.representative_point()
        pt = Point(c.x / MI_LON, c.y / MI_LAT)
        county = next((counties[j][0] for j in ctree.query(pt) if counties[j][1].contains(pt)), None)
        rows.append({
            "route": k[0],
            "cls": max(s["cls"], key=lambda h: (s["cls"][h], -CLASS_ORDER.index(h))),
            "len": s["len"],
            "lanes": s["laneLen"] / s["laneW"] if s["laneW"] else None,
            "speed": s["spdLen"] / s["spdW"] if s["spdW"] else None,
            "county": county,
            "aadt": s["aadtLen"] / s["aadtW"] if s["aadtW"] >= 0.5 * s["len"] else None,
            "truck": s["truckLen"] / s["truckW"] if s["truckW"] >= 0.5 * s["len"] else None,
            "urban": int(s["urbanLen"] >= 0.5 * s["len"]),
        })
    df = pd.DataFrame(rows)
    df["n"] = counts
    df["ka"] = ka
    df["expo"] = df["len"] * years

    # 4. Negative binomial model
    def lane_band(v):
        if v is None or pd.isna(v):
            return "unknown"
        return "2" if v < 2.5 else "3" if v < 3.5 else "4" if v < 4.5 else "5+"

    def speed_band(v):
        if v is None or pd.isna(v):
            return "unknown"
        return "<=40" if v <= 40 else "45-50" if v <= 50 else "55-60" if v <= 60 else "65+"

    df["laneBand"] = df["lanes"].map(lane_band)
    df["speedBand"] = df["speed"].map(speed_band)
    df["hasTraffic"] = df["aadt"].notna() & df["truck"].notna() & (df["aadt"] > 0)
    fit_rows = df["len"] >= 0.1

    def design(with_traffic):
        X = pd.get_dummies(df[["cls", "laneBand", "speedBand"]], drop_first=False).astype(float)
        for base in ("cls_secondary", "laneBand_2", "speedBand_unknown"):
            if base in X:
                X = X.drop(columns=base)
        X["urban"] = df["urban"].astype(float)
        if with_traffic:
            X["lnAADT"] = np.log(df["aadt"].where(df["hasTraffic"], 1.0))
            X["truckShare"] = (df["truck"] / df["aadt"]).where(df["hasTraffic"], 0.0).clip(0, 1)
        return sm.add_constant(X)

    models = {}
    df["pred"] = np.nan
    for with_traffic in (True, False):
        X = design(with_traffic)
        rows_ = fit_rows & (df["hasTraffic"] if with_traffic else True)
        keep = [c for c in X.columns if c == "const" or X.loc[rows_, c].nunique() > 1]
        X = X[keep]
        res = sm.NegativeBinomial(df.loc[rows_, "n"], X.loc[rows_],
                                  offset=np.log(df.loc[rows_, "expo"])).fit(disp=0, maxiter=300)
        beta = res.params.drop("alpha")
        use = df["hasTraffic"] if with_traffic else ~df["hasTraffic"]
        df.loc[use, "pred"] = np.exp(X.loc[use, beta.index] @ beta + np.log(df.loc[use, "expo"]))
        df.loc[use, "alpha"] = float(res.params["alpha"])
        models[with_traffic] = (res, beta, int(rows_.sum()))

    # 5. Empirical Bayes
    w = 1.0 / (1.0 + df["alpha"] * df["pred"])
    df["eb"] = w * df["pred"] + (1 - w) * df["n"]
    df["excess"] = df["eb"] - df["pred"]
    per = df["expo"]
    df["rate"] = df["n"] / per
    df["kaRate"] = df["ka"] / per
    df["predRate"] = df["pred"] / per
    df["excessRate"] = df["excess"] / per
    vmt = df["aadt"] * 365.0 * df["expo"]  # vehicle miles over the period
    df["vmtRate"] = (df["n"] / vmt * 1e8).where(df["hasTraffic"])  # per 100 million VMT
    df["truckRate"] = (df["n"] / (df["truck"] * 365.0 * df["expo"]) * 1e8).where(df["hasTraffic"] & (df["truck"] > 0))
    rankable = df["len"] >= MIN_RANK_MI
    df["rank"] = None
    order = df[rankable].sort_values("excessRate", ascending=False).index
    df.loc[order, "rank"] = range(1, len(order) + 1)

    def model_json(with_traffic):
        res, beta, n_fit = models[with_traffic]
        ci = res.conf_int()
        terms = [{"term": t, "coef": round(float(beta[t]), 3), "rateRatio": round(float(np.exp(beta[t])), 2),
                  "lo": round(float(np.exp(ci.loc[t, 0])), 2), "hi": round(float(np.exp(ci.loc[t, 1])), 2),
                  "p": round(float(res.pvalues[t]), 4)} for t in beta.index]
        return {"n": n_fit, "alpha": round(float(res.params["alpha"]), 3), "aic": round(float(res.aic), 1),
                "terms": terms}

    def r(v, d=3):
        return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), d)

    segments = []
    for i, row in df.iterrows():
        segments.append({
            "route": row["route"], "cls": CLASS_LABEL[row["cls"]],
            "county": row["county"] if isinstance(row["county"], str) else None,
            "lenMi": r(row["len"], 2), "lanes": r(row["lanes"], 1), "speed": r(row["speed"], 0),
            "n": int(row["n"]), "ka": int(row["ka"]),
            "rate": r(row["rate"]), "kaRate": r(row["kaRate"], 4), "predRate": r(row["predRate"]),
            "excessRate": r(row["excessRate"]), "eb": r(row["eb"], 1), "pred": r(row["pred"], 1),
            "aadt": None if pd.isna(row["aadt"]) else int(round(row["aadt"], -1)),
            "truck": None if pd.isna(row["truck"]) else int(round(row["truck"], -1)),
            "vmtRate": r(row["vmtRate"], 1), "truckRate": r(row["truckRate"], 1),
            "urban": bool(row["urban"]), "traffic": bool(row["hasTraffic"]),
            "rank": None if row["rank"] is None else int(row["rank"]),
            "path": seg[keys_list[i]]["path"],
        })

    eligible = sum(1 for i in range(crashes["n"])
                   if route_names[cols["route"][i]] in ("Interstate", "US Route", "State Route"))
    placed = int((np.array(crash_seg) >= 0).sum())
    out = {
        "preliminary": True,
        "source": "OpenStreetMap (Geofabrik Tennessee extract), FHWA HPMS Tennessee 2024, TITAN CMV crashes",
        "years": round(years, 2),
        "period": f"{first_year} to {last}",
        "snapMiles": SNAP_MI,
        "cellMiles": CELL_MI,
        "minRankMiles": MIN_RANK_MI,
        "crashesOnRoutes": eligible,
        "crashesPlaced": placed,
        "model": {
            "type": "Negative binomial (NB2), offset log(section miles x years)",
            "baseline": "secondary highway, 2 lanes, speed limit unknown, rural",
            "withTraffic": model_json(True),
            "withoutTraffic": model_json(False),
            "sectionsWithTraffic": int(df["hasTraffic"].sum()),
        },
        "segments": segments,
    }
    dest = os.path.join(DATA, "risk.json")
    with open(dest, "w") as fh:
        json.dump(out, fh, separators=(",", ":"), allow_nan=False)
    print(f"{len(segments)} sections, {placed}/{eligible} route crashes placed, "
          f"{int(df['hasTraffic'].sum())} with traffic, {os.path.getsize(dest) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
