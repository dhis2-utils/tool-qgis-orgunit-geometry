import pytest
from qgis.core import QgsGeometry, QgsWkbTypes

from dhis2_geometry.prepare.measure import is_valid_served, max_decimals
from dhis2_geometry.prepare.pipeline import auto_decimals, prepare_geometries

BOW_TIE = "POLYGON((0 0, 1 1, 1 0, 0 1, 0 0))"


def g(wkt):
    return QgsGeometry.fromWkt(wkt)


def square15(x):
    v = 0.123456789012345
    return g(f"POLYGON(({x + v} {v}, {x + 1 + v} {v}, {x + 1 + v} {1 + v}, {x + v} {1 + v}, {x + v} {v}))")


def no_repair(geom):
    return QgsGeometry(geom)


def test_auto_decimals():
    from dhis2_geometry.prepare.measure import metres_to_degrees

    assert auto_decimals(0) == 5
    for m in (20, 50, 100):
        assert auto_decimals(metres_to_degrees(m, 0)) == 5
    assert auto_decimals(metres_to_degrees(500, 0)) == 4


def test_off_rounds_to_five_and_keeps_valid():
    rows, summary = prepare_geometries({"a": square15(0), "b": square15(2)}, 0, None, 0, simplify_fn=None)
    assert summary.used_decimals == 5
    assert all(max_decimals(r.geometry) <= 5 for r in rows)
    assert all(r.valid_served_out for r in rows)
    assert summary.simplified is False


def test_invalid_input_repaired_first():
    [row], summary = prepare_geometries({"x": g(BOW_TIE)}, 0, None, 0, simplify_fn=None)
    assert row.valid_in is False
    assert row.valid_out is True
    assert row.repaired is True
    assert summary.invalid_in == 1


def test_escalation():
    # the vertex 4e-7 above the bottom edge lands on it when rounded to 6 or fewer decimals
    spike = g("POLYGON((0 0, 2 0, 2 2, 1 0.0000004, 0 2, 0 0))")
    [row], summary = prepare_geometries({"s": spike}, 0, None, 0, simplify_fn=None, repair_fn=no_repair)
    assert row.decimals == 7
    assert "decimals raised to 7" in row.note
    assert row.valid_served_out
    assert summary.used_decimals == 5


def test_still_invalid_flagged_not_dropped():
    spike = g("POLYGON((0 0, 2 0, 2 2, 1 0.000000004, 0 2, 0 0))")  # breaks at every rounding up to 8
    rows, _ = prepare_geometries({"s": spike}, 0, None, 0, simplify_fn=None, repair_fn=no_repair)
    [row] = rows
    assert row.valid_served_out is False
    assert "invalid after repair at 8 decimals" in row.note


def test_null_geometry_passed_through():
    rows, summary = prepare_geometries({"n": QgsGeometry(), "a": square15(0)}, 0, None, 0, simplify_fn=None)
    by_key = {r.key: r for r in rows}
    assert by_key["n"].note == "no geometry"
    assert by_key["n"].geometry.isNull()
    assert summary.invalid_in == 0
    assert summary.features == 2


def test_z_and_curves_become_2d_straight():
    curved = g("CURVEPOLYGON Z (CIRCULARSTRING Z (0 0 5, 1 1 5, 2 0 5, 1 -1 5, 0 0 5))")
    [row], _ = prepare_geometries({"c": curved}, 0, None, 0, simplify_fn=None)
    assert QgsWkbTypes.flatType(row.geometry.wkbType()) == QgsWkbTypes.MultiPolygon
    assert not QgsWkbTypes.hasZ(row.geometry.wkbType())
    assert row.valid_out


def test_part_lost_reported():
    two = g("MULTIPOLYGON(((0 0, 1 0, 1 1, 0 1, 0 0)), ((3 3, 4 3, 4 4, 3 4, 3 3)))")

    def first_part_only(geoms, tolerance_deg):
        return {k: QgsGeometry(next(v.constParts()).clone()) for k, v in geoms.items()}

    [row], summary = prepare_geometries({"t": two}, 50, None, 0, simplify_fn=first_part_only)
    assert "part lost" in row.note
    assert summary.parts_out == summary.parts_in - 1
    assert summary.simplified is True


