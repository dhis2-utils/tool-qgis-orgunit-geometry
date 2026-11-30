# DHIS2 Org Unit Geometry (QGIS plugin)

Processing tools to replace the geometry of DHIS2 organisation units from a
cleaned QGIS layer, matched by org unit **code** or **UID**.

- QGIS **3.44 LTR** or newer
- DHIS2 **2.43** only
- Authentication: a DHIS2 **personal access token** (PAT) only

The plugin **never changes your geometry**. It does not reproject, round,
simplify or repair. What you upload is exactly what is in your layer.

## Install

1. `scripts/package.sh` builds `dist/dhis2_geometry-<version>.zip`.
2. In QGIS: *Plugins → Manage and Install Plugins → Install from ZIP*.
3. The tools appear in the Processing Toolbox under **DHIS2**.

## Connect with a personal access token

1. In DHIS2: *Profile → Edit profile → Personal access tokens → Generate new
   token* (type "Server/script context"). The user needs update access to the
   org units you will change.
2. In QGIS: *Settings → Options → Authentication → Add*. Choose the
   **API Header** method and add one header:
   - key: `Authorization`
   - value: `ApiToken d2p_...` (your token, with the `ApiToken ` prefix)
3. In each tool, pick that configuration in the *DHIS2 personal access
   token* field. Other authentication methods are refused.

## Tools

| Tool | What it does |
|---|---|
| **Download org units** | Current DHIS2 geometry for one level (optionally under parent org unit UIDs, which must exist and sit above that level), in EPSG:4326, with `uid`, `code`, `name`, `level`, `parent`, `has_geometry`. Points go to a separate output. |
| **Compare codes** | Matches a field of your layer against DHIS2 at that level. Set *Layer field to match on* and *This field holds DHIS2* (`Code` or `UID`). Status per row: `matched`, `only_local`, `other_level`, `duplicate_local`, `no_code`, `only_dhis2`. |
| **Upload geometry** | Sends the geometry of `matched` features with a valid polygon. **Dry run is on by default** and sends nothing: the plugin checks codes, geometry and your update access itself, because DHIS2 2.43's own dry run writes data. Untick it to write. Returns a report per code (`would_update`, `no_access`, `skipped`, `ok`, `conflict` with DHIS2 error codes E7705-E7712, or `unknown` if the import failed as a whole). |

### Code or UID?

- A new shapefile with only codes: field `CODE`, holds `Code`.
- A layer from *Download org units* that you fixed: field `uid`, holds `UID`.

Either way the plugin looks the value up in DHIS2 and sends the org unit's
UID, so the level and parent checks always apply. If nothing matches and your
field looks like it holds UIDs, the log suggests switching to `UID`.

Only `matched` features are ever sent. A code that belongs to an org unit at
another level (`other_level`) is never uploaded. Org units without a matching
feature keep their current geometry. The tools never create, rename, move or
delete org units, and never clear a geometry.

## Recommended workflow (whole-level boundary replacement)

1. **Download org units** for the target level: a reference layer with `uid`
   and `code`.
2. Load the new shapefile.
3. **Reproject to EPSG:4326** first. *Upload geometry* refuses any other CRS,
   because reprojecting later would add digits and could break topology.
4. **Simplify** with a topology-preserving method (GRASS `v.generalize`, or
   mapshaper). Do not use per-feature *Simplify*: it opens gaps and overlaps
   along shared borders.
5. **Truncate decimals** (*Snap to grid* / *Round coordinates*).
6. **Fix all topology problems last**, on this simplified and truncated
   layer (*Fix geometries*, *Topology Checker*, GRASS `v.clean`), because
   simplification and truncation both create topology errors.
7. *Check validity*.
8. **Compare codes**: review `only_local`, `other_level`, `duplicate_local`
   and `only_dhis2` before going on.
9. **Upload geometry** with dry run on. Read the report.
10. **Upload geometry** with dry run off.

You don't need to join the reference layer to your shapefile: the tools look
up the UID for each code. You can still join on `code` (or join the Compare
output) for review.

## Development

Tests run in the official QGIS 3.44 Docker image:

```bash
scripts/test.sh -v                 # unit tests
DHIS2_URL=http://127.0.0.1:8243 DHIS2_PAT=d2p_... scripts/test.sh -m integration -v
```

The integration test writes one org unit geometry: use a disposable DHIS2
2.43 only (for example `dhis2/core:2.43.x` with the Sierra Leone demo
database), never a shared or production server.
