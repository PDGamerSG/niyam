"""The Niyam HTTP API.

    uv run uvicorn niyam.api.app:app --port 8080

Routes are plain `def` functions: FastAPI runs them in its thread pool, which suits
the synchronous retrievers, the LLM client and SelfGraph's `SyncSelfGraph`.
"""

from __future__ import annotations

import importlib
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from niyam.api.deps import (
    FALLBACK_RETRIEVER,
    VECTOR_RETRIEVERS,
    DependencyUnavailable,
    Services,
    get_services,
    reset_services,
)
from niyam.api.schemas import (
    AmendmentRequest,
    AskRequest,
    AskResponse,
    CheckResult,
    CitedPassage,
    Coverage,
    ExceptionCheck,
    GraphRead,
    HealthResponse,
    HistoryResponse,
    LinkedPassage,
    PassageOut,
    ReferencesResponse,
    WalkDecision,
)
from niyam.api.security import AccessControl
from niyam.api.security import describe as describe_access
from niyam.graph.backend import capture_reads, label_reads, new_correlation_id
from niyam.temporal.dated import AsOfCheck, DatedEvidence, read_evidence
from niyam.temporal.history import UnknownRule, impact, to_utc
from niyam.temporal.models import AmendmentResult, ChangeSet, ImpactedRule, RuleVersion
from niyam.types import Passage, PathStep, Retrieval

QUOTE_CHARS = 1200


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    reset_services()


app = FastAPI(
    title="Niyam",
    description="Compliance answers that follow the cross-references.",
    version="0.1.0",
    lifespan=lifespan,
)

ServicesDep = Annotated[Services, Depends(get_services)]


app.add_middleware(AccessControl)


class StripApiPrefix:
    """Serve every route under `/api` too, so the web app's pages and the API never clash."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api/"):
            scope = dict(scope, path=scope["path"][4:], niyam_api=True)
            if scope.get("raw_path"):
                scope["raw_path"] = scope["raw_path"][4:]
        await self.inner(scope, receive, send)


# Added last, so it runs first: access control and routing see the path without /api.
app.add_middleware(StripApiPrefix)


@app.exception_handler(DependencyUnavailable)
def _unavailable(_: Request, error: DependencyUnavailable) -> JSONResponse:
    return JSONResponse(
        status_code=503, content={"detail": str(error), "dependency": error.dependency}
    )


def _unavailable_error(dependency: str, error: Exception) -> DependencyUnavailable:
    if isinstance(error, DependencyUnavailable):
        return error
    text = str(error).strip() or type(error).__name__
    return DependencyUnavailable(dependency, text)


def _passage_or_404(services: Services, pid: str) -> Passage:
    passage = services.passage(pid)
    if passage is None:
        raise HTTPException(status_code=404, detail=f"unknown passage {pid!r}")
    return passage


# Ask


def _retrieve(
    services: Services, name: str, question: str, k: int
) -> tuple[Retrieval, str, list[str]]:
    try:
        return services.retriever(name).retrieve(question, k), name, []
    except Exception as error:  # noqa: BLE001 - a broken retriever falls back to BM25
        if name == FALLBACK_RETRIEVER:
            raise _unavailable_error(f"retriever {name}", error) from error
        reason = error.reason if isinstance(error, DependencyUnavailable) else str(error)
        reason = reason or type(error).__name__
    # Without the dense index, use the same pipeline with keyword seeds.
    keyword_seeded = VECTOR_RETRIEVERS.get(name)
    if keyword_seeded and keyword_seeded != FALLBACK_RETRIEVER:
        try:
            result = services.retriever(keyword_seeded).retrieve(question, k)
            return result, keyword_seeded, [
                f"retriever {name!r} failed ({reason}); used {keyword_seeded!r}"
            ]
        except Exception as error:  # noqa: BLE001 - then BM25 as before
            reason += f"; {keyword_seeded!r} also failed ({error})"
    note = f"retriever {name!r} failed ({reason}); used bm25"
    return services.retriever(FALLBACK_RETRIEVER).retrieve(question, k), FALLBACK_RETRIEVER, [
        note
    ]


def _walk(retrieval: Retrieval) -> list[WalkDecision]:
    """The adaptive walk's decisions, if the retriever recorded them."""
    rows = retrieval.meta.get("walk") if isinstance(retrieval.meta, dict) else None
    if not isinstance(rows, list):
        return []
    fields = set(WalkDecision.model_fields)
    return [WalkDecision(**{k: v for k, v in row.items() if k in fields}) for row in rows]


