"""Obligation register: who must, must not, may or should do what, from one passage.

Extraction runs on demand, one passage at a time, with the project's own LLM client
(`niyam.answer.llm.LLMClient`, which works with the API or the Claude CLI and caches
every call). The model must return strict JSON. Every record is checked before it is
stored: the modality must be one of four words and the quote must really be in the
passage text. Records that fail are returned under `rejected` with the reason.

Stored facts, written with SelfGraph's `insert.facts` into the regulation graph:

    (Obligation {pid, actor, modality, action, condition, deadline, quote, ...})
        -[FROM_PASSAGE]-> (Passage)
        -[BINDS]-> (Term)   when the actor is a defined term in the graph
        -[BINDS]-> (Actor)  otherwise

Both relations carry an evidence record: the passage as source and the quote.
Obligation ids are derived from the record, so storing the same extraction twice
writes nothing new.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from pydantic import ValidationError

from niyam.trust.models import Obligation, ObligationList
from niyam.types import Passage

FROM_PASSAGE = "FROM_PASSAGE"
BINDS = "BINDS"
PAGE = 500
MAX_TOKENS = 2000

SYSTEM_PROMPT = """\
You extract obligations from one passage of a financial regulation.

An obligation is a statement that someone must, must not, may or should do
something. For each one, return:
- actor: who it applies to, in the words of the passage, without "a", "an" or
  "the" (for example "Payment Service Provider", "Authorised Person").
- modality: exactly one of "must", "must not", "may", "should".
  "shall", "is required to" and "has to" are "must". "shall not", "may not" and
  "is not permitted to" are "must not". "may" (a permission) is "may".
  "should" (guidance) is "should".
- action: what the actor must, must not, may or should do, in a few words.
- condition: when or under what circumstances it applies, or "" if none.
- deadline: the time limit or deadline, such as "within 13 months of the debit",
  or "" if none.
- quote: the exact words of the passage that state it, copied character for
  character, in one piece, including the modal verb. Do not shorten or join parts.

Return only one JSON object and nothing else, in this form:
{"obligations": [{"actor": "...", "modality": "...", "action": "...",
"condition": "...", "deadline": "...", "quote": "..."}]}
Return {"obligations": []} if the passage states no obligation."""

USER_TEMPLATE = """\
Passage (document {document_id}, passage {passage_id}):
{text}"""

_MODALITY = {
    "must": "must",
    "shall": "must",
    "must not": "must not",
    "shall not": "must not",
    "may not": "must not",
    "may": "may",
    "should": "should",
}
# The actor of a passive duty ("the Prospectus must be identical to ...") is not named.
UNSPECIFIED = "Unspecified"
_ARTICLE = re.compile(r"^(?:a|an|the|each|every|any)\s+", re.I)


def _space(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    return " ".join(text.split())


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "unnamed"


def clean_actor(actor: str) -> str:
    return _ARTICLE.sub("", " ".join(actor.split())).strip(" .,;:")


def obligation_id(pid: str, ob: Obligation) -> str:
    digest = hashlib.sha1(
        "|".join((ob.modality, ob.actor.lower(), ob.action.lower(), ob.quote)).encode()
    ).hexdigest()[:12]
    return f"obligation:{pid}-{digest}"


def parse_reply(text: str) -> list[dict[str, Any]]:
    """The obligation objects in a model reply. Raises ValueError if it is not JSON."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("the model reply holds no JSON object")
    data = json.loads(text[start : end + 1])
    items = data.get("obligations") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ValueError('the model reply has no "obligations" list')
    return [item for item in items if isinstance(item, dict)]


def validate(passage: Passage, items: list[dict[str, Any]], model: str = "") -> ObligationList:
    """Keep the records whose fields are complete and whose quote is in the passage."""
    text = _space(passage.text)
    kept: dict[str, Obligation] = {}
    rejected: list[str] = []
    for i, item in enumerate(items, start=1):
        quote = _space(str(item.get("quote") or ""))
        modality = _MODALITY.get(_space(str(item.get("modality") or "")).lower())
        actor = clean_actor(str(item.get("actor") or "")) or UNSPECIFIED
        action = _space(str(item.get("action") or ""))
        if not quote or quote not in text:
            rejected.append(f"record {i}: quote is not in the passage text: {quote[:80]!r}")
            continue
        if modality is None:
            rejected.append(f"record {i}: unknown modality {item.get('modality')!r}")
            continue
        if not action:
            rejected.append(f"record {i}: action is empty")
            continue
        try:
            ob = Obligation(
                pid=passage.pid,
                document_id=passage.document_id,
                passage_id=passage.passage_id,
                actor=actor,
                modality=modality,
                action=action,
                condition=_space(str(item.get("condition") or "")),
                deadline=_space(str(item.get("deadline") or "")),
                quote=quote,
                model=model,
            )
        except ValidationError as error:
            rejected.append(f"record {i}: {error.errors()[0]['msg']}")
            continue
        ob.id = obligation_id(passage.pid, ob)
        kept.setdefault(ob.id, ob)
    return ObligationList(pid=passage.pid, obligations=list(kept.values()), rejected=rejected)


def extract(passage: Passage, llm: Any, model: str) -> ObligationList:
    """Ask the model for the obligations in one passage and validate them."""
    user = USER_TEMPLATE.format(
        document_id=passage.document_id, passage_id=passage.passage_id, text=passage.text
    )
    reply = llm.complete(SYSTEM_PROMPT, user, model, max_tokens=MAX_TOKENS)
    text = reply[0] if isinstance(reply, tuple) else str(reply)
    try:
        items = parse_reply(text)
    except (ValueError, json.JSONDecodeError) as error:
        return ObligationList(pid=passage.pid, rejected=[f"unreadable model reply: {error}"])
    return validate(passage, items, model)


