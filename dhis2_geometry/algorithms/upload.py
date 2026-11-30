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
from ..remote import compare_with_dhis2, fetch_update_access
from ..report import SKIPPED, ReportRow, parse_import_report
from . import common
from .compare import INPUT, add_layer_params, hint_wrong_match, log_status_counts, read_local

DRY_RUN = "DRY_RUN"
OUTPUT = "OUTPUT"
REQUIRED_CRS = "EPSG:4326"
WOULD_UPDATE = "would_update"
NO_ACCESS = "no_access"
NO_ACCESS_MESSAGE = "you have no update access to this org unit"


class UploadGeometryAlgorithm(QgsProcessingAlgorithm):
    def name(self):
        return "uploadgeometry"

    def displayName(self):  # noqa: N802
        return "Upload geometry"

    def shortHelpString(self):  # noqa: N802
        return (
            "Replaces the geometry of DHIS2 org units at a level with the geometry of matching "
            "features, matched by DHIS2 code or UID. Only 'matched' features with a valid, non-empty polygon are sent. "
            "The geometry is sent exactly as it is: the layer must already be in EPSG:4326, "
            "simplified, truncated and topology-fixed. Dry run is on by default: untick it to "
            "write to DHIS2. The dry run is checked by the plugin and sends nothing: DHIS2 2.43's "
            "own dry run writes data, so it is not used."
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
        local, match_by = read_local(self, parameters, context, layer)

        client = common.make_client(self, parameters, context, feedback)
        level, parents = common.scope(self, parameters, context, client)
        with common.dhis2_errors():
            compared = compare_with_dhis2(client, local, level, parents, match_by)
        log_status_counts(compared, feedback)
        hint_wrong_match(local, compared, match_by, feedback)

        matched = [r for r in compared if r.status == MATCHED]
        geometries = {}
        if matched:
            request = QgsFeatureRequest().setFilterFids([r.local_fid for r in matched])
            request.setNoAttributes()
            geometries = {f.id(): f.geometry() for f in layer.getFeatures(request)}

        rows = {}  # local_fid -> ReportRow, in local order later
        items, item_fids, item_values = [], [], []
        for r in compared:
            if r.status == ONLY_DHIS2:
                continue
            if r.status != MATCHED:
                rows[r.local_fid] = ReportRow(r.value or "", SKIPPED, None, r.status)
                continue
            geom = geometries.get(r.local_fid)
            reason = check_geometry(geom)
            if reason:
                rows[r.local_fid] = ReportRow(r.value, SKIPPED, None, reason)
                continue
            items.append(UploadItem(r.dhis2_uid, r.dhis2_code or "", geom))
            item_fids.append(r.local_fid)
            item_values.append(r.value)

        skipped = len(rows)
        result = {"IMPORTED": 0, "UPDATED": 0, "IGNORED": 0, "SKIPPED": skipped, DRY_RUN: dry_run}
        if not items:
            feedback.pushInfo("Nothing to upload: 0 matched features passed the checks")
        elif dry_run:
            # DHIS2 2.43's server-side dryRun=true still writes the geometry, so
            # a dry run never POSTs: it checks update access instead.
            with common.dhis2_errors():
                access = fetch_update_access(client, [i.uid for i in items])
            would = 0
            for fid, value, item in zip(item_fids, item_values, items):
                if access.get(item.uid):
                    rows[fid] = ReportRow(value, WOULD_UPDATE, None, None)
                    would += 1
                else:
                    rows[fid] = ReportRow(value, NO_ACCESS, None, NO_ACCESS_MESSAGE)
            feedback.pushInfo(
                f"DRY RUN: nothing was sent to DHIS2. {would} org units would be updated, "
                f"{len(items) - would} without update access, {skipped} skipped. "
                "Checks done locally (DHIS2 2.43's own dry run writes data, so it is not used)."
            )
        else:
            body = build_feature_collection(items)
            feedback.pushInfo(f"Sending {len(items)} geometries ({len(body) / 1e6:.1f} MB)")
            with common.dhis2_errors():
                response = client.post_geojson(
                    "/api/organisationUnits/geometry",
                    [("geoJsonId", "true"), ("dryRun", "false")],
                    body,
                )
            summary = parse_import_report(response, item_values)
            for fid, row in zip(item_fids, summary.rows):
                rows[fid] = row
            for message in summary.global_conflicts:
                feedback.reportError(message)
            result.update(IMPORTED=summary.imported, UPDATED=summary.updated, IGNORED=summary.ignored)
            feedback.pushInfo(
                f"Geometry WRITTEN to DHIS2: {summary.updated} updated, "
                f"{summary.imported} imported, {summary.ignored} ignored"
            )

        fields = QgsFields()
        for name in ("match_value", "result", "error_code", "message"):
            fields.append(common.field(name, "str"))
        sink, dest = self.parameterAsSink(
            parameters, OUTPUT, context, fields, QgsWkbTypes.NoGeometry, QgsCoordinateReferenceSystem()
        )
        for lf in local:
            row = rows.get(lf.fid)
            if row is None:
                continue
            f = QgsFeature(fields)
            f.setAttributes([row.value, row.result, row.error_code, row.message])
            sink.addFeature(f, QgsFeatureSink.FastInsert)
        result[OUTPUT] = dest
        return result