def test_crumb_parts_created_by_preparation_are_removed():
    square = g("MULTIPOLYGON(((0 0, 1 0, 1 1, 0 1, 0 0)))")

    def adds_crumb(geoms, tolerance_deg):
        # a 0.000003 x 0.000003 degree part (about 0.1 m2), like the one GRASS left next to BMC
        crumb = "((5 5, 5.000003 5, 5.000003 5.000003, 5 5.000003, 5 5))"
        return {k: g(f"MULTIPOLYGON(((0 0, 1 0, 1 1, 0 1, 0 0)), {crumb})") for k in geoms}

    [row], summary = prepare_geometries({"t": square}, 50, 8, 0, simplify_fn=adds_crumb)
    assert row.parts_out == 1
    assert "removed 1 part smaller than 1 m2 created by the preparation" in row.note
    assert summary.parts_out == summary.parts_in


def test_small_parts_already_in_input_are_kept():
    with_crumb = g(
        "MULTIPOLYGON(((0 0, 1 0, 1 1, 0 1, 0 0)), ((5 5, 5.000003 5, 5.000003 5.000003, 5 5.000003, 5 5)))"
    )
    [row], _ = prepare_geometries({"t": with_crumb}, 0, 8, 0, simplify_fn=None)
    assert row.parts_out == 2


def test_invalid_input_overlap_counted_as_existing():
    # a bow tie (invalid) overlapping a valid neighbour: the overlap exists in the input
    geoms = {"a": g(BOW_TIE), "b": g("POLYGON((0.5 0, 1.5 0, 1.5 1, 0.5 1, 0.5 0))")}
    _, summary = prepare_geometries(geoms, 0, None, 0, simplify_fn=None)
    assert summary.topology.overlaps_in == 1
    assert summary.topology.overlaps_out_new == 0


def test_invalid_enclosed_unit_is_not_an_existing_gap():
    ring = {
        "s": g("POLYGON((0 0, 3 0, 3 1, 0 1, 0 0))"),
        "n": g("POLYGON((0 2, 3 2, 3 3, 0 3, 0 2))"),
        "w": g("POLYGON((0 1, 1 1, 1 2, 0 2, 0 1))"),
        "e": g("POLYGON((2 1, 3 1, 3 2, 2 2, 2 1))"),
        # the centre square with a collapsed spike: invalid, repairs to the full square
        "c": g("POLYGON((1 1, 2 1, 2 1.5, 2.5 1.5, 2 1.5, 2 2, 1 2, 1 1))"),
    }
    assert not ring["c"].isGeosValid()
    _, summary = prepare_geometries(ring, 0, None, 0, simplify_fn=None)
    assert summary.topology.gaps_in == 0


def test_new_overlap_named_in_notes():
    geoms = {"a": g("POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))"), "b": g("POLYGON((2 0, 3 0, 3 1, 2 1, 2 0))")}

    def moves_b(gs, tolerance_deg):
        out = dict(gs)
        out["b"] = g("MULTIPOLYGON(((0.5 0, 1.5 0, 1.5 1, 0.5 1, 0.5 0)))")
        return out

    rows, summary = prepare_geometries(geoms, 50, 8, 0, simplify_fn=moves_b)
    notes = {r.key: r.note for r in rows}
    assert summary.topology.overlaps_out_new == 1
    assert "new overlap with b" in notes["a"]
    assert "new overlap with a" in notes["b"]


def test_simplify_failure_falls_back():
    def broken(gs, tolerance_deg):
        raise RuntimeError("GRASS exploded")

    rows, summary = prepare_geometries({"a": square15(0)}, 50, None, 0, simplify_fn=broken)
    assert len(rows) == 1 and rows[0].valid_served_out
    assert summary.simplified is False
    assert any("GRASS exploded" in w for w in summary.warnings)


def test_large_feature_is_fast():
    import math
    import time

    n = 40000
    pts = ", ".join(f"{math.cos(2 * math.pi * i / n):.12f} {math.sin(2 * math.pi * i / n):.12f}" for i in range(n))
    first = pts.split(", ")[0]
    big = g(f"POLYGON(({pts}, {first}))")
    start = time.monotonic()
    [row], _ = prepare_geometries({"big": big}, 0, None, 0, simplify_fn=None)
    assert time.monotonic() - start < 10
    assert row.valid_served_out
