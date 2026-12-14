"""Batched Bolt reads of the current relations written by SelfGraph 0.3."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence

from neo4j import Driver, GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from selfgraph.stores.hydradb import _sk

from niyam.config import Settings, get_settings
from niyam.graph.backend import DEFAULT_RELATIONS
from niyam.graph.citations import Edge
from niyam.graph.schema import NAMESPACE


class HydraBackend:
    def __init__(self, driver: Driver):
        self.driver = driver

    def close(self):
        self.driver.close()

    def query(self, cypher: str, **parameters):
        try:
            with self.driver.session() as session:
                return session.run(cypher, ns=NAMESPACE, **parameters).data()
        except (DriverError, Neo4jError, OSError) as exc:
            raise RuntimeError(
                f"HydraDB query failed. Check 'make hydradb' and NIYAM_HYDRADB_URI/token. {exc}"
            ) from exc

    def entity_index(self):
        return self.query(
            "MATCH (a:Entity) WHERE NOT a.ns <> $ns RETURN a.id AS iid, a.type AS kind"
        )

    def scan(self, entities, query):
        """Bound server memory while reading properties or counting outgoing edges."""
        for start in range(0, len(entities), 256):
            ids = [row["iid"] for row in entities[start : start + 256]]
            yield from self.query(query, ids=ids)

    def counts(self):
        nodes = self.entity_index()
        edges = self.scan(
            nodes,
            "MATCH (a:Entity)-[r:RELATES]->() WHERE a.id IN $ids "
            "AND NOT r.ns <> $ns AND NOT r.is_current <> true RETURN r.etype AS kind",
        )
        return {
            "nodes": dict(Counter(row["kind"] for row in nodes)),
            "edges": dict(Counter(row["kind"] for row in edges)),
        }

    def _edges(self, pids: Sequence[str], relations: Sequence[str], incoming: bool):
        if not pids or not relations:
            return []
        pattern = "()-[r:RELATES]->(a:Entity)" if incoming else "(a:Entity)-[r:RELATES]->()"
        # Use SelfGraph's integer keys to seek from the requested endpoints.
        rows = self.query(
            f"MATCH {pattern} WHERE a.id IN $ids AND NOT r.ns <> $ns "
            "AND NOT r.is_current <> true AND NOT (NOT r.etype IN $types) "
            "RETURN r.fa AS src, r.tb AS dst, r.etype AS kind, r.doc AS doc",
            ids=[_sk(NAMESPACE, "passage:" + pid) for pid in dict.fromkeys(pids)],
            types=list(relations),
        )
        return [
            Edge(
                from_pid=row["src"].removeprefix("passage:"),
                to_pid=row["dst"].removeprefix("passage:"),
                relation=row["kind"],
                **json.loads(json.loads(row["doc"])["properties_json"]),
            )
            for row in rows
        ]

    def out_edges(self, pids: Sequence[str], relations: Sequence[str] = DEFAULT_RELATIONS):
        return self._edges(pids, relations, False)

    def in_edges(self, pids: Sequence[str], relations: Sequence[str] = DEFAULT_RELATIONS):
        return self._edges(pids, relations, True)


def open_backend(settings: Settings | None = None, *, timeout: float = 5) -> HydraBackend:
    settings = settings or get_settings()
    backend = HydraBackend(
        GraphDatabase.driver(
            settings.hydradb_uri,
            auth=(settings.hydradb_user, settings.hydradb_token),
            connection_timeout=timeout,
            connection_acquisition_timeout=timeout,
            max_transaction_retry_time=0,
        )
    )
    try:
        backend.query("MATCH (a:Entity {id: 0}) RETURN a.id AS ready LIMIT 1")
    except Exception:
        backend.close()
        raise
    return backend
