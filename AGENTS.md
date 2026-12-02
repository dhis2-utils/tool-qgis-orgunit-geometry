# DHIS2 Org Unit Geometry - Agent Instructions

## Context

A QGIS Processing plugin (provider id `dhis2`) that downloads, compares, prepares and
uploads DHIS2 organisation unit geometry. Pure PyQGIS, no third-party Python packages.
Targets QGIS 3.44 LTR+ and DHIS2 2.43 only.

## Rules

- Never write to a DHIS2 instance you were not explicitly given as disposable. Production
  and shared servers are read-only for testing. Integration tests write geometry.
- Upload safety is the core feature: keep the client-side dry run as the default (DHIS2 2.43's
  own `dryRun` writes data), never send invalid, empty or non-`matched` geometry, and never
  create, rename, move or delete org units.
- *Prepare geometry for upload* writes a copy; it must never change the input layer.
- Authentication is a personal access token stored in a QGIS auth config (API Header method).
  Do not add other auth methods, and never hardcode URLs or tokens.
- All DHIS2 calls go through `Dhis2Client` (`client.py`). Paths start with a slash
  (`/api/...`); the base URL has its trailing slash stripped.
- No new runtime dependencies: QGIS ships only its own Python, and GRASS is optional
  (simplification falls back gracefully when it is missing).

## Layout

```
dhis2_geometry/
  plugin.py, provider.py      plugin entry point and Processing provider
  algorithms/                 download, compare, prepare, upload (+ common.py helpers)
  client.py, auth.py          HTTP client over QgsNetworkAccessManager, PAT from auth config
  codes.py, remote.py         code/UID matching and DHIS2 lookups
  payload.py, report.py       GeoJSON payload checks and per-org-unit reports
  prepare/                    repair, topology-aware simplification, measurement
tests/                        pytest, run inside the QGIS Docker image
docs/walkthrough/             worked example on the Sierra Leone demo database
```

## Commands

- `scripts/test.sh -q`: unit tests in `qgis/qgis:3.44` (Docker). Extra args go to pytest.
- `DHIS2_URL=... DHIS2_PAT=... scripts/test.sh -m integration -v`: integration tests against a
  disposable DHIS2 2.43 (for example `dhis2/core:2.43.x` with the Sierra Leone demo database).
- `scripts/package.sh`: builds `dist/dhis2_geometry-<version>.zip` (with LICENSE inside).

## Releases

Bump `version=` in `dhis2_geometry/metadata.txt`, add a `## <version>` section to
`CHANGELOG.md`, push tag `v<version>`. The release workflow tests, packages and publishes.

## Style

Python 3.10+, PEP 8, 4-space indent. Test-first for behaviour changes. User-facing text
(tool help, log messages, README) uses plain English for readers who often use English as a
second language; no em dashes.
