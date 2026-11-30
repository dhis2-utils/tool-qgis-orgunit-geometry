#!/usr/bin/env bash
# Build dist/dhis2_geometry-<version>.zip for QGIS "Install from ZIP".
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(sed -n 's/^version=//p' dhis2_geometry/metadata.txt)
mkdir -p dist
out="dist/dhis2_geometry-${version}.zip"
rm -f "$out"
zip -qr "$out" dhis2_geometry -x '*__pycache__*' '*.pyc'
echo "$out"
