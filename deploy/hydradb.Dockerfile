# HydraDB for a hosted single-node deployment.
# The upstream image reads its auth token from a file. Hosting platforms hand
# secrets over as environment variables, so this image writes the variable to a
# file and then starts the node.
FROM ghcr.io/hydra-db/hydradb:0.5.0

USER root
COPY deploy/hydradb-entrypoint.sh /usr/local/bin/hydradb-entrypoint
RUN chmod +x /usr/local/bin/hydradb-entrypoint

ENV CLOUD_PROVIDER=local \
    LOCAL_PATH=/data \
    GRAPH_NAMESPACE=default \
    GRAPH_ID=default \
    GRAPH_CELL_ID=cell-0 \
    GRAPH_CELLS=cell-0 \
    GRAPH_NODE_ID=node-0 \
    GRAPH_AUTH_TOKEN_FILE=/run/hydradb/auth-token \
    GRAPH_ALLOW_PLAINTEXT=true \
    GRAPH_USAGE_REPORT_ENABLED=false

EXPOSE 7687
ENTRYPOINT ["hydradb-entrypoint"]