# Graph storage


def _passage_entity(p: Passage) -> dict[str, Any]:
    """The Passage entity exactly as the graph build writes it."""
    return {
        "id": "passage:" + p.pid,
        "type": "Passage",
        "name": f"{p.document_id} {p.passage_id}",
        "properties": p.model_dump(),
    }


def _actor_entity(graph: Any, actor: str) -> tuple[str, dict[str, Any] | None]:
    """The Term the actor names when the graph has it, else a new Actor entity."""
    for name in (actor, actor[:-1] if actor.endswith("s") else ""):
        if not name:
            continue
        term = graph.entities.get("term:" + name.lower().replace(" ", "-"))
        if term is not None and term.type == "Term":
            return term.id, None
    aid = "actor:" + _slug(actor)
    return aid, {"id": aid, "type": "Actor", "name": actor}


def _evidence(passage: Passage, quote: str) -> list[dict[str, Any]]:
    record: dict[str, Any] = {"source_id": passage.pid, "quote": quote}
    start = passage.text.find(quote)
    if start >= 0:
        record |= {"start_offset": start, "end_offset": start + len(quote)}
    return [record]


def store(graph: Any, passage: Passage, found: ObligationList) -> ObligationList:
    """Write the obligations and their links. Writing the same records again adds nothing."""
    entities: list[dict[str, Any]] = []
    relations: list[dict[str, Any]] = []
    if graph.entities.get("passage:" + passage.pid) is None:
        entities.append(_passage_entity(passage))
    actors: dict[str, str] = {}
    for ob in found.obligations:
        if ob.actor not in actors:
            aid, entity = _actor_entity(graph, ob.actor)
            actors[ob.actor] = aid
            if entity:
                entities.append(entity)
        ob.actor_entity = actors[ob.actor]
        props = ob.model_dump(include={"pid", "document_id", "passage_id", "actor", "modality"})
        props |= {"actor_entity": ob.actor_entity, "action": ob.action, "quote": ob.quote}
        props |= {k: v for k, v in (("condition", ob.condition), ("deadline", ob.deadline),
                                    ("model", ob.model)) if v}  # fmt: skip
        entities.append(
            {
                "id": ob.id,
                "type": "Obligation",
                "name": f"{ob.actor} {ob.modality} {ob.action}"[:300],
                "properties": props,
            }
        )
        evidence = _evidence(passage, ob.quote)
        relations.append(
            {
                "from_entity": ob.id,
                "type": FROM_PASSAGE,
                "to_entity": "passage:" + passage.pid,
                "evidence": evidence,
            }
        )
        relations.append(
            {
                "from_entity": ob.id,
                "type": BINDS,
                "to_entity": ob.actor_entity,
                "evidence": evidence,
            }
        )
    if entities:
        graph.insert.facts({"entities": entities})
    if relations:
        graph.insert.facts({"relations": relations})
    return found


def _from_entity(entity: Any) -> Obligation:
    props = dict(entity.properties)
    return Obligation(
        id=entity.id,
        pid=str(props.get("pid", "")),
        document_id=props.get("document_id"),
        passage_id=str(props.get("passage_id", "")),
        actor=str(props.get("actor", "")),
        actor_entity=str(props.get("actor_entity", "")),
        modality=props.get("modality", "must"),
        action=str(props.get("action", "")),
        condition=str(props.get("condition", "")),
        deadline=str(props.get("deadline", "")),
        quote=str(props.get("quote", "")),
        model=str(props.get("model", "")),
    )


def stored(graph: Any, pid: str) -> list[Obligation]:
    """The obligations stored for one passage, in id order."""
    links = graph.relations.iterate(type=FROM_PASSAGE, to_entity="passage:" + pid, limit=PAGE)
    ids = [rel.from_entity for rel in links]
    found = [graph.entities.get(oid) for oid in sorted(set(ids))]
    return [_from_entity(e) for e in found if e is not None]


def extract_and_store(
    graph: Any, passage: Passage, llm: Any, model: str, refresh: bool = False
) -> ObligationList:
    """Stored obligations of a passage, extracting them first if there are none.

    With `refresh`, extract again and remove stored obligations the new run no
    longer finds.
    """
    if not refresh:
        existing = stored(graph, passage.pid)
        if existing:
            return ObligationList(pid=passage.pid, obligations=existing, stored=True)
    found = extract(passage, llm, model)
    store(graph, passage, found)
    if refresh:
        keep = {ob.id for ob in found.obligations}
        for old in stored(graph, passage.pid):
            if old.id not in keep:
                graph.entities.delete(old.id)
    return found


def register(
    graph: Any,
    actor: str | None = None,
    modality: str | None = None,
    document_id: int | None = None,
    limit: int = 50,
) -> list[Obligation]:
    """Stored obligations, filtered by actor (part of the name, any case), modality
    and document."""
    wanted_actor = (actor or "").strip().lower()
    out: list[Obligation] = []
    for entity in graph.entities.iterate(type="Obligation", limit=PAGE):
        ob = _from_entity(entity)
        if wanted_actor and wanted_actor not in ob.actor.lower():
            continue
        if modality and ob.modality != modality:
            continue
        if document_id is not None and ob.document_id != document_id:
            continue
        out.append(ob)
        if len(out) >= limit:
            break
    return out
