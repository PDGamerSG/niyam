"""Citation counts for the current regulation graph."""

from __future__ import annotations

import json
import os
from collections import Counter
from hashlib import sha256
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import TYPE_CHECKING

from pydantic import BaseModel

from niyam.config import Settings
from niyam.graph.backend import capture_reads

if TYPE_CHECKING:
    from niyam.graph.hydra import HydraBackend

CITATIONS = (
    "MATCH (a:Passage)-[r:RELATES]->(b) WHERE r.etype = 'REFERS_TO' "
    "AND r.ns = $ns AND r.is_current = true "
)
RANKING = CITATIONS + "RETURN b.sid AS sid, count(*) AS n ORDER BY n DESC, sid LIMIT 100"
DOCUMENTS = CITATIONS + "RETURN a.name AS src, b.name AS dst, count(*) AS n"
_cache_lock = Lock()


class RuleCount(BaseModel):
    pid: str
    citations: int


class DocumentCount(BaseModel):
    from_document_id: int
    to_document_id: int
    citations: int


class Ranking(BaseModel):
    graph_bookmark: str | None
    rules: list[RuleCount]


class DocumentCitations(BaseModel):
    graph_bookmark: str | None
    documents: list[DocumentCount]


def _compute(backend: HydraBackend, query: str):
    from niyam.graph.hydra import BATCH_TIMEOUT

    with capture_reads() as stamp:
        rows = backend.query(query, timeout=BATCH_TIMEOUT)
    if query == RANKING:
        rules = [RuleCount(pid=r["sid"].removeprefix("passage:"), citations=r["n"]) for r in rows]
        return Ranking(graph_bookmark=stamp.bookmark, rules=rules)
    # SelfGraph stores document_id inside JSON. Passage names start with it.
    counts = Counter()
    for row in rows:
        pair = int(row["src"].split(" ", 1)[0]), int(row["dst"].split(" ", 1)[0])
        counts[pair] += row["n"]
    documents = [
        DocumentCount(from_document_id=a, to_document_id=b, citations=n)
        for (a, b), n in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    return DocumentCitations(graph_bookmark=stamp.bookmark, documents=documents)


def _cached(backend: HydraBackend, settings: Settings, query: str, model, refresh: bool):
    identity = [settings.hydradb_uri, backend.database, settings.corpus, query]
    key = sha256(json.dumps(identity).encode()).hexdigest()
    path = settings.cache_dir / f"citations-{key[:16]}.json"
    with _cache_lock:
        if not refresh:
            try:
                return model.model_validate_json(path.read_bytes())
            except (FileNotFoundError, ValueError):
                pass
        result = _compute(backend, query)
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as tmp:
            tmp.write(result.model_dump_json())
        os.replace(tmp.name, path)
        return result


def most_cited(backend: HydraBackend, settings: Settings, limit: int = 20, *, refresh=False):
    if not 1 <= limit <= 100:
        raise ValueError("Use a limit from 1 to 100")
    ranking = _cached(backend, settings, RANKING, Ranking, refresh)
    return Ranking(graph_bookmark=ranking.graph_bookmark, rules=ranking.rules[:limit])


def document_citations(backend: HydraBackend, settings: Settings, *, refresh=False):
    return _cached(backend, settings, DOCUMENTS, DocumentCitations, refresh)
