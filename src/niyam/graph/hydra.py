"""Batched Bolt reads of the current relations written by SelfGraph 0.3."""

from __future__ import annotations

import json
import os
import re
import time
from collections import Counter
from collections.abc import Sequence
from typing import Literal
from uuid import UUID

from neo4j import Driver, GraphDatabase, Query
from neo4j.exceptions import DriverError, Neo4jError
from selfgraph.stores.hydradb import _sk

from niyam.config import Settings, get_settings
from niyam.graph.backend import (
    DEFAULT_RELATIONS,
    active_read,
    capture_reads,
    check_bounds,
    dependent_rules,
    read_label,
    read_subject,
    step_slug,
)
from niyam.graph.citations import Edge
from niyam.graph.schema import NAMESPACE
from niyam.types import PathStep

BATCH_TIMEOUT = 30.0
# The smallest batch `scan` splits a timed-out read down to.
SMALLEST_SCAN = 16


def database_name() -> str | None:
    """An optional database for citation reads. Keep it safe as one HTTP path segment."""
    name = os.getenv("NIYAM_HYDRADB_DATABASE")
    if name and not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", name):
        raise ValueError("Invalid NIYAM_HYDRADB_DATABASE")
    return name or None


def read_timeout() -> float:
    seconds = float(os.getenv("NIYAM_HYDRADB_TIMEOUT_SECONDS", "2"))
    if not 0.001 <= seconds < float("inf"):
        raise ValueError("NIYAM_HYDRADB_TIMEOUT_SECONDS must be at least 0.001")
    return seconds


def read_query(
    cypher: str,
    *,
    timeout: float | None = None,
    consistency: Literal["causal", "strong"] = "causal",
    metadata: dict[str, str] | None = None,
) -> Query:
    """Use strong reads after a write. Normal reads use HydraDB's causal default.

    `metadata` adds Bolt transaction metadata, for example `hydradb.correlation_id`.
    """
    merged = dict(metadata or {})
    if consistency == "strong":
        merged["hydradb.consistency"] = "strong"
    return Query(cypher, timeout=timeout or read_timeout(), metadata=merged or None)


def _citation_path(path, incoming: bool) -> list[PathStep]:
    # Bolt preserves relationship properties only on the original Path object.
    edges = reversed(path.relationships) if incoming else path.relationships
    steps = []
    seen = set()
    for edge in edges:
        if (
            edge.get("ns") != NAMESPACE
            or edge.get("is_current") is not True
            or edge.get("etype") != "REFERS_TO"
        ):
            return []
        source, target = edge["fa"], edge["tb"]
        if not source.startswith("passage:") or not target.startswith("passage:"):
            return []
        src, dst = source[8:], target[8:]
        seen.add(src)
        if dst in seen or (steps and steps[-1].to_pid != src):
            return []
        props = json.loads(json.loads(edge["doc"])["properties_json"])
        steps.append(
            PathStep(
                from_pid=src,
                relation="REFERS_TO",
                to_pid=dst,
                evidence=props.get("citation") or props["evidence"],
            )
        )
    return steps


