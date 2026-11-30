import pytest
from qgis.core import (
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProcessingUtils,
    QgsVectorLayer,
)

from dhis2_geometry.algorithms import common
from dhis2_geometry.provider import Dhis2Provider
from tests.conftest import FakeTransport, make_authcfg

INFO = ("GET", "/api/system/info")
OU = ("GET", "/api/organisationUnits")
OU_GEOJSON = ("GET", "/api/organisationUnits.geojson")
SQUARE = [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]


def test_provider_registers():
    registry = QgsApplication.processingRegistry()
    provider = Dhis2Provider()
    registry.addProvider(provider)
    try:
        assert registry.providerById("dhis2").name() == "DHIS2"
    finally:
        registry.removeProvider(provider)


@pytest.fixture(scope="module")
def provider(qgis_app):
    registry = QgsApplication.processingRegistry()
    prov = Dhis2Provider()
    registry.addProvider(prov)
    yield prov
    registry.removeProvider(prov)


@pytest.fixture
def pat_cfg(auth_manager):
    return make_authcfg(auth_manager, "APIHeader", {"Authorization": "ApiToken d2p_test"})


@pytest.fixture
def fake():
    transport = FakeTransport({INFO: (200, {"version": "2.43.1"})})
    common.TRANSPORT_OVERRIDE = transport
    yield transport
    common.TRANSPORT_OVERRIDE = None


class Run:
    def __init__(self, result, context, feedback):
        self.result = result
        self.context = context
        self.log = feedback.log

    def layer(self, key):
        value = self.result[key]
        if isinstance(value, QgsVectorLayer):
            return value
        return QgsProcessingUtils.mapLayerFromString(value, self.context)


class LogFeedback(QgsProcessingFeedback):
    def __init__(self):
        super().__init__()
        self.log = []

    def pushInfo(self, info):  # noqa: N802
        self.log.append(info)

    def pushWarning(self, warning):  # noqa: N802
        self.log.append(warning)

    def reportError(self, error, fatalError=False):  # noqa: N802
        self.log.append(error)


def run(alg_id, params):
    import processing

    context = QgsProcessingContext()
    feedback = LogFeedback()
    result = processing.run(f"dhis2:{alg_id}", params, context=context, feedback=feedback)
    return Run(result, context, feedback)


def memory_layer(geom_type, codes_and_wkt, crs="EPSG:4326"):
    layer = QgsVectorLayer(f"{geom_type}?crs={crs}&field=CODE:string", "local", "memory")
    feats = []
    for code, wkt in codes_and_wkt:
        f = QgsFeature(layer.fields())
        f.setAttribute("CODE", code)
        if wkt:
            f.setGeometry(QgsGeometry.fromWkt(wkt))
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    return layer


def ou(uid, code, level, parent="P1"):
    return {"id": uid, "code": code, "name": f"name {code}", "level": level, "parent": {"id": parent}}


