"""Prepare geometries for upload: repair, simplify, round, repair again, check.

Works on {key: QgsGeometry}; the Processing algorithm wraps it."""

from dataclasses import dataclass, field
from typing import Callable, Optional

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransformContext,
    QgsDistanceArea,
    QgsGeometry,
    QgsWkbTypes,
)

from . import simplify as simplify_module
from .measure import (
    SERVED_DECIMALS,
    geojson_size,
    is_valid_served,
    max_shift_m,
    metres_to_degrees,
    snapped,
)
from .topology import TopologyBaseline, TopologyReport, compare_against, measure_topology

OFF_DECIMALS = 5
# Exact max shift (discrete Hausdorff) costs vertices_in x vertices_out; above this the shift is
# reported as its bound (tolerance + rounding) instead, with a note.
EXACT_SHIFT_LIMIT = 20_000_000
# Same floor as the overlap check: smaller parts are rounding crumbs.
MIN_PART_M2 = 1.0
MIN_DECIMALS = 4


@dataclass
class PreparedFeature:
    key: object
    geometry: QgsGeometry
    vertices_in: int
    vertices_out: int
    parts_in: int
    parts_out: int
    area_change_pct: float
    max_shift_m: float
    valid_in: bool
    valid_out: bool
    valid_served_out: bool
    repaired: bool
    decimals: int
    note: str


@dataclass
class PrepareSummary:
    features: int
    vertices_in: int
    vertices_out: int
    parts_in: int
    parts_out: int
    area_change_pct: float
    max_shift_m: float
    invalid_in: int
    invalid_served_in: int
    invalid_out: int
    used_decimals: int
    recommended_decimals: int
    tolerance_m: float
    simplified: bool
    topology: TopologyReport
    size_in: tuple
    size_out: tuple
    warnings: list = field(default_factory=list)


@dataclass
class Baseline:
    """What only depends on the input: computed once, reused for every detail level."""

    originals: dict
    valid_in: dict
    repaired_in: dict
    topology: TopologyBaseline
    size_in: tuple
    invalid_served_in: int


class PrepareCancelled(Exception):
    pass


def auto_decimals(tolerance_deg: float) -> int:
    """Fewest decimals whose rounding step is at most a tenth of the tolerance."""
    if tolerance_deg <= 0:
        return OFF_DECIMALS
    for d in range(MIN_DECIMALS, SERVED_DECIMALS + 1):
        if 10.0**-d <= tolerance_deg / 10:
            return d
    return SERVED_DECIMALS


def default_repair(geom: QgsGeometry) -> QgsGeometry:
    """Same engine as Processing's Fix geometries with the Structure method."""
    return geom.makeValid(Qgis.MakeValidMethod.Structure)


def _empty(geom) -> bool:
    return geom is None or geom.isNull() or geom.isEmpty()


def _normalise(geom: QgsGeometry) -> QgsGeometry:
    """2D, straight segments, multipolygon."""
    g = QgsGeometry(geom)
    if QgsWkbTypes.isCurvedType(g.wkbType()):
        g = QgsGeometry(g.constGet().segmentize())
    g.get().dropZValue()
    g.get().dropMValue()
    g.convertToMultiType()
    return g


def _parts(geom) -> int:
    return 0 if _empty(geom) else sum(1 for _ in geom.constParts())


def _vertices(geom) -> int:
    return 0 if _empty(geom) else geom.constGet().nCoordinates()


def _ok(geom) -> bool:
    return not _empty(geom) and geom.isGeosValid() and is_valid_served(geom)


def _round_and_repair(geom: QgsGeometry, decimals: int, repair_fn: Callable) -> tuple:
    out = snapped(geom, decimals)
    repaired = False
    if not _ok(out):
        out = repair_fn(out)
        repaired = True
    out.convertToMultiType()
    return out, repaired


def _small_parts(geom, da) -> int:
    return 0 if _empty(geom) else sum(1 for p in geom.constParts() if da.measureArea(QgsGeometry(p.clone())) < MIN_PART_M2)


def _without_crumbs(geom: QgsGeometry, da) -> tuple:
    """Drop parts under MIN_PART_M2 (keeping at least one part); returns (geometry, removed)."""
    parts = [QgsGeometry(p.clone()) for p in geom.constParts()]
    keep = [p for p in parts if da.measureArea(p) >= MIN_PART_M2]
    if not keep or len(keep) == len(parts):
        return geom, 0
    out = QgsGeometry.collectGeometry(keep)
    out.convertToMultiType()
    return out, len(parts) - len(keep)


def _area_calculator() -> QgsDistanceArea:
    da = QgsDistanceArea()
    da.setSourceCrs(QgsCoordinateReferenceSystem("EPSG:4326"), QgsCoordinateTransformContext())
    da.setEllipsoid("WGS84")
    return da


def measure_input(geoms: dict, repair_fn: Callable = default_repair) -> Baseline:
    originals = {k: (QgsGeometry() if _empty(v) else _normalise(v)) for k, v in geoms.items()}
    valid_in = {k: (not _empty(v) and v.isGeosValid()) for k, v in originals.items()}
    repaired_in = {}
    for k, v in originals.items():
        if _empty(v):
            continue
        if valid_in[k]:
            repaired_in[k] = v
        else:
            fixed = repair_fn(v)
            fixed.convertToMultiType()
            repaired_in[k] = fixed
    return Baseline(
        originals=originals,
        valid_in=valid_in,
        repaired_in=repaired_in,
        # measured on the repaired input: GEOS cannot measure overlaps of invalid polygons
        topology=measure_topology(repaired_in),
        size_in=geojson_size(list(originals.values()), SERVED_DECIMALS),
        invalid_served_in=sum(1 for v in originals.values() if not _empty(v) and not is_valid_served(v)),
    )


