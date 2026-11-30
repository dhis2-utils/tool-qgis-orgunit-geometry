"""Processing tool: Prepare geometry for upload."""

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputBoolean,
    QgsProcessingOutputNumber,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterNumber,
    QgsProcessingParameterVectorLayer,
    QgsProcessingUtils,
    QgsWkbTypes,
)

from qgis.PyQt.QtCore import QVariant

from ..prepare.pipeline import PrepareCancelled, measure_input, prepare_geometries
from ..prepare.simplify import grass_available, simplify
from . import common

INPUT = "INPUT"
DETAIL = "DETAIL"
CUSTOM_TOLERANCE_M = "CUSTOM_TOLERANCE_M"
DECIMALS = "DECIMALS"
COMPARE_LEVELS = "COMPARE_LEVELS"
OUTPUT = "OUTPUT"
REPORT = "REPORT"
LEVELS = "LEVELS"

DETAIL_OPTIONS = ["Off", "Light (~20 m)", "Standard (~50 m)", "Strong (~100 m)", "Custom"]
LEVEL_PRESETS = [("Off", 0.0), ("Light", 20.0), ("Standard", 50.0), ("Strong", 100.0)]
DECIMAL_OPTIONS = ["Auto", "4", "5", "6", "7", "8"]
TARGET_CRS = "EPSG:4326"
GRASS_MISSING = (
    "GRASS is not available, so the layer was not simplified. "
    "Install GRASS (Ubuntu: qgis-plugin-grass) to simplify."
)
NUMBER_OUTPUTS = [
    "RECOMMENDED_DECIMALS", "USED_DECIMALS", "TOLERANCE_M", "FEATURES_IN", "FEATURES_OUT",
    "VERTICES_IN", "VERTICES_OUT", "PARTS_IN", "PARTS_OUT", "AREA_CHANGE_PCT", "MAX_SHIFT_M",
    "SIZE_IN_KB", "SIZE_OUT_KB", "SIZE_OUT_GZIP_KB", "INVALID_IN", "INVALID_OUT",
    "INVALID_SERVED_IN", "OVERLAPS_IN", "OVERLAPS_OUT", "GAPS_IN", "GAPS_OUT", "TOPOLOGY_ERRORS",
]
REPORT_METRICS = [
    ("vertices_in", "int"), ("vertices_out", "int"), ("parts_in", "int"), ("parts_out", "int"),
    ("area_change_pct", "double"), ("max_shift_m", "double"), ("valid_in", "bool"),
    ("valid_out", "bool"), ("valid_served_out", "bool"), ("repaired", "bool"),
    ("decimals", "int"), ("note", "str"),
]
LEVEL_FIELDS = [
    ("level", "str"), ("tolerance_m", "double"), ("decimals", "int"), ("vertices", "int"),
    ("size_kb", "double"), ("size_gzip_kb", "double"), ("max_shift_m", "double"),
    ("area_change_pct", "double"), ("invalid", "int"), ("overlaps_new", "int"),
    ("gaps_new", "int"), ("parts_lost", "int"), ("chosen", "bool"),
]


def _kb(n: int) -> float:
    return round(n / 1024.0, 1)


