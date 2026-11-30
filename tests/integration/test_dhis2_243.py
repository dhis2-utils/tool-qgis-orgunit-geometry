"""End-to-end test against a disposable DHIS2 2.43 (Sierra Leone demo).

Run with DHIS2_URL and DHIS2_PAT set:  scripts/test.sh -m integration -v
It writes one chiefdom geometry; never point it at a shared or production server."""

import os

import pytest
from qgis.core import (
    QgsApplication,
    QgsFeatureRequest,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProcessingUtils,
    QgsVectorLayer,
)

from dhis2_geometry.algorithms import common
from dhis2_geometry.provider import Dhis2Provider
from tests.conftest import make_authcfg

URL = os.environ.get("DHIS2_URL")
PAT = os.environ.get("DHIS2_PAT")
LEVEL = 3  # chiefdoms in the Sierra Leone demo

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not (URL and PAT), reason="DHIS2_URL and DHIS2_PAT not set"),
]


@pytest.fixture(scope="module")
def setup(qgis_app, auth_manager):
    common.TRANSPORT_OVERRIDE = None
    registry = QgsApplication.processingRegistry()
    provider = Dhis2Provider()
    registry.addProvider(provider)
    cfg = make_authcfg(auth_manager, "APIHeader", {"Authorization": f"ApiToken {PAT}"})
    yield cfg
    registry.removeProvider(provider)


def run(alg, params):
    import processing

    context = QgsProcessingContext()
    feedback = QgsProcessingFeedback()
    result = processing.run(f"dhis2:{alg}", params, context=context, feedback=feedback)

    def layer(key):
        value = result[key]
        if isinstance(value, QgsVectorLayer):
            return value
        return QgsProcessingUtils.mapLayerFromString(value, context)

    return result, layer


def download(cfg, parent=""):
    _, layer = run(
        "downloadorgunits",
        {"DHIS2_URL": URL, "AUTHCFG": cfg, "LEVEL": LEVEL, "PARENT": parent,
         "INCLUDE_EMPTY": False, "OUTPUT": "TEMPORARY_OUTPUT", "OUTPUT_POINTS": "TEMPORARY_OUTPUT"},
    )
    return layer("OUTPUT")


def test_download_compare_dry_run_and_write(setup):
    cfg = setup
    polys = download(cfg)
    features = list(polys.getFeatures())
    assert len(features) > 100
    assert all(f["uid"] and f["code"] for f in features)

    _, layer = run(
        "comparecodes",
        {"DHIS2_URL": URL, "AUTHCFG": cfg, "INPUT": polys, "MATCH_FIELD": "code", "LEVEL": LEVEL,
         "PARENT": "", "SELECTED_ONLY": False, "OUTPUT": "TEMPORARY_OUTPUT"},
    )
    statuses = {f["status"] for f in layer("OUTPUT").getFeatures()}
    assert statuses == {"matched"}

    # The same layer matched by its uid field.
    _, layer = run(
        "comparecodes",
        {"DHIS2_URL": URL, "AUTHCFG": cfg, "INPUT": polys, "MATCH_FIELD": "uid", "MATCH_BY": 1,
         "LEVEL": LEVEL, "PARENT": "", "SELECTED_ONLY": False, "OUTPUT": "TEMPORARY_OUTPUT"},
    )
    assert {f["status"] for f in layer("OUTPUT").getFeatures()} == {"matched"}

    # Dry run of the whole unchanged layer: every row would update or is
    # skipped locally (some demo polygons are invalid). Nothing is sent.
    result, layer = run(
        "uploadgeometry",
        {"DHIS2_URL": URL, "AUTHCFG": cfg, "INPUT": polys, "MATCH_FIELD": "code", "LEVEL": LEVEL,
         "PARENT": "", "SELECTED_ONLY": False, "DRY_RUN": True, "OUTPUT": "TEMPORARY_OUTPUT"},
    )
    results = [r["result"] for r in layer("OUTPUT").getFeatures()]
    assert set(results) <= {"would_update", "skipped"}
    assert results.count("would_update") > 100

    # Buffer one chiefdom and dry-run it: DHIS2 must be unchanged afterwards.
    target = next(f for f in features if f.geometry().isGeosValid())
    before_area = target.geometry().area()
    polys.startEditing()
    polys.changeGeometry(target.id(), target.geometry().buffer(0.001, 8))
    polys.commitChanges()
    polys.selectByIds([target.id()])
    one = {"DHIS2_URL": URL, "AUTHCFG": cfg, "INPUT": polys, "MATCH_FIELD": "code", "LEVEL": LEVEL,
           "PARENT": "", "SELECTED_ONLY": True, "OUTPUT": "TEMPORARY_OUTPUT"}
    result, layer = run("uploadgeometry", dict(one, DRY_RUN=True))
    assert [r["result"] for r in layer("OUTPUT").getFeatures()] == ["would_update"]
    request = QgsFeatureRequest().setFilterExpression(f"\"uid\" = '{target['uid']}'")
    [unchanged] = list(download(cfg, parent=target["parent"]).getFeatures(request))
    assert unchanged.geometry().area() == pytest.approx(before_area)

    # Real write.
    result, layer = run("uploadgeometry", dict(one, DRY_RUN=False))
    assert [r["result"] for r in layer("OUTPUT").getFeatures()] == ["ok"]
    assert result["UPDATED"] == 1
    [updated] = list(download(cfg, parent=target["parent"]).getFeatures(request))
    assert updated.geometry().area() > before_area


def test_prepare_standard_then_dry_run(setup):
    """Read-only: prepare the downloaded level at Standard detail, then dry-run the upload."""
    cfg = setup
    polys = download(cfg)
    result, layer = run(
        "preparegeometry",
        {"INPUT": polys, "DETAIL": 2, "OUTPUT": "TEMPORARY_OUTPUT", "REPORT": "TEMPORARY_OUTPUT",
         "LEVELS": "TEMPORARY_OUTPUT"},
    )
    assert result["FEATURES_OUT"] == result["FEATURES_IN"]
    assert result["PARTS_OUT"] == result["PARTS_IN"]
    assert result["INVALID_OUT"] == 0
    assert result["OVERLAPS_OUT"] == 0
    assert result["GAPS_OUT"] == 0
    assert result["VERTICES_OUT"] < result["VERTICES_IN"]
    prepared = layer("OUTPUT")

    dry, report = run(
        "uploadgeometry",
        {"DHIS2_URL": URL, "AUTHCFG": cfg, "INPUT": prepared, "MATCH_FIELD": "uid", "MATCH_BY": 1, "LEVEL": LEVEL,
         "PARENT": "", "SELECTED_ONLY": False, "DRY_RUN": True, "OUTPUT": "TEMPORARY_OUTPUT"},
    )
    assert {f["result"] for f in report("OUTPUT").getFeatures()} == {"would_update"}