def test_download_splits_polygons_and_points(provider, pat_cfg, fake):
    fake.responses[OU_GEOJSON] = (
        200,
        {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "id": "u1", "geometry": {"type": "Polygon", "coordinates": SQUARE},
                 "properties": {"code": "A", "name": "name A", "level": "3", "parent": "P1"}},
                {"type": "Feature", "id": "u2",
                 "geometry": {"type": "MultiPolygon", "coordinates": [SQUARE]},
                 "properties": {"code": "B", "name": "name B", "level": "3", "parent": "P1"}},
                {"type": "Feature", "id": "u3", "geometry": {"type": "Point", "coordinates": [5, 6]},
                 "properties": {"code": "C", "name": "name C", "level": "3", "parent": "P1"}},
            ],
        },
    )
    fake.responses[OU] = (
        200,
        {"organisationUnits": [ou("u1", "A", 3), ou("u2", "B", 3), ou("u3", "C", 3), ou("u4", "D", 3)]},
    )
    r = run(
        "downloadorgunits",
        {"DHIS2_URL": "https://x", "AUTHCFG": pat_cfg, "LEVEL": 3, "PARENT": "",
         "INCLUDE_EMPTY": True, "OUTPUT": "TEMPORARY_OUTPUT", "OUTPUT_POINTS": "TEMPORARY_OUTPUT"},
    )
    polys = r.layer("OUTPUT")
    points = r.layer("OUTPUT_POINTS")
    assert polys.crs().authid() == "EPSG:4326"
    rows = {f["code"]: f for f in polys.getFeatures()}
    assert sorted(rows) == ["A", "B", "D"]
    assert rows["A"]["uid"] == "u1" and rows["A"]["level"] == 3 and rows["A"]["parent"] == "P1"
    assert rows["A"]["has_geometry"] is True
    assert rows["D"]["has_geometry"] is False and rows["D"].geometry().isNull()
    assert [f["code"] for f in points.getFeatures()] == ["C"]
    geojson_call = [c for c in fake.calls if c.path == OU_GEOJSON[1]][0]
    assert geojson_call.param("level") == ["3"]
    assert geojson_call.param("parent") == []


PARENT_1 = "ImspTQPwCqd"
PARENT_2 = "O6uvpzGd5pu"


def download_params(cfg, parent):
    return {"DHIS2_URL": "https://x", "AUTHCFG": cfg, "LEVEL": 3, "PARENT": parent,
            "INCLUDE_EMPTY": True, "OUTPUT": "TEMPORARY_OUTPUT", "OUTPUT_POINTS": "TEMPORARY_OUTPUT"}


def known_parents(fake, levels):
    for uid, level in levels.items():
        fake.responses[("GET", f"/api/organisationUnits/{uid}")] = (200, {"id": uid, "level": level})


def test_download_passes_parents(provider, pat_cfg, fake):
    fake.responses[OU_GEOJSON] = (200, {"type": "FeatureCollection", "features": []})
    fake.responses[OU] = (200, {"organisationUnits": []})
    known_parents(fake, {PARENT_1: 1, PARENT_2: 2})
    run("downloadorgunits", download_params(pat_cfg, f"{PARENT_1}, {PARENT_2}"))
    geojson_call = [c for c in fake.calls if c.path == OU_GEOJSON[1]][0]
    assert geojson_call.param("parent") == [PARENT_1, PARENT_2]
    list_filters = [c.param("filter") for c in fake.calls if c.path == OU[1]]
    assert list_filters == [[f"path:like:/{PARENT_1}"], [f"path:like:/{PARENT_2}"]]


@pytest.mark.parametrize("bad", ["Q", "ImspTQPwCq", "ImspTQPwCqd/", "1mspTQPwCqd"])
def test_parent_must_be_a_uid(provider, pat_cfg, fake, bad):
    fake.responses[OU_GEOJSON] = (200, {"type": "FeatureCollection", "features": []})
    with pytest.raises(QgsProcessingException, match="not a valid org unit UID"):
        run("downloadorgunits", download_params(pat_cfg, bad))
    assert not [c for c in fake.calls if c.path.startswith("/api/organisationUnits")]


def test_unknown_parent_fails(provider, pat_cfg, fake):
    fake.responses[OU_GEOJSON] = (200, {"type": "FeatureCollection", "features": []})
    with pytest.raises(QgsProcessingException, match="XXXXXXXXXXX.*not found"):
        run("downloadorgunits", download_params(pat_cfg, "XXXXXXXXXXX"))
    assert not [c for c in fake.calls if c.path == OU_GEOJSON[1]]


def test_parent_at_or_below_level_fails(provider, pat_cfg, fake):
    known_parents(fake, {PARENT_1: 3})
    with pytest.raises(QgsProcessingException, match="level 3"):
        run("downloadorgunits", download_params(pat_cfg, PARENT_1))


