# DHIS2 Org Unit Geometry QGIS Plugin Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A QGIS plugin adding a "DHIS2" Processing provider with three algorithms (Download org units, Compare codes, Upload geometry) to replace a whole level of DHIS2 org unit boundaries from a cleaned local layer.

**Architecture:** Pure-Python core modules (PAT reading, HTTP client over an injectable transport, code comparison, payload building, report parsing) with unit tests that need only `qgis.core`; three thin `QgsProcessingAlgorithm` classes wire them to the Processing framework. HTTP goes through `QgsBlockingNetworkRequest`. An opt-in integration test runs against a disposable DHIS2 2.43.

**Tech Stack:** Python 3, PyQGIS 3.44 LTR (Qt5), QGIS Processing framework, pytest, Docker (`qgis/qgis` image for tests, `dhis2/core:2.43.x` for integration).

**Spec:** `docs/superpowers/specs/2026-11-30-dhis2-orgunit-geometry-design.md` (read it first; this plan argues from it).

## Global Constraints

- DHIS2 **2.43.x only**: refuse other versions after `GET /api/system/info` with a clear error.
- Auth: **DHIS2 personal access token only**, header `Authorization: ApiToken <token>`, held in a QGIS auth config of method "API Header". Reject any other method or non-`ApiToken` value. Secrets never in plugin settings or project files.
- QGIS 3.44 LTR target. The machine's system QGIS is 3.22 (no API Header auth method): all tests run in the `qgis/qgis` 3.44 Docker image.
- Upload **never modifies geometry**: no rounding, no reprojection, full double precision. Input layer must be EPSG:4326, else fail before any HTTP call.
- Upload **never sends a null or empty geometry**.
- Upload sends only `matched` features; payload feature `id` = resolved DHIS2 UID, `geoJsonId=true`, `properties.code` = code string.
- `dryRun` parameter default **true**. No stored dry-run state.
- Out of scope: `attributeId`, creating/renaming/moving org units, name matching, other DHIS2 versions, plugin repository publishing.
- Commit messages end with `🤖 AI Assisted` (no Co-Authored-By, no session links).

## Review Focus

1. **Numeric or padded code fields** (shapefile `CODE` as Real `1234.0`, or `" AB01 "`): expected to match DHIS2 code `"1234"` / `"AB01"`; NULL code becomes `no_code`. → tests in Task 3.
2. **One server conflict covering many features**: DHIS2 merges identical conflicts and lists every feature in `indexes`; each index must map back to its own code, and indexes are positions in the *payload*, not layer fids. → test in Task 5.
3. **Layer in a projected CRS or with Point geometry**: Upload must fail (CRS) or skip each feature with a reason (type) without any HTTP call for the CRS case. → tests in Task 8.
4. **"Selected features only" with nothing selected, or zero matched features**: no POST at all, and a clear log message instead of an empty import. → test in Task 8.
5. **Whole-country payloads** (thousands of polygons, tens of MB): request must not time out at the QGIS default; the client sets a long timeout for POST. → test in Task 2 (timeout passed to transport).

---

## File Structure

```
dhis2_geometry/                 # the plugin package (zip this folder to install)
  __init__.py                   # classFactory
  metadata.txt                  # QGIS plugin metadata
  plugin.py                     # Dhis2GeometryPlugin: registers/unregisters provider
  provider.py                   # Dhis2Provider(QgsProcessingProvider)
  auth.py                       # read_pat()
  client.py                     # Dhis2Client, Transport, QgsTransport, errors
  codes.py                      # normalize_code(), compare(), dataclasses
  payload.py                    # check_geometry(), build_feature_collection()
  report.py                     # parse_import_report()
  remote.py                     # fetch_units_for_compare(): HTTP + compare glue
  algorithms/
    __init__.py
    common.py                   # shared parameter helpers (URL, auth, level, parent)
    download.py                 # DownloadOrgUnitsAlgorithm
    compare.py                  # CompareCodesAlgorithm
    upload.py                   # UploadGeometryAlgorithm
tests/
  conftest.py                   # QgsApplication fixture, FakeTransport
  test_auth.py  test_client.py  test_codes.py  test_payload.py
  test_report.py  test_remote.py  test_algorithms.py
  integration/test_dhis2_243.py # opt-in, marked `integration`
scripts/test.sh                 # runs pytest inside the qgis/qgis 3.44 image
README.md                       # install, PAT setup, recommended workflow
pytest.ini
```

