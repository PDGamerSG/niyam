import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from selfgraph import Schema

from niyam.graph.backend import GraphBackend
from niyam.graph.build import SMALLEST_BATCH, write
from niyam.graph.hydra import HydraBackend, open_backend
from niyam.graph.schema import SCHEMA, extract
from niyam.types import Passage


def test_schema_and_terms():
    passages = [
        Passage(
            pid="a",
            document_id=7,
            passage_id="3.2",
            text='"Payment Service Provider" means a provider.',
        ),
        Passage(
            pid="b",
            document_id=7,
            passage_id="3.2.1",
            text="A Payment Service Provider must comply with Section 3.2.",
        ),
    ]
    facts = extract(passages)
    assert isinstance(SCHEMA, Schema)
    assert facts.stats()["edges"] == {"PART_OF": 2, "DEFINES": 1, "USES_TERM": 1, "REFERS_TO": 1}
    assert facts.stats()["share_resolved"] == 1
    assert facts.entities[2]["properties"] == passages[1].model_dump()
    assert {
        "from_entity": "passage:b",
        "type": "PART_OF",
        "to_entity": "passage:a",
    } in facts.relations


async def test_write_entities_before_relations():
    graph = MagicMock()
    graph.insert.facts = AsyncMock(return_value=SimpleNamespace(warnings=[]))
    p = Passage(pid="s", document_id=7, passage_id="9", text="Provision")
    facts = extract([p])
    await write(graph, facts, batch_size=1)
    calls = graph.insert.facts.call_args_list
    assert [list(c.args[0]) for c in calls] == [["entities"], ["entities"], ["relations"]]


async def test_write_splits_a_batch_that_times_out():
    from selfgraph.errors import StoreError

    sizes = []

    async def facts(payload):
        (rows,) = payload.values()
        sizes.append(len(rows))
        if len(rows) > 2 * SMALLEST_BATCH:
            raise StoreError("HydraDB query failed: client_query_runtime exceeded query timeout")
        return SimpleNamespace(warnings=[])

    graph = MagicMock()
    graph.insert.facts = facts
    rows = [{"id": str(i)} for i in range(4 * SMALLEST_BATCH)]
    await write(graph, SimpleNamespace(entities=rows, relations=[]), batch_size=len(rows))
    assert sizes == [4 * SMALLEST_BATCH, 2 * SMALLEST_BATCH, 2 * SMALLEST_BATCH]


async def test_write_raises_other_store_errors():
    from selfgraph.errors import StoreError

    graph = MagicMock()
    graph.insert.facts = AsyncMock(side_effect=StoreError("schema violation"))
    rows = [{"id": str(i)} for i in range(4 * SMALLEST_BATCH)]
    with pytest.raises(StoreError):
        await write(graph, SimpleNamespace(entities=rows, relations=[]))
    assert graph.insert.facts.call_count == 1


def test_bolt_batch_decodes_selfgraph_properties():
    driver = MagicMock()
    run = driver.session.return_value.__enter__.return_value.run
    props = {"evidence": "See Rule 1", "confidence": 0.85, "citation": "Rule 1", "resolver": "rule"}
    run.return_value.data.return_value = [
        {
            "src": "passage:a",
            "dst": "passage:b",
            "kind": "REFERS_TO",
            "doc": json.dumps({"properties_json": json.dumps(props)}),
        }
    ]
    backend = HydraBackend(driver)
    assert isinstance(backend, GraphBackend)
    assert backend.out_edges([]) == []
    (edge,) = backend.out_edges(["a", "c", "a"])
    assert run.call_count == 1 and len(run.call_args.kwargs["ids"]) == 2
    assert edge.confidence == 0.85 and edge.evidence == "See Rule 1"
    assert edge.from_pid == "a" and edge.to_pid == "b"
    assert backend.in_edges(["b"]) == [edge]
    assert run.call_count == 2


def test_scan_splits_a_read_that_times_out():
    backend = HydraBackend(MagicMock())
    sizes = []

    def query(cypher, *, ids, **_):
        sizes.append(len(ids))
        if len(ids) > 64:
            raise RuntimeError("HydraDB read timeout after 30s")
        return [{"iid": i} for i in ids]

    backend.query = query
    rows = list(backend.scan([{"iid": str(i)} for i in range(256)], "MATCH"))
    assert len(rows) == 256 and sizes == [256, 128, 64, 64, 128, 64, 64]


@pytest.mark.live
def test_stored_citation_round_trip():
    from niyam.config import get_settings
    from niyam.data import load_corpus

    backend = open_backend()
    try:
        passages = load_corpus(get_settings().corpus_dir)
        assert backend.counts()["nodes"]["Passage"] == len(passages)
        edge = backend.out_edges([p.pid for p in passages[:100]])[0]
        assert edge.citation and edge.citation in edge.evidence
        assert edge in backend.in_edges([edge.to_pid])
    finally:
        backend.close()


def test_repeat_build_skips_matching_rows_and_resumes_incomplete_batches():
    from niyam.graph.build import pending

    facts = extract([Passage(pid="s", document_id=7, passage_id="9", text="Provision")])
    nodes = [
        {
            "sid": e["id"],
            "doc": json.dumps(
                {
                    "name": e["name"],
                    "type": e["type"],
                    "properties_json": json.dumps(e["properties"]),
                }
            ),
        }
        for e in facts.entities
    ]
    edges = [
        {
            "src": "passage:s",
            "kind": "PART_OF",
            "dst": "document:7",
            "doc": json.dumps({"properties_json": "{}"}),
        }
    ]
    backend = MagicMock()
    backend.scan.side_effect = [nodes, edges, nodes, [], nodes[:1], []]
    matched = pending(backend, facts)
    assert not matched.entities and not matched.relations
    interrupted = pending(backend, facts)
    assert not interrupted.entities and interrupted.relations == facts.relations
    assert pending(backend, facts).entities == facts.entities[1:]
