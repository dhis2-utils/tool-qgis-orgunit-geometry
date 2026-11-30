"""Measurements used when preparing geometry for DHIS2."""

import gzip
import json
import math

from qgis.core import QgsGeometry

# DHIS2 writes GeoJSON with JTS GeoJsonWriter(), which rounds to at most 8 decimals.
SERVED_DECIMALS = 8
METRES_PER_DEGREE = 111320.0


def snapped(geom: QgsGeometry, decimals: int) -> QgsGeometry:
    step = 10.0**-decimals
    return geom.snappedToGrid(step, step)


def is_valid_served(geom: QgsGeometry) -> bool:
    """Whether the geometry is still valid after DHIS2 rounds it for output."""
    return snapped(geom, SERVED_DECIMALS).isGeosValid()


def _decimals(value: float) -> int:
    text = repr(round(value, 12))
    if "e" in text or "." not in text:
        return 0 if "e" not in text else 12
    return len(text.split(".")[1].rstrip("0"))


def max_decimals(geom: QgsGeometry) -> int:
    best = 0
    for p in geom.vertices():
        best = max(best, _decimals(p.x()), _decimals(p.y()))
    return best


def metres_to_degrees(metres: float, latitude: float) -> float:
    return metres / (METRES_PER_DEGREE * math.cos(math.radians(latitude)))


def _rounded(coords, decimals):
    if isinstance(coords[0], (int, float)):
        return [round(c, decimals) for c in coords]
    return [_rounded(c, decimals) for c in coords]


def geojson_size(geoms: list, decimals: int) -> tuple:
    """(raw bytes, gzip bytes) of a FeatureCollection with coordinates rounded to `decimals`."""
    features = []
    for g in geoms:
        if g is None or g.isNull() or g.isEmpty():
            continue
        geometry = json.loads(g.asJson(17))
        geometry["coordinates"] = _rounded(geometry["coordinates"], decimals)
        features.append({"type": "Feature", "geometry": geometry, "properties": {}})
    data = json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"))
    raw = data.encode("utf-8")
    return len(raw), len(gzip.compress(raw, compresslevel=6))


def max_shift_m(original: QgsGeometry, new: QgsGeometry) -> float:
    if original is None or new is None or original.isEmpty() or new.isEmpty():
        return 0.0
    latitude = original.centroid().asPoint().y()
    return original.hausdorffDistance(new) * METRES_PER_DEGREE * math.cos(math.radians(latitude))