---

### Task 1: Plugin skeleton, provider and test harness

**Files:**
- Create: `dhis2_geometry/__init__.py`, `metadata.txt`, `plugin.py`, `provider.py`, `algorithms/__init__.py`
- Create: `tests/conftest.py`, `tests/test_algorithms.py`, `scripts/test.sh`, `pytest.ini`, `.gitignore`

**Interfaces:**
- Produces: `Dhis2Provider` with `id() == "dhis2"`, `name() == "DHIS2"`; `loadAlgorithms()` adds every class listed in `algorithms.ALGORITHMS` (a list, empty for now). Fixture `qgis_app` (session scope, `QgsApplication([], False)`, `initQgis()`, registers `QgsNativeAlgorithms`).

- [ ] **Step 1: Pin the Docker image.** Find the `qgis/qgis` tag for 3.44 LTR (`docker pull qgis/qgis:release-3_44`; fall back to `qgis/qgis:3.44` / `ltr`). Confirm `python3 -c "from qgis.core import Qgis; print(Qgis.version())"` prints 3.44.x inside it. Write `scripts/test.sh` to run `python3 -m pytest "$@"` in that image with the repo mounted, `QT_QPA_PLATFORM=offscreen`, installing pytest first if absent.
- [ ] **Step 2: Write the failing test** `test_provider_registers` in `tests/test_algorithms.py`: add `Dhis2Provider()` to `QgsApplication.processingRegistry()`, assert `registry.providerById("dhis2").name() == "DHIS2"`.
- [ ] **Step 3: Run** `scripts/test.sh tests/test_algorithms.py -v`. Expected: FAIL (import error).
- [ ] **Step 4: Implement** the skeleton. `metadata.txt`: `name=DHIS2 Org Unit Geometry`, `qgisMinimumVersion=3.44`, `version=0.1.0`, `hasProcessingProvider=yes`. `plugin.py` registers the provider in `initProcessing()` / `initGui()` and removes it in `unload()`.
- [ ] **Step 5: Run** the test. Expected: PASS.
- [ ] **Step 6: Commit** `feat: plugin skeleton with DHIS2 processing provider`.

### Task 2: PAT reading and HTTP client

**Files:**
- Create: `dhis2_geometry/auth.py`, `dhis2_geometry/client.py`
- Test: `tests/test_auth.py`, `tests/test_client.py`; add `FakeTransport` to `tests/conftest.py`

**Interfaces:**
- Produces:
  - `class Dhis2Error(Exception)`; subclasses `Dhis2AuthError`, `Dhis2VersionError`, `Dhis2HttpError(status: int, body: str)`.
  - `read_pat(authcfg: str) -> str`: loads the config with `QgsApplication.authManager().loadAuthenticationConfig(authcfg, cfg, True)`; requires `cfg.method() == "APIHeader"` and a header `Authorization` whose value starts with `"ApiToken "`; returns the full header value. Raises `Dhis2AuthError` otherwise (missing config, wrong method, wrong value). Verify the exact config-map key layout of the APIHeader method in the 3.44 image before writing the check.
  - `Transport` protocol: `request(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout_ms: int) -> tuple[int, bytes]`.
  - `QgsTransport(feedback: QgsFeedback | None)`: implements `Transport` with `QgsBlockingNetworkRequest`.
  - `Dhis2Client(base_url: str, auth_header: str, transport: Transport)`: strips trailing `/` from `base_url`. Methods: `get_json(path: str, params: dict | list[tuple]) -> dict`, `post_geojson(path: str, params: dict, body: str) -> dict` (content type `application/geo+json`, timeout **600000 ms**), `check_version() -> str` (GET `/api/system/info`, returns `version`, raises `Dhis2VersionError` unless it starts with `"2.43"`). Non-2xx raises `Dhis2HttpError`; 401 raises `Dhis2AuthError("DHIS2 rejected the personal access token")`. GET timeout 120000 ms.
  - `FakeTransport(responses: dict[tuple[str, str], tuple[int, bytes | dict]])` records `calls` (method, url, headers, body, timeout_ms); keys are (method, path without query).

