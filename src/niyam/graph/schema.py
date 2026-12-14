"""SelfGraph schema and deterministic conversion of corpus text to facts."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from selfgraph import Schema

from niyam.graph.aliases import ALIASES
from niyam.graph.citations import Resolver
from niyam.types import Passage

NAMESPACE = "niyam-regulations"


def _properties(**fields):
    return [{"name": k, "type": v, "required": True} for k, v in fields.items()]


def _relation(name, *targets, **fields):
    return {
        "type": name,
        "from": {"types": ["Passage"]},
        "to": {"types": targets},
        "properties": _properties(**fields),
    }


SCHEMA = Schema.model_validate(
    {
        "entities": [
            {"name": "Document", "properties": _properties(document_id="integer")},
            {
                "name": "Passage",
                "properties": _properties(
                    pid="string", document_id="integer", passage_id="string", text="string"
                ),
            },
            {"name": "Term"},
        ],
        "relations": [
            _relation("PART_OF", "Document", "Passage"),
            _relation(
                "REFERS_TO",
                "Passage",
                evidence="string",
                citation="string",
                resolver="string",
                confidence="float",
            ),
            _relation("DEFINES", "Term"),
            _relation("USES_TERM", "Term"),
        ],
    }
)

_DEFINITION = re.compile(
    r'(?:^|["“])([A-Z][A-Za-z]+(?: (?:[A-Z][A-Za-z]+|of|and)){1,6})["”]? means\b',
    re.M,
)


@dataclass
class Facts:
    entities: list[dict]
    relations: list[dict]
    mentions: int
    resolved: int

    def stats(self):
        return {
            "nodes": dict(Counter(n["type"] for n in self.entities)),
            "edges": dict(Counter(e["type"] for e in self.relations)),
            "mentions": self.mentions,
            "resolved": self.resolved,
            "share_resolved": self.resolved / self.mentions if self.mentions else 0,
        }


def _hierarchy(key):
    key = re.sub(r"(?<!\.)\(", ".(", key.strip(".").lower())
    return tuple(part.strip() for part in key.split(".") if part.strip())


def extract(passages: list[Passage]) -> Facts:
    resolver = Resolver(passages)
    facts = Facts([], [], 0, 0)
    hierarchy = defaultdict(list)
    definitions = defaultdict(set)
    for doc in resolver.first:
        title = ALIASES.get(doc, (f"Document {doc}",))[0]
        facts.entities.append(
            {
                "id": f"document:{doc}",
                "type": "Document",
                "name": title,
                "properties": {"document_id": doc},
            }
        )
    for p in passages:
        sid = "passage:" + p.pid
        hierarchy[p.document_id, _hierarchy(p.passage_id)].append(sid)
        facts.entities.append(
            {
                "id": sid,
                "type": "Passage",
                "name": f"{p.document_id} {p.passage_id}",
                "properties": p.model_dump(),
            }
        )
        for term in _DEFINITION.findall(p.text):
            definitions[term].add(sid)
    terms = {term: "term:" + term.lower().replace(" ", "-") for term in definitions}
    for term, tid in terms.items():
        facts.entities.append({"id": tid, "type": "Term", "name": term})
    vocabulary = re.compile(r"\b(?:" + "|".join(sorted(terms, key=len, reverse=True)) + r")\b")
    for p in passages:
        sid = "passage:" + p.pid
        path = _hierarchy(p.passage_id)[:-1]
        while path and (p.document_id, path) not in hierarchy:
            path = path[:-1]
        parents = hierarchy.get((p.document_id, path), []) if path else []
        # A duplicated heading cannot identify a unique parent.
        parent = parents[0] if len(parents) == 1 else f"document:{p.document_id}"
        facts.relations.append({"from_entity": sid, "type": "PART_OF", "to_entity": parent})
        edges, total, resolved = resolver.resolve(p)
        facts.mentions += total
        facts.resolved += resolved
        for edge in edges:
            facts.relations.append(
                {
                    "from_entity": sid,
                    "type": edge.relation,
                    "to_entity": "passage:" + edge.to_pid,
                    "properties": edge.model_dump(exclude={"from_pid", "to_pid", "relation"}),
                }
            )
        if terms:
            for term in sorted(set(vocabulary.findall(p.text))):
                relation = "DEFINES" if sid in definitions[term] else "USES_TERM"
                facts.relations.append(
                    {"from_entity": sid, "type": relation, "to_entity": terms[term]}
                )
    return facts
