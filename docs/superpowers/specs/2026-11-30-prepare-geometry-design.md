# Prepare geometry for upload (design)

Date: 2026-11-30
Status: draft for approval
Builds on: `2026-11-30-dhis2-orgunit-geometry-design.md` (the plugin and its three tools)

## Intent

Preparing boundaries for DHIS2 needs several GIS steps in the right order: reproject, simplify
without breaking shared borders, reduce decimals, repair, and check. The Sierra Leone
walkthrough (`docs/walkthrough/2026-11-30-sierra-leone-notes.md`) showed that each step has
traps (GRASS defaults that drop islands or collapse polygons, snapping that breaks polygons,
DHIS2's 8-decimal output turning a valid polygon invalid) and that the user, an experienced
DHIS2 implementer, could not easily repeat the procedure. Most users will not run it at all.
They have used mapshaper before, which is one more tool and one more step.

The plugin gets a fourth tool that does this preparation, recommends the number of decimals
(and shows what each detail level costs), and writes a prepared **copy** that the user reviews
and then uploads with the existing Upload tool. It must be usable by a person in the Processing
dialog and by an AI agent driving QGIS (through the QGIS MCP), which reads the same outputs.

Success: a user with a raw boundary file (any CRS, full precision, possibly invalid polygons)
runs one tool with default settings, gets a valid, lighter layer and a report they can read,
and uploads it without other GIS steps.

## Users

- DHIS2 implementers and admins with little GIS experience (the main audience now).
- Experienced GIS users, who want the report and control over the settings.
- AI agents (e.g. Claude through the QGIS MCP), which run the tool, read its numeric outputs and
  tables, and explain or act on the recommendation.

## Goals

1. Measure a layer for upload: vertices, decimals in use, estimated download size, invalid
   polygons (as is, and after DHIS2's 8-decimal output rounding), overlaps and gaps between
   features.
2. Simplify (optional) with topology-aware simplification that keeps shared borders shared,
   with safe settings built in, chosen as a detail level in metres.
3. Show, before the user picks, what each detail level costs and gains: a comparison table
   (points, size, max shift, invalid, overlaps, gaps) for Off / Light / Standard / Strong.
4. Recommend the number of decimals for the chosen detail level, tested on the data, and apply
   it.
5. Repair polygons after rounding, and check that the result stays valid when DHIS2 serves it.
6. Write a prepared copy plus a per-feature report; never change the input layer.
7. Make every result available as numeric outputs and tables, so an AI agent can read them.
8. Upload tool: also reject a feature whose geometry becomes invalid after 8-decimal rounding
   (the Sittia case), with a clear reason.

## Non-goals

- Fixing overlaps or gaps between features. The tool reports them (count, area, which
  features); repairing them needs judgement (see the Dema/Sittia case). Topology-aware
  simplification does not create new ones.
- Hierarchy problems (one unit drawn over another), code matching, or anything the Compare and
  Upload tools do.
- Changing Upload's behaviour beyond goal 8. Upload still sends geometry unchanged.
- Calling mapshaper or other external tools.
- Supporting QGIS without GRASS for simplification (see fallback).
- Partial runs. The tool always prepares the **whole input layer** (user decision: simplifying
  borders consistently needs both sides in the run, and the main use is replacing a whole level).
  There is no "selected features only" option. Targeted fixes (like the Dema/Sittia/BMC edit)
  use Detail = Off (round and repair only, no simplification, so no seams beyond a few m² of
  rounding) and then Upload's existing "selected features only".

## Anti-goals (a failure even if it "works")

- **Silently losing anything**: a feature, a polygon part (island), or area. Every loss is
  measured and reported; GRASS import settings are set explicitly (min area 0, no snapping).
  *(Correction: an earlier draft said the min-area default would drop 67 GADM island parts; its
  unit is square metres, so the default is harmless.)*
- **Output that is valid in QGIS but invalid in DHIS2's output** (8-decimal rounding).
- **Simplifying each polygon on its own** (opens gaps and overlaps along every border: 233
  overlapping pairs and 502 gaps on GADM at 55 m).
- **Changing the user's layer.** The output is always a new layer.
- **A recommendation the user cannot check.** Every number in the recommendation is shown with
  the measurement behind it.

## Constraints and facts (from the walkthrough)

- DHIS2 2.43 serves org unit geometry with at most 8 decimals (JTS `GeoJsonWriter` default) and
  stores whatever it receives (DHIS2-22632 proposes rounding on import). A polygon can be valid
  as stored and invalid as served.
- The Upload tool requires EPSG:4326. Map units are degrees, so every distance setting must be
  converted from metres (use the latitude of the layer's centre: 1° of longitude = 111,320 m ×
  cos(latitude)).
- GRASS `v.generalize` (QGIS Processing, `grass:v.generalize`) settings that must be forced:
  threshold in degrees (default 1.0 = 1 degree), `GRASS_MIN_AREA_PARAMETER` 0 (default 0.0001
  m², harmless, set for clarity), `GRASS_SNAP_TOLERANCE_PARAMETER` -1, type boundary + area, output type area. GRASS
  writes each polygon part as its own feature: the original features must be restored by
  dissolving on a key field added before simplification.
- Topology-aware simplification only keeps borders shared where neighbours already share them
  exactly. If the input has overlaps or gaps, the tool reports them and still simplifies; the
  report says the result will keep (not fix) them.
- Snapping to a grid can make polygons invalid (it broke BMC and Sittia in the walkthrough).
  Order is: simplify → snap to grid → Fix geometries (Structure) → check.
- Fix geometries can add points with full precision. The check that matters is validity after
  8-decimal rounding.
- QGIS 3.44.16 on Ubuntu 22.04 (GEOS 3.10) crashed once on a scripted `QgsGeometry` operation on
  messy data, and `native:checkgeometryoverlap` failed once on it. Heavy geometry operations
  must be as robust as possible (see "left to the builder").
- Measured on GADM chiefdoms (the data behind the defaults):

| detail | tolerance | points | max shift | gzip size | overlaps/gaps (topology-aware) |
|---|---|---|---|---|---|
| off | none | 63,051 | 0 m | 336 KB (8 dec) / 249 KB (5 dec) | 0 / 0 |
| light | ~20 m | ~36,000 | ~23 m | ~162 KB | 0 / 0 |
| standard | ~55 m | ~17,000 | ~56 m | ~86 KB | 0 / 0 |
| strong | ~110 m | ~11,000 | ~111 m | ~57 KB | 0 / 0 |

## Approaches considered

1. **Recommend only.** A tool that measures and recommends; the user does the work in QGIS.
   Keeps the "never change geometry" promise, but most users cannot do the work.
2. **Recommend and prepare a copy (chosen).** The tool measures, recommends, simplifies,
   rounds, repairs and checks, and writes a new layer for review. Upload is unchanged and still
   never changes geometry.
3. **A rounding/simplify parameter on Upload.** Simplest, but changes happen at the moment of
   writing with nothing to review, which the dry-run design exists to avoid.

The user chose 2, with simplification included (option "also simplify"): mapshaper-like
functionality inside the plugin, so there is no extra tool or step.

## Design

### Tool: "Prepare geometry for upload" (`dhis2:preparegeometry`)

No DHIS2 connection is needed: the tool works on the layer alone.

Parameters:

| parameter | type | default | notes |
|---|---|---|---|
| `INPUT` | polygon vector layer | | any CRS |
| `DETAIL` | enum: Off, Light (~20 m), Standard (~50 m), Strong (~100 m), Custom | **Off** | detail level for simplification |
| `CUSTOM_TOLERANCE_M` | number, metres | 50 | used only when `DETAIL` = Custom |
| `DECIMALS` | enum: Auto, 4, 5, 6, 7, 8 | **Auto** | |
| `COMPARE_LEVELS` | bool | true | builds the comparison table (runs the simplification once per level) |
| `OUTPUT` | feature sink | | prepared copy, EPSG:4326, all input fields kept |
| `REPORT` | table sink | | one row per feature |
| `LEVELS` | table sink, optional | | comparison table, one row per detail level |

Numeric outputs (for AI agents and models): `RECOMMENDED_DECIMALS`, `USED_DECIMALS`,
`TOLERANCE_M`, `FEATURES_IN`, `FEATURES_OUT`, `VERTICES_IN`, `VERTICES_OUT`, `PARTS_IN`,
`PARTS_OUT`, `AREA_CHANGE_PCT`, `MAX_SHIFT_M`, `SIZE_IN_KB`, `SIZE_OUT_KB`, `SIZE_OUT_GZIP_KB`,
`INVALID_IN`, `INVALID_OUT`, `INVALID_SERVED_IN` (after 8-decimal rounding), `OVERLAPS_OUT`
(pairs ≥ 1 m²), `GAPS_OUT`, `SIMPLIFIED` (bool: false when GRASS was missing).

### Steps

0. **Reproject** to EPSG:4326 if needed (before anything else; reprojecting later would add
   digits and could break topology).
1. **Measure the input**: features, parts, vertices, maximum decimals, estimated GeoJSON size at
   8 decimals (raw and gzip), invalid (GEOS), invalid after 8-decimal rounding, overlaps and
   gaps between features (the input baseline).
   1b. **Repair the input** with Fix geometries (Structure) when any feature is invalid, before
   simplification: GRASS handles invalid rings badly (missing or duplicated areas after the
   dissolve). *(Planner's call.)* The report keeps `valid_in` from the raw input.
2. **Simplify** (when `DETAIL` is not Off): add a key field, run `grass:v.generalize` (douglas)
   with the forced settings above and the tolerance converted to degrees, dissolve on the key
   to restore the features, restore the original fields. Check: same features, same number of
   parts (unless a part collapsed: then report it), area change per feature.
3. **Decimals**: one value for the whole layer. Auto picks the smallest d in 4..8 such that
   10^-d ≤ tolerance / 10 (Off: aim for ~1 m, d = 5); a fixed value is used as given.
   **Snap to grid** 10^-d. *(Planner's call:)* a feature that is still invalid after step 4, or
   invalid after 8-decimal rounding, is re-done on its own with d + 1, d + 2 … up to 8; the
   report names it and its decimals (`USED_DECIMALS` stays the layer value). A feature still
   invalid at 8 is written but flagged (`valid_served_out` = false, `note`); Upload's 8-decimal
   check then skips it, so it never reaches DHIS2. No feature is left out of `OUTPUT`.
4. **Repair**: Fix geometries (Structure).
5. **Check the output**: valid (GEOS), valid after 8-decimal rounding, parts and area against
   the input, overlaps (≥ 1 m², the same rule as the DHIS2 integrity check
   `orgunits_overlapping_polygons`) and gaps between features, max shift from the input.
   *(Planner's call:)* overlaps and gaps are reported as **new** ones (created by the
   preparation: present in the output, absent from the input baseline) and separately as
   **existing** ones (already in the input). A gap is a hole in the union of all features; holes
   that already exist in the input (lakes, enclaves, land outside every unit) are therefore
   existing, not new. `OVERLAPS_OUT` and `GAPS_OUT` count new ones; add `OVERLAPS_IN` and
   `GAPS_IN` for the baseline.
6. **Write** `OUTPUT`, `REPORT`, `LEVELS` and the numeric outputs. Log a short summary in plain
   language, e.g. "Standard (~50 m): 63,051 → 17,410 points, download about 336 → 86 KB
   (gzip), 5 decimals, 0 invalid, 0 overlaps, 0 gaps, largest shift 56 m."

### Report (`REPORT`, one row per feature)

All input fields that identify the feature (at least the first text field and any field named
`uid`, `code` or `name`) plus: `vertices_in`, `vertices_out`, `parts_in`, `parts_out`,
`area_change_pct`, `max_shift_m`, `valid_in`, `valid_out`, `valid_served_out`, `repaired`
(bool), `note` (e.g. "part lost", "still overlaps <feature>", "invalid after repair").

### Comparison table (`LEVELS`, one row per detail level)

`level`, `tolerance_m`, `decimals`, `vertices`, `size_kb`, `size_gzip_kb`, `max_shift_m`,
`area_change_pct`, `invalid`, `overlaps`, `gaps`, `parts_lost`. Rows for Off, Light, Standard,
Strong (and Custom when chosen). The chosen level is marked.

### GRASS missing

If `grass:v.generalize` is not available, the tool still measures, rounds, repairs and checks,
sets `SIMPLIFIED` = false, leaves the comparison table with the Off row only, and says how to
install GRASS (Ubuntu: `qgis-plugin-grass`; Windows installers include it).

### Upload: 8-decimal check (goal 8)

`check_geometry` gains one rule: after the existing checks, round the geometry to 8 decimals
(as DHIS2 serves it) and check validity; if invalid, skip with the reason "becomes invalid when
DHIS2 rounds it to 8 decimals: run Prepare geometry for upload".

### Documentation

- README: the new tool, the detail levels with the GADM numbers, the decimals rule
  (10^-d ≤ tolerance / 10), and "Prepare → Compare → Upload (dry run) → Upload" as the
  recommended path for users who are not GIS specialists.
- A short section "For AI agents": the tool id, parameters, and which outputs carry the
  recommendation.

## Left to the builder

- How overlaps and gaps are computed robustly (spatial index + per-pair intersection with
  error handling; QGIS crashed once on a scripted geometry operation on messy data), and a
  sensible limit for very large layers (e.g. skip the gap check above N features, and say so).
- Size estimate method (serialising GeoJSON in memory at the chosen decimals and gzip-ing it is
  fine).
- Max shift measurement (Hausdorff distance per feature is fine; convert degrees to metres at
  the feature's latitude).
- How the decimal search counts "needs more than its share of repair" (or drop that criterion
  if validity alone is enough).
- Exact field names and the plain-language log text.
- Tests: unit tests in the qgis/qgis:3.44 image (it includes GRASS and `grass:v.generalize`,
  verified), using small synthetic fixtures for each trap (a small island, a
  polygon that snapping makes invalid, a polygon valid at full precision and invalid at 8
  decimals, shared-border neighbours, an invalid input polygon). *(Planner's call:)* the
  real-sized test reuses the existing integration setup (the Sierra Leone demo level 3 from a
  disposable DHIS2 2.43, downloaded by the test). GADM is not committed (its licence does not
  allow redistribution).
