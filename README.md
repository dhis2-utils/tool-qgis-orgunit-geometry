# DHIS2 Org Unit Geometry (QGIS plugin)

> ![Maturity: Experimental](https://img.shields.io/badge/maturity-Experimental-orange)  
> Intended use: preparing and replacing organisation unit boundaries in DHIS2 from QGIS.  
> Maintainers: HISP Centre implementation team.
>
> **WARNING**  
> This plugin is intended for system administrators and GIS specialists, not end users. It writes
> organisation unit geometry and has not been through the same testing as the DHIS2 core apps.
> Use it with care: always run the dry run first, and test on a development copy of your instance
> before changing production.

Processing tools to replace the geometry of DHIS2 organisation units from a
cleaned QGIS layer, matched by org unit **code** or **UID**.

## Supported versions

- QGIS **3.44 LTR** or newer
- DHIS2 **2.43** only (verified against 2.43, November 2026)
- Authentication: a DHIS2 **personal access token** (PAT) only

*Upload geometry* **never changes your geometry**: what you upload is exactly
what is in your layer. To get a layer ready, use *Prepare geometry for upload*,
which writes a prepared **copy** and never changes your layer.

## Install

1. Download `dhis2_geometry-<version>.zip` from the
   [releases](https://github.com/dhis2-utils/tool-qgis-orgunit-geometry/releases), or build it
   yourself with `scripts/package.sh` (writes `dist/dhis2_geometry-<version>.zip`).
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
| **Prepare geometry for upload** | Prepares a whole boundary layer: reprojects to EPSG:4326, repairs invalid polygons, optionally simplifies with shared borders kept shared, rounds to the recommended decimals, and checks that every polygon stays valid when DHIS2 serves it. Writes a prepared copy, a per-feature report and a table comparing detail levels. No DHIS2 connection needed. |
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

## Preparing boundaries (recommended for most users)

The simplest path, with no other GIS steps:

1. **Prepare geometry for upload** on the whole layer (all units of the level).
2. Read the log line and the *Detail levels compared* table; pick a detail level.
3. **Compare codes**, then **Upload geometry** with dry run on, then for real.

**Detail level** (simplification; shared borders stay shared):

| level | points move at most | measured on Sierra Leone chiefdoms (GADM 4.1) |
|---|---|---|
| Off (default) | ~1 m (rounding only) | 63k points, ~249 KB download (gzip) |
| Light | ~20 m | ~36k points, ~162 KB |
| Standard | ~50 m | ~17k points, ~86 KB |
| Strong | ~100 m | ~11k points, ~57 KB |

For choropleth maps at district or chiefdom scale, *Standard* is invisible on
the map and cuts the download by about two thirds. Climate rasters
(5-30 km pixels) are far coarser than any of these levels.

**Decimals** are set automatically to match the detail level: the rounding step
(10^-d degrees) is at most a tenth of the tolerance, usually 5 decimals (~1 m).
More digits add download size, not accuracy, and DHIS2 serves at most 8.

Always prepare the **whole level**: a border is only simplified consistently when
both sides are in the run. For a targeted fix of a few units, use detail level
*Off* (rounding and repair only) and Upload's *Selected features only*.

The report flags anything that needs a look: features still invalid (Upload will
skip them), parts lost, and overlaps or gaps the preparation created (existing
ones in your data are reported separately).

GRASS is needed for simplification (Windows installers include it; Ubuntu:
`qgis-plugin-grass`). Without it, the tool still rounds, repairs and checks.

## Worked example

[docs/walkthrough](docs/walkthrough/2026-11-30-sierra-leone-notes.md) follows a full session on
the Sierra Leone demo database: replacing chiefdom boundaries with GADM 4.1, fixing stacked
polygons, and how simplification and decimals affect download size.

## For AI agents

- Tool id: `dhis2:preparegeometry`. Parameters: `INPUT`, `DETAIL` (0 Off, 1 Light,
  2 Standard, 3 Strong, 4 Custom), `CUSTOM_TOLERANCE_M`, `DECIMALS` (0 Auto, 1-5 for
  4-8), `COMPARE_LEVELS`, `OUTPUT`, `REPORT`, `LEVELS`.
- The recommendation is in the numeric outputs (`RECOMMENDED_DECIMALS`,
  `USED_DECIMALS`, `VERTICES_IN/OUT`, `SIZE_IN_KB`, `SIZE_OUT_KB`, `SIZE_OUT_GZIP_KB`,
  `MAX_SHIFT_M`, `INVALID_OUT`, `OVERLAPS_OUT`, `GAPS_OUT` (new ones),
  `OVERLAPS_IN`, `GAPS_IN` (already in the input), `TOPOLOGY_ERRORS` (pairs
  that could not be compared), `SIMPLIFIED`) and in the `LEVELS`
  table (one row per detail level). Per-feature problems, including which
  features a new overlap involves, are in the `note` column of `REPORT`; join on
  `feature_id`.
- Then run `dhis2:comparecodes` and `dhis2:uploadgeometry` (dry run first) on `OUTPUT`.

## Recommended workflow for GIS specialists (whole-level boundary replacement)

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

Releases: bump `version=` in `dhis2_geometry/metadata.txt`, add a matching section to
`CHANGELOG.md`, then push a tag `v<version>`. The release workflow builds the zip and
attaches it to a GitHub release with the changelog section as notes.

## License

BSD 3-Clause, see [LICENSE](LICENSE). © Copyright University of Oslo 2026
