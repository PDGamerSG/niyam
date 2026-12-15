"""GET /rule-context: parent passages and term definitions, read only.

A fake Bolt driver stands in for HydraDB. It answers only by SelfGraph's integer keys
of full entity ids, so a term looked up with a `passage:` key finds nothing.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable
from selfgraph.stores.hydradb import _sk

from niyam.api.app import app
from niyam.api.deps import Services, get_services
from niyam.config import Settings
from niyam.graph.backend import MemoryBackend
from niyam.graph.hydra import HydraBackend
from niyam.graph.schema import NAMESPACE
from niyam.types import Passage

CIB_RULE = "c072ed7d-af2a-4802-b16f-4355aa292817"
CIB_DEF = "ee6c90c9-3b12-416e-bbf2-40e41029fa7c"
CIB_HEAD = "b9428e25-67a6-422d-bfb8-cea746aa9bb7"
GCI_A = "b1047d46-e92a-49df-947f-9a5b5e2c4bc0"
GCI_B = "aaaa8664-9680-47b2-82b1-a61cf70e565f"
GCI_HEAD = "89c9e41c-58d8-4c5e-94e6-6330df224007"
PSU_RULE = "9e69f77e-6b54-411e-bb70-41a02ee9e6cd"
GLO = "6fe4e84c-3379-4d77-9924-0b8cdbebf23e"
PLAIN = "11111111-2222-3333-4444-555555555555"

GLOSSARY_TEXT = (
    "Guidance\nDefined Terms\tDefinitions\n"
    + "".join(f"Filler Term {i}\tMeans filler text number {i} for the table.\n" for i in range(300))
    + "Payment Service User\tMeans a Person when making use of a Payment Service in the "
    "capacity of either Payer or Payee, or both.\n"
    "Service Provider\tMeans for the purpose of FUNDS, a Person who is delegated an activity.\n"
    "Captive Insurance\tHas the meaning given in CIB 1.2.1.\n"
    "Cell\tMeans a cell created by a Protected Cell Company:\n(a)\tfor one purpose; or\n"
    "(b)\tfor another.\n"
    "/Table\n"
)

CORPUS = [
    Passage(
        pid=CIB_RULE,
        document_id=2,
        passage_id="4.4.1",
        text=(
            "A Captive Cell that is conducting Captive Insurance Business (an active Cell) "
            "must meet the minimum solvency criterion."
        ),
    ),
    Passage(
        pid=CIB_DEF,
        document_id=2,
        passage_id="1.2.1",
        text=(
            "Captive Insurance Business means the business of effecting or carrying out "
            "Contracts of Insurance as a Class 1, Class 2, Class 3 or Class 4 Captive Insurer."
        ),
    ),
    Passage(pid=CIB_HEAD, document_id=2, passage_id="4.4", text="Minimum solvency criterion"),
    Passage(
        pid=GCI_A,
        document_id=17,
        passage_id="Schedule 1.Part 2.Chapter 18.78.(3)",
        text=(
            'In sub paragraph (2)(c), a "Group of Connected Individuals" means—\n'
            "(a)\tin relation to a party disposing of Shares, a single group of persons.\n"
            'A "Body Corporate" means a company.'
        ),
    ),
    Passage(
        pid=GCI_B,
        document_id=17,
        passage_id="Schedule 2.32.(4)",
        text='A "Group of Connected Individuals" means—\n(a)\ta single group of persons.',
    ),
    Passage(
        pid=GCI_HEAD,
        document_id=17,
        passage_id="Schedule 1.Part 2.Chapter 18.78.",
        text="Activities carried on in connection with the sale of a Body Corporate",
    ),
    Passage(
        pid=PSU_RULE,
        document_id=3,
        passage_id="19.17.1",
        text=(
            "A Payment Service User is entitled to redress only if it notifies its Payment "
            "Service Provider without undue delay."
        ),
    ),
    Passage(pid=GLO, document_id=8, passage_id="1.2.1.Guidance.4.", text=GLOSSARY_TEXT),
    Passage(pid=PLAIN, document_id=7, passage_id="9.9", text="nothing defined here at all."),
]
BY_PID = {p.pid: p for p in CORPUS}

CIB_TERM = "term:captive-insurance-business"
GCI_TERM = "term:group-of-connected-individuals"
RELATIONS = [
    (f"passage:{CIB_RULE}", "PART_OF", f"passage:{CIB_HEAD}"),
    (f"passage:{CIB_RULE}", "USES_TERM", CIB_TERM),
    (f"passage:{CIB_DEF}", "DEFINES", CIB_TERM),
    (f"passage:{CIB_DEF}", "PART_OF", "document:2"),
    (f"passage:{GCI_A}", "PART_OF", f"passage:{GCI_HEAD}"),
    (f"passage:{GCI_A}", "DEFINES", GCI_TERM),
    (f"passage:{GCI_B}", "DEFINES", GCI_TERM),
    (f"passage:{PSU_RULE}", "PART_OF", "document:3"),
    (f"passage:{PLAIN}", "PART_OF", "document:7"),
    # A citation edge must not show up in the context.
    (f"passage:{CIB_RULE}", "REFERS_TO", f"passage:{CIB_DEF}"),
]
NAMES = {CIB_TERM: "Captive Insurance Business", GCI_TERM: "Group of Connected Individuals"}


class FakeResult(list):
    def data(self):
        return list(self)


class FakeSession:
    def __init__(self, driver: FakeDriver):
        self.driver = driver

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def run(self, query, **params):
        self.driver.queries.append((query.text, params))
        if self.driver.down:
            raise ServiceUnavailable("connection refused")
        assert params["ns"] == NAMESPACE
        ids, types = set(params["ids"]), set(params["types"])
        if "()-[r:RELATES]->(a:Entity)" in query.text:
            return FakeResult(
                {"src": src, "dst": dst, "name": NAMES.get(dst)}
                for src, kind, dst in RELATIONS
                if _sk(NAMESPACE, dst) in ids and kind in types
            )
        return FakeResult(
            {"src": src, "dst": dst, "kind": kind}
            for src, kind, dst in RELATIONS
            if _sk(NAMESPACE, src) in ids and kind in types
        )

    def last_bookmarks(self):
        return SimpleNamespace(raw_values=set())


class FakeDriver:
    def __init__(self, down: bool = False):
        self.down = down
        self.queries: list = []

    def session(self, **_):
        return FakeSession(self)

    def close(self):
        pass


def get(pids, backend=None, status=200):
    services = Services(Settings(), passages=CORPUS, backend=backend or HydraBackend(FakeDriver()))
    app.dependency_overrides[get_services] = lambda: services
    try:
        response = TestClient(app).get("/rule-context", params=[("pid", p) for p in pids])
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == status, response.text
    return response.json()


def assert_slices(body):
    for rule in body["rules"]:
        for item in rule["definitions"]:
            text = BY_PID[item["defining_pid"]].text
            assert text[item["start"] : item["end"]] == item["quote"]


def test_term_use_leads_to_the_defining_rule_and_the_parent():
    body = get([CIB_RULE])
    assert body["partial"] is False and body["warnings"] == []
    (rule,) = body["rules"]
    assert rule["pid"] == CIB_RULE and rule["label"] == "CIB 4.4.1"
    assert rule["parent"] == {
        "pid": CIB_HEAD,
        "label": "CIB 4.4",
        "excerpt": "Minimum solvency criterion",
        "document_id": 2,
    }
    graph = [d for d in rule["definitions"] if d["source_kind"] == "graph"]
    assert len(graph) == 1
    definition = graph[0]
    assert definition["term"] == "Captive Insurance Business"
    assert definition["defining_pid"] == CIB_DEF and definition["book"] == "CIB"
    assert definition["quote"] == BY_PID[CIB_DEF].text
    assert definition["defined_here"] is False
    assert "may be limited" in definition["scope_warning"]
    assert_slices(body)


def test_term_reads_use_term_keys_not_passage_keys():
    driver = FakeDriver()
    get([CIB_RULE], backend=HydraBackend(driver))
    (_, links), (_, definers) = driver.queries
    assert links["ids"] == [_sk(NAMESPACE, f"passage:{CIB_RULE}")]
    assert definers["ids"] == [_sk(NAMESPACE, CIB_TERM)]
    assert definers["types"] == ["DEFINES"]


def test_glossary_rows_are_exact_and_skip_parts_of_longer_names():
    rule = get([CIB_RULE])["rules"][0]
    glossary = {d["term"]: d for d in rule["definitions"] if d["source_kind"] == "glossary"}
    # "Captive Insurance" sits inside the graph term "Captive Insurance Business".
    assert set(glossary) == {"Cell"}
    cell = glossary["Cell"]
    assert cell["defining_pid"] == GLO and cell["book"] == "GLO"
    assert cell["quote"].startswith("Cell\tMeans") and cell["quote"].endswith("for another.")
    assert "narrower meaning" in cell["scope_warning"]


def test_two_definitions_of_one_term_both_show_with_their_scope():
    body = get([GCI_A])
    definitions = [d for d in body["rules"][0]["definitions"] if d["source_kind"] == "graph"]
    assert [d["defining_pid"] for d in definitions] == [GCI_A, GCI_B]
    own, other = definitions
    assert own["defined_here"] is True
    assert own["quote"].startswith("In sub paragraph (2)(c)")
    assert "Body Corporate" not in own["quote"]
    assert own["scope_warning"] == 'Limited by its own words: "In sub paragraph (2)(c)".'
    assert "2 passages define this term" in other["scope_warning"]
    assert_slices(body)


def test_document_parent_has_no_pid():
    rule = get([PSU_RULE])["rules"][0]
    assert rule["parent"] == {
        "pid": None,
        "label": "COBS (whole document)",
        "excerpt": "",
        "document_id": 3,
    }


def test_definition_late_in_the_glossary():
    body = get([PSU_RULE])
    terms = {d["term"]: d for d in body["rules"][0]["definitions"]}
    # "Service Provider" is only part of "Payment Service Provider" here.
    assert set(terms) == {"Payment Service User"}
    row = terms["Payment Service User"]
    assert row["source_kind"] == "glossary" and row["start"] > 8000
    assert row["quote"].endswith("or both.")
    assert_slices(body)


def test_no_matches():
    body = get([PLAIN])
    assert body["rules"][0]["definitions"] == []
    assert body["rules"][0]["parent"]["pid"] is None
    assert body["partial"] is False


def test_graph_down_gives_a_partial_answer_with_glossary_rows():
    body = get([CIB_RULE], backend=HydraBackend(FakeDriver(down=True)))
    assert body["partial"] is True
    assert body["warnings"][0].startswith("Graph unavailable")
    rule = body["rules"][0]
    assert rule["parent"] is None
    assert {d["source_kind"] for d in rule["definitions"]} == {"glossary"}


def test_backend_without_query_support_is_partial():
    body = get([CIB_RULE], backend=MemoryBackend([]))
    assert body["partial"] is True and "need HydraDB" in body["warnings"][0]


def test_graph_not_built_is_partial(monkeypatch):
    import niyam.graph.hydra

    def refuse(**_):
        raise OSError("no")

    monkeypatch.setattr(niyam.graph.hydra, "open_backend", refuse)
    services = Services(Settings(), passages=CORPUS)
    app.dependency_overrides[get_services] = lambda: services
    try:
        body = TestClient(app).get("/rule-context", params={"pid": CIB_RULE}).json()
    finally:
        app.dependency_overrides.clear()
    assert body["partial"] is True and "OSError: no" in body["warnings"][0]


def test_duplicates_collapse_and_order_is_kept():
    body = get([GCI_A, CIB_RULE, GCI_A])
    assert [r["pid"] for r in body["rules"]] == [GCI_A, CIB_RULE]


@pytest.mark.parametrize(
    ("pids", "status"),
    [([], 422), (["missing"], 404), ([f"p{i}" for i in range(11)], 422)],
)
def test_bad_requests(pids, status):
    get(pids, status=status)


def test_citation_edges_are_not_context():
    body = get([CIB_RULE])
    pids = {d["defining_pid"] for d in body["rules"][0]["definitions"]}
    assert pids == {CIB_DEF, GLO}


@pytest.mark.live
def test_live_cib_term_leads_to_its_definition(monkeypatch):
    """Read only. Needs the built graph on a local HydraDB node and the corpus."""
    import os
    from contextlib import closing

    from niyam.config import get_settings
    from niyam.graph.hydra import open_backend
    from niyam.graph.rule_context import read_definers, read_links

    monkeypatch.setenv(
        "NIYAM_HYDRADB_URI", os.getenv("NIYAM_LIVE_HYDRADB_URI", "bolt://127.0.0.1:7687")
    )
    get_settings.cache_clear()
    with closing(open_backend()) as backend:
        links = read_links(backend, [CIB_RULE])
        assert (CIB_RULE, "PART_OF", f"passage:{CIB_HEAD}") in links
        assert (CIB_RULE, "USES_TERM", CIB_TERM) in links
        definers, names = read_definers(backend, [CIB_TERM, GCI_TERM])
    assert definers[CIB_TERM] == [CIB_DEF]
    assert names[CIB_TERM] == "Captive Insurance Business"
    assert sorted(definers[GCI_TERM]) == sorted([GCI_A, GCI_B])
