# DHIS2 org unit geometry: QGIS Processing plugin (design)

Date: 2026-11-30
Status: approved 2026-11-30

## Intent

The core DHIS2 team needs to replace the boundaries of a whole org unit level
(the immediate case: all township boundaries) with a new dataset delivered as a
shapefile. The work is done in QGIS: import the shapefile, fix topology
problems, simplify, then push the cleaned geometry into DHIS2. Today there is
no convenient path from QGIS to DHIS2 for this. This plugin gives one.

Success: an admin can take a township shapefile, clean it in QGIS, see exactly
which DHIS2 org units will change before anything is written, run a dry run,
and then update all matching township geometries in one upload, with a
readable per-feature report of what failed and why.

## Users and environment

- Core team / DHIS2 admins with significant GIS experience. No wizard or
  hand-holding needed; standard QGIS idioms are expected.
- DHIS2 **2.43 only** for this iteration.
- QGIS 3.44 LTR (Qt5). Avoid APIs removed in QGIS 4 / Qt6 where it costs
  nothing; do not test against QGIS 4.

## Goals

1. Download the current geometry of org units at a chosen level (optionally
   under a parent) as a QGIS layer, for reference and comparison.
2. Compare a local layer's code field against DHIS2 org units at the target
   level, and report matched / only-local / only-in-DHIS2 / problem codes.
3. Upload geometry from a local layer to DHIS2, matching on org unit **code**,
   with dry run on by default and the server's conflict report returned as a
   table.

## Non-goals (this iteration)

- Creating, renaming, moving, merging or deleting org units. The API only
  updates geometry and the plugin follows that.
- Editing attributes other than geometry.
- Building simplification or topology repair into the plugin. Users run
  QGIS / GRASS tools themselves; the plugin documents the recommended chain.
- Round-trip editing of DHIS2 geometry with change tracking.
- Matching by name, by fuzzy logic, or through a manual matching screen.
  (Matching by **UID** was added on 2026-11-30 at the user's request: a
  "This field holds DHIS2: Code | UID" option, for download-fix-upload
  round trips. The value is always resolved to a UID before upload.)
- Supporting DHIS2 versions other than 2.43, or publishing to the QGIS plugin
  repository.

## Anti-goals (a failure even if it "works")

- **Silently clearing geometry.** The import API treats `"geometry": null` as
  a delete. The plugin must never send a null or empty geometry.
- **Writing to org units at the wrong level.** Code matching on the server is
  not restricted to a level, so a code shared with a unit at another level
  could be updated by mistake.
- **Uploading invalid geometry.** The server only checks that a geometry
  parses (`GeometryJSON().read`), not OGC validity, so self-intersecting or
  otherwise invalid polygons would be stored and break maps later.
- **Writing without the user seeing the dry-run result first** (dry run is the
  default; the real write is an explicit choice).
  The safeguard is the default only (user decision): no stored dry-run state,
  no check that a dry run preceded the write. Scripts and models may set
  dry run off directly.

## Constraints from DHIS2 2.43 (verified in dhis2-core source, `origin/2.43`; the geo import service and controller are identical on master)

Download:
- `GET /api/organisationUnits.geojson?level=N&parent=UID[&parent=...]` returns
  a FeatureCollection. Feature `id` = org unit UID; properties: `code`, `name`,
  `level` (string), `parent`, `parentGraph`, `groups`. Coordinates are
  lon/lat WGS84 (EPSG:4326). **Units without geometry are omitted.**
  (`OrganisationUnitController#getGeoJson`)
- Full list of units at a level, including those without geometry:
  `GET /api/organisationUnits?level=N&fields=id,code,name,level,parent[id]&paging=false`
  (with `filter=path:like:<parentUid>` when a parent is given).

Upload:
- `POST /api/organisationUnits/geometry`, body a GeoJSON FeatureCollection,
  `Content-Type: application/geo+json`.
