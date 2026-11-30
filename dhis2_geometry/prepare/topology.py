"""Overlaps and gaps between features, and which of them a preparation created."""

from dataclasses import dataclass, field

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransformContext,
    QgsDistanceArea,
    QgsFeature,
    QgsGeometry,
    QgsSpatialIndex,
)

# Same rule as the DHIS2 integrity check orgunits_overlapping_polygons.
MIN_OVERLAP_M2 = 1.0


def _area_calculator() -> QgsDistanceArea:
    da = QgsDistanceArea()
    da.setSourceCrs(QgsCoordinateReferenceSystem("EPSG:4326"), QgsCoordinateTransformContext())
    da.setEllipsoid("WGS84")
    return da


def _usable(geom) -> bool:
    return geom is not None and not geom.isNull() and not geom.isEmpty()


def _overlaps_with_errors(geoms: dict, min_m2: float) -> tuple:
    da = _area_calculator()
    keys = [k for k, g in geoms.items() if _usable(g)]
    index = QgsSpatialIndex()
    for i, key in enumerate(keys):
        f = QgsFeature(i)
        f.setGeometry(geoms[key])
        index.addFeature(f)
    pairs, errors = [], 0
    for i, key in enumerate(keys):
        a = geoms[key]
        for j in index.intersects(a.boundingBox()):
            if j <= i:
                continue
            other = keys[j]
            b = geoms[other]
            try:
                if not a.intersects(b) or a.touches(b):
                    continue
                inter = a.intersection(b)
                if inter.isNull():
                    errors += 1
                    continue
                m2 = da.measureArea(inter)
            except Exception:  # noqa: BLE001 - GEOS may fail on messy input
                errors += 1
                continue
            if m2 >= min_m2:
                k1, k2 = sorted((key, other), key=str)
                pairs.append((k1, k2, m2))
    return pairs, errors


def overlaps(geoms: dict, min_m2: float = MIN_OVERLAP_M2) -> list:
    """(key_a, key_b, area_m2) for pairs whose interiors share at least min_m2."""
    return _overlaps_with_errors(geoms, min_m2)[0]


def gaps(geoms: dict) -> list:
    """Holes in the union of all features, as polygons."""
    union = QgsGeometry.unaryUnion([g for g in geoms.values() if _usable(g) and g.isGeosValid()])
    holes = []
    if not _usable(union):
        return holes
    polygons = union.asMultiPolygon() if union.isMultipart() else [union.asPolygon()]
    for polygon in polygons:
        for ring in polygon[1:]:
            holes.append(QgsGeometry.fromPolygonXY([ring]))
    return holes


@dataclass
class TopologyReport:
    overlaps_in: int
    overlaps_out_new: int
    gaps_in: int
    gaps_out_new: int
    new_overlap_pairs: list = field(default_factory=list)
    errors: int = 0


def _is_existing_gap(hole: QgsGeometry, before: list) -> bool:
    for old in before:
        if hole.intersects(old):
            inter = hole.intersection(old)
            if not inter.isNull() and inter.area() >= 0.5 * min(hole.area(), old.area()):
                return True
    return False


def compare_topology(before: dict, after: dict) -> TopologyReport:
    pairs_in, errors_in = _overlaps_with_errors(before, MIN_OVERLAP_M2)
    pairs_out, errors_out = _overlaps_with_errors(after, MIN_OVERLAP_M2)
    existing = {(a, b) for a, b, _ in pairs_in}
    new_pairs = [(a, b) for a, b, _ in pairs_out if (a, b) not in existing]
    gaps_in = gaps(before)
    gaps_out = gaps(after)
    new_gaps = [h for h in gaps_out if not _is_existing_gap(h, gaps_in)]
    return TopologyReport(
        overlaps_in=len(pairs_in),
        overlaps_out_new=len(new_pairs),
        gaps_in=len(gaps_in),
        gaps_out_new=len(new_gaps),
        new_overlap_pairs=new_pairs,
        errors=errors_in + errors_out,
    )
