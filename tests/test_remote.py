from qgis.core import QgsFeature, QgsVectorLayer

from dhis2_geometry.client import Dhis2Client
from dhis2_geometry.codes import MATCHED, OTHER_LEVEL, LocalFeature
from dhis2_geometry.remote import (
    compare_with_dhis2,
    fetch_level_units,
    fetch_units_by,
    read_local_features,
)
from tests.conftest import FakeTransport

OU = "/api/organisationUnits"


def unit(uid, code, level, name=None):
    return {"id": uid, "code": code, "name": name or uid, "level": level}


def make_client(handler):
    fake = FakeTransport({("GET", OU): handler})
    return Dhis2Client("https://x", "ApiToken t", fake), fake


def test_level_request_params_and_parent_filter():
    client, fake = make_client(lambda c: (200, {"organisationUnits": [unit("u1", "A", 3)]}))
    units = fetch_level_units(client, 3, ["ImspTQPwCqd"])
    call = fake.calls[0]
    assert call.param("level") == ["3"]
    assert call.param("paging") == ["false"]
    assert call.param("fields") == ["id,code,name,level"]
    assert call.param("filter") == ["path:like:/ImspTQPwCqd"]
    assert [u.code for u in units] == ["A"]


def test_level_two_parents_two_requests_deduplicated():
    client, fake = make_client(lambda c: (200, {"organisationUnits": [unit("u1", "A", 3)]}))
    units = fetch_level_units(client, 3, ["P1", "P2"])
    assert len(fake.calls) == 2
    assert [u.uid for u in units] == ["u1"]


def test_level_drops_units_without_code():
    client, _ = make_client(lambda c: (200, {"organisationUnits": [{"id": "u1", "name": "x", "level": 3}]}))
    assert fetch_level_units(client, 3, []) == []


def handler_level_and_codes(call):
    if call.param("level"):
        return 200, {"organisationUnits": [unit("uA", "A", 3)]}
    return 200, {"organisationUnits": [unit("uC", "C", 2)]}


def test_other_level_lookup_only_for_missing():
    client, fake = make_client(handler_level_and_codes)
    rows = compare_with_dhis2(client, [LocalFeature(1, "A"), LocalFeature(2, "C")], 3, [])
    by_code_calls = [c for c in fake.calls if not c.param("level")]
    assert len(by_code_calls) == 1
    assert by_code_calls[0].param("filter") == ["code:in:[C]"]
    assert {r.value: r.status for r in rows} == {"A": MATCHED, "C": OTHER_LEVEL}


def test_by_code_batches_of_100():
    client, fake = make_client(lambda c: (200, {"organisationUnits": []}))
    fetch_units_by(client, "code", {f"C{i}" for i in range(250)})
    assert len(fake.calls) == 3


def test_by_code_awkward_codes_queried_singly():
    client, fake = make_client(lambda c: (200, {"organisationUnits": []}))
    fetch_units_by(client, "code", {"A,B", "X]"})
    assert sorted(c.param("filter")[0] for c in fake.calls) == ["code:eq:A,B", "code:eq:X]"]


def test_read_local_numeric_field():
    layer = QgsVectorLayer("Polygon?crs=EPSG:4326&field=CODE:double", "t", "memory")
    feats = []
    for value in (1234.0, None, 12.5):
        f = QgsFeature(layer.fields())
        f.setAttribute("CODE", value)
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    local = read_local_features(layer, "CODE", selected_only=False)
    assert [lf.value for lf in local] == ["1234", None, None]


def test_read_local_selected_only():
    layer = QgsVectorLayer("Polygon?crs=EPSG:4326&field=CODE:string", "t", "memory")
    feats = []
    for value in ("A", "B"):
        f = QgsFeature(layer.fields())
        f.setAttribute("CODE", value)
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    first = next(layer.getFeatures())
    layer.selectByIds([first.id()])
    assert [lf.value for lf in read_local_features(layer, "CODE", selected_only=True)] == ["A"]
    layer.removeSelection()
    assert read_local_features(layer, "CODE", selected_only=True) == []


def test_compare_by_uid_looks_up_missing_ids():
    def handler(call):
        if call.param("level"):
            return 200, {"organisationUnits": [unit("uA", "A", 3)]}
        return 200, {"organisationUnits": [unit("uC", "C", 2)]}

    client, fake = make_client(handler)
    rows = compare_with_dhis2(
        client, [LocalFeature(1, "uA"), LocalFeature(2, "uC")], 3, [], match_by="uid"
    )
    by_id_calls = [c for c in fake.calls if not c.param("level")]
    assert [c.param("filter") for c in by_id_calls] == [["id:in:[uC]"]]
    assert {r.value: r.status for r in rows} == {"uA": MATCHED, "uC": OTHER_LEVEL}
