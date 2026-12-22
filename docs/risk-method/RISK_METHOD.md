# Measuring risk on Tennessee roads (preliminary)

Working method behind the dashboard's **Risk Assessment** tab. It is a first
version to discuss and refine before it goes to the wider group.
Code: `data/prep_risk.py`. Output: `app/public/data/risk.json`.

## Question

Which stretches of Tennessee's interstates, US routes and state routes have
more CMV crashes than we would expect for that kind of road carrying that
traffic?

Raw crash counts mostly track traffic, so they mainly point at cities. Comparing
each section with similar roads separates "busy" from "riskier than it should be".

## Data

| Source | What it adds | Notes |
|---|---|---|
| TITAN CMV crashes, 2015 to Mar 2025 (`crashes.json`) | location, route type, severity | 45,650 crashes; 33,159 coded on an interstate, US or state route |
| OpenStreetMap, Geofabrik Tennessee extract | road lines, route numbers, lanes, speed limits | fills what TITAN and the TDOT files we have don't record (e.g. number of lanes) |
| FHWA HPMS, Tennessee, data year 2024 | AADT, single-unit and combination truck AADT, through lanes, speed limit, urban/rural | public FHWA service; this is the inventory TDOT reports to FHWA. Functional classes 1 to 5 |

Downloads: `data/osm/extract_osm_roads.py` and `data/hpms/download_hpms.py`.
The raw files live in `data/raw_geo/` (gitignored).

## Steps

1. **Road sections.** Every OSM way tagged motorway, trunk, primary or secondary
   that carries an I, US or SR/TN number is cut into pieces of at most 0.25 mi.
   Pieces of the same route that fall in the same 1 x 1 mile grid cell form a
   section (about one mile of road). A divided highway counts once: each one-way
   carriageway adds half its length. Result: 16,730 sections, 13,821 miles.
2. **Traffic and inventory.** Each piece takes AADT, truck AADT, through lanes,
   speed limit and urban/rural from the nearest HPMS section within 0.08 mi,
   preferring the same route number. OSM lanes and speed fill HPMS gaps.
   98% of sections get traffic data.
3. **Crashes onto sections.** A crash coded on an interstate goes to the nearest
   interstate piece; one coded on a US or state route goes to the nearest
   non-interstate route piece, if within 0.15 mi. 31,981 of 33,159 route crashes
   (96%) are placed. Crashes on county roads and city streets are not used.
4. **Prediction model (safety performance function).** Negative binomial
   regression of CMV crashes per section, offset log(miles x years), with
   log(AADT), truck share, road class, lanes, speed limit band and urban area as
   predictors. A second model without traffic covers the 2% of sections HPMS
   doesn't reach; those sections are flagged.
5. **Empirical Bayes.** For each section,
   `EB = w x predicted + (1 - w) x observed`, with `w = 1 / (1 + alpha x predicted)`
   (alpha is the model's overdispersion). This pulls short or low-volume sections
   toward what similar roads have, so one bad year doesn't top the list.
6. **Risk measure.** `excess = EB - predicted`, per mile per year. Sections of at
   least 0.25 mi are ranked by it (14,466 ranked). 1,689 have more than 0.05
   excess crashes per mile per year.
7. **Reported beside it.** Crashes per mile per year, per 100 million vehicle
   miles, per 100 million truck miles, and fatal + serious injury (K+A) crashes
   per mile per year.

This follows the network screening approach in the AASHTO Highway Safety Manual
(Part B): a safety performance function plus Empirical Bayes, ranked by excess
expected crashes.

## First results (to check, not to share yet)

- The top sections are on I-24 in Davidson County, then I-75 in Hamilton County
  and I-40 in Davidson County.
- By route, I-24, I-40, I-65 and I-75 have the most excess CMV crashes per year;
  I-240 and I-55 (Memphis) have fewer than predicted.
- In the model, traffic and truck share are the strongest predictors; freeways
  have about twice the CMV crashes of secondary highways at the same traffic.

## Limits and open questions

- One year of traffic (2024) stands in for 2015 to 2025. Better: the AADT for
  each crash year (HPMS by year, or TDOT counts).
- Crash location and route type come from the police report; misplaced or
  miscoded crashes go to the wrong section or are dropped.
- Grid-cell sections are about a mile but uneven at cell edges. The TDOT Road
  Geometrics file (log miles) would give official, consistent sections.
- Interchanges and ramps are not separated from the mainline yet.
- Fatal + serious crashes are shown but not modeled separately; a severity model
  (or EPDO weighting) is a next step.
- The model ignores curves, grades and shoulders, which HPMS has for sample
  sections only.

## Next

1. Swap the 2024 AADT for year-by-year traffic and fit the model on crash years.
2. Use TDOT Road Geometrics for official sections once the shapefile is in.
3. Separate interchange areas; add curve and grade where available.
4. Add a severity model and predictive maps (Mode 3).
