"""Citation evidence written by the graph build, on an embedded Kuzu store."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from conftest import PASSAGES
from selfgraph import KuzuStore, SelfGraph

from niyam.graph.build import evidence_keys, missing_evidence, pending, sync, write
from niyam.graph.schema import NAMESPACE, SCHEMA, Facts, extract
from niyam.types import Passage

CORPUS = [Passage(**row) for row in PASSAGES]


def _without_evidence(facts: Facts) -> Facts:
    relations = [{k: v for k, v in r.items() if k != "evidence"} for r in facts.relations]
    return Facts(facts.entities, relations, facts.mentions, facts.resolved)


async def _edges(graph):
    rows = []
    async for rel in graph.relations.iterate():
        rows.append(
            (rel.from_entity, rel.type, rel.to_entity, rel.properties, rel.revision, rel.created_at)
        )
    return sorted(rows, key=lambda r: r[:3])


@pytest.fixture
async def graph(tmp_path):
    store = KuzuStore(str(tmp_path / "graph.kuzu"))
    async with SelfGraph(
        store, namespace=NAMESPACE, schema=SCHEMA, schema_mode="strict", resolver="exact"
    ) as g:
        yield g


def test_every_citation_edge_carries_its_source_record():
    facts = extract(CORPUS)
    refs = [r for r in facts.relations if r["type"] == "REFERS_TO"]
    assert refs
    for rel in refs:
        (ev,) = rel["evidence"]
        source = next(p for p in CORPUS if "passage:" + p.pid == rel["from_entity"])
        assert ev["source_id"] == source.pid
        assert ev["quote"] == rel["properties"]["citation"]
        assert ev["confidence"] == rel["properties"]["confidence"]
        assert source.text[ev["start_offset"] : ev["end_offset"]] == ev["quote"]
    others = [r for r in facts.relations if r["type"] != "REFERS_TO"]
    assert all("evidence" not in r for r in others)
    assert len(evidence_keys(refs)) == len(refs)


async def test_old_graph_is_upgraded_without_changing_edges(graph):
    facts = extract(CORPUS)
    refs = [r for r in facts.relations if r["type"] == "REFERS_TO"]
    await write(graph, _without_evidence(facts))
    before = await _edges(graph)
    assert len(await missing_evidence(graph, refs)) == len(refs)

    report = await sync(graph, facts, Facts([], [], 0, 0))

    assert await _edges(graph) == before  # same edges, properties, revisions and times
    assert await missing_evidence(graph, refs) == []
    for rel in refs:
        stored = (
            await graph.relations.list(
                from_entity=rel["from_entity"], type="REFERS_TO", to_entity=rel["to_entity"]
            )
        ).items[0]
        (ev,) = (await graph.relations.evidence(stored.id)).items
        assert ev.quote == rel["properties"]["citation"]
        assert ev.source_id == rel["from_entity"].removeprefix("passage:")
        assert ev.confidence == rel["properties"]["confidence"]
    # Only the structural relations (PART_OF here) are left without evidence.
    part_of = sum(r["type"] == "PART_OF" for r in facts.relations)
    assert report["lint"]["unsupported_fact"] == part_of
    assert report["counts"]["relation_types"]["REFERS_TO"] == len(refs)


async def test_sync_is_idempotent(graph, capsys):
    facts = extract(CORPUS)
    await write(graph, facts)
    capsys.readouterr()
    await sync(graph, facts, Facts([], [], 0, 0))
    assert "No writes needed" in capsys.readouterr().out
    refs = [r for r in facts.relations if r["type"] == "REFERS_TO"]
    for rel in refs:
        stored = (await graph.relations.list(from_entity=rel["from_entity"])).items
        for item in stored:
            assert len((await graph.relations.evidence(item.id)).items) <= 1


def test_pending_ignores_trust_layer_types():
    facts = extract([Passage(pid="s", document_id=7, passage_id="9", text="Provision")])
    backend = MagicMock()
    backend.entity_index.return_value = [
        {"iid": 1, "kind": "Passage"},
        {"iid": 2, "kind": "Obligation"},
    ]
    backend.scan.side_effect = lambda entities, query: (
        [] if "RELATES" in query else [{"sid": "passage:s", "doc": "{}"}][:0]
    )
    result = pending(backend, facts)
    scanned = backend.scan.call_args_list[0].args[0]
    assert scanned == [{"iid": 1, "kind": "Passage"}]
    assert result.entities == facts.entities