- [ ] **Step 1: Write failing tests**
  - `test_read_pat_accepts_apiheader_token`: create an APIHeader config with `Authorization: ApiToken d2p_abc` in the auth DB (set a master password in the fixture), assert `read_pat(id) == "ApiToken d2p_abc"`.
  - `test_read_pat_rejects_basic`: a Basic config raises `Dhis2AuthError`.
  - `test_read_pat_rejects_non_pat_header`: APIHeader with `Authorization: Bearer x` raises `Dhis2AuthError`.
  - `test_check_version_243_ok`: system/info `{"version": "2.43.1"}` returns `"2.43.1"`; header `Authorization` sent equals the PAT.
  - `test_check_version_rejects_242`: `{"version": "2.42.7"}` raises `Dhis2VersionError` whose message contains `"2.42.7"` and `"2.43"`.
  - `test_401_is_auth_error`, `test_500_is_http_error` (status and body kept).
  - `test_post_uses_long_timeout_and_geojson_content_type`: `calls[-1].timeout_ms == 600000`, `headers["Content-Type"] == "application/geo+json"`.
  - `test_base_url_trailing_slash`: `"https://x/"` + `/api/system/info` gives `https://x/api/system/info`.
- [ ] **Step 2: Run** `scripts/test.sh tests/test_auth.py tests/test_client.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `auth.py` and `client.py` per the interfaces.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat: PAT-only auth and DHIS2 HTTP client`.

### Task 3: Code normalisation and comparison

**Files:**
- Create: `dhis2_geometry/codes.py`
- Test: `tests/test_codes.py`

**Interfaces:**
- Produces:
  - `normalize_code(value) -> str | None`: `None` / NULL `QVariant` / blank after trim gives `None`; `int` gives `str(int)`; `float` with integral value gives `str(int(v))` (`1234.0` gives `"1234"`); non-integral float raises `ValueError`; strings are trimmed, case kept.
  - `@dataclass(frozen=True) LocalFeature(fid: int, code: str | None)`
  - `@dataclass(frozen=True) RemoteUnit(uid: str, code: str, name: str, level: int)`
  - `@dataclass(frozen=True) CompareRow(code: str | None, status: str, local_fid: int | None, dhis2_uid: str | None, dhis2_name: str | None, dhis2_level: int | None)`
  - Status constants: `MATCHED="matched"`, `ONLY_LOCAL="only_local"`, `OTHER_LEVEL="other_level"`, `ONLY_DHIS2="only_dhis2"`, `DUPLICATE_LOCAL="duplicate_local"`, `NO_CODE="no_code"`.
  - `compare(local: list[LocalFeature], remote: list[RemoteUnit], level: int) -> list[CompareRow]`: `remote` holds all units at the target level **plus** any unit elsewhere whose code appears locally. One row per local feature (duplicate codes give one `duplicate_local` row per feature), plus one `only_dhis2` row per target-level unit with no local feature. Rows ordered: local rows in input order, then `only_dhis2` by code.

