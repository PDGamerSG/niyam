"""Write explicit facts through the SelfGraph SDK."""

from __future__ import annotations

import json
from contextlib import closing
from typing import Any

from selfgraph import HydraDBStore, SelfGraph
from selfgraph.errors import StoreError
from selfgraph.ids import evidence_id, relation_id

from niyam.config import Settings
from niyam.graph.hydra import HydraBackend, open_backend
from niyam.graph.schema import (
    NAMESPACE,
    SCHEMA,
    TRUST_ENTITY_TYPES,
    TRUST_RELATION_TYPES,
    Facts,
    extract,
)
from niyam.types import Passage

# SelfGraph stores each evidence record as a node with this label.
EVIDENCE_LABEL = "Evidence"
EVIDENCE_BATCH = 256


# A loaded node shortens its query deadline, and a large batch can then run out of
# time. Such a batch is split in half and sent again, down to this size. Writing a
# fact again with the same properties changes nothing, so a retry is safe.
SMALLEST_BATCH = 50


async def insert(graph: SelfGraph, kind: str, batch: list[dict]) -> list[str]:
    """Insert one batch, splitting it on a query timeout. Returns the warnings."""
    try:
        result = await graph.insert.facts({kind: batch})
    except StoreError as exc:
        if "timeout" not in str(exc).lower() or len(batch) <= SMALLEST_BATCH:
            raise
        half = len(batch) // 2
        print(f"{kind}: query timeout on {len(batch)} rows, retrying in two halves", flush=True)
        return await insert(graph, kind, batch[:half]) + await insert(graph, kind, batch[half:])
    return list(result.warnings or [])


async def write(graph: SelfGraph, facts: Facts, batch_size: int = 1500):
    for kind, rows in (("entities", facts.entities), ("relations", facts.relations)):
        for start in range(0, len(rows), batch_size):
            batch = rows[start : start + batch_size]
            warnings = await insert(graph, kind, batch)
            if warnings:
                print(warnings[0], flush=True)
            print(f"{kind} {start + len(batch)}/{len(rows)}", flush=True)


def pending(backend: HydraBackend, facts: Facts) -> Facts:
    """Skip matching facts, including batches committed before an interruption."""
    nodes = {e["id"]: e for e in facts.entities}
    edges = {(e["from_entity"], e["type"], e["to_entity"]): e for e in facts.relations}
    # Obligations and reviewers belong to the trust layer, not to the build.
    entities = [row for row in backend.entity_index() if row["kind"] not in TRUST_ENTITY_TYPES]
    for row in backend.scan(
        entities,
        "MATCH (n:Entity) WHERE n.id IN $ids AND NOT n.ns <> $ns RETURN n.sid AS sid, n.doc AS doc",
    ):
        expected = nodes.get(row["sid"])
        if not expected:
            raise RuntimeError("Stored graph contains other entities. Use graph build --rebuild.")
        stored = json.loads(row["doc"])
        if all(stored[k] == expected[k] for k in ("name", "type")) and json.loads(
            stored["properties_json"]
        ) == expected.get("properties", {}):
            del nodes[row["sid"]]
    for row in backend.scan(
        entities,
        "MATCH (a:Entity)-[r:RELATES]->() WHERE a.id IN $ids "
        "AND NOT r.ns <> $ns AND NOT r.is_current <> true "
        "RETURN r.fa AS src, r.etype AS kind, r.tb AS dst, r.doc AS doc",
    ):
        key = row["src"], row["kind"], row["dst"]
        if row["kind"] in TRUST_RELATION_TYPES:
            continue
        if key not in edges:
            raise RuntimeError("Stored graph contains other relations. Use graph build --rebuild.")
        if json.loads(json.loads(row["doc"])["properties_json"]) == edges[key].get(
            "properties", {}
        ):
            del edges[key]
    return Facts(list(nodes.values()), list(edges.values()), facts.mentions, facts.resolved)


def evidence_keys(relations: list[dict]) -> dict[str, tuple[str, str, str]]:
    """The id SelfGraph gives each evidence record of these relations, mapped to its relation.

    Evidence passed to `insert.facts` without a source gets the source version
    "<source_id>:manual", so the id can be computed before anything is written.
    """
    keys = {}
    for rel in relations:
        rid = relation_id(rel["from_entity"], rel["type"], rel["to_entity"])
        for ev in rel.get("evidence", []):
            evid = evidence_id(
                rid,
                ev["source_id"],
                f"{ev['source_id']}:manual",
                ev.get("chunk_id"),
                ev.get("quote"),
                ev.get("start_offset"),
                ev.get("end_offset"),
            )
            keys[evid] = (rel["from_entity"], rel["type"], rel["to_entity"])
    return keys


