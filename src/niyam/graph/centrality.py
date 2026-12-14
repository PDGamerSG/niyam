"""Keystone and bridge rules from HydraDB's own graph algorithms.

SelfGraph stores every relation as one physical type, `RELATES`, with the logical
type in a property. HydraDB's `algo.degree` and its GDS calls filter by physical
type only, so on `RELATES` they would mix citations with hierarchy and term edges.

This module copies the current `REFERS_TO` pairs between passages into a separate
scratch HydraDB node as `(:Passage)-[:CITES]->(:Passage)`, then runs `algo.degree`,
`gds.graph.project`, `gds.pageRank.stream` and `gds.betweenness.stream` there.
The main node is only read. A procedure that fails is recorded with its error;
no number from another library is put in its place.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import Any

from selfgraph.stores.hydradb import _sk

from niyam.graph.aliases import ALIASES
from niyam.graph.schema import NAMESPACE
from niyam.types import Passage

LABEL = "Passage"
EDGE_TYPE = "CITES"
GRAPH_NAME = "niyam_cites"
BATCH = 1000
TOP = 50
CHECK_TOP = 100
MEASURES = ("pagerank", "betweenness", "in_degree")
PACKAGE_FILE = "centrality.json"

NODE_BATCH = "UNWIND $rows AS row MERGE (n {id: row.id}) SET n:Passage, n.sid = row.sid"
EDGE_BATCH = "UNWIND $rows AS row CREATE (a {id: row.src})-[:CITES]->(b {id: row.dst})"
COUNT_EDGES = "MATCH (a:Passage)-[r:CITES]->(b) RETURN count(*) AS n"
COUNT_NODES = "MATCH (a:Passage) RETURN count(*) AS n"
DEGREE = (
    "CALL algo.degree({label: 'Passage', relTypes: ['CITES'], relDirection: 'incoming', "
    "neighborLabel: 'Passage', minDegree: 1, limit: $limit}) YIELD node, degree "
    "RETURN node.id AS id, degree"
)
GDS_VERSION = "RETURN gds.version() AS version"
EXISTS = f"CALL gds.graph.exists('{GRAPH_NAME}') YIELD exists"
DROP = f"CALL gds.graph.drop('{GRAPH_NAME}') YIELD graphName"
PROJECT = (
    f"CALL gds.graph.project('{GRAPH_NAME}', '{LABEL}', '{EDGE_TYPE}') "
    "YIELD graphName, nodeCount, relationshipCount, projectMillis"
)
PAGERANK = (
    f"CALL gds.pageRank.stream('{GRAPH_NAME}', "
    "{maxIterations: 100, dampingFactor: 0.85}) YIELD nodeId, score"
)


def betweenness_query(sampling_size: int) -> str:
    """HydraDB samples 512 source nodes by default. A size of every node is exact."""
    return (
        f"CALL gds.betweenness.stream('{GRAPH_NAME}', "
        f"{{samplingSize: {int(sampling_size)}, samplingSeed: 0}}) YIELD nodeId, score"
    )


def node_id(pid: str) -> int:
    """The same integer key SelfGraph gives this passage on the main node."""
    return _sk(NAMESPACE, "passage:" + pid)


def document_name(document_id: int) -> str:
    names = ALIASES.get(document_id)
    return names[0] if names else f"Document {document_id}"


class Scratch:
    """Auto-commit reads and writes on the scratch node. Keeps the last bookmark.

    HydraDB refuses a per-query timeout above 30 seconds at admission.
    """

    def __init__(self, driver, timeout: float = 30.0):
        self.driver = driver
        self.timeout = timeout
        self.bookmark: str | None = None

    def run(self, cypher: str, **parameters) -> list[dict[str, Any]]:
        from neo4j import Query

        with self.driver.session() as session:
            rows = session.run(Query(cypher, timeout=self.timeout), **parameters).data()
            self.bookmark = next(iter(session.last_bookmarks().raw_values), self.bookmark)
        return rows


def _batches(rows: Sequence[dict], size: int) -> Iterable[list[dict]]:
    for start in range(0, len(rows), size):
        yield list(rows[start : start + size])


class Steps:
    """Time each step. Keep the error of a step that fails and carry on."""

    def __init__(self, clock: Callable[[], float] = time.perf_counter):
        self.clock = clock
        self.timings_ms: dict[str, float] = {}
        self.errors: dict[str, str] = {}

    def run(self, name: str, action: Callable[[], Any]):
        start = self.clock()
        try:
            return action()
        except Exception as exc:  # noqa: BLE001 - the exact refusal is the result
            self.errors[name] = f"{type(exc).__name__}: {exc}"
            return None
        finally:
            self.timings_ms[name] = round((self.clock() - start) * 1000, 1)


def write_citations(scratch: Scratch, passages: Sequence[Passage], pairs: Sequence[tuple]):
    """Label every passage first, then add the edges. Both batches are re-runnable."""
    nodes = [{"id": node_id(p.pid), "sid": "passage:" + p.pid} for p in passages]
    for rows in _batches(nodes, BATCH):
        scratch.run(NODE_BATCH, rows=rows)
    edges = [{"src": node_id(a), "dst": node_id(b)} for a, b in pairs]
    for rows in _batches(edges, BATCH):
        scratch.run(EDGE_BATCH, rows=rows)
    return len(nodes), len(edges)


def count(scratch: Scratch, query: str) -> int:
    return int(scratch.run(query)[0]["n"])


def project(scratch: Scratch, expected_edges: int, wait: float, sleep=time.sleep) -> dict:
    """Project Passage/CITES. Retry until HydraDB's index holds every CITES edge.

    GDS reads only published index generations, which the graph indexer builds
    after a write. A new type is refused until its first generation exists.
    """
    deadline = time.monotonic() + wait
    attempts = 0
    while True:
        attempts += 1
        if scratch.run(EXISTS)[0]["exists"]:
            scratch.run(DROP)
        try:
            row = scratch.run(PROJECT)[0]
            if row["relationshipCount"] == expected_edges:
                return {**row, "attempts": attempts}
            error = RuntimeError(
                f"projection holds {row['relationshipCount']} of {expected_edges} CITES edges"
            )
        except Exception as exc:  # noqa: BLE001 - retried, then raised as it was
            if "index generation" not in str(exc):
                raise
            error = exc
        if time.monotonic() >= deadline:
            raise error
        sleep(2)


def _rank(scores: dict[str, float], limit: int) -> list[str]:
    return [pid for pid, _ in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]


def degree_check(degree: dict[str, int], ranking: Sequence[dict]) -> dict:
    """Compare algo.degree with the Cypher aggregate behind /rules/most-cited."""
    mismatches = [
        {"pid": r["pid"], "aggregate": r["citations"], "algo_degree": degree.get(r["pid"], 0)}
        for r in ranking
        if degree.get(r["pid"], 0) != r["citations"]
    ]
    return {
        "compared": len(ranking),
        "equal": len(ranking) - len(mismatches),
        "mismatches": mismatches,
    }


def cached_ranking(settings) -> dict | None:
    """Read the most-cited cache that analytics.py wrote. Never write it."""
    from hashlib import sha256

    from niyam.graph.analytics import RANKING, Ranking
    from niyam.graph.hydra import database_name

    identity = [settings.hydradb_uri, database_name(), settings.corpus, RANKING]
    key = sha256(json.dumps(identity).encode()).hexdigest()
    path = settings.cache_dir / f"citations-{key[:16]}.json"
    try:
        ranking = Ranking.model_validate_json(path.read_bytes())
    except (FileNotFoundError, ValueError):
        return None
    return {
        "bookmark": ranking.graph_bookmark,
        "rules": [r.model_dump() for r in ranking.rules],
        "from": str(path.name),
    }


def check_degree(scratch: Scratch, passages: Sequence[Passage], ranking: Sequence[dict]):
    """Run algo.degree on the scratch node and compare it with a most-cited ranking."""
    pid_of = {node_id(p.pid): p.pid for p in passages}
    rows = scratch.run(DEGREE, limit=len(pid_of))
    degree = {pid_of[r["id"]]: int(r["degree"]) for r in rows if r["id"] in pid_of}
    return degree_check(degree, ranking[:CHECK_TOP])


def compute(
    scratch: Scratch,
    passages: Sequence[Passage],
    pairs: Sequence[tuple[str, str]],
    *,
    source: dict,
    ranking: Sequence[dict] = (),
    sampling_size: int | None = None,
    wait: float = 180.0,
    steps: Steps | None = None,
    hydradb_version: str | None = None,
) -> dict:
    """Write CITES on the scratch node and run the algorithms there."""
    steps = steps or Steps()
    by_pid = {p.pid: p for p in passages}
    pairs = sorted({(a, b) for a, b in pairs if a in by_pid and b in by_pid})
    pid_of = {node_id(pid): pid for pid in by_pid}
    # Default: every passage is a source, so betweenness is exact, not sampled.
    sampling_size = min(sampling_size or len(by_pid), len(by_pid)) or 1
    errors = steps.errors

    gds_version = steps.run("gds_version", lambda: scratch.run(GDS_VERSION)[0]["version"])
    before = steps.run("count_before", lambda: count(scratch, COUNT_EDGES))
    steps.run("write", lambda: write_citations(scratch, passages, pairs))
    after = steps.run("count_after", lambda: count(scratch, COUNT_EDGES))
    nodes = steps.run("count_nodes", lambda: count(scratch, COUNT_NODES))
    write_bookmark = scratch.bookmark

    rows = steps.run("algo_degree", lambda: scratch.run(DEGREE, limit=len(by_pid)))
    degree = {pid_of[r["id"]]: int(r["degree"]) for r in rows or () if r["id"] in pid_of}
    check = degree_check(degree, ranking[:CHECK_TOP]) if rows is not None and ranking else None

    projection = steps.run("gds_project", lambda: project(scratch, after or len(pairs), wait))
    scores: dict[str, dict[str, float]] = {}
    if projection:
        for name, query in (
            ("pagerank", PAGERANK),
            ("betweenness", betweenness_query(sampling_size)),
        ):
            result = steps.run(f"gds_{name}", lambda q=query: scratch.run(q))
            if result is not None:
                scores[name] = {
                    pid_of[r["nodeId"]]: float(r["score"]) for r in result if r["nodeId"] in pid_of
                }
        steps.run("gds_drop", lambda: scratch.run(DROP))
    else:
        for name in ("pagerank", "betweenness"):
            errors.setdefault(f"gds_{name}", "not run: the projection failed")

    measures = {"in_degree": {pid: float(n) for pid, n in degree.items()}, **scores}

    def entry(pid: str) -> dict:
        passage = by_pid[pid]
        pagerank, betweenness = scores.get("pagerank"), scores.get("betweenness")
        return {
            "pid": pid,
            "document_id": passage.document_id,
            "document": document_name(passage.document_id),
            "passage_id": passage.passage_id,
            "pagerank": None if pagerank is None else pagerank.get(pid, 0.0),
            "betweenness": None if betweenness is None else betweenness.get(pid, 0.0),
            "in_degree": degree.get(pid, 0) if rows is not None else None,
        }

    return {
        "method": (
            "Current REFERS_TO pairs between passages, read from the main HydraDB node, "
            f"written to a scratch HydraDB node as (:{LABEL})-[:{EDGE_TYPE}]->(:{LABEL}). "
            "In-degree from algo.degree; PageRank (damping 0.85, up to 100 iterations) and "
            "betweenness from gds.pageRank.stream and gds.betweenness.stream on a "
            f"gds.graph.project of {LABEL}/{EDGE_TYPE}, with {sampling_size} of "
            f"{len(by_pid)} passages as betweenness sources. Structure only: no weights."
        ),
        "computed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "hydradb_version": hydradb_version,
        "gds_version": gds_version,
        "source": source,
        "source_bookmark": source.get("bookmark"),
        "scratch_bookmark": scratch.bookmark,
        "scratch": {
            "citation_pairs": len(pairs),
            "passages": len(passages),
            "edges_before": before,
            "edges_after": after,
            "new_edges": None if before is None or after is None else after - before,
            "passage_nodes": nodes,
            "write_bookmark": write_bookmark,
            "projection": projection,
            "betweenness_sampling_size": sampling_size,
            "betweenness_sampling_seed": 0,
        },
        "degree_check": check,
        "timings_ms": steps.timings_ms,
        "errors": errors,
        "top": {
            name: [{"rank": i, **entry(pid)} for i, pid in enumerate(_rank(values, TOP), 1)]
            for name, values in measures.items()
        },
    }


def load_snapshot(path: Path | None = None) -> dict:
    """The committed snapshot ships inside the package, so the hosted image has it."""
    if path is not None:
        return json.loads(path.read_text(encoding="utf-8"))
    return json.loads(resources.files("niyam.graph").joinpath(PACKAGE_FILE).read_text("utf-8"))


def ranked(snapshot: dict, measure: str, limit: int) -> list[dict]:
    if measure not in MEASURES:
        raise ValueError(f"measure must be one of {', '.join(MEASURES)}")
    rules = snapshot.get("top", {}).get(measure)
    if not rules:
        step = "algo_degree" if measure == "in_degree" else f"gds_{measure}"
        error = snapshot.get("errors", {}).get(step) or "not in the snapshot"
        raise LookupError(f"{measure} was not computed: {error}")
    return rules[:limit]