def _cited(services: Services, retrieval: Retrieval, pids: list[str]) -> list[CitedPassage]:
    found = {rp.passage.pid: rp for rp in retrieval.passages}
    tags = {rp.passage.pid: rank for rank, rp in enumerate(retrieval.passages, 1)}
    cited = []
    for pid in dict.fromkeys(pids):
        hit = found.get(pid)
        passage = hit.passage if hit else services.passages().get(pid)
        if passage is None:
            cited.append(CitedPassage(pid=pid))
            continue
        cited.append(
            CitedPassage(
                pid=pid,
                document_id=passage.document_id,
                passage_id=passage.passage_id,
                quote=passage.text[:QUOTE_CHARS],
                origin=hit.origin if hit else "",
                path=hit.path if hit else [],
                tag=tags.get(pid),
            )
        )
    return cited


def _unique_steps(steps: list[PathStep]) -> list[PathStep]:
    seen: dict[tuple[str, str, str], PathStep] = {}
    for step in steps:
        seen.setdefault((step.from_pid, step.relation, step.to_pid), step)
    return list(seen.values())


def _links_between(services: Services, pids: list[str]) -> list[PathStep]:
    """Citation edges that connect the cited passages to each other.

    A citing rule and the rule it cites are often both found by search, so neither
    carries a walk path. The edge between them is still the reason they belong in
    one answer, so it is read from the graph and shown.
    """
    edges = services.backend().out_edges(pids)
    wanted = set(pids)
    return [edge for edge in edges if edge.to_pid in wanted and edge.to_pid != edge.from_pid]


def _coverage(services: Services, question: str, notes: list[str]) -> Coverage:
    """Question words that occur in no passage of the corpus."""
    try:
        from niyam.trust.coverage import coverage
    except ModuleNotFoundError:
        return Coverage()
    try:
        return Coverage(**coverage(question, services.passages()))
    except Exception as error:  # noqa: BLE001 - never lose an answer over the note
        notes.append(f"coverage note unavailable ({error})")
        return Coverage()


def _check_answer(text: str, retrieval: Retrieval, notes: list[str]) -> dict | None:
    """Check the English answer against the passages it cites.

    The check runs on the text the model wrote, before translation, so figures and
    rule numbers are compared with the English source. A failing check is reported,
    not hidden: the answer is still returned and the caller decides what to do.
    """
    try:
        from niyam.trust.citation_check import check_answer
    except ModuleNotFoundError:
        return None
    try:
        return check_answer(text, retrieval).model_dump()
    except Exception as error:  # noqa: BLE001 - never lose an answer over its check
        notes.append(f"answer check unavailable ({error})")
        return None


# The one setup `check_exceptions` supports for now.
EXCEPTION_CHECK_RETRIEVER = "graph_adaptive"
EXCEPTION_CHECK_K = 10


def _check_exceptions(
    services: Services,
    retrieval: Retrieval,
    asked: str,
    used: str,
    k: int,
    notes: list[str],
) -> tuple[Retrieval, ExceptionCheck]:
    """Give one limiting rule the search missed a place in the evidence, if one is found.

    Runs only for the graph_adaptive retriever with ten passages. On a failed graph
    read the original evidence is kept and the reason is shown.
    """
    from niyam.graph.qualifiers import apply_check, not_run

    if asked != EXCEPTION_CHECK_RETRIEVER or used != EXCEPTION_CHECK_RETRIEVER:
        result = not_run(
            f"runs only with the {EXCEPTION_CHECK_RETRIEVER} retriever; "
            f"asked for {asked}, used {used}"
        )
    elif k != EXCEPTION_CHECK_K:
        result = not_run(f"runs only with k={EXCEPTION_CHECK_K}; asked for k={k}")
    else:
        try:
            retrieval, result = apply_check(retrieval, services.backend(), services.passages(), k)
        except Exception as error:  # noqa: BLE001 - never lose an answer over the check
            text = str(error).strip() or type(error).__name__
            warning = f"exception check unavailable ({text})"
            notes.append(warning)
            result = not_run("the graph read for the check failed", warning)
    return retrieval, ExceptionCheck(**asdict(result))


