"""Fetch DHIS2 org units and compare them with a local layer."""

from .codes import LocalFeature, RemoteUnit, compare, normalize_code

OU_PATH = "/api/organisationUnits"
FIELDS = "id,code,name,level"
CODE_BATCH = 100


def _units(response: dict) -> list:
    units = []
    for ou in response.get("organisationUnits", []):
        code = ou.get("code")
        if not code:
            continue
        units.append(RemoteUnit(ou["id"], code, ou.get("name", ""), int(ou.get("level", 0))))
    return units


def fetch_level_units(client, level: int, parents: list) -> list:
    """All coded units at `level`, optionally only under any of `parents`."""
    base = [("level", level), ("fields", FIELDS), ("paging", "false")]
    if not parents:
        return _units(client.get_json(OU_PATH, base))
    seen = {}
    for parent in parents:
        for u in _units(client.get_json(OU_PATH, base + [("filter", f"path:like:/{parent}")])):
            seen.setdefault(u.uid, u)
    return list(seen.values())


def fetch_units_by_code(client, codes: set) -> list:
    """Units anywhere in the hierarchy with one of `codes`."""
    plain = sorted(c for c in codes if "," not in c and "]" not in c)
    awkward = sorted(c for c in codes if c not in plain)
    base = [("fields", FIELDS), ("paging", "false")]
    units = []
    for i in range(0, len(plain), CODE_BATCH):
        batch = ",".join(plain[i : i + CODE_BATCH])
        units += _units(client.get_json(OU_PATH, base + [("filter", f"code:in:[{batch}]")]))
    for code in awkward:
        units += _units(client.get_json(OU_PATH, base + [("filter", f"code:eq:{code}")]))
    return units


def compare_with_dhis2(client, local: list, level: int, parents: list) -> list:
    at_level = fetch_level_units(client, level, parents)
    known = {u.code for u in at_level}
    missing = {f.code for f in local if f.code is not None and f.code not in known}
    others = [u for u in fetch_units_by_code(client, missing) if u.level != level] if missing else []
    return compare(local, at_level + others, level)


def read_local_features(layer, code_field: str, selected_only: bool) -> list:
    features = layer.getSelectedFeatures() if selected_only else layer.getFeatures()
    out = []
    for f in features:
        try:
            code = normalize_code(f[code_field])
        except ValueError:
            code = None
        out.append(LocalFeature(f.id(), code))
    return out


def fetch_update_access(client, uids: list) -> dict:
    """uid -> whether the current user may update that org unit (the same
    check DHIS2 applies to each feature of a geometry import)."""
    access = {}
    for i in range(0, len(uids), CODE_BATCH):
        batch = ",".join(uids[i : i + CODE_BATCH])
        resp = client.get_json(
            OU_PATH,
            [("filter", f"id:in:[{batch}]"), ("fields", "id,access[update]"), ("paging", "false")],
        )
        for ou in resp.get("organisationUnits", []):
            access[ou["id"]] = bool((ou.get("access") or {}).get("update"))
    return access
