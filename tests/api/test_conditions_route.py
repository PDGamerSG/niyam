"""GET /conditions with fake services: no database, no network, no model."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from niyam.api.app import app
from niyam.api.deps import Services, get_services
from niyam.config import Settings
from niyam.graph.backend import MemoryBackend
from niyam.graph.citations import Edge
from niyam.trust.service import TrustService, get_trust
from niyam.types import Passage

R1 = "5c21fe85-f19e-4984-bd0b-9f4b0d76bebe"
R2 = "74fba309-e803-4091-943a-510cb845f259"
R3 = "ddd7b7c2-8a0a-43d4-ab4e-f9dec2d2b012"
PLAIN = "p-plain"
CORPUS = [
    Passage(
        pid=R1,
        document_id=3,
        passage_id="20.12.1",
        text="Subject to Rules 20.10 and 20.11, the Third Party Provider must refund.",
    ),
    Passage(
        pid=R2,
        document_id=3,
        passage_id="20.12.2",
        text="The Third Party Provider must provide a refund under Rule 20.12.1 promptly.",
    ),
    Passage(
        pid=R3,
        document_id=3,
        passage_id="20.12.3",
        text=(
            "The requirement to provide a refund within the timeframe prescribed in Rule "
            "20.12.2 does not apply where there are reasonable grounds to suspect fraud."
        ),
    ),
    Passage(pid=PLAIN, document_id=7, passage_id="2.1", text="A firm must hold capital."),
]
EDGES = [
    Edge(from_pid=R2, to_pid=R1, relation="REFERS_TO", citation="Rule 20.12.1"),
    Edge(from_pid=R3, to_pid=R2, relation="REFERS_TO", citation="Rule 20.12.2"),
]
CONTRACT = {"origin_pid", "source_pid", "rule_label", "direction", "cue", "quote", "start", "end"}


class EmptyTrustGraph:
    relations = SimpleNamespace(iterate=lambda **_: [])
    entities = SimpleNamespace(get=lambda _: None)


def client_for(backend, trust_graph=None):
    services = Services(Settings(), passages=CORPUS, backend=backend)
    trust = TrustService(Settings(), graph=trust_graph or EmptyTrustGraph())
    app.dependency_overrides[get_services] = lambda: services
    app.dependency_overrides[get_trust] = lambda: trust
    return TestClient(app)


@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    app.dependency_overrides.clear()


def test_contract_shape_and_incoming_limitation():
    client = client_for(MemoryBackend(EDGES))
    response = client.get("/conditions", params={"pid": [R2, R2]})
    assert response.status_code == 200
    body = response.json()
    assert {"items", "checked", "skipped", "warnings"} <= set(body)
    assert body["checked"] == 3
    assert body["skipped"] == 0
    assert body["warnings"] == []
    assert body["obligations_status"] == "none stored"
    by_source = {item["source_pid"]: item for item in body["items"]}
    limit = by_source[R3]
    assert CONTRACT | {"target_pid"} <= set(limit)
    assert limit["origin_pid"] == R2
    assert limit["direction"] == "incoming"
    assert limit["cue"] == "does not apply"
    assert limit["rule_label"] == "COBS 20.12.3"
    assert limit["target_pid"] == R2
    text = CORPUS[2].text
    assert text[limit["start"] : limit["end"]] == limit["quote"]
    # The rule 20.12.2 cites is scanned too; its target is not one rule.
    assert by_source[R1]["direction"] == "outgoing"
    assert by_source[R1]["target_pid"] is None


def test_graph_unavailable_still_answers():
    class Down:
        def out_edges(self, *_):
            raise RuntimeError("HydraDB read timeout after 2s")

        in_edges = out_edges

    client = client_for(Down())
    body = client.get("/conditions", params={"pid": [R3]}).json()
    assert body["checked"] == 1
    assert body["items"][0]["direction"] == "self"
    assert body["items"][0]["target_pid"] is None
    assert body["graph_checked"] is False
    assert "Graph unavailable" in body["warnings"][0]


def test_no_match_and_no_obligation_read():
    class Explodes:
        def __getattr__(self, name):
            raise AssertionError("the trust graph must not be read")

    client = client_for(MemoryBackend(EDGES), trust_graph=Explodes())
    body = client.get("/conditions", params={"pid": PLAIN, "obligations": "false"}).json()
    assert body["items"] == []
    assert body["message"] == "No matching phrase found in the rules checked."
    assert body["obligations_status"] == "not checked"


def test_bad_requests():
    client = client_for(MemoryBackend(EDGES))
    assert client.get("/conditions").status_code == 422
    eleven = [f"pid-{n}" for n in range(11)]
    assert client.get("/conditions", params={"pid": eleven}).status_code == 422
    missing = client.get("/conditions", params={"pid": [R2, "nope"]})
    assert missing.status_code == 404
    assert "nope" in missing.json()["detail"]