def _align_exception_check(
    check: ExceptionCheck, retrieval: Retrieval, dated: DatedEvidence
) -> None:
    """Keep the exception check's quote and passage numbers tied to the final evidence."""
    if not check.candidate_pid or not check.anchor_pid:
        return
    hits = {hit.passage.pid: hit for hit in retrieval.passages}
    candidate = hits.get(check.candidate_pid)
    anchor = hits.get(check.anchor_pid)
    if (
        not candidate
        or not anchor
        or not any(check.quote in hit.passage.text for hit in (candidate, anchor))
    ):
        check.quote = check.cue = ""
        check.reason = "The current corpus match could not be confirmed in the dated evidence."
    elif dated.check.dropped and check.supplied_tag is not None:
        check.reason = f"[P{candidate.rank}] was selected with its anchor [P{anchor.rank}]."
    if check.supplied_tag is not None:
        check.supplied_tag = candidate.rank if candidate else None


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest, services: ServicesDep) -> AskResponse:
    from niyam.i18n.sarvam import TranslatorError, UnsupportedLanguage
    from niyam.retrieve.registry import RETRIEVERS

    start = time.perf_counter()
    if request.retriever not in RETRIEVERS:
        raise HTTPException(
            status_code=422,
            detail=f"unknown retriever {request.retriever!r}; known: {sorted(RETRIEVERS)}",
        )

    language = request.language.strip().lower() or "auto"
    question = request.question
    translator = None
    try:
        if language in ("en", "en-in"):
            lang = "en"
        else:
            translator = services.translator()
            question, lang = translator.to_english(request.question, language)
    except UnsupportedLanguage as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except TranslatorError as error:
        raise _unavailable_error("translator", error) from error

    name, notes_before = request.retriever, []
    if lang != "en":  # translated questions may need seeds that do not rely on exact words
        from niyam.i18n.retrieval import translated_retriever

        name, notes_before = translated_retriever(services, request.retriever)
    request_id = new_correlation_id()
    with capture_reads(request_id) as stamp, label_reads(subject="the search results"):
        retrieval, used, notes = _retrieve(services, name, question, request.k)
        exception_check = None
        if request.check_exceptions:
            retrieval, exception_check = _check_exceptions(
                services, retrieval, request.retriever, used, request.k, notes
            )
    reads = list(stamp.reads)
    notes[:0] = notes_before
    graph_failed = used == FALLBACK_RETRIEVER and request.retriever in ("graph", "graph_hybrid")

    dated: DatedEvidence | None = None
    as_of_check = None
    if request.as_of is not None:
        try:
            dated = read_evidence(services.history(), retrieval, request.as_of, request.known_at)
        except Exception:  # noqa: BLE001 - discard partial results if any history read fails
            warning = "Rule history unavailable. Used current corpus text for all passages."
            notes.append(warning)
            as_of_check = AsOfCheck(
                as_of=request.as_of, known_at=request.known_at, unchanged=len(retrieval.passages)
            )
            as_of_check.note += " " + warning
        else:
            as_of_check = dated.check
            retrieval = dated.apply(retrieval)
            if exception_check is not None:
                _align_exception_check(exception_check, retrieval, dated)

    answerer = services.answerer(request.show_paths)
    try:
        answer = answerer.answer(question, retrieval)
    except Exception as error:  # noqa: BLE001 - surface LLM failures as 503 with the reason
        raise _unavailable_error("LLM", error) from error

    text = answer.text
    if lang != "en":
        if translator is None:  # pragma: no cover - set above for every non-English path
            translator = services.translator()
        try:
            text = translator.from_english(answer.text, lang)
        except TranslatorError as error:
            notes.append(f"answer not translated to {lang} ({error}); returned in English")

    cited_pids = answer.cited_pids
    if dated is not None:
        # Never let _cited fetch a dropped passage from the current corpus.
        supplied = set(retrieval.pids)
        cited_pids = [pid for pid in cited_pids if pid in supplied]
    cited = _cited(services, retrieval, cited_pids)
    if exception_check is not None and exception_check.status in ("added", "already_supplied"):
        exception_check.cited = exception_check.candidate_pid in cited_pids
    pids = [c.pid for c in cited]
    links, connections = [], []
    if not graph_failed and len(pids) > 1:
        with capture_reads(request_id) as extra:
            try:
                with label_reads("links among cited rules"):
                    links = _links_between(services, pids)
                with label_reads(subject="cited rules"):
                    connections = services.backend().connections(pids)
            except (RuntimeError, OSError, ValueError) as error:
                notes.append(f"citation connections unavailable ({error})")
        reads += extra.reads
        if stamp.bookmark is None:
            stamp = extra
    paths = _unique_steps((answer.paths or [step for c in cited for step in c.path]) + links)
    walk = _walk(retrieval)
    if dated is not None:
        paths = [step for step in paths if dated.supports(step)]
        connections = [path for path in connections if all(map(dated.supports, path))]
        for decision in walk:
            source = decision.via if decision.direction == "cited by the seed" else decision.pid
            if not dated.supports_quote(source, decision.citation):
                decision.citation = ""
    coverage = _coverage(services, question, notes)
    return AskResponse(
        citation_check=_check_answer(answer.text, retrieval, notes),
        answer=text,
        language=lang,
        answer_english=answer.text,
        cited=cited,
        paths=paths,
        connections=connections,
        graph_bookmark=None if graph_failed else stamp.bookmark,
        graph_consistency=None if graph_failed else stamp.consistency,
        retriever_used=used,
        walk=walk,
        degraded=bool(notes),
        degraded_reasons=notes,
        usage=answer.usage,
        latency_ms=round((time.perf_counter() - start) * 1000, 1),
        request_id=request_id,
        graph_reads=[GraphRead(**asdict(read)) for read in reads],
        coverage=coverage,
        exception_check=exception_check,
        as_of_check=as_of_check,
    )


