import pytest
from qgis.core import QgsGeometry

from dhis2_geometry.prepare.measure import (
    geojson_size,
    is_valid_served,
    max_decimals,
    max_shift_m,
    metres_to_degrees,
)

# valid as stored; the vertex at y = 4e-9 lands on the bottom edge when rounded to 8 decimals
VALID_NOW_INVALID_SERVED = "POLYGON((0 0, 2 0, 2 2, 1 0.000000004, 0 2, 0 0))"
SQUARE = "POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))"


def test_is_valid_served():
    g = QgsGeometry.fromWkt(VALID_NOW_INVALID_SERVED)
    assert g.isGeosValid()
    assert not is_valid_served(g)
    assert is_valid_served(QgsGeometry.fromWkt(SQUARE))


def test_max_decimals_ignores_float_noise():
    g = QgsGeometry.fromWkt("POLYGON((7.428470000000001 1, 8 1, 8 2, 7.42847 2, 7.428470000000001 1))")
    assert max_decimals(g) == 5
    assert max_decimals(QgsGeometry.fromWkt(SQUARE)) == 0


def test_metres_to_degrees():
    assert metres_to_degrees(111320, 0) == pytest.approx(1.0)
    assert metres_to_degrees(111320, 60) == pytest.approx(2.0, rel=1e-6)


def test_geojson_size_drops_with_decimals():
    g = QgsGeometry.fromWkt(
        "POLYGON((0.123456789012345 0.123456789012345, 1.123456789012345 0.123456789012345, "
        "1.123456789012345 1.123456789012345, 0.123456789012345 0.123456789012345))"
    )
    raw8, gz8 = geojson_size([g] * 20, 8)
    raw5, gz5 = geojson_size([g] * 20, 5)
    assert raw5 < raw8
    assert gz8 < raw8


def test_max_shift_m():
    a = QgsGeometry.fromWkt(SQUARE)
    b = QgsGeometry.fromWkt("POLYGON((0.001 0, 1.001 0, 1.001 1, 0.001 1, 0.001 0))")
    assert max_shift_m(a, b) == pytest.approx(111.3, abs=1)
