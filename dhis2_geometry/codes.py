"""Org unit code normalisation and local-vs-DHIS2 comparison."""

from dataclasses import dataclass
from typing import Optional

from qgis.PyQt.QtCore import QVariant

MATCHED = "matched"
ONLY_LOCAL = "only_local"
OTHER_LEVEL = "other_level"
ONLY_DHIS2 = "only_dhis2"
DUPLICATE_LOCAL = "duplicate_local"
NO_CODE = "no_code"


@dataclass(frozen=True)
class LocalFeature:
    fid: int
    code: Optional[str]


@dataclass(frozen=True)
class RemoteUnit:
    uid: str
    code: str
    name: str
    level: int


@dataclass(frozen=True)
class CompareRow:
    code: Optional[str]
    status: str
    local_fid: Optional[int]
    dhis2_uid: Optional[str]
    dhis2_name: Optional[str]
    dhis2_level: Optional[int]


def normalize_code(value) -> Optional[str]:
    """Turn a layer attribute value into a DHIS2 code string, or None.

    Integral floats lose their '.0' (shapefile numeric fields); strings are
    trimmed; case is kept (DHIS2 codes are case-sensitive)."""
    if value is None:
        return None
    if isinstance(value, QVariant):
        if value.isNull():
            return None
        value = value.value()
    if isinstance(value, bool):
        raise ValueError(f"not a code: {value!r}")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(f"code {value!r} is not a whole number")
        return str(int(value))
    text = str(value).strip()
    return text or None


def compare(local: list, remote: list, level: int) -> list:
    """Classify each local feature against DHIS2 units.

    `remote` holds all units at the target level plus any unit at another
    level whose code appears locally."""
    at_level = {u.code: u for u in remote if u.level == level}
    elsewhere = {u.code: u for u in remote if u.level != level}
    counts: dict = {}
    for f in local:
        if f.code is not None:
            counts[f.code] = counts.get(f.code, 0) + 1

    rows = []
    for f in local:
        if f.code is None:
            rows.append(CompareRow(None, NO_CODE, f.fid, None, None, None))
            continue
        unit = at_level.get(f.code) or elsewhere.get(f.code)
        uid, name, lvl = (unit.uid, unit.name, unit.level) if unit else (None, None, None)
        if counts[f.code] > 1:
            status = DUPLICATE_LOCAL
        elif f.code in at_level:
            status = MATCHED
        elif f.code in elsewhere:
            status = OTHER_LEVEL
        else:
            status = ONLY_LOCAL
        rows.append(CompareRow(f.code, status, f.fid, uid, name, lvl))

    for code in sorted(c for c in at_level if c not in counts):
        u = at_level[code]
        rows.append(CompareRow(code, ONLY_DHIS2, None, u.uid, u.name, u.level))
    return rows
