#!/bin/bash
# Start HydraDB and the API in one container. If either one stops, the container
# stops, so the platform restarts both.
set -euo pipefail

: "${NIYAM_HYDRADB_TOKEN:?set NIYAM_HYDRADB_TOKEN (32 characters or more)}"

mkdir -p /run/hydradb "${LOCAL_PATH}"
(umask 077 && printf '%s\n' "${NIYAM_HYDRADB_TOKEN}" > "${GRAPH_AUTH_TOKEN_FILE}")

/usr/local/bin/graph-node &
hydradb_pid=$!

niyam data download

# Load the regulation graph when HydraDB is up. The API answers /health in the
# meantime and /ask falls back to keyword search until the graph is there.
if [ "${NIYAM_BUILD_GRAPH_ON_START:-1}" = "1" ]; then
  (niyam graph wait && niyam graph build) > /var/niyam/graph-build.log 2>&1 &
fi

# Optionally build the dense index in the background at low priority. Off by default:
# on a one-CPU, 2 GB instance the build had not finished after 47 minutes and slowed
# every request. Without it, /ask serves the vector-seeded retrievers with keyword
# seeds and says so.
if [ "${NIYAM_WARM_VECTOR_INDEX:-0}" = "1" ]; then
  nice -n 15 niyam index build > /var/niyam/index-build.log 2>&1 &
fi

uvicorn niyam.api.app:app --host 0.0.0.0 --port "${PORT:-8080}" &
api_pid=$!

trap 'kill "${hydradb_pid}" "${api_pid}" 2>/dev/null || true' TERM INT
wait -n "${hydradb_pid}" "${api_pid}"
status=$?
kill "${hydradb_pid}" "${api_pid}" 2>/dev/null || true
exit "${status}"
