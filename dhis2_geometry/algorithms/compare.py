from collections import Counter

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureSink,
    QgsFields,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterField,
    QgsProcessingParameterVectorLayer,
    QgsWkbTypes,
)

from ..codes import (
    DUPLICATE_LOCAL,
    MATCHED,
    NO_CODE,
    ONLY_DHIS2,
    ONLY_LOCAL,
    OTHER_LEVEL,
    looks_like_uid,
)
from ..remote import compare_with_dhis2, read_local_features
from . import common

INPUT = "INPUT"
MATCH_FIELD = "MATCH_FIELD"
MATCH_BY = "MATCH_BY"
MATCH_BY_OPTIONS = ["Code", "UID"]
MATCH_BY_KEYS = ["code", "uid"]
SELECTED_ONLY = "SELECTED_ONLY"
OUTPUT = "OUTPUT"

STATUS_ORDER = (MATCHED, ONLY_LOCAL, OTHER_LEVEL, DUPLICATE_LOCAL, NO_CODE, ONLY_DHIS2)


def add_layer_params(alg):
    alg.addParameter(
        QgsProcessingParameterVectorLayer(INPUT, "Layer with new geometry", [QgsProcessing.TypeVectorAnyGeometry])
    )
    alg.addParameter(
        QgsProcessingParameterField(MATCH_FIELD, "Layer field to match on", parentLayerParameterName=INPUT)
    )
    alg.addParameter(
        QgsProcessingParameterEnum(MATCH_BY, "This field holds DHIS2", MATCH_BY_OPTIONS, defaultValue=0)
    )
    alg.addParameter(QgsProcessingParameterBoolean(SELECTED_ONLY, "Selected features only", False))


def read_local(alg, parameters, context, layer):
    """(local features, match_by) for the layer, checking UID values before
    anything is sent to DHIS2."""
    field_name = alg.parameterAsString(parameters, MATCH_FIELD, context)
    match_by = MATCH_BY_KEYS[alg.parameterAsEnum(parameters, MATCH_BY, context)]
    local = read_local_features(layer, field_name, alg.parameterAsBool(parameters, SELECTED_ONLY, context))
    if match_by == "uid":
        bad = [f.value for f in local if f.value is not None and not looks_like_uid(f.value)]
        if bad:
            raise QgsProcessingException(
                f"'{bad[0]}' in field '{field_name}' is not a DHIS2 UID ({len(bad)} values are not). "
                "Set 'This field holds DHIS2' to Code if the field holds codes."
            )
    return local, match_by


def hint_wrong_match(local, rows, match_by, feedback):
    values = [f.value for f in local if f.value is not None]
    if (
        match_by == "code"
        and values
        and not any(r.status == MATCHED for r in rows)
        and all(looks_like_uid(v) for v in values)
    ):
        feedback.pushWarning(
            "Nothing matched, and the match field looks like it holds UIDs. "
            "Set 'This field holds DHIS2' to UID?"
        )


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
            "Compares a field of a local layer (holding DHIS2 codes or UIDs) with DHIS2 org units "
            "at a level. "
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
        layer = self.parameterAsVectorLayer(parameters, INPUT, context)
        local, match_by = read_local(self, parameters, context, layer)
        client = common.make_client(self, parameters, context, feedback)
        level, parents = common.scope(self, parameters, context, client)

        with common.dhis2_errors():
            rows = compare_with_dhis2(client, local, level, parents, match_by)

        fields = QgsFields()
        for name, kind in (("match_value", "str"), ("status", "str"), ("local_fid", "int"),
                           ("dhis2_uid", "str"), ("dhis2_code", "str"), ("dhis2_name", "str"),
                           ("dhis2_level", "int")):
            fields.append(common.field(name, kind))
        sink, dest = self.parameterAsSink(
            parameters, OUTPUT, context, fields, QgsWkbTypes.NoGeometry, QgsCoordinateReferenceSystem()
        )
        for r in rows:
            f = QgsFeature(fields)
            f.setAttributes(
                [r.value, r.status, r.local_fid, r.dhis2_uid, r.dhis2_code, r.dhis2_name, r.dhis2_level]
            )
            sink.addFeature(f, QgsFeatureSink.FastInsert)
        log_status_counts(rows, feedback)
        hint_wrong_match(local, rows, match_by, feedback)
        return {OUTPUT: dest}
