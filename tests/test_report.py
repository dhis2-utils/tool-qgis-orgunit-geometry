from dhis2_geometry.report import parse_import_report

REPORT = {
    "status": "WARNING",
    "importCount": {"imported": 0, "updated": 1, "ignored": 2, "deleted": 0},
    "conflicts": [
        {"errorCode": "E7710", "value": "Not allowed to update", "property": "", "indexes": [0, 2]}
    ],
}


def test_merged_conflict_indexes():
    summary = parse_import_report(REPORT, ["A", "B", "C"])
    assert [(r.value, r.result, r.error_code) for r in summary.rows] == [
        ("A", "conflict", "E7710"),
        ("B", "ok", None),
        ("C", "conflict", "E7710"),
    ]
    assert summary.rows[0].message == "Not allowed to update"
    assert (summary.imported, summary.updated, summary.ignored, summary.deleted) == (0, 1, 2, 0)
    assert summary.status == "WARNING"
    assert summary.global_conflicts == []


def test_envelope_and_bare_equivalent():
    envelope = {"httpStatus": "OK", "status": "OK", "response": REPORT}
    assert parse_import_report(envelope, ["A", "B", "C"]) == parse_import_report(REPORT, ["A", "B", "C"])


def test_global_conflict():
    report = {
        "status": "ERROR",
        "importCount": {"imported": 0, "updated": 0, "ignored": 0, "deleted": 0},
        "conflicts": [{"errorCode": "E7701", "value": "No list of features found"}],
    }
    summary = parse_import_report(report, ["A"])
    assert summary.global_conflicts == ["E7701: No list of features found"]
    assert [(r.result, r.message) for r in summary.rows] == [
        ("unknown", "DHIS2 reported an error for the whole import; see the log")
    ]


def test_index_out_of_range_is_global():
    report = dict(REPORT, conflicts=[{"errorCode": "E7708", "value": "x", "indexes": [7]}])
    summary = parse_import_report(report, ["A"])
    assert summary.global_conflicts == ["E7708: x (feature index 7)"]


def test_counts_not_matching_sent_features_is_unknown():
    report = {"status": "OK", "importCount": {"imported": 0, "updated": 1, "ignored": 0, "deleted": 0},
              "conflicts": []}
    summary = parse_import_report(report, ["A", "B"])
    assert [r.result for r in summary.rows] == ["unknown", "unknown"]
