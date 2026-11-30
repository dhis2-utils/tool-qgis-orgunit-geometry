from collections import Counter

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterField,
    QgsProcessingParameterVectorLayer,
    QgsWkbTypes,
)

from ..codes import DUPLICATE_LOCAL, MATCHED, NO_CODE, ONLY_DHIS2, ONLY_LOCAL, OTHER_LEVEL
from ..remote import compare_with_dhis2, read_local_features
from . import common

INPUT = "INPUT"
CODE_FIELD = "CODE_FIELD"
SELECTED_ONLY = "SELECTED_ONLY"
OUTPUT = "OUTPUT"

STATUS_ORDER = (MATCHED, ONLY_LOCAL, OTHER_LEVEL, DUPLICATE_LOCAL, NO_CODE, ONLY_DHIS2)


def add_layer_params(alg):
    alg.addParameter(
        QgsProcessingParameterVectorLayer(INPUT, "Layer with new geometry", [QgsProcessing.TypeVectorAnyGeometry])
    )
    alg.addParameter(
        QgsProcessingParameterField(CODE_FIELD, "Field holding the DHIS2 org unit code", parentLayerParameterName=INPUT)
    )
    alg.addParameter(QgsProcessingParameterBoolean(SELECTED_ONLY, "Selected features only", False))


def log_status_counts(rows, feedback):
    counts = Counter(r.status for r in rows)
    for status in STATUS_ORDER:
        feedback.pushInfo(f"{status}: {counts.get(status, 0)}")


class CompareCodesAlgorithm(QgsProcessingAlgorithm):
    def name(self):
        return "comparecodes"

    def displayName(self):  # noqa: N802
        return "Compare codes"

    def shortHelpString(self):  # noqa: N802
        return (
            "Compares the code field of a local layer with DHIS2 org units at a level. "
            "Statuses: matched (will be uploaded), only_local, other_level (code belongs to "
            "a unit at another level; never uploaded), duplicate_local, no_code, only_dhis2 "
            "(geometry stays unchanged)."
        )

    def createInstance(self):  # noqa: N802
        return CompareCodesAlgorithm()

    def initAlgorithm(self, config=None):  # noqa: N802
        common.add_connection_params(self)
        add_layer_params(self)
        common.add_scope_params(self)
        self.addParameter(QgsProcessingParameterFeatureSink(OUTPUT, "Comparison", QgsProcessing.TypeVector))

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        client = common.make_client(self, parameters, context, feedback)
        layer = self.parameterAsVectorLayer(parameters, INPUT, context)
        code_field = self.parameterAsString(parameters, CODE_FIELD, context)
        selected = self.parameterAsBool(parameters, SELECTED_ONLY, context)
        level, parents = common.scope(self, parameters, context, client)

        local = read_local_features(layer, code_field, selected)
        with common.dhis2_errors():
            rows = compare_with_dhis2(client, local, level, parents)

        fields = QgsFields()
        for name, kind in (("code", "str"), ("status", "str"), ("local_fid", "int"),
                           ("dhis2_uid", "str"), ("dhis2_name", "str"), ("dhis2_level", "int")):
            fields.append(common.field(name, kind))
        sink, dest = self.parameterAsSink(
            parameters, OUTPUT, context, fields, QgsWkbTypes.NoGeometry, QgsCoordinateReferenceSystem()
        )
        for r in rows:
            f = QgsFeature(fields)
            f.setAttributes([r.code, r.status, r.local_fid, r.dhis2_uid, r.dhis2_name, r.dhis2_level])
            sink.addFeature(f, QgsFeatureSink.FastInsert)
        log_status_counts(rows, feedback)
        return {OUTPUT: dest}
