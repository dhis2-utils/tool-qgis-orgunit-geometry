"""Identifier normalisation and local-vs-DHIS2 comparison (by code or UID)."""

import re
from dataclasses import dataclass
from typing import Optional

from qgis.PyQt.QtCore import QVariant

MATCHED = "matched"
ONLY_LOCAL = "only_local"
OTHER_LEVEL = "other_level"
ONLY_DHIS2 = "only_dhis2"
DUPLICATE_LOCAL = "duplicate_local"
NO_CODE = "no_code"

UID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9]{10}$")


def looks_like_uid(value) -> bool:
    return isinstance(value, str) and bool(UID_PATTERN.match(value))


@dataclass(frozen=True)
class LocalFeature:
    fid: int
    value: Optional[str]


@dataclass(frozen=True)
class RemoteUnit:
    uid: str
    code: str
    name: str
    level: int


@dataclass(frozen=True)
class CompareRow:
    value: Optional[str]
    status: str
    local_fid: Optional[int]
    dhis2_uid: Optional[str]
    dhis2_code: Optional[str]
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


def compare(local: list, remote: list, level: int, key: str = "code") -> list:
    """Classify each local feature against DHIS2 units.

    `key` is the RemoteUnit attribute the local values hold ("code" or
    "uid"). `remote` holds all units at the target level plus any unit at
    another level whose identifier appears locally."""
    at_level = {getattr(u, key): u for u in remote if u.level == level}
    elsewhere = {getattr(u, key): u for u in remote if u.level != level}
    counts: dict = {}
    for f in local:
        if f.value is not None:
            counts[f.value] = counts.get(f.value, 0) + 1

    def row(value, status, fid, unit):
        if unit is None:
            return CompareRow(value, status, fid, None, None, None, None)
        return CompareRow(value, status, fid, unit.uid, unit.code, unit.name, unit.level)

    rows = []
    for f in local:
        if f.value is None:
            rows.append(row(None, NO_CODE, f.fid, None))
            continue
        unit = at_level.get(f.value) or elsewhere.get(f.value)
        if counts[f.value] > 1:
            status = DUPLICATE_LOCAL
        elif f.value in at_level:
            status = MATCHED
        elif f.value in elsewhere:
            status = OTHER_LEVEL
        else:
            status = ONLY_LOCAL
        rows.append(row(f.value, status, f.fid, unit))

    for value in sorted(v for v in at_level if v not in counts):
        rows.append(row(value, ONLY_DHIS2, None, at_level[value]))
    return rows
