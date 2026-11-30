# Prepare Geometry for Upload Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A fourth Processing tool, "Prepare geometry for upload", that measures a boundary layer, optionally simplifies it topology-aware with GRASS `v.generalize`, recommends and applies decimals, repairs and checks it, and writes a prepared copy plus reports; and an 8-decimal validity check in Upload.

**Architecture:** Pure functions in a new `dhis2_geometry/prepare/` package (measurement, topology, GRASS wrapper, pipeline) work on `dict[key, QgsGeometry]` so they can be tested without Processing; a thin `PrepareGeometryAlgorithm` wires them to parameters, sinks and numeric outputs. The pipeline takes the simplify and repair steps as injectable callables for tests.

**Tech Stack:** Python 3, PyQGIS 3.44, QGIS Processing, GRASS 8 (`grass:v.generalize`, present in the `qgis/qgis:3.44` image), pytest via `scripts/test.sh`.

**Spec:** `docs/superpowers/specs/2026-11-30-prepare-geometry-design.md` (read it; it carries the facts from the Sierra Leone walkthrough behind every default).

## Global Constraints

- The input layer is never modified; output is always a new layer in EPSG:4326 with all input fields kept.
- The tool always processes the **whole input layer** (no "selected features only").
- No feature is ever left out of `OUTPUT`; a feature still invalid at 8 decimals is written and flagged.
- DHIS2 serves at most 8 decimals: "valid as served" = valid after snapping to a 1e-8 grid.
- `v.generalize` forced settings: `type` = [1, 2] (boundary, area), `method` = 0 (douglas), `threshold` = tolerance in **degrees**, `GRASS_MIN_AREA_PARAMETER` = 0, `GRASS_SNAP_TOLERANCE_PARAMETER` = -1, `GRASS_OUTPUT_TYPE_PARAMETER` = 3 (area), `-t` = False.
- Detail levels: Off (0 m), Light 20 m, Standard 50 m, Strong 100 m, Custom (`CUSTOM_TOLERANCE_M`, default 50). Default **Off**.
- Metres → degrees at the layer's centre latitude: `deg = m / (111320 * cos(lat))`.
- Auto decimals: smallest d in 4..8 with `10**-d <= tolerance_deg / 10`; Off → 5.
- Step order: reproject → measure → repair input (if any invalid) → simplify → snap to 10^-d → Fix geometries (Structure) → per-feature escalation d+1..8 → check → write.
- Overlaps count only pairs ≥ 1 m² (`ST_Intersects AND NOT ST_Touches`-equivalent: `intersects and not touches`, intersection area ≥ 1 m²). Gaps = holes in the union of all features. Both reported as **new** (output only) and **existing** (already in input).
- Commit messages end with `🤖 AI Assisted`.

## Review Focus

1. **Features with Z/M values or curved geometry** (GeoPackage, some shapefiles): the output is 2D straight-segment polygons, never a crash → test in Task 4.
2. **Null or empty geometry features**: written unchanged, flagged `note = "no geometry"`, not counted as invalid or lost → test in Task 4.
3. **Input in a projected CRS** (e.g. UTM shapefile): reprojected first; the output is EPSG:4326 → test in Task 5.
4. **Input fields that collide with the tool's internal key field or with GRASS output fields** (`cat`, `fid`): all original fields and values come back unchanged → test in Task 5.
5. **A layer whose neighbours already overlap or have gaps**: those are reported as existing, not new, and simplification does not make the count grow → test in Task 2 (counting) and Task 3 (simplification on a fixture with an existing overlap).

---

## File Structure

```
dhis2_geometry/
  payload.py                    # modify: check_geometry adds the served (8-decimal) rule
  prepare/
    __init__.py
    measure.py                  # decimals, served validity, sizes, metres<->degrees, shift
    topology.py                 # overlaps and gaps, new vs existing
    simplify.py                 # GRASS availability, v.generalize with safe settings
    pipeline.py                 # PreparedFeature, PrepareSummary, prepare_geometries()
  algorithms/
    prepare.py                  # PrepareGeometryAlgorithm (dhis2:preparegeometry)
    __init__.py                 # register it
tests/
  test_payload.py               # modify
  test_prepare_measure.py  test_prepare_topology.py  test_prepare_simplify.py
  test_prepare_pipeline.py  test_prepare_algorithm.py
  integration/test_dhis2_243.py # modify: prepare + dry run on the SL demo
README.md                       # modify
```

---

### Task 1: Measurement helpers and the served-validity rule in Upload