async def missing_evidence(graph: SelfGraph, relations: list[dict]) -> list[dict]:
    """Relations whose evidence records are not all stored yet.

    A graph built before evidence was added has every citation edge with the same
    properties but no evidence, so `pending` alone would call it complete. This reads
    the evidence nodes by id through the store's `match_nodes` primitive, which every
    SelfGraph store implements, so it works on HydraDB and on embedded Kuzu alike.
    """
    keys = evidence_keys(relations)
    ids = list(keys)
    stored: set[str] = set()
    for start in range(0, len(ids), EVIDENCE_BATCH):
        batch = ids[start : start + EVIDENCE_BATCH]
        rows = await graph.store.match_nodes(
            NAMESPACE, EVIDENCE_LABEL, any_of={"id": batch}, limit=len(batch)
        )
        stored.update(row["id"] for row in rows)
    lacking = {key for evid, key in keys.items() if evid not in stored}
    return [r for r in relations if (r["from_entity"], r["type"], r["to_entity"]) in lacking]


async def add_missing_evidence(graph: SelfGraph, facts: Facts, todo: Facts) -> Facts:
    """Add to `todo` the matched relations that still lack their evidence.

    Writing such a relation again with the same properties keeps its revision and
    its properties and only adds the evidence records.
    """
    queued = {(r["from_entity"], r["type"], r["to_entity"]) for r in todo.relations}
    matched = [
        r
        for r in facts.relations
        if r.get("evidence") and (r["from_entity"], r["type"], r["to_entity"]) not in queued
    ]
    upgrade = await missing_evidence(graph, matched)
    if upgrade:
        print(f"{len(upgrade)} stored relations have no evidence yet", flush=True)
    return Facts(todo.entities, todo.relations + upgrade, todo.mentions, todo.resolved)


def without_trust(counts: dict[str, dict[str, int]]) -> dict[str, dict[str, int]]:
    """Stored counts without the types the trust layer writes."""
    skip = set(TRUST_ENTITY_TYPES) | set(TRUST_RELATION_TYPES)
    return {
        group: {kind: n for kind, n in values.items() if kind not in skip}
        for group, values in counts.items()
    }


async def sync(graph: SelfGraph, facts: Facts, todo: Facts) -> dict[str, Any]:
    """Write what is pending, upgrade relations without evidence, then lint the graph."""
    from niyam.trust.readiness import readiness_report

    todo = await add_missing_evidence(graph, facts, todo)
    if not todo.entities and not todo.relations:
        print("Stored facts match. No writes needed.", flush=True)
    else:
        await write(graph, todo)
    print("Checking graph readiness", flush=True)
    return await readiness_report(graph)


async def build(settings: Settings, passages: list[Passage], rebuild: bool = False):
    print(f"Extracting facts from {len(passages)} passages", flush=True)
    facts = extract(passages)
    stats = facts.stats()
    print(json.dumps(stats, indent=2), flush=True)
    with closing(open_backend(settings)) as backend:
        todo = facts
        if not rebuild:
            print("Comparing stored facts", flush=True)
            todo = pending(backend, facts)
        store = HydraDBStore(
            settings.hydradb_uri, auth=(settings.hydradb_user, settings.hydradb_token)
        )
        async with SelfGraph(
            store, namespace=NAMESPACE, schema=SCHEMA, schema_mode="strict", resolver="exact"
        ) as graph:
            if rebuild:
                print("Removing the previous regulation graph", flush=True)
                await store.delete_nodes_by(NAMESPACE, "Entity", equals={})
            report = await sync(graph, facts, todo)
        counts = without_trust(backend.counts())
        if any(stats[k] != v for k, v in counts.items()):
            raise RuntimeError(f"Unexpected stored counts {counts}. Use graph build --rebuild.")
    print(json.dumps({"readiness": report}, indent=2), flush=True)
    stats["readiness"] = report
    settings.results_dir.mkdir(parents=True, exist_ok=True)
    (settings.results_dir / "graph_stats.json").write_text(json.dumps(stats, indent=2) + "\n")