def test_upload_scoped_to_valid_parent_only(provider, pat_cfg, fake):
    fake.responses[OU] = remote_abc
    layer = memory_layer("Polygon", [("A", SQ)])
    with pytest.raises(QgsProcessingException, match="not a valid org unit UID"):
        run("uploadgeometry", upload_params(pat_cfg, layer, PARENT="Q", DRY_RUN=False))
    assert posts(fake) == []


def test_download_rejects_242(provider, pat_cfg, fake):
    fake.responses[INFO] = (200, {"version": "2.42.7"})
    with pytest.raises(QgsProcessingException, match="2.43"):
        run(
            "downloadorgunits",
            {"DHIS2_URL": "https://x", "AUTHCFG": pat_cfg, "LEVEL": 3,
             "OUTPUT": "TEMPORARY_OUTPUT", "OUTPUT_POINTS": "TEMPORARY_OUTPUT"},
        )


def test_compare_outputs_table(provider, pat_cfg, fake):
    def handler(call):
        if call.param("level"):
            return 200, {"organisationUnits": [ou("uA", "A", 3), ou("uE", "E", 3)]}
        return 200, {"organisationUnits": [ou("uC", "C", 2)]}

    fake.responses[OU] = handler
    layer = memory_layer("Polygon", [("A", None), ("C", None), (None, None)])
    r = run(
        "comparecodes",
        {"DHIS2_URL": "https://x", "AUTHCFG": pat_cfg, "INPUT": layer, "MATCH_FIELD": "CODE",
         "LEVEL": 3, "PARENT": "", "SELECTED_ONLY": False, "OUTPUT": "TEMPORARY_OUTPUT"},
    )
    table = r.layer("OUTPUT")
    statuses = sorted((f["match_value"] or "", f["status"]) for f in table.getFeatures())
    assert statuses == [("", "no_code"), ("A", "matched"), ("C", "other_level"), ("E", "only_dhis2")]
    assert any("matched: 1" in line for line in r.log)


# ---- Upload -------------------------------------------------------------

POST_GEOM = ("POST", "/api/organisationUnits/geometry")
SQ = "POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))"
BOWTIE = "POLYGON((0 0, 1 1, 1 0, 0 1, 0 0))"


def ok_report(updated=1, conflicts=None):
    ignored = sum(len(c.get("indexes", [])) for c in conflicts or [])
    return (200, {"httpStatus": "OK", "status": "OK", "response": {
        "status": "OK" if not conflicts else "WARNING",
        "importCount": {"imported": 0, "updated": updated, "ignored": ignored, "deleted": 0},
        "conflicts": conflicts or []}})


UNITS = {"uA": ("A", 3), "uB": ("B", 3), "uC": ("C", 2)}


def remote_abc(call, no_access=()):
    flt = call.param("filter")
    if flt and flt[0].startswith("id:in:"):
        ids = flt[0][len("id:in:["):-1].split(",")
        if "access" in call.param("fields")[0]:
            return 200, {"organisationUnits": [{"id": i, "access": {"update": i not in no_access}} for i in ids]}
        return 200, {"organisationUnits": [ou(i, *UNITS[i]) for i in ids if i in UNITS]}
    if call.param("level"):
        return 200, {"organisationUnits": [ou("uA", "A", 3), ou("uB", "B", 3)]}
    return 200, {"organisationUnits": [ou("uC", "C", 2)]}


def upload_params(cfg, layer, **extra):
    params = {"DHIS2_URL": "https://x", "AUTHCFG": cfg, "INPUT": layer, "MATCH_FIELD": "CODE",
              "LEVEL": 3, "PARENT": "", "OUTPUT": "TEMPORARY_OUTPUT"}
    params.update(extra)
    return params


def report_rows(r):
    return {f["match_value"]: (f["result"], f["error_code"], f["message"]) for f in r.layer("OUTPUT").getFeatures()}


def posts(fake):
    return [c for c in fake.calls if c.method == "POST"]


