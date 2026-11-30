import pytest
from qgis.core import QgsGeometry

from dhis2_geometry.prepare.topology import compare_topology, gaps, overlaps


def sq(x, y, w=1.0, h=1.0):
    return QgsGeometry.fromWkt(f"POLYGON(({x} {y}, {x + w} {y}, {x + w} {y + h}, {x} {y + h}, {x} {y}))")


def test_shared_edge_is_not_overlap():
    assert overlaps({"a": sq(0, 0), "b": sq(1, 0)}) == []


def test_overlap_found_with_area():
    [(a, b, m2)] = overlaps({"a": sq(0, 0), "b": sq(0.5, 0)})
    assert (a, b) == ("a", "b")
    # half a square degree at the equator: 0.5 * ~111.32 km * ~110.6 km
    assert m2 == pytest.approx(0.5 * 111320 * 110574, rel=0.01)


def test_overlap_below_one_m2_ignored():
    assert overlaps({"a": sq(0, 0), "b": sq(0.999999999999, 0)}) == []


def test_gap_found():
    ring = {"s": sq(0, 0, 3, 1), "n": sq(0, 2, 3, 1), "w": sq(0, 1, 1, 1), "e": sq(2, 1, 1, 1)}
    [hole] = gaps(ring)
    assert hole.area() == pytest.approx(1.0)


def test_existing_vs_new():
    before = {"a": sq(0, 0), "b": sq(0.5, 0), "c": sq(5, 5)}
    after = {"a": sq(0, 0), "b": sq(0.5, 0), "c": sq(0.8, 0.5)}
    report = compare_topology(before, after)
    assert report.overlaps_in == 1
    assert report.overlaps_out_new == 2  # a x c and b x c are new; a x b existed
    assert sorted(report.new_overlap_pairs) == [("a", "c"), ("b", "c")]


def test_gaps_existing_vs_new():
    ring = {"s": sq(0, 0, 3, 1), "n": sq(0, 2, 3, 1), "w": sq(0, 1, 1, 1), "e": sq(2, 1, 1, 1)}
    opened = dict(ring, e=sq(2.2, 1, 0.8, 1))  # widens the existing hole: still one existing gap
    report = compare_topology(ring, opened)
    assert report.gaps_in == 1
    assert report.gaps_out_new == 0


def test_new_gap_detected():
    ring = {"s": sq(0, 0, 3, 1), "n": sq(0, 2, 3, 1), "w": sq(0, 1, 1, 1), "e": sq(2, 1, 1, 1)}
    filled = dict(ring, c=sq(1, 1, 1, 1))
    shrunk = dict(ring, c=sq(1.1, 1.1, 0.8, 0.8))  # opens a new gap around the centre
    report = compare_topology(filled, shrunk)
    assert report.gaps_in == 0
    assert report.gaps_out_new == 1


def test_gap_below_one_m2_ignored():
    ring = {"s": sq(0, 0, 3, 1), "n": sq(0, 2, 3, 1), "w": sq(0, 1, 1, 1), "e": sq(2, 1, 1, 1)}
    # the centre is filled except a hole of 1e-6 x 1e-6 degrees (about 0.01 m2)
    ring["c"] = QgsGeometry.fromWkt(
        "POLYGON((1 1, 2 1, 2 2, 1 2, 1 1), (1.5 1.5, 1.500001 1.5, 1.500001 1.500001, 1.5 1.500001, 1.5 1.5))"
    )
    assert gaps(ring) == []