- Params used: `geoJsonId=true` (feature `id` = org unit UID), `dryRun=false`.
- **DHIS2 2.43's `dryRun=true` writes the geometry anyway** (verified on
  2.43.2.1, 2026-11-30: the managed entity is changed before the dry-run
  check and flushed on commit, and `lastUpdated` is not touched). The
  plugin therefore never uses the server dry run: its dry run is done
  client-side (codes, geometry checks, `access[update]` per unit) and sends
  nothing.
  `async` stays false for this iteration (see "left to the builder").
  *Planner's call:* matching is by code in the plugin, but the payload carries
  the UID that the comparison resolved, not the code. This rules out any write
  to a unit at another level, including a code reassigned between compare and
  POST, and maps conflicts straight to a unit. (The server can also match by
  code with `geoJsonId=false&geoJsonProperty=<p>&orgUnitProperty=code`; not
  used.)
- `attributeId` (write to a GEOJSON-typed org unit attribute) is **out of scope
  this iteration** (planner's call): it would need per-attribute geometry type
  rules and the township case does not need it.
- Org unit `code` is unique across the whole hierarchy (`unique="true"`,
  nullable, max 50, case-sensitive in Postgres; `identifiableProperties.hbm`).
  So a code maps to at most one DHIS2 unit, and E7711 (not unique) cannot
  occur here. Future matching on attribute values will need duplicate
  handling, because those values are not unique.
- Whole import runs in one transaction but succeeds per feature; the response
  is a `GeoJsonImportReport` with `importCount` (imported/updated/ignored/
  deleted), `status`, and `conflicts` carrying error codes E7705-E7712
  (lacks identifier, lacks geometry, invalid geometry, org unit not found,
  org unit invalid, not accessible, not unique, coordinates empty).
- Requires the user to have update access to each target org unit.
  (`GeoJsonImportController`, `DefaultGeoJsonService`)

Auth:
- **DHIS2 personal access token only** (user requirement). Sent as
  `Authorization: ApiToken <token>`. No basic auth, no OAuth, no session
  cookies.

## Approaches considered

- **A. Processing algorithms in a plugin (chosen).** A "DHIS2" provider in the
  Processing Toolbox. Chainable in the Graphical Modeler with Fix geometries /
  v.generalize etc., batchable, scriptable via `processing.run`. Minimal UI
  code. Fits experienced GIS users.
- B. Dock-panel wizard (connect, download, match, upload). Friendlier for
  occasional users, much more UI code, less flexible. Not needed for this
  audience.
- C. PyQGIS console script. Fastest to write, but no parameter forms, awkward
  to share and gets messy as it grows.

The user picked A.

## Design

### Connection

- A connection is a DHIS2 base URL plus a QGIS **auth config** (`QgsAuthManager`
  id). The auth config holds the PAT, using the QGIS "API Header" method with
  header `Authorization` = `ApiToken d2p_...`. The plugin rejects any other
  auth method or a header value that is not an `ApiToken` PAT, with a clear
  error. Secrets never live in plugin settings or project files.
- All HTTP goes through QGIS networking (`QgsBlockingNetworkRequest` /
  `QgsNetworkAccessManager`) so proxy and SSL settings are respected, and the
  auth config is applied with `QgsAuthManager.updateNetworkRequest`.
- Each algorithm takes `DHIS2 URL` (string) and `Authentication` (auth config)
  parameters. The builder may add a small settings store to remember the last
  values.
- On first contact, call `GET /api/system/info` and refuse to continue (clear
  error) if the version is not 2.43.x.

### Algorithm 1: Download org units

Inputs: connection, level (int), parent UID(s) (optional), "include units
without geometry" (bool, default true).
Output: a vector layer (default memory/temp, or a file the user chooses) in
EPSG:4326 with fields `uid`, `code`, `name`, `level`, `parent`, `has_geometry`.

- Fetch `/api/organisationUnits.geojson` for geometry and, when "include units
  without geometry" is on, the full list from `/api/organisationUnits` so
  units without geometry appear as rows with null geometry.
- Mixed geometry types at one level (Point and Polygon both occur in DHIS2)
  need a decision: produce polygons in the main output and points in a
  second output, or one layer per type. Builder picks; polygons are the case
  that matters now.

### Algorithm 2: Compare codes

Inputs: connection, local layer, code field, target level, parent (optional).
Outputs: a summary in the log, and a table (no geometry) with one row per code:
`code`, `status`, `local_fid`, `dhis2_uid`, `dhis2_name`, `dhis2_level`.

Statuses:
- `matched` - exactly one local feature, exactly one DHIS2 unit at the target
  level with that code.
- `only_local` - code not found in DHIS2 at the target level (will be ignored
  by the server or, worse, hit another level; see next).
- `other_level` - code exists in DHIS2 but on a unit at a different level.
  **Upload must exclude these.**
- `only_dhis2` - unit at target level has no local feature; its geometry will
  stay unchanged.
- `duplicate_local` - the code occurs on more than one local feature. (No
  DHIS2-side duplicate status: org unit codes are unique.)
- `no_code` - local feature with empty code.

Code comparison is on trimmed strings. Numeric shapefile codes are converted
to their integer string form (no `.0`). Case is compared exactly.

### Algorithm 3: Upload geometry

Inputs: connection, local layer, code field, target level, parent (optional),
dry run (bool, **default true**), selected features only (bool).
Outputs: report table (`code`, `result`, `error_code`, `message`) and the
counts in the log.

Steps:
1. Run the same comparison as Algorithm 2 internally. Only `matched` features
   are sent; everything else is reported locally and skipped.
2. **The plugin does not modify geometry** (user decision). No rounding or
   truncation: coordinates are serialised at full double precision, so the
   user's own truncation is exactly what DHIS2 stores. No reprojection
   (planner's call): the input layer **must be EPSG:4326** and the algorithm
   fails with a clear error otherwise, because reprojecting after the user
   truncated and fixed topology would add digits and could re-break
   topology.
3. Local checks on each matched feature, on the geometry as it will be sent,
   reported and skipped on failure: geometry not null/empty,
   `isGeosValid()`, geometry type is the expected family for the target
   (polygon/multipolygon for boundaries).
4. Build a FeatureCollection: feature `id` = the resolved DHIS2 UID,
   `properties` = the code (as a string, for readability only), plus the
   geometry. Never emit a null geometry. Promote everything to MultiPolygon or keep
   the type as-is: builder's call, as long as DHIS2 maps render it.
5. Dry run: check `access[update]` for each UID and report `would_update`
   or `no_access`; send nothing. Real run: POST with `dryRun=false`. Map server conflicts back to codes using the
   conflict's feature index (conflicts carry it).
6. If not dry run, say clearly in the log that geometry was written and how
   many units were updated.

Recommended workflow, documented in the README (not enforced):
Download org units (reference layer with `uid` + `code`) → load shapefile →
reproject to EPSG:4326 → simplify / generalize (topology-preserving: GRASS
`v.generalize` or mapshaper; not per-feature Simplify, which opens gaps along
shared borders) → truncate decimals (Snap to grid / Round coordinates) →
fix all topology issues **on this final simplified and truncated version**
→ Check validity → Compare codes → Upload (dry run) → Upload.
Topology is fixed last (user decision) because simplification and truncation
both create topology errors.

No manual join of the reference layer to the shapefile is needed: Compare and
Upload resolve code → UID themselves. Users may still join (on `code`, or join
Compare's output table on `code`) for QA and side-by-side review.

## Left to the builder

- Plugin and repo layout, module names, tests framework (pytest with
  `qgis.testing` is expected), how a test DHIS2 2.43 is obtained.
- Whether to use `async=true` plus job polling for large uploads; start
  synchronous and switch only if timeouts appear in practice.
- How mixed Point/Polygon output is handled in Algorithm 1.
- Exact field names of output tables.