class HydraBackend:
    def __init__(self, driver: Driver):
        self.database = database_name()
        self.driver = driver

    def close(self):
        self.driver.close()

    def query(
        self,
        cypher: str,
        *,
        timeout: float | None = None,
        consistency: Literal["causal", "strong"] = "causal",
        paths: bool = False,
        label: str = "graph read",
        kind: str = "cypher",
        **parameters,
    ):
        stamp = active_read.get()
        label = read_label.get() or label
        metadata = None
        if stamp is not None and stamp.correlation_id:
            # Tags for the node's query telemetry. They do not change the rows.
            metadata = {
                "hydradb.correlation_id": stamp.correlation_id,
                "hydradb.caller.step": step_slug(label),
            }
        query = read_query(cypher, timeout=timeout, consistency=consistency, metadata=metadata)
        try:
            options = {"database": self.database} if self.database else {}
            with self.driver.session(**options) as session:
                start = time.perf_counter()
                result = session.run(query, ns=NAMESPACE, **parameters)
                rows = [r["path"] for r in result] if paths else result.data()
                ms = (time.perf_counter() - start) * 1000
                if stamp is not None:
                    stamp.record(
                        label=label,
                        kind=kind,
                        ms=ms,
                        rows=len(rows),
                        consistency=consistency,
                        bookmark=next(iter(session.last_bookmarks().raw_values), None),
                    )
                return rows
        except (DriverError, Neo4jError, OSError) as exc:
            if isinstance(exc, TimeoutError) or "timeout" in str(exc).lower():
                raise RuntimeError(f"HydraDB read timeout after {query.timeout:g}s") from exc
            raise RuntimeError(
                f"HydraDB query failed. Check 'make hydradb' and NIYAM_HYDRADB_URI/token. {exc}"
            ) from exc

    def citation_paths(self, from_pid: str, to_pid: str, max_hops: int = 4, limit: int = 3):
        check_bounds(max_hops, limit)
        if from_pid == to_pid:
            return []
        paths = self.query(
            "CALL algo.SPpaths({sourceNode: $s, targetNode: $t, relTypes: ['RELATES'], "
            "relDirection: 'outgoing', maxLen: $hops, pathCount: $limit}) "
            "YIELD path, pathWeight RETURN path, pathWeight",
            s=_sk(NAMESPACE, "passage:" + from_pid),
            t=_sk(NAMESPACE, "passage:" + to_pid),
            hops=max_hops,
            limit=limit,
            paths=True,
            label="shortest citation paths between two rules (algo.SPpaths)",
            kind="algo.SPpaths",
        )
        return [
            steps
            for path in paths
            if (steps := _citation_path(path, False))
            and steps[0].from_pid == from_pid
            and steps[-1].to_pid == to_pid
            and len(steps) <= max_hops
        ][:limit]

    def connections(self, pids: Sequence[str]):
        # HydraDB 0.5 requires literal lists here. Only interpolate UUID output.
        unique = {str(UUID(pid)) for pid in pids}
        if len(unique) < 2:
            return []
        values = ["passage:" + pid for pid in sorted(unique)]
        paths = self.query(
            "CALL algo.MSpaths({sourceLabel: 'Passage', sourceProperty: 'sid', "
            f"sourceValues: {values}, targetValues: {values}, relTypes: ['RELATES'], "
            "relDirection: 'outgoing', maxLen: 3, pathCount: 1, pairwise: false, "
            "resultLimit: 2500}) YIELD path RETURN path",
            paths=True,
            label=f"multi-hop connections among {read_subject.get()} (algo.MSpaths)",
            kind="algo.MSpaths",
        )
        return [
            steps
            for path in paths
            if (steps := _citation_path(path, False))
            and steps[0].from_pid in unique
            and steps[-1].to_pid in unique
            and len(steps) <= 3
        ]

    def dependents(self, pid: str, hops: int = 3):
        if not 1 <= hops <= 3:
            raise ValueError("Use 1 to 3 hops")
        paths = self.query(
            "CALL algo.SSpaths({sourceNode: $t, relTypes: ['RELATES'], "
            "relDirection: 'incoming', maxLen: $hops, pathCount: 10000}) YIELD path RETURN path",
            t=_sk(NAMESPACE, "passage:" + pid),
            hops=hops,
            paths=True,
            label=f"rules that cite this rule, up to {hops} hops (algo.SSpaths)",
            kind="algo.SSpaths",
        )
        return dependent_rules(
            steps
            for path in paths
            if (steps := _citation_path(path, True))
            and steps[-1].to_pid == pid
            and len(steps) <= hops
        )

    def entity_index(self):
        return self.query(
            "MATCH (a:Entity) WHERE NOT a.ns <> $ns RETURN a.id AS iid, a.type AS kind",
            timeout=BATCH_TIMEOUT,
            label="passage index",
        )

    def scan(self, entities, query):
        """Bound server memory while reading properties or counting outgoing edges."""
        for start in range(0, len(entities), 256):
            ids = [row["iid"] for row in entities[start : start + 256]]
            yield from self._scan_batch(query, ids)

    def _scan_batch(self, query, ids):
        """Read one batch. On a timeout from a loaded node, read it again in two halves."""
        try:
            return self.query(query, ids=ids, timeout=BATCH_TIMEOUT, label="batch scan")
        except RuntimeError as exc:
            if "timeout" not in str(exc).lower() or len(ids) <= SMALLEST_SCAN:
                raise
            half = len(ids) // 2
            return self._scan_batch(query, ids[:half]) + self._scan_batch(query, ids[half:])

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
            label=(
                f"citation edges into {read_subject.get()}, incoming"
                if incoming
                else f"citation edges from {read_subject.get()}, outgoing"
            ),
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


