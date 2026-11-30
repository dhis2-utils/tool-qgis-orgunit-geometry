#!/usr/bin/env bash
# Run the test suite inside the QGIS 3.44 LTR Docker image.
# Extra args go to pytest. Set DHIS2_URL / DHIS2_PAT for integration tests.
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE="${QGIS_IMAGE:-qgis/qgis:3.44}"
exec docker run --rm --network host \
  -u "$(id -u):$(id -g)" -e HOME=/tmp \
  -e QT_QPA_PLATFORM=offscreen \
  -e DHIS2_URL="${DHIS2_URL:-}" -e DHIS2_PAT="${DHIS2_PAT:-}" \
  -v "$PWD":/plugin -w /plugin "$IMAGE" \
  python3 -m pytest -p no:cacheprovider "$@"
