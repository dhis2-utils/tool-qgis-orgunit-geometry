import json

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsJsonUtils,
    QgsProcessingAlgorithm,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFeatureSink,
    QgsWkbTypes,
)

from . import common

INCLUDE_EMPTY = "INCLUDE_EMPTY"
OUTPUT = "OUTPUT"
OUTPUT_POINTS = "OUTPUT_POINTS"


def _fields() -> QgsFields:
    fields = QgsFields()
    for name, kind in (
        ("uid", "str"),
        ("code", "str"),
        ("name", "str"),
        ("level", "int"),
        ("parent", "str"),
        ("has_geometry", "bool"),
    ):
        fields.append(common.field(name, kind))
    return fields


class DownloadOrgUnitsAlgorithm(QgsProcessingAlgorithm):
    def name(self):
        return "downloadorgunits"

    def displayName(self):  # noqa: N802
        return "Download org units"

    def shortHelpString(self):  # noqa: N802
        return (
            "Downloads the current geometry of DHIS2 org units at one level (EPSG:4326). "
            "Polygons go to the main output, points to the points output. Units without "
            "geometry are included with an empty geometry when requested."
        )

    def createInstance(self):  # noqa: N802
        return DownloadOrgUnitsAlgorithm()

    def initAlgorithm(self, config=None):  # noqa: N802
        common.add_connection_params(self)
        common.add_scope_params(self)
        self.addParameter(
            QgsProcessingParameterBoolean(INCLUDE_EMPTY, "Include org units without geometry", True)
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(OUTPUT, "Org units (polygons)", optional=False)
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(OUTPUT_POINTS, "Org units (points)", optional=True)
        )

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        client = common.make_client(self, parameters, context, feedback)
        level, parents = common.scope(self, parameters, context, client)
        include_empty = self.parameterAsBool(parameters, INCLUDE_EMPTY, context)
        crs = QgsCoordinateReferenceSystem("EPSG:4326")
        fields = _fields()
        sink, dest = self.parameterAsSink(
            parameters, OUTPUT, context, fields, QgsWkbTypes.MultiPolygon, crs
        )
        points, points_dest = self.parameterAsSink(
            parameters, OUTPUT_POINTS, context, fields, QgsWkbTypes.Point, crs
        )

        with common.dhis2_errors():
            params = [("level", level)] + [("parent", p) for p in parents]
            collection = client.get_json("/api/organisationUnits.geojson", params)
            listed = self._list_units(client, level, parents) if include_empty else []

        seen = set()
        counts = {"polygons": 0, "points": 0, "empty": 0, "other": 0}
        for feat in collection.get("features", []):
            props = feat.get("properties") or {}
            geom = QgsJsonUtils.geometryFromGeoJson(json.dumps(feat.get("geometry")))
            row = self._feature(fields, feat.get("id"), props.get("code"), props.get("name"),
                                props.get("level"), props.get("parent"), True)
            seen.add(feat.get("id"))
            kind = QgsWkbTypes.geometryType(geom.wkbType())
            if kind == QgsWkbTypes.PolygonGeometry:
                geom.convertToMultiType()
                row.setGeometry(geom)
                sink.addFeature(row, QgsFeatureSink.FastInsert)
                counts["polygons"] += 1
            elif kind == QgsWkbTypes.PointGeometry and points is not None:
                row.setGeometry(geom)
                points.addFeature(row, QgsFeatureSink.FastInsert)
                counts["points"] += 1
            else:
                counts["other"] += 1

        for ou in listed:
            if ou["id"] in seen:
                continue
            parent = (ou.get("parent") or {}).get("id")
            row = self._feature(fields, ou["id"], ou.get("code"), ou.get("name"),
                                ou.get("level"), parent, False)
            sink.addFeature(row, QgsFeatureSink.FastInsert)
            counts["empty"] += 1

        feedback.pushInfo(
            f"Level {level}: {counts['polygons']} polygons, {counts['points']} points, "
            f"{counts['empty']} without geometry, {counts['other']} other geometry types skipped"
        )
        result = {OUTPUT: dest}
        if points is not None:
            result[OUTPUT_POINTS] = points_dest
        return result

    @staticmethod
    def _list_units(client, level, parents):
        base = [("level", level), ("fields", "id,code,name,level,parent[id]"), ("paging", "false")]
        if not parents:
            return client.get_json("/api/organisationUnits", base).get("organisationUnits", [])
        units = {}
        for p in parents:
            resp = client.get_json("/api/organisationUnits", base + [("filter", f"path:like:/{p}")])
            for ou in resp.get("organisationUnits", []):
                units.setdefault(ou["id"], ou)
        return list(units.values())

    @staticmethod
    def _feature(fields, uid, code, name, level, parent, has_geometry):
        f = QgsFeature(fields)
        f.setAttributes(
            [uid, code, name, int(level) if level not in (None, "") else None, parent, has_geometry]
        )
        return f