def open_backend(settings: Settings | None = None, *, timeout: float | None = None) -> HydraBackend:
    settings = settings or get_settings()
    timeout = timeout or read_timeout()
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
        # A readiness probe must never become the audit stamp for an answer.
        with capture_reads():
            backend.query(
                "MATCH (a:Entity {id: 0}) RETURN a.id AS ready LIMIT 1",
                timeout=timeout,
                label="readiness probe",
            )
    except Exception:
        backend.close()
        raise
    return backend


def admin_health() -> dict:
    """Admin endpoints are optional and independent of each other."""
    import httpx

    url = os.getenv("NIYAM_HYDRADB_ADMIN_URL", "http://127.0.0.1:9090")
    health = {}
    with httpx.Client(timeout=0.4, trust_env=False) as client:
        try:
            health["ready"] = client.get(f"{url}/readyz").status_code == 200
        except (httpx.HTTPError, httpx.InvalidURL):
            pass
        try:
            data = client.get(f"{url}/metrics").raise_for_status().text
        except (httpx.HTTPError, httpx.InvalidURL):
            return health
    health.update(_metrics(data))
    return health


def _metrics(data: str) -> dict:
    from math import isfinite

    names = {
        "graph_query_failed": "query_failures",
        'graph_query_failed_by_class{error_class="timeout"}': "query_timeouts",
        "graph_cache_resident_bytes": "cache_bytes",
        "graph_query_rows_duration_microseconds_sum": "duration",
        "graph_query_rows_duration_microseconds_count": "count",
    }
    totals = Counter()
    for line in data.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        key = names.get(parts[0]) or names.get(parts[0].partition("{")[0])
        if key:
            try:
                value = float(parts[1])
            except ValueError:
                continue
            if isfinite(value) and value >= 0:
                totals[key] += value
    count, duration = totals.pop("count", 0), totals.pop("duration", None)
    if count and duration is not None:
        totals["mean_query_ms"] = round(duration / count / 1000, 3)
    return dict(totals)


def stream_citations(settings: Settings):
    """Decode the typed rows of a single HTTP query. Require a complete summary."""
    import httpx

    from niyam.graph.analytics import CITATIONS

    url = os.getenv("NIYAM_HYDRADB_HTTP_URL", "http://127.0.0.1:8443")
    database = database_name() or "default"
    headers = {
        "Authorization": f"Bearer {settings.hydradb_token}",
        "X-Graph-Namespace": "default",
        "Accept": "application/x-ndjson",
    }
    body = {
        "cell_id": "cell-0",
        "query": CITATIONS + "RETURN r.fa AS src, r.tb AS dst, r.doc AS doc",
        "parameters": {"ns": NAMESPACE},
        "timeout_ms": int(BATCH_TIMEOUT * 1000),
    }
    with httpx.stream(
        "POST",
        f"{url}/v1/graphs/{database}/query",
        headers=headers,
        json=body,
        timeout=BATCH_TIMEOUT,
        trust_env=False,
    ) as response:
        response.raise_for_status()
        lines = response.iter_lines()
        header = json.loads(next(lines, "{}"))
        if header.get("type") != "header" or header["columns"] != ["src", "dst", "doc"]:
            raise RuntimeError("Expected a HydraDB NDJSON header")
        for line in lines:
            item = json.loads(line)
            if item["type"] == "summary" and item["has_more"] is False:
                return
            if item["type"] != "row":
                break
            src, dst, doc = (cell["value"] for cell in item["values"])
            yield Edge(
                from_pid=src.removeprefix("passage:"),
                to_pid=dst.removeprefix("passage:"),
                relation="REFERS_TO",
                **json.loads(json.loads(doc)["properties_json"]),
            )
    raise RuntimeError("Incomplete HydraDB citation stream")
