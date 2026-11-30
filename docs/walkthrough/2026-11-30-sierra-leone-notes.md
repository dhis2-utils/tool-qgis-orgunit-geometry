# Walkthrough notes: Sierra Leone demo, chiefdom boundaries (raw notes for user docs)

Environment: QGIS 3.44.16, plugin 0.1.0, disposable DHIS2 2.43.2.1 with the Sierra Leone 2.43 demo
database, reset to the original demo before the walkthrough. Org unit level 3 = chiefdoms
(152), level 2 = districts (13).

## 1. Download the current boundaries

- *DHIS2 → Download org units*, level 3. Result: 152 polygons, EPSG:4326, fields `uid`,
  `code`, `name`, `level`, `parent`, `has_geometry`.

## 2. Check validity (per-feature problems)

- *Vector geometry → Check validity* on the downloaded layer: 151 valid, 1 invalid (Sittia).
- **Docs warning:** the outputs of Check validity ("Valid output", "Invalid output", "Error
  output") are for inspection only. Never fix or upload them. "Valid output" looks like a
  cleaned layer but simply leaves the invalid features out. (A user fixed "Valid output" and
  lost Sittia from the upload; it was silently missing, reported only as `only_dhis2`.)
- Sittia: a tiny 3-vertex extra polygon part (about 200 m², part 14 of 15) drawn on top of the
  main part (about 539 km²), touching it at -12.6965, 7.502. Multipolygon parts may touch but
  must not overlap, so GEOS reports a self-intersection at that vertex (the pink error point).
  Screenshot taken (wedge + error point). Caption draft: "The pink point marks the error found
  by Check validity. The thin wedge is a tiny extra polygon part drawn on top of the chiefdom's
  main part. Fix geometries merges it into the main part; boundary and area stay the same."

## 3. Fix geometries

- *Vector geometry → Fix geometries* on the **full downloaded layer** (152), method
  **Structure**. Check the output still has 152 features.
- Sittia after the fix: valid, 14 parts (was 15), area unchanged (0.044607 sq deg / ~544 km²).
  Linework and Structure gave the same result here.
- Check validity on the fixed layer: 152 valid.

## 4. Topology between features (not found by Check validity)

- Screenshot taken: lines inside the fill around Sittia/Dema. These are not inside one
  polygon: neighbouring chiefdoms overlap. Every polygon is valid on its own.
- Overlaps across all 152 chiefdoms: 13 pairs, 552.5 km² in total.
  - Gross: Dema (633 km²) covers 97% of Sittia (529 km²) and 97% of BMC (15 km²).
  - Ordinary edge misalignment: 11 pairs, 0.0 to 2.0 km² each, all under 1% of the smaller
    unit (e.g. Bendu Cha × Sittia 2.0 km², Koya (kenema) × Tunkia 1.6 km²).
- One spike: Sittia, 3.8° angle at -12.5769, 7.4530 (the short dangling line in the
  screenshot).
- QGIS 3.44 tools for this (Processing → Check geometry / Fix geometry groups): Overlaps,
  Small gaps, Small angles, Sliver polygons; fixes: Delete overlaps, Fill gaps, Delete small
  angles. Also GRASS v.clean.
- Possible plugin feature (offered, not built): warn before upload when uploaded features
  overlap each other.

## 5. Compare with GADM 4.1 (gadm41_SLE.gpkg)

- Layers: ADM_ADM_0 (1), ADM_ADM_1 provinces (4), ADM_ADM_2 districts (14), ADM_ADM_3
  chiefdoms (153). EPSG:4326. No DHIS2 codes or UIDs: matching needs names or space.
- Districts: names match except DHIS2 "Western Area" = GADM "Western Rural" + "Western Urban".
- Chiefdoms by name within district: only 109 of 152 match, almost all failures are spelling
  (Baoma/Boama, Bargbe/Bagbe, Kargboro/Kagboro, Galliness Perri/Gallinas Peri, ...). Name
  matching is not usable on its own.
- Chiefdoms by spatial overlap (best match, ≥80% overlap both ways): 149 of 153 GADM features
  match one DHIS2 chiefdom cleanly. Remaining:
  - Western Area: GADM Freetown1 = DHIS2 Freetown (98%); GADM Freetown2-5 together = DHIS2
    "Rural Western Area" (each 10-37% of it). Structural difference: 1 DHIS2 unit vs 4 GADM.
- **GADM does not fix Dema.** GADM Dema matches DHIS2 Dema at 99.7% / 99.7%: the same
  boundary, also covering Sittia and BMC. GADM has no Sittia or BMC features at all. DHIS2's
  demo boundaries were evidently derived from the same lineage; Sittia and BMC were added in
  DHIS2 as separate units on top. A new source is not automatically better or consistent with
  the DHIS2 hierarchy.
- Both GADM 4.1 and the demo use the pre-2017 structure (14 districts / ~150 chiefdoms).
  Sierra Leone reorganised in 2017 (16 districts, 190 chiefdoms); a current source would not
  match the demo hierarchy 1:1.

## Open questions for the docs

- How to carry DHIS2 codes onto an external source that has none (spatial join, then review
  of non-1:1 cases) before Compare/Upload.
- What to do when the source and DHIS2 hierarchies differ (Western Area 1 vs 4; Dema/Sittia/BMC).

## 6. Carry DHIS2 codes onto GADM (spatial join)

- *Vector general → Join attributes by location*:
  - Input: `GADM level 3 (chiefdoms)` (153); Join layer: the **fixed** DHIS2 download (152,
    all valid; joining against an invalid geometry can fail or mis-measure overlaps).
  - Predicate: intersects. Fields to add: `uid`, `code`, `name`. Prefix: `dhis2_`.
  - Join type: **Take attributes of the feature with largest overlap only (one-to-one)**.
  - Discard records which could not be joined: off.
  - Output named "GADM chiefdoms + DHIS2 codes".
- Result: all 153 GADM features got a code. "Largest overlap" always picks something, so the
  join alone hides structural differences:
  - Freetown2, 3, 4 and 5 all got `OU_278366` (Rural Western Area).
  - Sittia (OU_197397) and BMC (OU_197440) got no GADM feature (GADM does not have them).
- *DHIS2 → Compare codes* on the joined layer, field `dhis2_code`, holds `Code`, level 3:
  matched 149, duplicate_local 4 (the Freetown2-5 pieces), only_dhis2 2 (Sittia, BMC).
  **Compare is the safety net after a spatial join**: duplicates are never uploaded, and
  only_dhis2 units keep their current geometry.
- Docs point: always run Compare after a spatial join and read every non-`matched` row
  before uploading.

## 7. Checks on the new source (GADM) vs the current DHIS2 boundaries

| Check | GADM chiefdoms (153) | DHIS2 fixed (152) |
|---|---|---|
| Check validity | 0 invalid | 0 invalid (1 before Fix geometries: Sittia) |
| Overlaps between features | 0 | 13 pairs, 552.5 km² (Dema×Sittia 529.5, Dema×BMC 14.7, 11 small) |
| Enclosed gaps (holes in the union) | 0 | 35, 6.7 km² total, largest 1.56 km² |
| Small angles (< 5°) | 4 (Freetown5 ×2, Sulima, Malema) | (not run; Sittia spike seen earlier) |
| Total area | 72,601 km² | 72,607 km² |

- Tools: *Check validity* (`qgis:checkvalidity`, GEOS), *Check geometry → Overlaps*
  (`native:checkgeometryoverlap`, min area 0), *Check geometry → Small gaps*
  (`native:checkgeometrygap`, threshold 0.01 sq deg ≈ 120 km²), *Check geometry → Small angles*
  (`native:checkgeometryangle`, 5°). Unique ID field: `GID_3` for GADM, `uid` for DHIS2.
- **Docs finding:** *Check geometry → Overlaps* failed on the DHIS2 layer with "Failed to
  perform geometry overlay operation" (QGIS 3.44.16, GEOS 3.10.2), even after Fix geometries.
  On GADM it ran fine. Overlaps were measured independently with pairwise intersections
  (results above). The docs need a fallback for this, e.g. *Overlap analysis* or
  *Intersection* of the layer with itself.
- GADM small angles: Freetown5 (-13.11673 8.35313, -13.12681 8.37623), Sulima
  (-11.44563 9.99922), Malema (-10.60023 7.93184). Freetown5 is not uploaded anyway
  (duplicate_local). Sulima and Malema are cosmetic spikes; *Delete small angles* or a manual
  vertex edit.
- Conclusion: GADM is topologically clean (no overlaps, no gaps) and the current DHIS2 data is
  not. But GADM still lacks Sittia and BMC, and its Dema covers them. Uploading GADM as-is would
  give 149 clean chiefdoms while Sittia and BMC keep their old overlapping geometry, so the
  Dema overlap remains until the hierarchy question is settled.

## 8. Dema / Sittia / BMC: stacked polygons

- Rendered with separate semi-transparent colours: `docs/walkthrough/dema-sittia-bmc-overlap.png`
  (Dema blue, Sittia red, BMC yellow). With one fill colour the stacking is invisible except for
  interior outlines.
- Dema's polygon covers the whole area; Sittia and BMC are separate polygons on top of it.
  West to east (centroid longitude): Dema-only area -12.875, Sittia -12.646, BMC -12.501. The
  user's reading, confirmed against published maps: Dema = the western part, Sittia = the
  main island, BMC = the small eastern area. BMC is most likely Bonthe Municipal Council (the
  town of Bonthe): a municipal council, not a chiefdom, so chiefdom boundary sets such as GADM
  leave it out while the health hierarchy reports it as a unit (to confirm with the country).
  Correct fix: Dema = Dema minus (Sittia ∪ BMC), cleaned of slivers.
- Dema minus (Sittia ∪ BMC) = 88.5 km² (Dema now 632.8 km²), but in **128 pieces**: most are
  slivers along Sittia's edge, because the boundaries were never digitised to match. Cutting
  one unit out of another needs a clean-up pass (drop tiny parts, or snap boundaries first).
- Integrity angle: nothing in DHIS2 detects this today. Existing checks: invalid geometry
  (`orgunits_invalid_geometry`, would catch Sittia's wedge) and points outside their parent
  (`orgunits_not_contained_by_parent`, points only). No check for overlapping polygons.
  -> New check `orgunits_overlapping_polygons` (dhis2-core branch
  `feat/orgunits-overlapping-polygons`, worktree ~/development/dhis2-core-overlap). On the
  original demo it flags 16 of 165 polygon org units (9.7%), Dema/Sittia/BMC first.
  Design points: compare by level (Sittia × Timidale crosses a district border); ST_MakeValid
  first (an invalid Sittia would otherwise hide the largest overlap); sort by overlap size so
  hierarchy errors come before digitising slivers. organisationunit.geometry has no GiST index.

## 9. Cutting Dema back

All steps are Processing tools; each output is written to `walkthrough-data/walkthrough.gpkg`
and the project is saved after each step (memory layers are lost if QGIS crashes).

1. *Extract by expression* from the fixed layer: `"name" = 'Dema'` -> `dema`;
   `"name" IN ('Sittia', 'BMC')` -> `sittia_bmc`.
2. *Difference*: input `dema`, overlay `sittia_bmc` -> 88.5 km² in 128 pieces after step 3.
3. *Multipart to singleparts* -> `dema_pieces_raw` (128).
4. Measure each piece: *Join attributes by nearest* to `sittia_bmc` (adds `distance`, in
   degrees; a piece equally close to Sittia and BMC appears twice) and *Field calculator*
   `area_km2 = $area / 1000000` (project ellipsoid set to WGS 84 so `$area` is in m²).
5. Classify: largest piece (western mainland, 70.3 km²) + 12 islets more than ~10 m from Sittia/BMC
   (268 m to 25 km away) = Dema's core. Everything else (115 slivers along Sittia's edge,
   each ≤ 0.41 km²) is a sliver. An exact "does not intersect" test misclassifies 11 slivers
   that lie a rounding-level distance from Sittia: use a ~10 m tolerance
   (`"distance" > 0.00009`).
6. *Extract by expression* + *Dissolve* on `uid` -> `dema_core` (1 feature, 13 parts, 84.16 km²).
   Slivers: extract, *Dissolve* (removes the duplicates from step 4), *Multipart to singleparts*
   -> 115.
7. Decision (made by Claude when the user asked for a call): give each sliver to the neighbour
   with which it shares the longest border. *Merge vector layers* (`dema_core`, `sittia_bmc`,
   `slivers`), select `"layer" = 'slivers'`, *Eliminate selected polygons* (mode: largest
   common boundary). Result: 100 slivers merged, all into Sittia (+3.16 km² -> 547.60) or BMC
   (+1.14 km² -> 16.24); none into Dema. 15 slivers share no border line with any of the three
   (only points); 9 ha in total, largest 3.1 ha: dropped, leaving a 9 ha gap.
8. *Extract by expression* `"layer" <> 'slivers'` -> `bonthe_edit`: Dema, Sittia, BMC with their
   original `uid`/`code`. All valid; no overlaps among the three. Sittia keeps its original small
   overlaps with Timidale (1.165 km²) and Bendu Cha (1.973 km²): general border clean-up, not
   part of this fix.
9. *Upload geometry* on `bonthe_edit`, field `uid`, holds `UID`, level 3: dry run -> 3 ×
   `would_update`; then real -> 3 × `ok`, 3 updated.
10. After the upload: 0 invalid geometries in the database. The new integrity check
    (`orgunits_overlapping_polygons`) goes from 16 to 15 units: Dema × Sittia (529.5 km²) and
    Dema × BMC (14.7 km²) are gone, BMC is no longer flagged. Remaining rows are the ordinary border
    slivers, plus Dema × Sittia at 0.000 km²: a floating-point artefact (intersection area
    0.0000 m², no polygon pieces, but DE-9IM `212111212` says the interiors meet), because the
    shared border went through Difference/Dissolve/Eliminate and is no longer coordinate-identical.
    -> Possible change to the check: ignore overlaps below 1 m².

- **QGIS crashed** (whole application) during a QgsGeometry difference/distance step on this
  data, QGIS 3.44.16 with GEOS 3.10.2 (Ubuntu 22.04). Earlier, *Check geometry → Overlaps*
  failed on the same data with "Failed to perform geometry overlay operation". The PostGIS
  container (GEOS 3.9) ran the same operations without problems, so the GEOS version alone does
  not explain it; the crash was in a scripted QgsGeometry call inside QGIS, not a Processing
  tool. Docs advice: save the project before heavy geometry operations on messy boundaries, and
  use the Processing tools (which handle errors per feature) rather than console scripts.

## 10. Points vs decimals: what affects download size (guidance core)

- DHIS2 writes geometry with JTS `GeoJsonWriter()` (default **8 decimals**) in
  `CoordinateUtils.getCoordinatesFromGeometry`, used by `/api/organisationUnits.geojson` and by
  `GeoFeatureService` (Maps). Stored precision beyond 8 decimals never reaches the browser.
- Sweep on GADM 4.1 chiefdoms (153 polygons, 70,317 vertices, 15-16 decimals), in PostGIS:
  `ST_SnapToGrid(ST_SimplifyPreserveTopology(geom, tol), 10^-d)`; size = FeatureCollection of
  `ST_AsGeoJSON(geom, d)`, raw and gzip -6; shift = max Hausdorff distance to the original.
  Full table: `gadm-simplify-decimals-sweep.tsv` (35 combinations).

| tolerance | decimals | points | max shift | raw / gzip | invalid |
|---|---|---|---|---|---|
| none | 8 (DHIS2 default) | 63,051 | 0 m | 1,474 / 336 KB | 0 |
| none | 5 | 63,049 | 1 m | 1,239 / 249 KB | 0 |
| none | 3 | 42,200 | 170 m | 663 / 126 KB | 25 |
| 0.0002° (~22 m) | 5 | 35,992 | 23 m | 714 / 162 KB | 0 |
| 0.0005° (~55 m) | 5 | 17,410 | 56 m | 352 / 86 KB | 0 |
| 0.0005° | 4 | 17,406 | 60 m | 315 / 80 KB | 1 |
| 0.001° (~110 m) | 5 | 11,115 | 111 m | 230 / 57 KB | 0 |
| 0.005° (~550 m) | 5 | 4,222 | 555 m | 95 / 23 KB | 1 |

Findings:
1. Points drive size. Simplifying at ~55 m cuts raw size by 70% and gzip by 65%.
2. Decimals are nearly free down to 5 (~1 m): 8 -> 5 saves 15-20% raw and 25-30% gzip
   (random trailing digits do not compress).
3. 4 decimals (~11 m): ~10% more saving, but polygons start to become invalid (1-2 here):
   always re-check validity. 3 decimals: never (25 invalid, 170 m shifts).
4. Rule of thumb: choose the simplification tolerance for the map scale, then the decimals so
   that 10^-d ≤ tolerance / 10. More digits add bytes, not accuracy.
5. GADM has ~7,300 duplicate consecutive vertices (70,317 -> 63,051 after snapping at 8
   decimals): free savings from any cleanup step.
6. Reference: the current DHIS2 demo chiefdoms have 29,840 points at 4 decimals.
- Caveat: the sweep simplifies each polygon on its own (not shared-border aware), which opens
  gaps and overlaps between neighbours. For the upload use a topology-preserving method
  (GRASS v.generalize); sizes are comparable.
- Not measured yet: browser rendering time, and the Maps app's own request
  (`/api/geoFeatures`), which also carries other properties.

## 11. Simplification method vs use case (maps vs spatial analysis)

- Two uses with different needs: choropleth maps for slides (main use) vs spatial analysis such
  as climate zonal statistics in Google Earth Engine.
- Detail barely matters for either at sensible tolerances: 55 m shift, 0.026% total area change;
  climate rasters are coarse (ERA5 ~9-31 km, CHIRPS ~5 km).
- Topology matters for analysis: overlaps count pixels twice, gaps drop them.
- Measured on GADM chiefdoms (PostGIS, same predicates as the new integrity check):

| version | overlapping pairs | overlap | gaps | gap area |
|---|---|---|---|---|
| GADM original | 0 | 0 | 0 | 0 |
| per-feature ST_SimplifyPreserveTopology 0.0005° + 5 decimals | 233 | 9.5 km² | 502 | 9.6 km² |

- About 0.03% of the country, but spread along almost every border: noise for 5 km rasters,
  real double counting for 10-30 m products, and it would make the overlap integrity check flag
  233 pairs of simplification noise, hiding real problems.
- Guidance: the simplification *method* is the decision that matters. Use topology-aware
  simplification (GRASS v.generalize on the whole layer, mapshaper, or PostGIS
  ST_CoverageSimplify with GEOS 3.12+). Then one geometry serves both maps and analysis.
- If an analysis needs full detail: DHIS2 can store a second geometry in a GEOJSON-type
  org unit attribute (the geometry import API supports `attributeId`; a possible plugin
  feature). Measure before doing this.

## 12. GADM chiefdoms: simplify, truncate, check (step by step)

Starting point: `gadm_level3_dhis2` (GADM chiefdoms with DHIS2 codes from section 6). All outputs
are written to `walkthrough-data/walkthrough.gpkg`; the project is saved after each step.

**Step 1: prepare the input.**
- 1a. *Vector geometry → Dissolve*, input `gadm_level3_dhis2`, dissolve field `dhis2_code`.
  Only Freetown2-5 share a code, so only they merge: one "Rural Western Area" feature
  (6 parts, valid). 153 → 150 features. Output `gadm_s1_dissolved`.
- 1b. *Extract by expression* `"dhis2_code" <> 'OU_197421'` (removes Dema, which is fixed in
  DHIS2 already; GADM's Dema is the old stacked shape). 150 → 149 features, 61,996 vertices.
  Output `gadm_s1_input`.

**Step 2: topology-aware simplification, GRASS `v.generalize`** (Processing Toolbox → GRASS).
Settings (the tolerance default is dangerous in EPSG:4326, where map units are degrees):

| parameter | value | default and why it matters |
|---|---|---|
| Input feature type | boundary, area | default also includes line (harmless) |
| Generalization algorithm | douglas | |
| Maximal tolerance value | **0.0005** (~55 m) | **default 1.0 = 1 degree ≈ 110 km**: chiefdoms collapse |
| v.in.ogr min area (advanced) | 0 | default 0.0001 is in **square metres** (v.in.ogr docs), so it drops nothing real. *Correction:* an earlier version of these notes said it was square degrees and would drop 67 of 237 GADM parts; that was computed, not run, and is wrong. A GRASS run with the default kept a 0.3 km² island. |
| v.in.ogr snap tolerance | -1 (no snap) | default |
| v.out.ogr output type | area | |

- GRASS builds a topology on import, so each shared border is simplified once for both
  neighbours. This only works when neighbours share borders exactly (GADM does: 0 overlaps,
  0 gaps). Snap or clean a messier source first.
- Output: 208 features with 16,516 vertices. **GRASS writes every polygon part as its own
  feature**, so: *Dissolve* by `dhis2_code` again → 149 features (output `gadm_s2_generalized`).
- Checks: all 149 codes present; 208 parts in, 208 out (no island lost); total area change
  -0.000%; largest change for one chiefdom 0.16%.

**Step 3: truncate to 5 decimals.** *Vector geometry → Snap points to grid*, X and Y spacing
0.00001 (Z, M 0). Output `gadm_s3_truncated`: 149 features, 16,516 vertices, max 5 decimals.
*Check validity* (GEOS): 149 valid, 0 invalid.

**Step 4: topology check.** *Check geometry → Overlaps* (unique ID `dhis2_code`, min area 0):
0 overlaps. *Check geometry → Small gaps* (threshold 0.01): 0 gaps. Independent check in PostGIS
with the integrity check's predicate (`ST_Intersects AND NOT ST_Touches`): 0 overlapping pairs
(any size), 0 gaps (holes in the union), 0 invalid.
Compare: per-polygon simplification at the same tolerance gave 233 overlapping pairs and 502 gaps
(section 11).

**Baseline before upload (current DHIS2 level 3, 152 chiefdoms, 29,840 vertices, 4 decimals):**
`/api/organisationUnits.geojson?level=3` 547 KB raw / 157 KB gzip; `/api/geoFeatures?ou=ou:LEVEL-3`
537 KB / 157 KB. The test container sends these **uncompressed** (Content-Length, no
Content-Encoding): check that production servers (nginx) gzip JSON responses.

**Step 5: Compare.** *DHIS2 → Compare codes* on `gadm_s3_truncated`, field `dhis2_code`, holds
`Code`, level 3: 149 matched; only_dhis2 = Sittia, Dema, BMC (fixed by hand in section 9; they
keep their geometry).

**Step 6: dry run.** *DHIS2 → Upload geometry*, same settings, Dry run ticked: 149 × `would_update`,
0 skipped.

**Step 7: upload.** Dry run unticked: 149 × `ok`, 149 updated, 0 ignored.

**Step 8: verify from the DHIS2 side.**
- Level 3 now has 18,070 vertices (was 29,840).
- `/api/organisationUnits.geojson?level=3`: 547 → **388 KB raw**, 157 → **107 KB gzip**
  (-29% / -32%). `/api/geoFeatures?ou=ou:LEVEL-3`: 537 → 378 KB, 157 → 107 KB.
- Overlap integrity check: 14 → 3 units. Remaining: Sittia × Bendu Cha (1.98 km²) and
  Sittia × Timidale (1.14 km²), the seams between GADM borders and DHIS2's own Sittia boundary
  (accepted; Sittia is not in GADM).

### Finding: truncate last, or DHIS2's output rounding can break a polygon

- After step 7, PostGIS reported 0 invalid geometries, but QGIS flagged **Sittia invalid in a
  fresh download**. Cause: the Bonthe edit (section 9) was uploaded without truncation. The
  Eliminate step produced full-precision intersection points (e.g. -12.7380480114028), and DHIS2
  writes GeoJSON with 8 decimals (JTS `GeoJsonWriter` default). The rounding on output created a
  self-intersection at -12.73805, 7.51639: valid in the database, invalid for every client
  (Maps, QGIS, API).
- Test: `ST_IsValid(ST_GeomFromGeoJSON(ST_AsGeoJSON(geometry, 8)))` = validity as clients see it.
- **Rule: snap to grid (truncate) as the last geometric step after every edit**, so the output
  rounding has nothing to change. Snapping can itself break polygons (it broke BMC and Sittia:
  *Upload geometry* skipped both as invalid, so nothing bad was sent), so the order is
  **truncate → Fix geometries → check validity**, which matches the user's original workflow
  (fix topology last).
- Fix applied: `bonthe_edit` → *Snap points to grid* 0.00001 → *Fix geometries* (Structure) →
  valid, and valid after 8-decimal rounding → dry run 3 × `would_update` → upload 3 × `ok`.
  Round trip: 152 downloaded, 0 invalid. Database: 0 invalid stored, 0 invalid after 8-decimal
  output.
- Side effect: snapping each unit separately left two tiny overlaps where neighbours' shared
  borders were not vertex-identical: BMC × Sittia 16.3 m², Dema × Sittia 5.7 m² (one piece
  each). The overlap check (1 m² floor) reports them as 0.000 km². With 5-decimal data
  (~1.1 m grid), overlaps of a few m² are truncation noise.
- Plugin idea: check validity on the geometry rounded to 8 decimals (as DHIS2 will serve it),
  not only on the geometry as sent.

### Decision: the overlap check keeps its 1 m² floor

- Overlaps below 1 m² are rounding artefacts and never significant ("DHIS2 is not a cadastre").
- Above that, significance depends on the use: at district/chiefdom scale even 10 m² to 1,000 m²
  is insignificant for maps and coarse-raster analysis. The check reports area and share of the
  unit so each implementer can judge.
- Guidance for reading the check (proposed for the white paper):
  - tens of % of a unit: a hierarchy or boundary-source problem (Dema/Sittia: 97%);
  - under ~1% / under a few km²: borders digitised or simplified separately; clean up when
    convenient, priority depends on spatial analysis needs;
  - a few m²: truncation noise (e.g. BMC × Sittia 16 m² after snapping to 5 decimals); ignore.

### DHIS2 serves at most 8 decimals (not always 8)

- Verified on the live API after the GADM upload: served coordinates had 5 decimals (32,809
  numbers), 1-4 decimals where trailing zeros were dropped (3,317), and 7-8 decimals only for 5
  numbers (points added at full precision by Fix geometries). Floating-point noise in storage
  (7.428470000000001) is served as 7.42847.
- The gap: DHIS2 stores whatever precision it receives but serves at most 8 decimals, so a
  polygon can be valid as stored and invalid as served, and the integrity check does not see it.
- Ticket: DHIS2-22632 "Round org unit geometry to 8 decimals on import, as it is served"
  (entry points: JacksonObjectMapperConfig.createJtsModule, DefaultGeoJsonService,
  OrganisationUnit GeoJSON setter, GEOJSON attributes).
