"""Local geometry checks and the GeoJSON payload for DHIS2's geometry import.

The plugin never changes geometry: no rounding, no reprojection."""

import json
from dataclasses import dataclass
from typing import Optional

from qgis.core import Qgis, QgsGeometry, QgsWkbTypes

from .prepare.measure import is_valid_served

SERVED_INVALID_REASON = (
    "becomes invalid when DHIS2 rounds it to 8 decimals: run Prepare geometry for upload"
)



@dataclass(frozen=True)
class UploadItem:
    uid: str
    code: str
    geometry: QgsGeometry


def _is_empty(geom) -> bool:
    return geom is None or geom.isNull() or geom.isEmpty()


def check_geometry(geom: Optional[QgsGeometry]) -> Optional[str]:
    """Return why `geom` must not be uploaded, or None if it is fine."""
    if _is_empty(geom):
        return "null or empty geometry"
    if QgsWkbTypes.geometryType(geom.wkbType()) != QgsWkbTypes.PolygonGeometry:
        return "not a polygon"
    if QgsWkbTypes.isCurvedType(geom.wkbType()):
        return "curved geometry: convert to straight segments first"
    errors = geom.validateGeometry(Qgis.GeometryValidationEngine.Geos)
    if errors:
        return f"invalid geometry: {errors[0].what()}"
    if not is_valid_served(geom):
        return SERVED_INVALID_REASON
    return None


def _ring(points) -> list:
    return [[p.x(), p.y()] for p in points]


def _geojson_geometry(geom: QgsGeometry) -> dict:
    """GeoJSON for a (multi)polygon with the exact stored doubles.

    QgsGeometry.asJson(precision) rounds to a number of decimals, which adds
    noise in the last digit; json.dumps writes floats so they round-trip."""
    if geom.isMultipart():
        return {
            "type": "MultiPolygon",
            "coordinates": [[_ring(r) for r in poly] for poly in geom.asMultiPolygon()],
        }
    return {"type": "Polygon", "coordinates": [_ring(r) for r in geom.asPolygon()]}


def build_feature_collection(items: list) -> str:
    features = []
    for item in items:
        if _is_empty(item.geometry):
            raise ValueError(f"refusing to send a null or empty geometry for {item.code}")
        features.append(
            {
                "type": "Feature",
                "id": item.uid,
                "properties": {"code": item.code},
                "geometry": _geojson_geometry(item.geometry),
            }
        )
    return json.dumps({"type": "FeatureCollection", "features": features})