# Passages and the citation graph


@app.get("/passages/{pid}", response_model=PassageOut)
def get_passage(pid: str, services: ServicesDep) -> PassageOut:
    return PassageOut(**_passage_or_404(services, pid).model_dump())


def _linked(services: Services, pid: str, edge: PathStep) -> LinkedPassage:
    passage = services.passages().get(pid)
    return LinkedPassage(
        pid=pid,
        document_id=passage.document_id if passage else None,
        passage_id=passage.passage_id if passage else "",
        text=passage.text if passage else "",
        relation=edge.relation,
        evidence=edge.evidence,
    )


@app.get("/passages/{pid}/references", response_model=ReferencesResponse)
def get_references(pid: str, services: ServicesDep) -> ReferencesResponse:
    """What this passage cites."""
    _passage_or_404(services, pid)
    backend = services.backend()
    try:
        edges = backend.out_edges([pid])
    except Exception as error:  # noqa: BLE001
        raise _unavailable_error("graph", error) from error
    return ReferencesResponse(
        pid=pid, references=[_linked(services, e.to_pid, e) for e in _unique_steps(edges)]
    )


@app.get("/passages/{pid}/impact", response_model=list[ImpactedRule])
def get_impact(
    pid: str, services: ServicesDep, hops: Annotated[int, Query(ge=1, le=2)] = 1
) -> list[ImpactedRule]:
    """What cites this passage, directly or through one other passage."""
    _passage_or_404(services, pid)
    backend = services.backend()
    try:
        return impact(pid, backend, hops=hops, passages=services.passages())
    except Exception as error:  # noqa: BLE001
        raise _unavailable_error("graph", error) from error


# Rule history


def _history_call(services: Services, call):
    history = services.history()
    try:
        return call(history)
    except UnknownRule as error:
        raise HTTPException(status_code=404, detail=f"unknown passage {error.args[0]!r}") from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:  # noqa: BLE001 - store down or unreachable
        raise _unavailable_error("rule history", error) from error