**Files:**
- Create: `dhis2_geometry/prepare/__init__.py`, `dhis2_geometry/prepare/measure.py`
- Modify: `dhis2_geometry/payload.py` (`check_geometry`)
- Test: `tests/test_prepare_measure.py`, `tests/test_payload.py`

**Interfaces:**
- Produces (in `measure.py`):
  - `SERVED_DECIMALS = 8`
  - `snapped(geom: QgsGeometry, decimals: int) -> QgsGeometry` (grid 10^-decimals; returns a new geometry)
  - `is_valid_served(geom: QgsGeometry) -> bool` (valid after `snapped(geom, 8)`)
  - `max_decimals(geom: QgsGeometry) -> int` (largest number of decimals over all vertex x/y, after `round(c, 12)` and stripping trailing zeros, so float noise like `7.428470000000001` counts as 5)
  - `metres_to_degrees(metres: float, latitude: float) -> float`
  - `geojson_size(geoms: list[QgsGeometry], decimals: int) -> tuple[int, int]` (raw bytes, gzip-6 bytes of a FeatureCollection with coordinates rounded to `decimals`)
  - `max_shift_m(original: QgsGeometry, new: QgsGeometry) -> float` (Hausdorff distance in degrees × 111320 × cos(latitude of the original's centroid); 0 for empty)
- Payload: `check_geometry` gains the reason string `"becomes invalid when DHIS2 rounds it to 8 decimals: run Prepare geometry for upload"`, checked after the existing GEOS validity rule.

Fixture for "valid now, invalid as served" (use in both test files):
`POLYGON((0 0, 2 0, 2 2, 1 0.000000004, 0 2, 0 0))`: the vertex at y = 4e-9 is above the bottom edge (valid); rounded to 8 decimals it lands on the edge (ring self-touch, invalid).

- [ ] **Step 1: Write failing tests**
  - `test_is_valid_served`: the fixture `isGeosValid()` is True and `is_valid_served` is False; a plain square is served-valid.
  - `test_max_decimals_ignores_float_noise`: `POLYGON((7.428470000000001 1, 8 1, 8 2, 7.42847 1))`-style square with that x gives 5; a square with integer coordinates gives 0.
  - `test_metres_to_degrees`: `metres_to_degrees(111320, 0) == pytest.approx(1.0)`; at latitude 60 the result is ≈ 2.0.
  - `test_geojson_size_drops_with_decimals`: for a polygon with 15-decimal coordinates, size at 5 decimals < size at 8; gzip < raw.
  - `test_max_shift_m`: a square moved 0.001° east at latitude 0 gives ≈ 111 m (±1).
  - In `tests/test_payload.py`: `test_check_rejects_invalid_when_served`: `check_geometry(fixture)` starts with `"becomes invalid when DHIS2 rounds it to 8 decimals"`.
- [ ] **Step 2: Run** `scripts/test.sh tests/test_prepare_measure.py tests/test_payload.py -q`. Expected: FAIL (import error / new payload test fails).
- [ ] **Step 3: Implement** `measure.py`, and the extra rule in `check_geometry` (import `is_valid_served` from `prepare.measure`).
- [ ] **Step 4: Run** `scripts/test.sh -q`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: served-validity check and measurement helpers`.

### Task 2: Overlaps and gaps, new vs existing

**Files:**
- Create: `dhis2_geometry/prepare/topology.py`
- Test: `tests/test_prepare_topology.py`

**Interfaces:**
- Produces:
  - `MIN_OVERLAP_M2 = 1.0`
  - `overlaps(geoms: dict, min_m2: float = MIN_OVERLAP_M2) -> list[tuple]` → `(key_a, key_b, area_m2)` with `key_a < key_b` by `str()`, for pairs where `a.intersects(b) and not a.touches(b)` and the ellipsoidal intersection area (`QgsDistanceArea`, WGS84) ≥ `min_m2`. Uses a `QgsSpatialIndex`. A pair whose intersection raises or returns an invalid result is skipped and counted in a module-level/returned `errors` list (see next).
  - `gaps(geoms: dict) -> list[QgsGeometry]`: interior rings of `QgsGeometry.unaryUnion(valid geoms)` as polygons.
  - `compare_topology(before: dict, after: dict) -> TopologyReport`, `@dataclass TopologyReport(overlaps_in: int, overlaps_out_new: int, gaps_in: int, gaps_out_new: int, new_overlap_pairs: list, errors: int)`. A pair is "new" when it is in `after` and not in `before` (by key pair). A gap is "new" when it does not intersect any gap of `before` with ≥ 50% of its area.
- [ ] **Step 1: Write failing tests**
  - `test_shared_edge_is_not_overlap`: squares (0,0)-(1,1) and (1,0)-(2,1) → `overlaps(...) == []`.
  - `test_overlap_found_with_area`: squares (0,0)-(1,1) and (0.5,0)-(1.5,1) → one pair, area ≈ 0.5 × 1° × 1° at the equator in m² (± 1%).
  - `test_overlap_below_one_m2_ignored`: second square starts at x = 0.999999999999 → `[]`.
  - `test_gap_found`: four squares around an empty centre square → one gap of the centre's size.
  - `test_existing_vs_new`: `before` with one overlapping pair, `after` with the same pair plus a new one → `overlaps_in == 1`, `overlaps_out_new == 1`.
- [ ] **Step 2: Run** `scripts/test.sh tests/test_prepare_topology.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `topology.py`.
- [ ] **Step 4: Run** `scripts/test.sh -q`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: overlap and gap measurement for prepare`.

### Task 3: GRASS v.generalize wrapper with safe settings

**Files:**
- Create: `dhis2_geometry/prepare/simplify.py`
- Test: `tests/test_prepare_simplify.py`

**Interfaces:**
- Produces:
  - `grass_available() -> bool` (`QgsApplication.processingRegistry().algorithmById("grass:v.generalize") is not None`)
  - `simplify(geoms: dict, tolerance_deg: float, context=None, feedback=None) -> dict` (same keys, simplified multipolygons). Builds a memory layer with one string field `prep_key` (the key as text), runs `grass:v.generalize` with the Global Constraints settings, output to a temporary GeoPackage, then `native:dissolve` on `prep_key` (GRASS writes one feature per part), and returns `{key: geometry}` mapped back through `prep_key`. Keys whose features GRASS dropped map to an empty `QgsGeometry()` (the pipeline reports them).
- [ ] **Step 1: Write failing tests** (all skip if `not grass_available()`; the image has GRASS):
  - `test_small_island_survives`: a feature with a main square and an island 0.005° × 0.005° (about 0.3 km²; correction: the GRASS min-area default is 0.0001 m², not square degrees, so this guards against part loss in general rather than that default) → output has 2 parts.
  - `test_shared_border_stays_shared`: two neighbours sharing a zig-zag border with 50 vertices at 0.0001° amplitude, tolerance 0.0005 → `topology.overlaps(out) == []` and `topology.gaps(out) == []`, and vertex count dropped.
  - `test_existing_overlap_not_grown`: two features overlapping by a 0.01° strip → after simplify, `overlaps` has 1 pair and its area is within 10% of before.
  - `test_keys_preserved`: keys `1`, `"a"`, `"OU_1"` all come back.
- [ ] **Step 2: Run** `scripts/test.sh tests/test_prepare_simplify.py -q`. Expected: FAIL (import error).
- [ ] **Step 3: Implement** `simplify.py`.
- [ ] **Step 4: Run** `scripts/test.sh -q`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: topology-aware simplification via v.generalize with safe settings`.

### Task 4: The prepare pipeline

**Files:**
- Create: `dhis2_geometry/prepare/pipeline.py`
- Test: `tests/test_prepare_pipeline.py`

**Interfaces:**
- Consumes: `measure.*`, `topology.compare_topology`, `simplify.simplify`.
- Produces:
  - `auto_decimals(tolerance_deg: float) -> int` (Off / 0 → 5; else smallest d in 4..8 with `10**-d <= tolerance_deg / 10`, capped at 8).
  - `@dataclass PreparedFeature(key, geometry: QgsGeometry, vertices_in: int, vertices_out: int, parts_in: int, parts_out: int, area_change_pct: float, max_shift_m: float, valid_in: bool, valid_out: bool, valid_served_out: bool, repaired: bool, decimals: int, note: str)`
  - `@dataclass PrepareSummary(features: int, vertices_in: int, vertices_out: int, parts_in: int, parts_out: int, area_change_pct: float, max_shift_m: float, invalid_in: int, invalid_served_in: int, invalid_out: int, used_decimals: int, recommended_decimals: int, tolerance_m: float, simplified: bool, topology: TopologyReport, size_in: tuple, size_out: tuple)`
  - `prepare_geometries(geoms: dict, tolerance_m: float, decimals: int | None, latitude: float, simplify_fn=simplify.simplify, repair_fn=default_repair) -> tuple[list[PreparedFeature], PrepareSummary]` where `decimals=None` means Auto, and `default_repair(geom) -> QgsGeometry` is `geom.makeValid(Qgis.MakeValidMethod.Structure)` (same engine as *Fix geometries*, Structure).
  - Order inside: segmentize curves and drop Z/M (`QgsGeometry` `convertToStraightSegment`, `get().dropZValue()/dropMValue()`); null/empty → passed through with `note="no geometry"`; repair invalid input; simplify (skipped when `tolerance_m == 0` or `simplify_fn is None`); snap to d; repair; escalation per feature d+1..8 while not (`isGeosValid` and `is_valid_served`), each time re-snapping the **simplified** geometry and repairing; notes `"decimals raised to N"`, `"invalid after repair at 8 decimals"`, `"part lost"` (parts_out < parts_in).
  - `size_in` at 8 decimals on the original geometries, `size_out` at `used_decimals` on the output.
- [ ] **Step 1: Write failing tests**
  - `test_auto_decimals`: `auto_decimals(0) == 5`; for 20, 50, 100 m at latitude 0 → 5; for 500 m → 4.
  - `test_off_rounds_to_five_and_keeps_valid`: two 15-decimal squares, `tolerance_m=0`, `simplify_fn=None` → every `max_decimals(f.geometry) <= 5`, `summary.used_decimals == 5`, all `valid_served_out`.
  - `test_invalid_input_repaired_first`: a bow tie → `valid_in` False, `valid_out` True, `repaired` True, `summary.invalid_in == 1`.
  - `test_escalation`: `repair_fn` stub that returns an invalid bow tie for features snapped at fewer than 7 decimals (detect via `max_decimals`) → that feature has `decimals == 7`, note `"decimals raised to 7"`, `summary.used_decimals == 5`.
  - `test_still_invalid_flagged_not_dropped`: `repair_fn` that always returns a bow tie → the feature is in the output, `valid_served_out` False, note contains `"invalid after repair at 8 decimals"`.
  - `test_null_geometry_passed_through`: a `QgsGeometry()` entry → present, note `"no geometry"`, not counted in `invalid_in`.
  - `test_z_and_curves_become_2d_straight`: a `CurvePolygonZ` → output wkbType is `MultiPolygon`, valid.
  - `test_part_lost_reported`: `simplify_fn` stub that returns only the first part of a 2-part feature → note contains `"part lost"`, `summary.parts_out == summary.parts_in - 1`.
- [ ] **Step 2: Run** `scripts/test.sh tests/test_prepare_pipeline.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `pipeline.py`.
- [ ] **Step 4: Run** `scripts/test.sh -q`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: prepare pipeline with auto decimals, repair and escalation`.

### Task 5: The Processing tool

**Files:**
- Create: `dhis2_geometry/algorithms/prepare.py`; modify `dhis2_geometry/algorithms/__init__.py` (append `PrepareGeometryAlgorithm` to `ALGORITHMS`)
- Test: `tests/test_prepare_algorithm.py`

**Interfaces:**
- Consumes: `pipeline.prepare_geometries`, `pipeline.auto_decimals`, `simplify.grass_available`, `measure.metres_to_degrees`.
- Produces: `PrepareGeometryAlgorithm`, id `preparegeometry`, display "Prepare geometry for upload", group as the others. No DHIS2 connection parameters.
  - Parameters (names exact): `INPUT` (polygon vector layer), `DETAIL` (enum `["Off", "Light (~20 m)", "Standard (~50 m)", "Strong (~100 m)", "Custom"]`, default 0), `CUSTOM_TOLERANCE_M` (double, default 50, min 0), `DECIMALS` (enum `["Auto", "4", "5", "6", "7", "8"]`, default 0), `COMPARE_LEVELS` (bool, default True), `OUTPUT` (feature sink, MultiPolygon, EPSG:4326), `REPORT` (no-geometry sink), `LEVELS` (no-geometry sink, optional).
  - Steps: reproject to EPSG:4326 with the context's transform context if needed (`native:reprojectlayer`); key = feature id; latitude = centre of the layer extent; run `prepare_geometries`; when `COMPARE_LEVELS`, run it also for each of Off/Light/Standard/Strong (and Custom when chosen) with `decimals=None` and write one `LEVELS` row each; write `OUTPUT` (input attributes + prepared geometry, in input order), `REPORT`, numeric outputs.
  - `REPORT` fields: the input fields named `uid`, `code`, `name` if present, else the first string field, then `vertices_in, vertices_out, parts_in, parts_out, area_change_pct, max_shift_m, valid_in, valid_out, valid_served_out, repaired, decimals, note`.
  - `LEVELS` fields: `level, tolerance_m, decimals, vertices, size_kb, size_gzip_kb, max_shift_m, area_change_pct, invalid, overlaps_new, gaps_new, parts_lost, chosen` (bool).
  - Numeric outputs (`QgsProcessingOutputNumber` unless noted): `RECOMMENDED_DECIMALS, USED_DECIMALS, TOLERANCE_M, FEATURES_IN, FEATURES_OUT, VERTICES_IN, VERTICES_OUT, PARTS_IN, PARTS_OUT, AREA_CHANGE_PCT, MAX_SHIFT_M, SIZE_IN_KB, SIZE_OUT_KB, SIZE_OUT_GZIP_KB, INVALID_IN, INVALID_OUT, INVALID_SERVED_IN, OVERLAPS_IN, OVERLAPS_OUT, GAPS_IN, GAPS_OUT`, and `SIMPLIFIED` (`QgsProcessingOutputBoolean`).
  - GRASS missing and `DETAIL` ≠ Off: run with `simplify_fn=None`, `SIMPLIFIED` False, `LEVELS` has the Off row only, and `feedback.pushWarning` with "GRASS is not available, so the layer was not simplified. Install GRASS (Ubuntu: qgis-plugin-grass) to simplify."
  - Final log line, exact shape: `"{level}: {vertices_in:,} → {vertices_out:,} points, download about {size_in_gzip_kb} → {size_out_gzip_kb} KB (gzip), {used_decimals} decimals, {invalid_out} invalid, {overlaps_new} new overlaps, {gaps_new} new gaps, largest shift {max_shift_m:.0f} m."`
- [ ] **Step 1: Write failing tests** (`processing.run("dhis2:preparegeometry", ...)` on memory layers):
  - `test_default_off_rounds_and_keeps_input`: 15-decimal squares → `OUTPUT` features ≤ 5 decimals, `USED_DECIMALS == 5`, `SIMPLIFIED` False, input layer geometry unchanged (compare WKT before/after).
  - `test_standard_simplifies_and_reports_levels`: zig-zag neighbours (Task 3 fixture) with `DETAIL=2` → `VERTICES_OUT < VERTICES_IN`, `OVERLAPS_OUT == 0`, `GAPS_OUT == 0`, `LEVELS` has 4 rows and exactly one `chosen`.
  - `test_projected_input_reprojected`: a layer in EPSG:32629 → `OUTPUT` CRS is EPSG:4326 and feature count equals input.
  - `test_fields_round_trip`: input fields `uid`, `code`, `name`, `cat`, `fid_x` with values → identical values in `OUTPUT` in the same order.
  - `test_grass_missing_falls_back`: monkeypatch `simplify.grass_available` to return False, `DETAIL=2` → `SIMPLIFIED` False, `LEVELS` has 1 row, log contains "GRASS is not available".
- [ ] **Step 2: Run** `scripts/test.sh tests/test_prepare_algorithm.py -q`. Expected: FAIL (algorithm not found).
- [ ] **Step 3: Implement** `algorithms/prepare.py` and register it.
- [ ] **Step 4: Run** `scripts/test.sh -q`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: Prepare geometry for upload algorithm`.

### Task 6: Integration test, README, packaging

**Files:**
- Modify: `tests/integration/test_dhis2_243.py`, `README.md`

- [ ] **Step 1: Add the integration test** `test_prepare_standard_then_dry_run`: download level 3, run `dhis2:preparegeometry` with `DETAIL=2`, assert `FEATURES_OUT == FEATURES_IN`, `PARTS_OUT == PARTS_IN`, `INVALID_OUT == 0`, `OVERLAPS_OUT == 0`, `GAPS_OUT == 0`, `VERTICES_OUT < VERTICES_IN`; then Upload with `MATCH_FIELD="uid"`, `MATCH_BY=1`, `DRY_RUN=True` → every row `would_update`. Nothing is written to DHIS2.
- [ ] **Step 2: Run** against the disposable instance: `DHIS2_URL=http://127.0.0.1:8243 DHIS2_PAT=… scripts/test.sh -m integration -q`. Expected: all pass. (Reset the instance first only if it is not in a known state; the test only reads and dry-runs.)
- [ ] **Step 3: README**: add the tool to the Tools table; a section "Preparing boundaries" with the detail levels and the GADM table from the spec, the decimals rule (10^-d ≤ tolerance / 10), the "whole layer" rule, and the recommended path **Prepare → Compare → Upload (dry run) → Upload**; a section "For AI agents" listing the tool id `dhis2:preparegeometry`, its parameters, and that `RECOMMENDED_DECIMALS`, `LEVELS` and the counts carry the recommendation.
- [ ] **Step 4: Run** `scripts/test.sh -q` and `scripts/package.sh`. Expected: all pass; the zip contains `dhis2_geometry/prepare/`.
- [ ] **Step 5: Commit** `test: prepare + dry run on the SL demo; docs: preparing boundaries`.