def test_upload_rejects_projected_crs_without_http(provider, pat_cfg, fake):
    layer = memory_layer("Polygon", [("A", SQ)], crs="EPSG:32735")
    with pytest.raises(QgsProcessingException, match="EPSG:4326"):
        run("uploadgeometry", upload_params(pat_cfg, layer))
    assert fake.calls == []


def test_upload_payload_and_local_skips(provider, pat_cfg, fake):
    import json

    fake.responses[OU] = remote_abc
    fake.responses[POST_GEOM] = ok_report()
    layer = memory_layer("Polygon", [("A", SQ), ("B", BOWTIE), ("C", SQ)])
    r = run("uploadgeometry", upload_params(pat_cfg, layer, DRY_RUN=False))
    [post] = posts(fake)
    assert post.param("dryRun") == ["false"]
    assert post.param("geoJsonId") == ["true"]
    payload = json.loads(post.body)
    assert [f["id"] for f in payload["features"]] == ["uA"]
    rows = report_rows(r)
    assert rows["A"][0] == "ok"
    assert rows["B"][0] == "skipped" and rows["B"][2].startswith("invalid geometry")
    assert rows["C"] == ("skipped", None, "other_level")


def test_upload_point_layer_skipped(provider, pat_cfg, fake):
    fake.responses[OU] = remote_abc
    layer = memory_layer("Point", [("A", "POINT(1 1)"), ("B", "POINT(2 2)")])
    r = run("uploadgeometry", upload_params(pat_cfg, layer))
    assert posts(fake) == []
    assert {v[2] for v in report_rows(r).values()} == {"not a polygon"}


def test_upload_nothing_selected_no_post(provider, pat_cfg, fake):
    fake.responses[OU] = remote_abc
    layer = memory_layer("Polygon", [("A", SQ)])
    r = run("uploadgeometry", upload_params(pat_cfg, layer, SELECTED_ONLY=True))
    assert posts(fake) == []
    assert any("Nothing to upload" in line for line in r.log)


def test_upload_maps_conflicts(provider, pat_cfg, fake):
    fake.responses[OU] = remote_abc
    fake.responses[POST_GEOM] = ok_report(
        updated=1, conflicts=[{"errorCode": "E7710", "value": "no access", "indexes": [0]}]
    )
    layer = memory_layer("Polygon", [("A", SQ), ("B", SQ)])
    r = run("uploadgeometry", upload_params(pat_cfg, layer, DRY_RUN=False))
    rows = report_rows(r)
    assert rows["A"] == ("conflict", "E7710", "no access")
    assert rows["B"][0] == "ok"


def test_upload_real_write_param(provider, pat_cfg, fake):
    fake.responses[OU] = remote_abc
    fake.responses[POST_GEOM] = ok_report()
    layer = memory_layer("Polygon", [("A", SQ)])
    r = run("uploadgeometry", upload_params(pat_cfg, layer, DRY_RUN=False))
    assert posts(fake)[0].param("dryRun") == ["false"]
    assert r.result["UPDATED"] == 1
    assert any("WRITTEN" in line for line in r.log)


def test_upload_null_geometry_skipped_not_sent(provider, pat_cfg, fake):
    fake.responses[OU] = remote_abc
    fake.responses[POST_GEOM] = ok_report()
    layer = memory_layer("Polygon", [("A", None), ("B", SQ)])
    r = run("uploadgeometry", upload_params(pat_cfg, layer, DRY_RUN=False))
    import json

    assert [f["id"] for f in json.loads(posts(fake)[0].body)["features"]] == ["uB"]
    assert report_rows(r)["A"] == ("skipped", None, "null or empty geometry")


