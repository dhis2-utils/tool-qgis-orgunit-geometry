import pytest
from qgis.core import NULL

from dhis2_geometry.codes import (
    DUPLICATE_LOCAL,
    MATCHED,
    NO_CODE,
    ONLY_DHIS2,
    ONLY_LOCAL,
    OTHER_LEVEL,
    LocalFeature,
    RemoteUnit,
    compare,
    normalize_code,
)


def test_normalize_float_integral():
    assert normalize_code(1234.0) == "1234"
    assert normalize_code(1234) == "1234"
    assert normalize_code(" AB01 ") == "AB01"
    assert normalize_code("") is None
    assert normalize_code("   ") is None
    assert normalize_code(None) is None
    assert normalize_code(NULL) is None
    with pytest.raises(ValueError):
        normalize_code(12.5)


def test_compare_statuses():
    local = [
        LocalFeature(1, "A"),
        LocalFeature(2, "B"),
        LocalFeature(3, "C"),
        LocalFeature(4, "D"),
        LocalFeature(5, "D"),
        LocalFeature(6, None),
    ]
    remote = [
        RemoteUnit("uidA", "A", "Alpha", 3),
        RemoteUnit("uidE", "E", "Echo", 3),
        RemoteUnit("uidC", "C", "Charlie district", 2),
    ]
    rows = compare(local, remote, level=3)
    by_fid = {r.local_fid: r for r in rows if r.local_fid is not None}

    assert by_fid[1].status == MATCHED
    assert (by_fid[1].dhis2_uid, by_fid[1].dhis2_code, by_fid[1].dhis2_name, by_fid[1].dhis2_level) == (
        "uidA", "A", "Alpha", 3
    )
    assert by_fid[2].status == ONLY_LOCAL
    assert by_fid[3].status == OTHER_LEVEL
    assert by_fid[3].dhis2_level == 2
    assert by_fid[4].status == DUPLICATE_LOCAL
    assert by_fid[5].status == DUPLICATE_LOCAL
    assert by_fid[6].status == NO_CODE

    only_dhis2 = [r for r in rows if r.status == ONLY_DHIS2]
    assert [(r.value, r.dhis2_uid, r.local_fid) for r in only_dhis2] == [("E", "uidE", None)]
    # local rows first, in input order, then only_dhis2
    assert [r.local_fid for r in rows] == [1, 2, 3, 4, 5, 6, None]


def test_duplicate_local_of_a_dhis2_code_is_not_only_dhis2():
    rows = compare(
        [LocalFeature(1, "A"), LocalFeature(2, "A")], [RemoteUnit("uidA", "A", "Alpha", 3)], level=3
    )
    assert [r.status for r in rows] == [DUPLICATE_LOCAL, DUPLICATE_LOCAL]


def test_compare_case_sensitive():
    rows = compare([LocalFeature(1, "ab01")], [RemoteUnit("uid1", "AB01", "x", 3)], level=3)
    assert [r.status for r in rows] == [ONLY_LOCAL, ONLY_DHIS2]


def test_compare_by_uid():
    local = [LocalFeature(1, "uA"), LocalFeature(2, "uC"), LocalFeature(3, "uZ")]
    remote = [
        RemoteUnit("uA", "A", "Alpha", 3),
        RemoteUnit("uC", "C", "Charlie district", 2),
        RemoteUnit("uE", "E", "Echo", 3),
    ]
    rows = compare(local, remote, level=3, key="uid")
    assert [(r.value, r.status, r.dhis2_code) for r in rows] == [
        ("uA", MATCHED, "A"),
        ("uC", OTHER_LEVEL, "C"),
        ("uZ", ONLY_LOCAL, None),
        ("uE", ONLY_DHIS2, "E"),
    ]


def test_looks_like_uid():
    from dhis2_geometry.codes import looks_like_uid

    assert looks_like_uid("ImspTQPwCqd")
    assert not looks_like_uid("OU_197397")
    assert not looks_like_uid("1mspTQPwCqd")
    assert not looks_like_uid(None)
