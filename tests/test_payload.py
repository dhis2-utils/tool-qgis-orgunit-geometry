import json

import pytest
from qgis.core import QgsGeometry

from dhis2_geometry.payload import UploadItem, build_feature_collection, check_geometry

SQUARE = "POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))"


def test_check_ok_polygon():
    assert check_geometry(QgsGeometry.fromWkt(SQUARE)) is None


def test_check_ok_multipolygon():
    geom = QgsGeometry.fromWkt("MULTIPOLYGON(((0 0,1 0,1 1,0 1,0 0)),((2 2,3 2,3 3,2 3,2 2)))")
    assert check_geometry(geom) is None


def test_check_bowtie_invalid():
    reason = check_geometry(QgsGeometry.fromWkt("POLYGON((0 0, 1 1, 1 0, 0 1, 0 0))"))
    assert reason.startswith("invalid geometry")


def test_check_point_rejected():
    assert check_geometry(QgsGeometry.fromWkt("POINT(1 2)")) == "not a polygon"


def test_check_empty():
    assert check_geometry(QgsGeometry()) == "null or empty geometry"
    assert check_geometry(None) == "null or empty geometry"


def test_build_keeps_full_precision():
    x = 30.123456789012345
    geom = QgsGeometry.fromWkt(f"POLYGON(({x} 0, 31 0, 31 1, {x} 1, {x} 0))")
    out = json.loads(build_feature_collection([UploadItem("uid1", "A", geom)]))
    assert out["features"][0]["geometry"]["coordinates"][0][0][0] == x


def test_build_structure():
    items = [
        UploadItem("uid1", "A", QgsGeometry.fromWkt(SQUARE)),
        UploadItem("uid2", "B", QgsGeometry.fromWkt(SQUARE)),
    ]
    out = json.loads(build_feature_collection(items))
    assert out["type"] == "FeatureCollection"
    assert [f["id"] for f in out["features"]] == ["uid1", "uid2"]
    assert out["features"][1]["properties"] == {"code": "B"}
    assert out["features"][1]["type"] == "Feature"
    assert out["features"][1]["geometry"]["type"] == "Polygon"


def test_build_rejects_null():
    with pytest.raises(ValueError):
        build_feature_collection([UploadItem("uid1", "A", QgsGeometry())])


def test_check_curved_rejected():
    geom = QgsGeometry.fromWkt("CURVEPOLYGON(CIRCULARSTRING(0 0, 1 1, 2 0, 1 -1, 0 0))")
    assert check_geometry(geom) == "curved geometry: convert to straight segments first"


def test_check_rejects_invalid_when_served():
    g = QgsGeometry.fromWkt("POLYGON((0 0, 2 0, 2 2, 1 0.000000004, 0 2, 0 0))")
    assert check_geometry(g).startswith("becomes invalid when DHIS2 rounds it to 8 decimals")
