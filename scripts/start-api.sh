#!/bin/sh
# Start the API. The benchmark corpus is not stored in the image: it is downloaded
# from the benchmark authors' hosting and hash-checked on first start.
set -eu

niyam data download

# Load the regulation graph into HydraDB when it is empty. This runs beside the
# API so the service answers /health while the graph loads. Until it is loaded,
# /ask falls back to keyword search and says so in its response.
if [ "${NIYAM_BUILD_GRAPH_ON_START:-1}" = "1" ]; then
  (niyam graph wait && niyam graph build) > /var/niyam/graph-build.log 2>&1 &
fi

exec uvicorn niyam.api.app:app --host 0.0.0.0 --port "${PORT:-8080}"
