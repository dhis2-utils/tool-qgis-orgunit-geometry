import pytest
from qgis.core import (
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProcessingUtils,
    QgsVectorLayer,
)

from dhis2_geometry.prepare.measure import max_decimals
from dhis2_geometry.provider import Dhis2Provider
from tests.test_prepare_simplify import zigzag_neighbours


@pytest.fixture(scope="module")
def provider(qgis_app):
    registry = QgsApplication.processingRegistry()
    prov = Dhis2Provider()
    registry.addProvider(prov)
    yield prov
    registry.removeProvider(prov)


class LogFeedback(QgsProcessingFeedback):
    def __init__(self):
        super().__init__()
        self.log = []

    def pushInfo(self, info):  # noqa: N802
        self.log.append(info)

    def pushWarning(self, warning):  # noqa: N802
        self.log.append(warning)


def layer_of(geoms, crs="EPSG:4326", fields="field=name:string"):
    layer = QgsVectorLayer(f"MultiPolygon?crs={crs}&{fields}", "in", "memory")
    feats = []
    for attrs, geom in geoms:
        f = QgsFeature(layer.fields())
        f.setAttributes(attrs)
        f.setGeometry(geom)
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    return layer


def run(params):
    import processing

    context, feedback = QgsProcessingContext(), LogFeedback()
    result = processing.run("dhis2:preparegeometry", params, context=context, feedback=feedback)

    def layer(key):
        v = result[key]
        return v if isinstance(v, QgsVectorLayer) else QgsProcessingUtils.mapLayerFromString(v, context)

    return result, layer, feedback.log


def square15(x):
    v = 0.123456789012345
    return QgsGeometry.fromWkt(
        f"POLYGON(({x + v} {v}, {x + 1 + v} {v}, {x + 1 + v} {1 + v}, {x + v} {1 + v}, {x + v} {v}))"
    )


def base(layer, **extra):
    p = {"INPUT": layer, "OUTPUT": "TEMPORARY_OUTPUT", "REPORT": "TEMPORARY_OUTPUT", "LEVELS": "TEMPORARY_OUTPUT"}
    p.update(extra)
    return p


def test_default_off_rounds_and_keeps_input(provider):
    layer = layer_of([(["a"], square15(0)), (["b"], square15(2))])
    before = [f.geometry().asWkt(17) for f in layer.getFeatures()]
    result, out, _ = run(base(layer))
    assert all(max_decimals(f.geometry()) <= 5 for f in out("OUTPUT").getFeatures())
    assert result["USED_DECIMALS"] == 5
    assert result["SIMPLIFIED"] is False
    assert [f.geometry().asWkt(17) for f in layer.getFeatures()] == before


def test_standard_simplifies_and_reports_levels(provider):
    geoms = zigzag_neighbours()
    layer = layer_of([(["left"], geoms["left"]), (["right"], geoms["right"])])
    result, out, log = run(base(layer, DETAIL=2))
    assert result["VERTICES_OUT"] < result["VERTICES_IN"]
    assert result["OVERLAPS_OUT"] == 0
    assert result["GAPS_OUT"] == 0
    levels = list(out("LEVELS").getFeatures())
    assert len(levels) == 4
    assert sum(1 for f in levels if f["chosen"]) == 1
    assert any("points, download about" in line for line in log)


def test_projected_input_reprojected(provider):
    utm = [
        (["a"], QgsGeometry.fromWkt("POLYGON((500000 1000000, 501000 1000000, 501000 1001000, 500000 1001000, 500000 1000000))")),
        (["b"], QgsGeometry.fromWkt("POLYGON((502000 1000000, 503000 1000000, 503000 1001000, 502000 1001000, 502000 1000000))")),
    ]
    layer = layer_of(utm, crs="EPSG:32629")
    result, out, _ = run(base(layer))
    o = out("OUTPUT")
    assert o.crs().authid() == "EPSG:4326"
    assert o.featureCount() == 2


def test_fields_round_trip(provider):
    fields = "field=uid:string&field=code:string&field=name:string&field=cat:integer&field=fid_x:integer"
    layer = layer_of(
        [(["uA", "OU_1", "Alpha", 7, 70], square15(0)), (["uB", "OU_2", "Beta", 8, 80], square15(2))], fields=fields
    )
    _, out, _ = run(base(layer))
    got = [f.attributes() for f in out("OUTPUT").getFeatures()]
    assert got == [["uA", "OU_1", "Alpha", 7, 70], ["uB", "OU_2", "Beta", 8, 80]]


def test_grass_missing_falls_back(provider, monkeypatch):
    import dhis2_geometry.algorithms.prepare as prepare_alg

    monkeypatch.setattr(prepare_alg, "grass_available", lambda: False)
    geoms = zigzag_neighbours()
    layer = layer_of([(["left"], geoms["left"]), (["right"], geoms["right"])])
    result, out, log = run(base(layer, DETAIL=2))
    assert result["SIMPLIFIED"] is False
    assert out("LEVELS").featureCount() == 1
    assert any("GRASS is not available" in line for line in log)


def test_report_identity_fields_case_insensitive(provider):
    layer = layer_of(
        [(["Alpha", "OU_1", 5], square15(0)), (["Beta", "OU_2", 6], square15(2))],
        fields="field=NAME:string&field=CODE:string&field=other:integer",
    )
    result, out, _ = run(base(layer))
    report = out("REPORT")
    names = report.fields().names()
    assert "NAME" in names and "CODE" in names and "feature_id" in names
    assert sorted(f["CODE"] for f in report.getFeatures()) == ["OU_1", "OU_2"]
    assert result["TOPOLOGY_ERRORS"] == 0