@app.post("/amendments", response_model=AmendmentResult, status_code=201)
def post_amendment(request: AmendmentRequest, services: ServicesDep) -> AmendmentResult:
    _passage_or_404(services, request.pid)
    return _history_call(
        services,
        lambda h: h.amend(request.pid, request.text, request.effective_date, request.source),
    )


@app.get("/passages/{pid}/history", response_model=HistoryResponse)
def get_history(pid: str, services: ServicesDep) -> HistoryResponse:
    _passage_or_404(services, pid)
    return HistoryResponse(pid=pid, versions=_history_call(services, lambda h: h.history(pid)))


@app.get("/passages/{pid}/as-of", response_model=RuleVersion)
def get_as_of(
    pid: str, services: ServicesDep, on: Annotated[date, Query(alias="date")]
) -> RuleVersion:
    _passage_or_404(services, pid)
    version = _history_call(services, lambda h: h.version_as_of(pid, on))
    if version is None:
        raise HTTPException(status_code=404, detail=f"no text of {pid!r} was in force on {on}")
    return version


@app.get("/changes", response_model=ChangeSet)
def get_changes(
    services: ServicesDep,
    since: str,
    until: str | None = None,
    by: Literal["effective", "recorded"] = "effective",
) -> ChangeSet:
    """Amendments by effective date in [since, until], or by recorded time in (since, until]."""
    try:
        start = to_utc(since)
        end = to_utc(until) if until else None
    except ValueError as error:
        raise HTTPException(
            status_code=422, detail=f"since and until must be ISO dates or times: {error}"
        ) from error
    return _history_call(services, lambda h: h.changes(start, end, by=by))


# Health


@app.get("/health", response_model=HealthResponse)
def health(services: ServicesDep) -> HealthResponse:
    count = 0
    try:
        count = len(services.passages())
        corpus = CheckResult(ok=True, detail=f"{count} passages")
    except Exception as error:  # noqa: BLE001
        corpus = CheckResult(ok=False, detail=str(error))

    admin = None
    try:
        backend = services.backend()
        from niyam.graph.hydra import HydraBackend, admin_health

        if isinstance(backend, HydraBackend):
            admin = admin_health()
        backend.out_edges(["health-check"])
        graph = CheckResult(ok=True, detail="reachable")
    except Exception as error:  # noqa: BLE001
        graph = CheckResult(ok=False, detail=str(error))

    try:
        services.answerer(False)
        llm = CheckResult(ok=True, detail="answerer built")
    except Exception as error:  # noqa: BLE001
        llm = CheckResult(ok=False, detail=str(error))

    try:
        available = services.translator().available
        translator = CheckResult(
            ok=available,
            detail="Sarvam key set" if available else "SARVAM_API_KEY not set; English only",
        )
    except Exception as error:  # noqa: BLE001
        translator = CheckResult(ok=False, detail=str(error))

    vector_index = None
    if corpus.ok:
        try:
            from niyam.retrieve.vector import index_ready

            ready = index_ready(list(services.passages().values()))
            vector_index = CheckResult(
                ok=ready,
                detail="ready" if ready else "not built yet; vector-seeded retrievers fall back",
            )
        except Exception as error:  # noqa: BLE001
            vector_index = CheckResult(ok=False, detail=str(error))

    checks = (corpus, graph, llm, translator)
    return HealthResponse(
        status="ok" if all(c.ok for c in checks) else "degraded",
        hydradb=admin,
        corpus=corpus,
        graph=graph,
        llm=llm,
        translator=translator,
        vector_index=vector_index,
        passages=count,
        access=describe_access(),
    )


# Optional route groups. Each module exposes an APIRouter named `router`.
# `routes_web` goes last: it serves the web app for any GET no other route answers.
OPTIONAL_ROUTERS = (
    "niyam.api.routes_graph",
    "niyam.api.routes_trust",
    "niyam.api.routes_insight",
    "niyam.api.routes_reports",
    "niyam.api.routes_applicability",
    "niyam.api.routes_extract",
    "niyam.api.routes_web",
)
for _module in OPTIONAL_ROUTERS:
    try:
        app.include_router(importlib.import_module(_module).router)
    except ModuleNotFoundError as error:
        if error.name != _module:
            raise