class PrepareGeometryAlgorithm(QgsProcessingAlgorithm):
    def name(self):
        return "preparegeometry"

    def displayName(self):  # noqa: N802
        return "Prepare geometry for upload"

    def shortHelpString(self):  # noqa: N802
        return (
            "Prepares a whole boundary layer for upload and writes a prepared copy (your layer is "
            "never changed): reprojects to EPSG:4326, repairs invalid polygons, optionally "
            "simplifies with shared borders kept shared (GRASS v.generalize), rounds to the "
            "recommended number of decimals and checks that every polygon stays valid when DHIS2 "
            "serves it. The report and the levels table show what each detail level costs: "
            "points, download size, largest shift, and new overlaps or gaps. Then use Compare "
            "codes and Upload geometry (dry run first)."
        )

    def createInstance(self):  # noqa: N802
        return PrepareGeometryAlgorithm()

    def initAlgorithm(self, config=None):  # noqa: N802
        self.addParameter(
            QgsProcessingParameterVectorLayer(INPUT, "Boundary layer", [QgsProcessing.TypeVectorPolygon])
        )
        self.addParameter(QgsProcessingParameterEnum(DETAIL, "Detail level (simplification)", DETAIL_OPTIONS, defaultValue=0))
        self.addParameter(
            QgsProcessingParameterNumber(
                CUSTOM_TOLERANCE_M, "Custom simplification tolerance (metres)",
                QgsProcessingParameterNumber.Double, defaultValue=50, minValue=0,
            )
        )
        self.addParameter(QgsProcessingParameterEnum(DECIMALS, "Decimals", DECIMAL_OPTIONS, defaultValue=0))
        self.addParameter(QgsProcessingParameterBoolean(COMPARE_LEVELS, "Compare detail levels", True))
        self.addParameter(QgsProcessingParameterFeatureSink(OUTPUT, "Prepared layer"))
        self.addParameter(QgsProcessingParameterFeatureSink(REPORT, "Preparation report", QgsProcessing.TypeVector))
        self.addParameter(
            QgsProcessingParameterFeatureSink(LEVELS, "Detail levels compared", QgsProcessing.TypeVector, optional=True)
        )
        for key in NUMBER_OUTPUTS:
            self.addOutput(QgsProcessingOutputNumber(key, key.replace("_", " ").capitalize()))
        self.addOutput(QgsProcessingOutputBoolean("SIMPLIFIED", "Simplified"))

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        import processing

        layer = self.parameterAsVectorLayer(parameters, INPUT, context)
        if layer.crs().authid() != TARGET_CRS:
            feedback.pushInfo(f"Reprojecting from {layer.crs().authid() or 'unknown CRS'} to {TARGET_CRS}")
            reprojected = processing.run(
                "native:reprojectlayer",
                {"INPUT": layer, "TARGET_CRS": TARGET_CRS, "OUTPUT": "memory:"},
                context=context, feedback=feedback, is_child_algorithm=True,
            )["OUTPUT"]
            layer = reprojected if not isinstance(reprojected, str) else QgsProcessingUtils.mapLayerFromString(reprojected, context)

        features = list(layer.getFeatures())
        geoms = {f.id(): f.geometry() for f in features}
        latitude = layer.extent().center().y()

        detail = self.parameterAsEnum(parameters, DETAIL, context)
        custom = self.parameterAsDouble(parameters, CUSTOM_TOLERANCE_M, context)
        tolerance_m = custom if detail == 4 else ([p[1] for p in LEVEL_PRESETS] + [custom])[detail]
        level_name = "Custom" if detail == 4 else LEVEL_PRESETS[detail][0]
        decimals_choice = self.parameterAsEnum(parameters, DECIMALS, context)
        decimals = None if decimals_choice == 0 else int(DECIMAL_OPTIONS[decimals_choice])

        has_grass = grass_available()
        simplify_fn = (lambda g, t: simplify(g, t, context, feedback)) if has_grass else None
        if tolerance_m > 0 and not has_grass:
            feedback.pushWarning(GRASS_MISSING)

        feedback.pushInfo("Measuring the input layer")
        baseline = measure_input(geoms)

        def progress(fraction):
            feedback.setProgress(100.0 * fraction)
            return not feedback.isCanceled()

        try:
            rows, summary = prepare_geometries(
                geoms, tolerance_m, decimals, latitude, simplify_fn=simplify_fn, baseline=baseline, progress=progress
            )
        except PrepareCancelled as exc:
            raise QgsProcessingException("Cancelled.") from exc
        for warning in summary.warnings:
            feedback.pushWarning(warning)

        crs = QgsCoordinateReferenceSystem(TARGET_CRS)
        out_sink, out_dest = self.parameterAsSink(parameters, OUTPUT, context, layer.fields(), QgsWkbTypes.MultiPolygon, crs)
        by_key = {r.key: r for r in rows}
        for f in features:
            o = QgsFeature(layer.fields())
            o.setAttributes(f.attributes())
            o.setGeometry(by_key[f.id()].geometry)
            out_sink.addFeature(o, QgsFeatureSink.FastInsert)

        names = layer.fields().names()
        id_fields = [n for n in names if n.lower() in ("uid", "code", "name")]
        first_text = [fd.name() for fd in layer.fields() if fd.type() == QVariant.String][:1]
        id_fields += [n for n in first_text if n not in id_fields]
        report_fields = QgsFields()
        report_fields.append(common.field("feature_id", "int"))
        for n in id_fields:
            report_fields.append(layer.fields().field(n))
        for n, kind in REPORT_METRICS:
            report_fields.append(common.field(n, kind))
        rep_sink, rep_dest = self.parameterAsSink(
            parameters, REPORT, context, report_fields, QgsWkbTypes.NoGeometry, QgsCoordinateReferenceSystem()
        )
        for f in features:
            r = by_key[f.id()]
            row = QgsFeature(report_fields)
            row.setAttributes(
                [f.id()] + [f[n] for n in id_fields]
                + [r.vertices_in, r.vertices_out, r.parts_in, r.parts_out, round(r.area_change_pct, 4),
                   round(r.max_shift_m, 1), r.valid_in, r.valid_out, r.valid_served_out, r.repaired,
                   r.decimals, r.note]
            )
            rep_sink.addFeature(row, QgsFeatureSink.FastInsert)

        result = {OUTPUT: out_dest, REPORT: rep_dest}

        level_fields = QgsFields()
        for n, kind in LEVEL_FIELDS:
            level_fields.append(common.field(n, kind))
        lev_sink, lev_dest = self.parameterAsSink(
            parameters, LEVELS, context, level_fields, QgsWkbTypes.NoGeometry, QgsCoordinateReferenceSystem()
        )
        if lev_sink is not None:
            presets = list(LEVEL_PRESETS) if has_grass else [LEVEL_PRESETS[0]]
            if detail == 4 and has_grass:
                presets.append(("Custom", tolerance_m))
            if not self.parameterAsBool(parameters, COMPARE_LEVELS, context):
                presets = [p for p in presets if p[0] == level_name]
            for name, tol in presets:
                if feedback.isCanceled():
                    break
                chosen = name == level_name
                try:
                    s = summary if chosen else prepare_geometries(
                        geoms, tol, None, latitude, simplify_fn=simplify_fn, baseline=baseline, progress=progress
                    )[1]
                except PrepareCancelled as exc:
                    raise QgsProcessingException("Cancelled.") from exc
                row = QgsFeature(level_fields)
                row.setAttributes([
                    name, tol, s.used_decimals, s.vertices_out, _kb(s.size_out[0]), _kb(s.size_out[1]),
                    round(s.max_shift_m, 1), round(s.area_change_pct, 4), s.invalid_out,
                    s.topology.overlaps_out_new, s.topology.gaps_out_new,
                    max(0, s.parts_in - s.parts_out), chosen,
                ])
                lev_sink.addFeature(row, QgsFeatureSink.FastInsert)
            result[LEVELS] = lev_dest

        t = summary.topology
        result.update({
            "RECOMMENDED_DECIMALS": summary.recommended_decimals, "USED_DECIMALS": summary.used_decimals,
            "TOLERANCE_M": tolerance_m, "FEATURES_IN": len(features), "FEATURES_OUT": len(rows),
            "VERTICES_IN": summary.vertices_in, "VERTICES_OUT": summary.vertices_out,
            "PARTS_IN": summary.parts_in, "PARTS_OUT": summary.parts_out,
            "AREA_CHANGE_PCT": summary.area_change_pct, "MAX_SHIFT_M": summary.max_shift_m,
            "SIZE_IN_KB": _kb(summary.size_in[0]), "SIZE_OUT_KB": _kb(summary.size_out[0]),
            "SIZE_OUT_GZIP_KB": _kb(summary.size_out[1]), "INVALID_IN": summary.invalid_in,
            "INVALID_OUT": summary.invalid_out, "INVALID_SERVED_IN": summary.invalid_served_in,
            "OVERLAPS_IN": t.overlaps_in, "OVERLAPS_OUT": t.overlaps_out_new,
            "GAPS_IN": t.gaps_in, "GAPS_OUT": t.gaps_out_new, "TOPOLOGY_ERRORS": t.errors,
            "SIMPLIFIED": summary.simplified,
        })
        feedback.pushInfo(
            f"{level_name}: {summary.vertices_in:,} → {summary.vertices_out:,} points, download about "
            f"{_kb(summary.size_in[1]):g} → {_kb(summary.size_out[1]):g} KB (gzip), {summary.used_decimals} "
            f"decimals, {summary.invalid_out} invalid, {t.overlaps_out_new} new overlaps, "
            f"{t.gaps_out_new} new gaps, largest shift {summary.max_shift_m:.0f} m."
        )
        if summary.invalid_out:
            feedback.pushWarning(f"{summary.invalid_out} features are still invalid: see the note column in the report.")
        return result
