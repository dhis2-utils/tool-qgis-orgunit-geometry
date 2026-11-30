from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureRequest,
    QgsFeatureSink,
    QgsFields,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputBoolean,
    QgsProcessingOutputNumber,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFeatureSink,
    QgsWkbTypes,
)

from ..codes import MATCHED, ONLY_DHIS2
from ..payload import UploadItem, build_feature_collection, check_geometry
from ..remote import compare_with_dhis2, read_local_features
from ..report import SKIPPED, ReportRow, parse_import_report
from . import common
from .compare import CODE_FIELD, INPUT, SELECTED_ONLY, add_layer_params, log_status_counts

DRY_RUN = "DRY_RUN"
OUTPUT = "OUTPUT"
REQUIRED_CRS = "EPSG:4326"


class UploadGeometryAlgorithm(QgsProcessingAlgorithm):
    def name(self):
        return "uploadgeometry"

    def displayName(self):  # noqa: N802
        return "Upload geometry"

    def shortHelpString(self):  # noqa: N802
        return (
            "Replaces the geometry of DHIS2 org units at a level with the geometry of matching "
            "features (by code). Only 'matched' features with a valid, non-empty polygon are sent. "
            "The geometry is sent exactly as it is: the layer must already be in EPSG:4326, "
            "simplified, truncated and topology-fixed. Dry run is on by default: untick it to "
            "write to DHIS2."
        )

    def createInstance(self):  # noqa: N802
        return UploadGeometryAlgorithm()

    def initAlgorithm(self, config=None):  # noqa: N802
        common.add_connection_params(self)
        add_layer_params(self)
        common.add_scope_params(self)
        self.addParameter(
            QgsProcessingParameterBoolean(DRY_RUN, "Dry run (validate only, write nothing)", True)
        )
        self.addParameter(QgsProcessingParameterFeatureSink(OUTPUT, "Upload report", QgsProcessing.TypeVector))
        for key in ("IMPORTED", "UPDATED", "IGNORED", "SKIPPED"):
            self.addOutput(QgsProcessingOutputNumber(key, key.capitalize()))
        self.addOutput(QgsProcessingOutputBoolean(DRY_RUN, "Dry run"))

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        layer = self.parameterAsVectorLayer(parameters, INPUT, context)
        authid = layer.crs().authid()
        if authid != REQUIRED_CRS:
            raise QgsProcessingException(
                f"Layer must be in {REQUIRED_CRS} (WGS 84); it is {authid or 'unknown'}. "
                "Reproject before simplifying and truncating."
            )
        dry_run = self.parameterAsBool(parameters, DRY_RUN, context)
        code_field = self.parameterAsString(parameters, CODE_FIELD, context)
        selected = self.parameterAsBool(parameters, SELECTED_ONLY, context)
        level, parents = common.scope(self, parameters, context)

        client = common.make_client(self, parameters, context, feedback)
        local = read_local_features(layer, code_field, selected)
        with common.dhis2_errors():
            compared = compare_with_dhis2(client, local, level, parents)
        log_status_counts(compared, feedback)

        matched = [r for r in compared if r.status == MATCHED]
        geometries = {}
        if matched:
            request = QgsFeatureRequest().setFilterFids([r.local_fid for r in matched])
            request.setNoAttributes()
            geometries = {f.id(): f.geometry() for f in layer.getFeatures(request)}

        rows = {}  # local_fid -> ReportRow, in local order later
        items, item_fids = [], []
        for r in compared:
            if r.status == ONLY_DHIS2:
                continue
            if r.status != MATCHED:
                rows[r.local_fid] = ReportRow(r.code or "", SKIPPED, None, r.status)
                continue
            geom = geometries.get(r.local_fid)
            reason = check_geometry(geom)
            if reason:
                rows[r.local_fid] = ReportRow(r.code, SKIPPED, None, reason)
                continue
            items.append(UploadItem(r.dhis2_uid, r.code, geom))
            item_fids.append(r.local_fid)

        skipped = len(rows)
        result = {"IMPORTED": 0, "UPDATED": 0, "IGNORED": 0, "SKIPPED": skipped, DRY_RUN: dry_run}
        if not items:
            feedback.pushInfo("Nothing to upload: 0 matched features passed the checks")
        else:
            body = build_feature_collection(items)
            feedback.pushInfo(
                f"Sending {len(items)} geometries ({len(body) / 1e6:.1f} MB), dryRun={str(dry_run).lower()}"
            )
            with common.dhis2_errors():
                response = client.post_geojson(
                    "/api/organisationUnits/geometry",
                    [("geoJsonId", "true"), ("dryRun", str(dry_run).lower())],
                    body,
                )
            summary = parse_import_report(response, [i.code for i in items])
            for fid, row in zip(item_fids, summary.rows):
                rows[fid] = row
            for message in summary.global_conflicts:
                feedback.reportError(message)
            result.update(IMPORTED=summary.imported, UPDATED=summary.updated, IGNORED=summary.ignored)
            counts = f"{summary.updated} updated, {summary.imported} imported, {summary.ignored} ignored"
            if dry_run:
                feedback.pushInfo(f"DRY RUN: nothing was written to DHIS2 (would be: {counts})")
            else:
                feedback.pushInfo(f"Geometry WRITTEN to DHIS2: {counts}")

        fields = QgsFields()
        for name in ("code", "result", "error_code", "message"):
            fields.append(common.field(name, "str"))
        sink, dest = self.parameterAsSink(
            parameters, OUTPUT, context, fields, QgsWkbTypes.NoGeometry, QgsCoordinateReferenceSystem()
        )
        for lf in local:
            row = rows.get(lf.fid)
            if row is None:
                continue
            f = QgsFeature(fields)
            f.setAttributes([row.code, row.result, row.error_code, row.message])
            sink.addFeature(f, QgsFeatureSink.FastInsert)
        result[OUTPUT] = dest
        return result
