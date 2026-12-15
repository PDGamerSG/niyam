#!/bin/bash
# Start HydraDB and the API in one container. If either one stops, the container
# stops, so the platform restarts both.
set -euo pipefail

: "${NIYAM_HYDRADB_TOKEN:?set NIYAM_HYDRADB_TOKEN (32 characters or more)}"

mkdir -p /run/hydradb "${LOCAL_PATH}"
(umask 077 && printf '%s\n' "${NIYAM_HYDRADB_TOKEN}" > "${GRAPH_AUTH_TOKEN_FILE}")

# HydraDB 0.5.0 on a local directory accepts writes only while the node that
# created the store is still running. After a restart, a write fails with
# "internal query execution error" (the local object store has no conditional
# update), so reviews, amendments, obligations and the demo records cannot be
# stored. With NIYAM_FRESH_STORE_ON_START=1 the store is emptied before the node
# starts, and the graph is built again from the corpus, which takes a few minutes.
# Everything written since the last start is lost. Use object storage instead of a
# local directory when stored reviews must survive a restart.
if [ "${NIYAM_FRESH_STORE_ON_START:-0}" = "1" ]; then
  find "${LOCAL_PATH}" -mindepth 1 -delete
  echo "HydraDB store emptied; the graph will be rebuilt from the corpus" >&2
fi

/usr/local/bin/graph-node &
hydradb_pid=$!

niyam data download

# Load the regulation graph when HydraDB is up. The API answers /health in the
# meantime and /ask falls back to keyword search until the graph is there.
# With NIYAM_SEED_DEMO=1, write the labelled demo records after the build (see
# docs/TRUST.md). It runs even if the build stopped early: records whose rule is not
# in the graph yet are skipped, and stored ones are not written again. A failure only
# goes to its log; HydraDB and the API keep running.
seed_demo() {
  if [ "${NIYAM_SEED_DEMO:-0}" = "1" ]; then
    niyam demo seed > /var/niyam/demo-seed.log 2>&1 \
      || echo "demo seed failed; see /var/niyam/demo-seed.log" >&2
  fi
}
if [ "${NIYAM_BUILD_GRAPH_ON_START:-1}" = "1" ]; then
  ( (niyam graph wait && niyam graph build) > /var/niyam/graph-build.log 2>&1; seed_demo ) &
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
