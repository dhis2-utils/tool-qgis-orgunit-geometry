# Changelog

All notable changes to this project will be documented in this file.

## 0.1.0

First release (experimental). Processing provider **DHIS2** with four tools:

- **Download org units**: current geometry of one level, optionally under given parents, in EPSG:4326.
- **Compare codes**: match a layer field against DHIS2 by code or UID, with a status per row.
- **Prepare geometry for upload**: reproject, repair, topology-aware simplification (GRASS
  `v.generalize`), automatic decimals, and a check that every polygon stays valid as DHIS2 serves it.
- **Upload geometry**: client-side dry run (on by default), then upload of matched, valid polygons only,
  with a report per org unit.

Requires QGIS 3.44 LTR or newer, DHIS2 2.43 and a personal access token.
