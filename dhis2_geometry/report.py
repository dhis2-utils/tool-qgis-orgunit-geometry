"""Turn DHIS2's GeoJsonImportReport into one row per uploaded code."""

from dataclasses import dataclass, field
from typing import Optional

OK = "ok"
CONFLICT = "conflict"
SKIPPED = "skipped"


@dataclass(frozen=True)
class ReportRow:
    code: str
    result: str
    error_code: Optional[str]
    message: Optional[str]


@dataclass
class ImportSummary:
    status: str
    imported: int
    updated: int
    ignored: int
    deleted: int
    rows: list = field(default_factory=list)
    global_conflicts: list = field(default_factory=list)


def parse_import_report(response: dict, sent_codes: list) -> ImportSummary:
    """`indexes` in a conflict are positions in the uploaded FeatureCollection;
    DHIS2 merges identical conflicts, so one conflict may list many indexes."""
    report = response.get("response", response) if isinstance(response, dict) else {}
    counts = report.get("importCount") or {}
    hits: dict = {}
    global_conflicts = []
    for conflict in report.get("conflicts") or []:
        code = conflict.get("errorCode")
        value = conflict.get("value")
        indexes = conflict.get("indexes") or []
        if not indexes:
            global_conflicts.append(f"{code}: {value}")
        for i in indexes:
            if 0 <= i < len(sent_codes):
                hits.setdefault(i, (code, value))
            else:
                global_conflicts.append(f"{code}: {value} (feature index {i})")
    rows = []
    for i, sent in enumerate(sent_codes):
        if i in hits:
            rows.append(ReportRow(sent, CONFLICT, hits[i][0], hits[i][1]))
        else:
            rows.append(ReportRow(sent, OK, None, None))
    return ImportSummary(
        status=str(report.get("status", "")),
        imported=int(counts.get("imported", 0)),
        updated=int(counts.get("updated", 0)),
        ignored=int(counts.get("ignored", 0)),
        deleted=int(counts.get("deleted", 0)),
        rows=rows,
        global_conflicts=global_conflicts,
    )
