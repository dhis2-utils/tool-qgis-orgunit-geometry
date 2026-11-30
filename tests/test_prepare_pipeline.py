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
