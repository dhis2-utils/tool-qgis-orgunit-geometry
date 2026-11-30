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


def test_download_passes_parents(provider, pat_cfg, fake):
    fake.responses[OU_GEOJSON] = (200, {"type": "FeatureCollection", "features": []})
    fake.responses[OU] = (200, {"organisationUnits": []})
    run(
        "downloadorgunits",
        {"DHIS2_URL": "https://x", "AUTHCFG": pat_cfg, "LEVEL": 3, "PARENT": "P1, P2",
         "INCLUDE_EMPTY": True, "OUTPUT": "TEMPORARY_OUTPUT", "OUTPUT_POINTS": "TEMPORARY_OUTPUT"},
    )
    geojson_call = [c for c in fake.calls if c.path == OU_GEOJSON[1]][0]
    assert geojson_call.param("parent") == ["P1", "P2"]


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
        {"DHIS2_URL": "https://x", "AUTHCFG": pat_cfg, "INPUT": layer, "CODE_FIELD": "CODE",
         "LEVEL": 3, "PARENT": "", "SELECTED_ONLY": False, "OUTPUT": "TEMPORARY_OUTPUT"},
    )
    table = r.layer("OUTPUT")
    statuses = sorted((f["code"] or "", f["status"]) for f in table.getFeatures())
    assert statuses == [("", "no_code"), ("A", "matched"), ("C", "other_level"), ("E", "only_dhis2")]
    assert any("matched: 1" in line for line in r.log)
