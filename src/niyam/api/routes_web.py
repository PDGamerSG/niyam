"""Routes for the web app: passage search and the built single-page app.

The web app calls the API under `/api` (see `StripApiPrefix` in `app.py`), so its own
pages (`/`, `/q`, `/rule/...`) never collide with API routes such as `POST /ask`.
When `web/dist` exists (or `NIYAM_WEB_DIR` points at a build), any GET that no API
route answered returns a file from the build, or `index.html` for client-side routes.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from niyam.api.deps import Services, get_services
from niyam.graph.aliases import ALIASES

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]

SNIPPET_CHARS = 220
_SHORT = {name.casefold(): doc for doc, names in ALIASES.items() for name in names}
_NUMBER = re.compile(
    r"^\s*(?:(?P<book>[A-Za-z][A-Za-z ]*?)\s+)?(?:rule\s+|section\s+)?"
    r"(?P<num>\d+(?:\.\d+)*(?:\.?\([0-9a-z]+\))*)\s*$",
    re.I,
)


class SearchHit(BaseModel):
    pid: str
    document_id: int
    document: str = ""
    passage_id: str
    snippet: str
    match: str  # "number" when the query named the rule, otherwise "text"


def _document(doc: int) -> str:
    names = ALIASES.get(doc)
    return names[0] if names else ""


def _snippet(text: str) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    return flat if len(flat) <= SNIPPET_CHARS else flat[: SNIPPET_CHARS - 1].rstrip() + "…"


def _hit(passage, match: str) -> SearchHit:
    return SearchHit(
        pid=passage.pid,
        document_id=passage.document_id,
        document=_document(passage.document_id),
        passage_id=passage.passage_id,
        snippet=_snippet(passage.text),
        match=match,
    )


def _by_number(services: Services, query: str, k: int) -> list[SearchHit]:
    found = _NUMBER.match(query)
    if not found:
        return []
    number = found["num"].replace(".(", "(")
    book = (found["book"] or "").strip().casefold()
    doc = _SHORT.get(book) if book else None
    if book and doc is None:
        return []
    hits = []
    for passage in services.passages().values():
        if doc is not None and passage.document_id != doc:
            continue
        pid_number = passage.passage_id.replace(".(", "(").rstrip(".")
        if pid_number == number or pid_number.endswith("." + number):
            hits.append(_hit(passage, "number"))
            if len(hits) >= k:
                break
    return hits


@router.get("/search", response_model=list[SearchHit])
def search(
    services: ServicesDep,
    q: Annotated[str, Query(min_length=1, max_length=300)],
    k: Annotated[int, Query(ge=1, le=30)] = 8,
) -> list[SearchHit]:
    """Find passages by rule number ("COBS 19.17.2", "19.17.2") or by their words."""
    hits = _by_number(services, q, k)
    if len(hits) < k:
        seen = {h.pid for h in hits}
        for passage, _score in services.retriever("bm25").search(q, k):
            if passage.pid not in seen:
                hits.append(_hit(passage, "text"))
    return hits[:k]


# The built web app


def _web_dir() -> Path | None:
    configured = os.environ.get("NIYAM_WEB_DIR")
    candidates = [Path(configured)] if configured else []
    candidates.append(Path(__file__).resolve().parents[3] / "web" / "dist")
    for path in candidates:
        if (path / "index.html").is_file():
            return path
    return None


WEB_DIR = _web_dir()

if WEB_DIR is not None:

    @router.get("/{path:path}", include_in_schema=False)
    def web_app(path: str, request: Request) -> FileResponse:
        # A path that came in under /api is an API call with no route, not a page.
        if request.scope.get("niyam_api") or path.startswith("api/"):
            raise HTTPException(status_code=404, detail=f"no API route /{path}")
        root = WEB_DIR.resolve()
        file = (root / path).resolve()
        if path and file.is_file() and root in file.parents:
            headers = (
                {"cache-control": "public, max-age=31536000, immutable"}
                if path.startswith("assets/")
                else None
            )
            return FileResponse(file, headers=headers)
        return FileResponse(root / "index.html", headers={"cache-control": "no-cache"})