def test_upload_dry_run_is_default_and_never_posts(provider, pat_cfg, fake):
    # DHIS2 2.43's server-side dryRun=true writes the geometry (verified on
    # 2.43.2.1), so a dry run must not POST at all.
    fake.responses[OU] = remote_abc
    fake.responses[POST_GEOM] = ok_report()
    layer = memory_layer("Polygon", [("A", SQ), ("B", BOWTIE), ("C", SQ)])
    r = run("uploadgeometry", upload_params(pat_cfg, layer))
    assert posts(fake) == []
    rows = report_rows(r)
    assert rows["A"] == ("would_update", None, None)
    assert rows["B"][0] == "skipped"
    assert rows["C"] == ("skipped", None, "other_level")
    assert r.result["DRY_RUN"] is True
    assert r.result["UPDATED"] == 0
    assert any("DRY RUN" in line and "nothing was sent" in line for line in r.log)


def test_upload_dry_run_reports_missing_update_access(provider, pat_cfg, fake):
    fake.responses[OU] = lambda call: remote_abc(call, no_access=("uB",))
    layer = memory_layer("Polygon", [("A", SQ), ("B", SQ)])
    r = run("uploadgeometry", upload_params(pat_cfg, layer))
    assert posts(fake) == []
    rows = report_rows(r)
    assert rows["A"][0] == "would_update"
    assert rows["B"] == ("no_access", None, "you have no update access to this org unit")



# ---- Match by UID -------------------------------------------------------

UID_A = "uAaaaaaaaaa"
UID_C = "uCccccccccc"


def remote_real_uids(call):
    flt = call.param("filter")
    if call.param("level"):
        return 200, {"organisationUnits": [ou(UID_A, "A", 3)]}
    if flt and flt[0].startswith("id:in:") and "access" not in call.param("fields")[0]:
        return 200, {"organisationUnits": [ou(UID_C, "C", 2)]}
    return remote_abc(call)


def test_compare_match_by_uid(provider, pat_cfg, fake):
    fake.responses[OU] = remote_real_uids
    layer = memory_layer("Polygon", [(UID_A, None), (UID_C, None)])
    r = run(
        "comparecodes",
        {"DHIS2_URL": "https://x", "AUTHCFG": pat_cfg, "INPUT": layer, "MATCH_FIELD": "CODE",
         "MATCH_BY": 1, "LEVEL": 3, "PARENT": "", "SELECTED_ONLY": False, "OUTPUT": "TEMPORARY_OUTPUT"},
    )
    rows = {f["match_value"]: (f["status"], f["dhis2_code"]) for f in r.layer("OUTPUT").getFeatures()}
    assert rows[UID_A] == ("matched", "A")
    assert rows[UID_C] == ("other_level", "C")


def test_upload_match_by_uid_payload(provider, pat_cfg, fake):
    import json

    fake.responses[OU] = remote_real_uids
    fake.responses[POST_GEOM] = ok_report()
    layer = memory_layer("Polygon", [(UID_A, SQ)])
    r = run("uploadgeometry", upload_params(pat_cfg, layer, MATCH_BY=1, DRY_RUN=False))
    [feature] = json.loads(posts(fake)[0].body)["features"]
    assert feature["id"] == UID_A
    assert feature["properties"] == {"code": "A"}
    assert report_rows(r)[UID_A][0] == "ok"


def test_match_by_uid_rejects_values_that_are_not_uids(provider, pat_cfg, fake):
    layer = memory_layer("Polygon", [("OU_197397", SQ)])
    with pytest.raises(QgsProcessingException, match="OU_197397.*not a DHIS2 UID"):
        run("uploadgeometry", upload_params(pat_cfg, layer, MATCH_BY=1, DRY_RUN=False))
    assert not [c for c in fake.calls if c.path.startswith("/api/organisationUnits")]


def test_code_mode_hints_when_field_holds_uids(provider, pat_cfg, fake):
    fake.responses[OU] = remote_abc
    layer = memory_layer("Polygon", [(UID_A, SQ)])
    r = run("uploadgeometry", upload_params(pat_cfg, layer))
    assert any("looks like it holds UIDs" in line for line in r.log)