def _shift_bound_m(tolerance_m: float, decimals: int) -> float:
    # rounding moves a point at most half a grid step in x and y: 0.71 x 10^-d degrees
    return tolerance_m + 0.71 * 10.0**-decimals * 111320.0


def prepare_geometries(
    geoms: dict,
    tolerance_m: float,
    decimals: Optional[int],
    latitude: float,
    simplify_fn: Optional[Callable] = simplify_module.simplify,
    repair_fn: Callable = default_repair,
    baseline: Optional[Baseline] = None,
    progress: Optional[Callable] = None,
) -> tuple:
    """progress(fraction) is called per feature; returning False cancels (PrepareCancelled)."""
    tolerance_deg = metres_to_degrees(tolerance_m, latitude) if tolerance_m > 0 else 0.0
    recommended = auto_decimals(tolerance_deg)
    used = decimals if decimals is not None else recommended
    simplifying = tolerance_m > 0 and simplify_fn is not None
    warnings = []

    baseline = baseline or measure_input(geoms, repair_fn)
    originals, valid_in, repaired_in = baseline.originals, baseline.valid_in, baseline.repaired_in

    simplified = dict(repaired_in)
    if simplifying:
        try:
            simplified = simplify_fn(repaired_in, tolerance_deg)
        except Exception as exc:  # noqa: BLE001 - GRASS can fail on messy data
            simplifying = False
            warnings.append(f"Simplification failed ({exc}); the layer was rounded and repaired but not simplified.")

    rows, outputs = [], {}
    da = _area_calculator()
    total = max(1, len(originals))
    for index, (key, original) in enumerate(originals.items()):
        if progress is not None and progress(index / total) is False:
            raise PrepareCancelled()
        if _empty(original):
            rows.append(PreparedFeature(key, QgsGeometry(), 0, 0, 0, 0, 0.0, 0.0, False, False, False,
                                        False, used, "no geometry"))
            outputs[key] = QgsGeometry()
            continue
        notes = []
        source = simplified.get(key)
        if _empty(source):
            source = repaired_in[key]
            notes.append("not simplified: simplification returned nothing")
        out, repaired = _round_and_repair(source, used, repair_fn)
        feature_decimals = used
        while not _ok(out) and feature_decimals < SERVED_DECIMALS:
            feature_decimals += 1
            out, again = _round_and_repair(source, feature_decimals, repair_fn)
            repaired = repaired or again
        if _small_parts(original, da) == 0:
            out, removed = _without_crumbs(out, da)
            if removed:
                plural = "s" if removed > 1 else ""
                notes.append(f"removed {removed} part{plural} smaller than 1 m2 created by the preparation")
        if feature_decimals != used and _ok(out):
            notes.append(f"decimals raised to {feature_decimals}")
        if not _ok(out):
            notes.append(f"invalid after repair at {SERVED_DECIMALS} decimals")
        parts_in, parts_out = _parts(original), _parts(out)
        if parts_out < parts_in:
            notes.append("part lost")
        area_in = da.measureArea(original)
        area_out = da.measureArea(out) if not _empty(out) else 0.0
        if _vertices(original) * _vertices(out) > EXACT_SHIFT_LIMIT:
            shift = _shift_bound_m(tolerance_m if simplifying else 0.0, feature_decimals)
            notes.append("max shift estimated (large feature)")
        else:
            shift = max_shift_m(original, out)
        rows.append(
            PreparedFeature(
                key=key,
                geometry=out,
                vertices_in=_vertices(original),
                vertices_out=_vertices(out),
                parts_in=parts_in,
                parts_out=parts_out,
                area_change_pct=(100.0 * (area_out - area_in) / area_in) if area_in else 0.0,
                max_shift_m=shift,
                valid_in=valid_in[key],
                valid_out=not _empty(out) and out.isGeosValid(),
                valid_served_out=_ok(out),
                repaired=repaired or not valid_in[key],
                decimals=feature_decimals,
                note="; ".join(notes),
            )
        )
        outputs[key] = out

    topology = compare_against(baseline.topology, outputs)
    by_key = {r.key: r for r in rows}
    for a, b, m2 in topology.new_overlaps:
        for one, other in ((a, b), (b, a)):
            note = f"new overlap with {other} ({m2:.0f} m2)"
            by_key[one].note = f"{by_key[one].note}; {note}" if by_key[one].note else note
    if topology.errors:
        warnings.append(f"{topology.errors} feature pairs could not be compared for overlaps (geometry errors).")

    present = [r for r in rows if r.note != "no geometry"]
    area_in_total = sum(da.measureArea(originals[r.key]) for r in present)
    area_out_total = sum(da.measureArea(r.geometry) for r in present if not _empty(r.geometry))
    summary = PrepareSummary(
        features=len(rows),
        vertices_in=sum(r.vertices_in for r in rows),
        vertices_out=sum(r.vertices_out for r in rows),
        parts_in=sum(r.parts_in for r in rows),
        parts_out=sum(r.parts_out for r in rows),
        area_change_pct=(100.0 * (area_out_total - area_in_total) / area_in_total) if area_in_total else 0.0,
        max_shift_m=max((r.max_shift_m for r in rows), default=0.0),
        invalid_in=sum(1 for r in present if not r.valid_in),
        invalid_served_in=baseline.invalid_served_in,
        invalid_out=sum(1 for r in present if not r.valid_served_out),
        used_decimals=used,
        recommended_decimals=recommended,
        tolerance_m=tolerance_m,
        simplified=simplifying,
        topology=topology,
        size_in=baseline.size_in,
        size_out=geojson_size(list(outputs.values()), used),
        warnings=warnings,
    )
    return rows, summary
