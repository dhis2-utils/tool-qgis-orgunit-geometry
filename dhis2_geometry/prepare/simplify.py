"""Topology-aware simplification with GRASS v.generalize, with safe settings forced.

v.generalize simplifies each shared border once for both neighbours, so it does not open gaps
or overlaps the way simplifying each polygon on its own does. Three of its defaults are traps in
EPSG:4326 (map units are degrees): threshold 1.0 (= 1 degree). The import min area (default
0.0001, in square metres per the v.in.ogr docs, so harmless) and snapping are also set
explicitly."""

from qgis.core import (
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProcessingUtils,
    QgsVectorLayer,
)

ALGORITHM = "grass:v.generalize"
KEY_FIELD = "prep_key"


def grass_available() -> bool:
    return QgsApplication.processingRegistry().algorithmById(ALGORITHM) is not None


def _input_layer(geoms: dict) -> QgsVectorLayer:
    layer = QgsVectorLayer(f"MultiPolygon?crs=EPSG:4326&field={KEY_FIELD}:string", "prep_input", "memory")
    features = []
    for key, geom in geoms.items():
        if geom is None or geom.isNull() or geom.isEmpty():
            continue
        f = QgsFeature(layer.fields())
        f.setAttribute(KEY_FIELD, str(key))
        g = QgsGeometry(geom)
        g.convertToMultiType()
        f.setGeometry(g)
        features.append(f)
    layer.dataProvider().addFeatures(features)
    return layer


def simplify(geoms: dict, tolerance_deg: float, context=None, feedback=None) -> dict:
    """Simplified multipolygons for the same keys; a key GRASS dropped gets an empty geometry."""
    import processing

    context = context or QgsProcessingContext()
    feedback = feedback or QgsProcessingFeedback()
    output = QgsProcessingUtils.generateTempFilename("prep_generalized.gpkg", context)
    processing.run(
        ALGORITHM,
        {
            "input": _input_layer(geoms),
            "type": [1, 2],  # boundary, area
            "method": 0,  # douglas
            "threshold": tolerance_deg,  # degrees; the default 1.0 would be 1 degree
            "-l": True,
            "-t": False,
            "GRASS_SNAP_TOLERANCE_PARAMETER": -1,
            "GRASS_MIN_AREA_PARAMETER": 0,  # explicit; the default is 0.0001 m2
            "GRASS_OUTPUT_TYPE_PARAMETER": 3,  # area
            "output": output,
            "error": "TEMPORARY_OUTPUT",
        },
        context=context,
        feedback=feedback,
        is_child_algorithm=True,
    )
    # GRASS writes every polygon part as its own feature: put the features back together.
    dissolved = processing.run(
        "native:dissolve",
        {"INPUT": output, "FIELD": [KEY_FIELD], "SEPARATE_DISJOINT": False, "OUTPUT": "memory:"},
        context=context,
        feedback=feedback,
        is_child_algorithm=True,
    )["OUTPUT"]
    if isinstance(dissolved, str):
        dissolved = QgsProcessingUtils.mapLayerFromString(dissolved, context)
    by_text = {str(k): k for k in geoms}
    result = {key: QgsGeometry() for key in geoms}
    for f in dissolved.getFeatures():
        key = by_text.get(f[KEY_FIELD])
        if key is not None:
            g = QgsGeometry(f.geometry())
            g.convertToMultiType()
            result[key] = g
    return result
