"""Write explicit facts through the SelfGraph SDK."""

from __future__ import annotations

import json
from contextlib import closing

from selfgraph import HydraDBStore, SelfGraph

from niyam.config import Settings
from niyam.graph.hydra import HydraBackend, open_backend
from niyam.graph.schema import NAMESPACE, SCHEMA, Facts, extract
from niyam.types import Passage


async def write(graph: SelfGraph, facts: Facts, batch_size: int = 1500):
    for kind, rows in (("entities", facts.entities), ("relations", facts.relations)):
        for start in range(0, len(rows), batch_size):
            batch = rows[start : start + batch_size]
            result = await graph.insert.facts({kind: batch})
            if result.warnings:
                print(result.warnings[0], flush=True)
            print(f"{kind} {start + len(batch)}/{len(rows)}", flush=True)


def pending(backend: HydraBackend, facts: Facts) -> Facts:
    """Skip matching facts, including batches committed before an interruption."""
    nodes = {e["id"]: e for e in facts.entities}
    edges = {(e["from_entity"], e["type"], e["to_entity"]): e for e in facts.relations}
    entities = backend.entity_index()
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
        if key not in edges:
            raise RuntimeError("Stored graph contains other relations. Use graph build --rebuild.")
        if json.loads(json.loads(row["doc"])["properties_json"]) == edges[key].get(
            "properties", {}
        ):
            del edges[key]
    return Facts(list(nodes.values()), list(edges.values()), facts.mentions, facts.resolved)


async def build(settings: Settings, passages: list[Passage], rebuild: bool = False):
    print(f"Extracting facts from {len(passages)} passages", flush=True)
    facts = extract(passages)
    stats = facts.stats()
    print(json.dumps(stats, indent=2), flush=True)
    with closing(open_backend(settings)) as backend:
        if not rebuild:
            print("Comparing stored facts", flush=True)
            facts = pending(backend, facts)
        if not facts.entities and not facts.relations:
            print("Stored facts match. No writes needed.")
        else:
            store = HydraDBStore(
                settings.hydradb_uri, auth=(settings.hydradb_user, settings.hydradb_token)
            )
            async with SelfGraph(
                store, namespace=NAMESPACE, schema=SCHEMA, schema_mode="strict", resolver="exact"
            ) as graph:
                if rebuild:
                    print("Removing the previous regulation graph", flush=True)
                    await store.delete_nodes_by(NAMESPACE, "Entity", equals={})
                await write(graph, facts)
            counts = backend.counts()
            if any(stats[k] != v for k, v in counts.items()):
                raise RuntimeError(f"Unexpected stored counts {counts}. Use graph build --rebuild.")
    settings.results_dir.mkdir(parents=True, exist_ok=True)
    (settings.results_dir / "graph_stats.json").write_text(json.dumps(stats, indent=2) + "\n")
