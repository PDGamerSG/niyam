#!/bin/sh
set -eu

: "${HYDRADB_AUTH_TOKEN:?set HYDRADB_AUTH_TOKEN (32 characters or more)}"
: "${HYDRADB_ADVERTISED_HOST:?set HYDRADB_ADVERTISED_HOST (the host clients use)}"

mkdir -p /run/hydradb "${LOCAL_PATH}"
umask 077
printf '%s\n' "${HYDRADB_AUTH_TOKEN}" > "${GRAPH_AUTH_TOKEN_FILE}"

export GRAPH_ADVERTISED_BOLT_ADDR="${HYDRADB_ADVERTISED_HOST}:7687"
export GRAPH_BOLT_NODE_ADDRESSES="${GRAPH_NODE_ID}=${HYDRADB_ADVERTISED_HOST}:7687"

exec /usr/local/bin/graph-node "$@"
