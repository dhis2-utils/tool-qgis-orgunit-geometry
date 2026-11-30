import pytest
from qgis.core import QgsGeometry

from dhis2_geometry.prepare.simplify import grass_available, simplify
from dhis2_geometry.prepare.topology import gaps, overlaps



@pytest.fixture(autouse=True)
def needs_grass(qgis_app):
    # evaluated after Processing (and its GRASS provider) is initialised
    if not grass_available():
        pytest.skip("GRASS not available")


def sq(x, y, w=1.0, h=1.0):
    return QgsGeometry.fromWkt(f"POLYGON(({x} {y}, {x + w} {y}, {x + w} {y + h}, {x} {y + h}, {x} {y}))")


def zigzag_neighbours(n=50, amp=0.0001):
    border = [(1 + (amp if i % 2 else -amp), i / n) for i in range(n + 1)]
    border[0], border[-1] = (1, 0), (1, 1)
    left = [(0, 0)] + border + [(0, 1), (0, 0)]
    right = [(1, 1)] + [p for p in reversed(border)][1:] + [(2, 0), (2, 1), (1, 1)]
    wkt = lambda pts: "POLYGON((" + ", ".join(f"{x} {y}" for x, y in pts) + "))"
    return {"left": QgsGeometry.fromWkt(wkt(left)), "right": QgsGeometry.fromWkt(wkt(right))}


def test_small_island_survives():
    g = QgsGeometry.fromWkt(
        "MULTIPOLYGON(((0 0, 1 0, 1 1, 0 1, 0 0)), ((2 2, 2.005 2, 2.005 2.005, 2 2.005, 2 2)))"
    )
    out = simplify({"u": g}, 0.0005)
    assert sum(1 for _ in out["u"].constParts()) == 2


def test_shared_border_stays_shared():
    geoms = zigzag_neighbours()
    assert geoms["left"].isGeosValid() and geoms["right"].isGeosValid()
    assert overlaps(geoms) == []
    out = simplify(geoms, 0.0005)
    assert overlaps(out) == []
    assert gaps(out) == []
    before = sum(g.constGet().nCoordinates() for g in geoms.values())
    after = sum(g.constGet().nCoordinates() for g in out.values())
    assert after < before


def test_existing_overlap_not_grown():
    geoms = {"a": sq(0, 0), "b": sq(0.99, 0)}
    [(_, _, before)] = overlaps(geoms)
    out = simplify(geoms, 0.0005)
    [(_, _, after)] = overlaps(out)
    assert after == pytest.approx(before, rel=0.1)


def test_keys_preserved():
    out = simplify({1: sq(0, 0), "a": sq(2, 0), "OU_1": sq(4, 0)}, 0.0005)
    assert set(out) == {1, "a", "OU_1"}
    assert all(not g.isEmpty() for g in out.values())