- [ ] **Step 1: Write failing tests**
  - `test_normalize_float_integral`: `normalize_code(1234.0) == "1234"`; `normalize_code(" AB01 ") == "AB01"`; `normalize_code("") is None`; `normalize_code(None) is None`; `normalize_code(NULL)` (`qgis.core.NULL`) `is None`; `normalize_code(12.5)` raises `ValueError`.
  - `test_compare_statuses`: local `[(1,"A"),(2,"B"),(3,"C"),(4,"D"),(5,"D"),(6,None)]`, remote level-3 units `A`, `E` and a level-2 unit `C`; target level 3. Assert statuses by fid: 1 `matched` (with uid/name/level filled), 2 `only_local`, 3 `other_level` (with dhis2_level 2), 4 and 5 `duplicate_local`, 6 `no_code`; plus one `only_dhis2` row for `E`.
  - `test_compare_case_sensitive`: local `"ab01"` vs remote `"AB01"` gives `only_local` and `only_dhis2`.
- [ ] **Step 2: Run** `scripts/test.sh tests/test_codes.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `codes.py`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat: code normalisation and comparison`.

### Task 4: Geometry checks and payload building

**Files:**
- Create: `dhis2_geometry/payload.py`
- Test: `tests/test_payload.py`

**Interfaces:**
- Produces:
  - `check_geometry(geom: QgsGeometry) -> str | None`: returns a reason string or `None` when OK. Reasons, exact strings: `"null or empty geometry"`, `"not a polygon"` (type not Polygon/MultiPolygon), `"invalid geometry: <GEOS message>"` (via `QgsGeometry.validateGeometry(Qgis.GeometryValidationEngine.Geos)` or `isGeosValid()` plus the first error's `what()`).
  - `@dataclass(frozen=True) UploadItem(uid: str, code: str, geometry: QgsGeometry)`
  - `build_feature_collection(items: list[UploadItem]) -> str`: JSON text `{"type":"FeatureCollection","features":[{"type":"Feature","id":uid,"properties":{"code":code},"geometry":<geom>}...]}` in the order of `items`. Geometry JSON from `geom.asJson(17)` (full precision; no rounding). Raises `ValueError` if any geometry is null/empty (defence in depth for the never-send-null constraint). Geometry type kept as-is (no MultiPolygon promotion).

- [ ] **Step 1: Write failing tests**
  - `test_check_ok_polygon`: valid square gives `None`.
  - `test_check_bowtie_invalid`: `POLYGON((0 0,1 1,1 0,0 1,0 0))` gives a reason starting `"invalid geometry"`.
  - `test_check_point_rejected`: `"not a polygon"`; `test_check_empty`: `QgsGeometry()` gives `"null or empty geometry"`.
  - `test_build_keeps_full_precision`: a polygon with vertex `30.123456789012345` round-trips through `json.loads` with that exact float.
  - `test_build_structure`: two items; parsed `features[1]["id"] == uid2`, `features[1]["properties"] == {"code": "B"}`, `type == "FeatureCollection"`.
  - `test_build_rejects_null`: an item with `QgsGeometry()` raises `ValueError`.
- [ ] **Step 2: Run** `scripts/test.sh tests/test_payload.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `payload.py`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat: geometry checks and GeoJSON payload builder`.

### Task 5: Import report parsing

**Files:**
- Create: `dhis2_geometry/report.py`
- Test: `tests/test_report.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) ReportRow(code: str, result: str, error_code: str | None, message: str | None)`; `result` is `"ok"`, `"conflict"`, or `"skipped"` (skipped is used by the Upload algorithm for local rejects).
  - `@dataclass ImportSummary(status: str, imported: int, updated: int, ignored: int, deleted: int, rows: list[ReportRow], global_conflicts: list[str])`
  - `parse_import_report(response: dict, sent_codes: list[str]) -> ImportSummary`: accepts the WebMessage envelope (`response["response"]`) or the bare report. Each conflict has `errorCode`, `value`, `property`, `indexes` (int list, payload positions; one conflict may list many). Each index i gives a `conflict` row for `sent_codes[i]` with `error_code` and `message=value`; conflicts with no `indexes` go to `global_conflicts` as `"<errorCode>: <value>"`. Every sent code not hit by a conflict gives an `"ok"` row. Rows in payload order.

- [ ] **Step 1: Write failing tests**
  - `test_merged_conflict_indexes`: response with `conflicts=[{"errorCode":"E7710","value":"x","indexes":[0,2]}]`, `importCount={"imported":0,"updated":1,"ignored":2,"deleted":0}`, status `"WARNING"`, sent `["A","B","C"]`. Rows: A conflict E7710, B ok, C conflict E7710; `updated == 1`.
  - `test_envelope_and_bare_equivalent`.
  - `test_global_conflict`: conflict without `indexes` (E7701) goes to `global_conflicts == ["E7701: No list of features found"]`, all codes stay `ok`.
- [ ] **Step 2: Run** `scripts/test.sh tests/test_report.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `report.py`. Before implementing, confirm the JSON property names on `ImportConflict` / `GeoJsonImportReport` in `/home/jason/development/dhis2-core` on `origin/2.43` (`dhis-services/dhis-service-dxf2/.../importsummary/ImportConflict.java`, `geojson/GeoJsonImportReport.java`) and adjust the test fixture if any differ.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat: parse GeoJSON import report into per-code rows`.

### Task 6: Fetching DHIS2 units for comparison

**Files:**
- Create: `dhis2_geometry/remote.py`
- Test: `tests/test_remote.py`

**Interfaces:**
- Consumes: `Dhis2Client.get_json`, `RemoteUnit`, `LocalFeature`, `compare`, `normalize_code`.
- Produces:
  - `fetch_level_units(client, level: int, parent: str | None) -> list[RemoteUnit]`: GET `/api/organisationUnits` with `level`, `fields=id,code,name,level`, `paging=false`, and `filter=path:like:<parent>` when a parent is given. Units without a code are dropped.
  - `fetch_units_by_code(client, codes: set[str]) -> list[RemoteUnit]`: GET `/api/organisationUnits` with `filter=code:in:[c1,c2,...]`, `fields=id,code,name,level`, `paging=false`, in batches of **100** codes. Codes containing `,` or `]` are queried one at a time with `filter=code:eq:<c>`.
  - `compare_with_dhis2(client, local: list[LocalFeature], level: int, parent: str | None) -> list[CompareRow]`: level units, plus by-code lookup for local codes not found at the level (to detect `other_level`), then `compare`.
  - `read_local_features(layer: QgsVectorLayer, code_field: str, selected_only: bool) -> list[LocalFeature]`: uses `normalize_code`; a `ValueError` from it gives `code=None`.

- [ ] **Step 1: Write failing tests** with `FakeTransport`:
  - `test_parent_filter_param`: the level request URL contains `filter=path%3Alike%3AImspTQPwCqd` (or the unencoded form; assert on the decoded query).
  - `test_other_level_lookup_only_for_missing`: local codes A (at level), C (not at level); exactly one by-code call, containing `C` and not `A`; the result has C as `other_level`.
  - `test_by_code_batches_of_100`: 250 missing codes give 3 by-code calls.
  - `test_read_local_numeric_field`: memory layer with Real field `CODE` values `1234.0`, NULL; gives codes `"1234"`, `None`.
- [ ] **Step 2: Run** `scripts/test.sh tests/test_remote.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `remote.py`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat: fetch DHIS2 units and compare with local layer`.

### Task 7: Download and Compare algorithms

**Files:**
- Create: `dhis2_geometry/algorithms/common.py`, `download.py`, `compare.py`; modify `algorithms/__init__.py` (`ALGORITHMS`)
- Test: `tests/test_algorithms.py`

**Interfaces:**
- Consumes: `read_pat`, `Dhis2Client`, `QgsTransport`, `fetch_level_units`, `compare_with_dhis2`, `read_local_features`.
- Produces:
  - `common.py`: `add_connection_params(alg)` adds `DHIS2_URL` (QgsProcessingParameterString) and `AUTHCFG` (QgsProcessingParameterAuthConfig); `add_scope_params(alg)` adds `LEVEL` (integer, min 1) and `PARENT` (string, optional, one or more UIDs separated by commas). `make_client(alg, parameters, context, feedback, transport=None) -> Dhis2Client` reads the PAT, builds the client (a `QgsTransport` unless a transport is injected via the `transport` argument or the module attribute `common.TRANSPORT_OVERRIDE` used by tests) and calls `check_version()`, logging the version.
  - `DownloadOrgUnitsAlgorithm` id `downloadorgunits`, display "Download org units". Extra param `INCLUDE_EMPTY` (bool, default true). Output `OUTPUT` (feature sink, MultiPolygon, EPSG:4326, fields `uid`, `code`, `name`, `level` (int), `parent`, `has_geometry` (bool)), plus `OUTPUT_POINTS` (feature sink, Point, same fields) for point-geometry units. Geometry from GET `/api/organisationUnits.geojson` with `level` and repeated `parent` params; units only in the full list (no geometry) go to `OUTPUT` with null geometry when `INCLUDE_EMPTY`. Polygons are promoted to MultiPolygon for the sink.
  - `CompareCodesAlgorithm` id `comparecodes`, display "Compare codes". Params `INPUT` (vector layer), `CODE_FIELD` (field of INPUT), scope params, `SELECTED_ONLY` (bool, default false). Output `OUTPUT` (no-geometry sink with the `CompareRow` fields; `status` string). Logs counts per status.

- [ ] **Step 1: Write failing tests** (processing.run with `common.TRANSPORT_OVERRIDE = FakeTransport(...)` and a test auth config):
  - `test_download_splits_polygons_and_points`: geojson with 2 polygons, 1 point, and a full list with one extra unit without geometry; `OUTPUT` has 3 features (one null geometry, `has_geometry` false), `OUTPUT_POINTS` has 1; CRS is EPSG:4326.
  - `test_download_rejects_242`: system/info 2.42 makes processing raise `QgsProcessingException` mentioning 2.43.
  - `test_compare_outputs_table`: local memory layer codes A, C, NULL against fake remote; output rows have statuses `matched`, `other_level`, `no_code`, plus `only_dhis2` for E.
- [ ] **Step 2: Run** `scripts/test.sh tests/test_algorithms.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the two algorithms. Wrap `Dhis2Error` as `QgsProcessingException` with the error's message.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat: Download org units and Compare codes algorithms`.

### Task 8: Upload algorithm

**Files:**
- Create: `dhis2_geometry/algorithms/upload.py`; modify `algorithms/__init__.py`
- Test: `tests/test_algorithms.py`

**Interfaces:**
- Consumes: everything above.
- Produces: `UploadGeometryAlgorithm` id `uploadgeometry`, display "Upload geometry". Params: connection, `INPUT`, `CODE_FIELD`, scope params, `SELECTED_ONLY` (bool, default false), `DRY_RUN` (bool, **default true**). Output `OUTPUT`: no-geometry sink with `ReportRow` fields. Returns dict also holding `IMPORTED`, `UPDATED`, `IGNORED`, `SKIPPED`, `DRY_RUN`.

Order of `processAlgorithm` (this order is the decision):
1. If the layer CRS authid is not `EPSG:4326`: raise `QgsProcessingException("Layer must be in EPSG:4326 (WGS 84); it is <authid>. Reproject before simplifying and truncating.")` **before** building the client (no HTTP).
2. Build the client (version check), `read_local_features`, `compare_with_dhis2`.
3. Every non-`matched` local row becomes a `skipped` ReportRow with `message=status`; `only_dhis2` rows are logged as a count only.
4. For each matched feature: `check_geometry` on the layer geometry (unchanged); a failure gives `skipped` with the reason.
5. If no items remain: log `"Nothing to upload: 0 matched features passed the checks"`, POST nothing, return.
6. `build_feature_collection`, POST `/api/organisationUnits/geometry` with `geoJsonId=true`, `dryRun=true|false`.
7. `parse_import_report`; write skipped rows plus server rows to `OUTPUT`; log counts. Dry run logs `"DRY RUN: nothing was written to DHIS2"`; a real run logs `"Geometry WRITTEN to DHIS2: <updated> updated, <imported> imported"`. Global conflicts are logged via `feedback.reportError`.

- [ ] **Step 1: Write failing tests**
  - `test_upload_rejects_projected_crs_without_http`: layer in EPSG:32735 raises `QgsProcessingException`; `fake.calls == []`.
  - `test_upload_dry_run_default_and_payload`: matched A (valid), matched B (bowtie), C `other_level`; one POST with query `dryRun=true` and `geoJsonId=true`; payload has exactly one feature with `id` = A's uid; B `skipped` with "invalid geometry...", C `skipped` with `other_level`.
  - `test_upload_point_layer_skipped`: point geometries give all `skipped` "not a polygon" and no POST.
  - `test_upload_nothing_selected_no_post`: `SELECTED_ONLY=True` with an empty selection makes no POST call, and the log contains "Nothing to upload".
  - `test_upload_maps_conflicts`: fake response conflict E7710 at index 0 gives an A row `conflict` `E7710`.
  - `test_upload_real_write_param`: `DRY_RUN=False` sends `dryRun=false`.
- [ ] **Step 2: Run** `scripts/test.sh tests/test_algorithms.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `upload.py`.
- [ ] **Step 4: Run** the full suite `scripts/test.sh -v`. Expected: all PASS.
- [ ] **Step 5: Commit** `feat: Upload geometry algorithm with dry run default`.

### Task 9: Integration test against DHIS2 2.43, README, packaging

**Files:**
- Create: `tests/integration/test_dhis2_243.py`, `README.md`, `scripts/package.sh`
- Modify: `pytest.ini` (register the `integration` marker; exclude it by default with `-m "not integration"` in addopts)

**Interfaces:**
- Consumes: the three algorithms via `processing.run("dhis2:...")`.

- [ ] **Step 1: Get a disposable DHIS2 2.43** with the Sierra Leone demo database (use the `dhis2-test-instances` skill; never a shared or production server). Create a PAT for admin. Export `DHIS2_URL`, `DHIS2_PAT`. Make the container reachable from the qgis test container (shared Docker network or host networking in `scripts/test.sh`).
- [ ] **Step 2: Write the integration test** (skipped unless both env vars are set; creates an APIHeader auth config from `DHIS2_PAT`):
  - Download level 3 (chiefdoms in SL demo); assert > 100 polygons, and every feature has `uid` and `code`.
  - Compare the downloaded layer against itself (code field `code`): every row `matched`.
  - Upload with `DRY_RUN` true: server counts show all `updated` or `ignored`, no conflicts; then GET one unit and assert its geometry is unchanged.
  - Buffer one chiefdom by 0.001°, upload it alone (`SELECTED_ONLY`) with `DRY_RUN` false, re-download that unit, and assert its area increased.
- [ ] **Step 3: Run** `scripts/test.sh -m integration -v`. Expected: PASS. Note the actual DHIS2 version from the log in the commit message.
- [ ] **Step 4: Write README.md:** install (zip `dhis2_geometry/`, "Install from ZIP"); create a PAT in DHIS2; create the QGIS "API Header" auth config (`Authorization` = `ApiToken d2p_...`); the three algorithms; the recommended workflow copied from the spec (reproject to 4326, simplify topology-preserving, truncate, fix topology last, check validity, compare, dry run, upload); "the plugin never changes your geometry". `scripts/package.sh` builds `dist/dhis2_geometry-<version>.zip` from the package folder.
- [ ] **Step 5: Run** `scripts/package.sh`, then install the zip in QGIS 3.44 (from the Docker image or a local 3.44 install) and confirm the DHIS2 group shows three algorithms. (The machine's system QGIS is 3.22 and below `qgisMinimumVersion`.)
- [ ] **Step 6: Commit** `test: integration test against DHIS2 2.43; docs: README and packaging`.
