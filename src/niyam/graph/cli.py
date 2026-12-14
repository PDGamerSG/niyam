"""Manage and inspect the regulation graph."""

from __future__ import annotations

import asyncio
import json
import random
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Annotated

import typer

from niyam.config import get_settings
from niyam.data import load_corpus, load_items

app = typer.Typer(no_args_is_help=True)


@contextmanager
def _backend():
    from niyam.graph.hydra import open_backend

    try:
        with closing(open_backend()) as backend:
            yield backend
    except (RuntimeError, ValueError, OSError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc


@app.command()
def wait(timeout: float = 60):
    """Wait for an authenticated Bolt query."""
    from niyam.graph.hydra import open_backend

    end = time.monotonic() + timeout
    while True:
        try:
            remaining = max(0.01, end - time.monotonic())
            open_backend(timeout=min(2, remaining)).close()
            typer.echo("HydraDB is ready")
            return
        except RuntimeError as exc:
            if time.monotonic() >= end:
                typer.echo(str(exc), err=True)
                raise typer.Exit(1) from exc
            time.sleep(min(0.5, max(0, end - time.monotonic())))


@app.command()
def build(rebuild: bool = False, limit: int | None = None):
    """Load the ADGM corpus with SelfGraph."""
    from selfgraph.errors import StoreError

    from niyam.graph.build import build as load
    from niyam.graph.hydra import database_name

    # The SelfGraph writer still targets the default database.
    if database_name() not in (None, "default"):
        raise typer.BadParameter("NIYAM_HYDRADB_DATABASE selects reads only. Build uses default.")

    settings = get_settings()
    if limit is not None and limit <= 0:
        raise typer.BadParameter("limit must be positive")
    try:
        asyncio.run(load(settings, load_corpus(settings.corpus_dir)[:limit], rebuild))
    except (StoreError, RuntimeError) as exc:
        typer.echo(f"Graph build failed. Check 'make hydradb'. {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command()
def stats():
    """Count current nodes and relations in HydraDB."""
    with _backend() as backend:
        counts = backend.counts()
    path = get_settings().results_dir / "graph_stats.json"
    if path.exists():
        saved = json.loads(path.read_text())
        if all(saved.get(key) == value for key, value in counts.items()):
            counts = saved
    typer.echo(json.dumps(counts, indent=2))


@app.command()
def refs(pid: str):
    """Show outgoing citations."""
    with _backend() as backend:
        for edge in backend.out_edges([pid]):
            typer.echo(edge.model_dump_json())


@app.command()
def impact(pid: str):
    """Show passages that cite this passage."""
    with _backend() as backend:
        for edge in backend.in_edges([pid]):
            typer.echo(edge.model_dump_json())


def _ratio(n: int, total: int) -> str:
    return f"{n}/{total} ({n / total:.4f})" if total else "0/0 (undefined)"


@app.command()
def resolve_report(split: str = "dev", sample: int = 10):
    """Check source to target coverage and sample edges for inspection."""
    root = get_settings().corpus_dir
    items = load_items(root, split)
    corpus = {p.pid: p for p in load_corpus(root)}
    sources = sorted({q.source_pid for q in items})
    edges = {}
    with _backend() as backend:
        for i in range(0, len(sources), 100):
            for edge in backend.out_edges(sources[i : i + 100]):
                edges[edge.from_pid, edge.to_pid] = edge
    hits = sum(q.gold_pids in edges for q in items)
    unique = {q.gold_pids for q in items}
    known = len(unique.intersection(edges))
    typer.echo(f"{split} pair recall {_ratio(hits, len(items))}")
    typer.echo(f"Distinct pair recall {_ratio(known, len(unique))}")
    typer.echo(f"Precision lower bound on split sources {_ratio(known, len(edges))}")
    typer.echo("Other edges may be valid. The split labels only selected pairs.")
    for pair in random.Random(42).sample(sorted(edges), min(max(sample, 0), len(edges))):
        a, b = (corpus[pid] for pid in pair)
        typer.echo(
            f"{a.document_id}/{a.passage_id} -> {b.document_id}/{b.passage_id} "
            f"{edges[pair].citation!r}"
        )


@app.command()
def compare(split: str = "dev"):
    """Measure retrieval only. No answer model or API key is needed."""
    from niyam.graph.retriever import GraphRetriever
    from niyam.retrieve.bm25 import BM25Retriever

    root = get_settings().corpus_dir
    passages, items = load_corpus(root), load_items(root, split)
    bm25 = BM25Retriever(passages)
    with _backend() as backend:
        for retriever in (bm25, GraphRetriever(bm25, backend, passages)):
            both = recall = 0
            elapsed = 0.0
            for item in items:
                result = retriever.retrieve(item.question, k=10)
                hits = sum(pid in result.pids for pid in item.gold_pids)
                both += hits == 2
                recall += hits
                elapsed += result.latency_ms
            typer.echo(
                f"{split} {retriever.name} Both@10 {_ratio(both, len(items))} "
                f"Recall@10 {_ratio(recall, 2 * len(items))} "
                f"mean {elapsed / max(1, len(items)):.2f} ms/question"
            )


@app.command()
def path(from_pid: str, to_pid: str, max_hops: int = 4, limit: int = 3):
    """Find directed citation paths, shortest first."""
    from niyam.graph.backend import check_bounds

    try:
        check_bounds(max_hops, limit)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    with _backend() as backend:
        paths = backend.citation_paths(from_pid, to_pid, max_hops, limit)
    if not paths:
        typer.echo(f"no path within {max_hops} hops")
    for steps in paths:
        typer.echo(json.dumps([step.model_dump() for step in steps]))


@app.command()
def dependents(pid: str, hops: int = 3):
    """Show each citing rule with its path back to this rule."""
    if not 1 <= hops <= 3:
        raise typer.BadParameter("Use 1 to 3 hops")
    with _backend() as backend:
        for rule in backend.dependents(pid, hops):
            typer.echo(rule.model_dump_json())


@app.command()
def most_cited(limit: int = 20, refresh: bool = False):
    """Rank rules by current incoming citations. Refresh both caches after a rebuild."""
    from niyam.graph import analytics

    if not 1 <= limit <= 100:
        raise typer.BadParameter("Use a limit from 1 to 100")
    with _backend() as backend:
        settings = get_settings()
        result = analytics.most_cited(backend, settings, limit, refresh=refresh)
        if refresh:
            analytics.document_citations(backend, settings, refresh=True)
        typer.echo(result.model_dump_json())


@app.command()
def export(out: Annotated[Path, typer.Option(help="Destination JSON Lines file.")]):
    """Stream current citations over HTTP. Replace the file only after a complete read."""
    from tempfile import NamedTemporaryFile

    import httpx

    from niyam.graph.hydra import stream_citations

    count = 0
    temp = None
    try:
        with NamedTemporaryFile(dir=out.parent, mode="w", encoding="utf-8", delete=False) as f:
            temp = Path(f.name)
            for edge in stream_citations(get_settings()):
                f.write(edge.model_dump_json() + "\n")
                count += 1
        temp.replace(out)
    except (httpx.HTTPError, OSError, ValueError, KeyError, RuntimeError) as exc:
        typer.echo(f"Export failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    typer.echo(f"Exported {count} citations to {out}")


@app.command()
def centrality(
    scratch_uri: Annotated[str, typer.Option(help="Bolt URI of a scratch HydraDB node.")],
    out: Annotated[Path, typer.Option(help="Snapshot JSON file.")] = Path(
        "results/centrality.json"
    ),
    scratch_token: Annotated[
        str, typer.Option(envvar="NIYAM_SCRATCH_TOKEN", help="Token of the scratch node.")
    ] = "local-development-token-32-bytes",
    sampling_size: Annotated[
        int | None, typer.Option(help="Betweenness source sample. Default: every passage (exact).")
    ] = None,
    expect: Annotated[int | None, typer.Option(help="Expected number of CITES edges.")] = 14134,
    wait: Annotated[float, typer.Option(help="Seconds to wait for the CITES index.")] = 180,
    check_only: Annotated[
        bool, typer.Option(help="Only rerun the algo.degree check for an existing snapshot.")
    ] = False,
):
    """Keystone (PageRank) and bridge (betweenness) rules on a scratch HydraDB node.

    Reads current citations from the main node and writes them only to the scratch node.
    """
    from neo4j import GraphDatabase

    from niyam.graph import centrality

    settings = get_settings()
    if scratch_uri.rstrip("/") == settings.hydradb_uri.rstrip("/"):
        raise typer.BadParameter("The scratch URI is the main node. Use a separate node.")
    steps = centrality.Steps()
    passages = load_corpus(settings.corpus_dir)
    driver = GraphDatabase.driver(scratch_uri, auth=("neo4j", scratch_token))
    try:
        scratch = centrality.Scratch(driver)
        if check_only:
            snapshot = json.loads(out.read_text(encoding="utf-8"))
            ranking = _source_ranking(steps, settings)
            check = steps.run(
                "algo_degree_check",
                lambda: centrality.check_degree(scratch, passages, ranking["rules"]),
            )
            if check is not None:
                snapshot["degree_check"] = {**check, "ranking": _describe(ranking)}
            if snapshot.get("source_bookmark") is None and ranking["bookmark"]:
                snapshot["source_bookmark"] = snapshot["source"]["bookmark"] = ranking["bookmark"]
                snapshot["source"]["bookmark_from"] = (
                    _describe(ranking)["source"] + " most-cited read"
                )
            snapshot["checks_ms"] = steps.timings_ms
            snapshot["check_errors"] = steps.errors
        else:
            snapshot = _centrality_run(
                steps, settings, passages, scratch, sampling_size, wait, driver
            )
            snapshot["scratch"]["expected_edges"] = expect
    finally:
        driver.close()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    scratch_info = snapshot["scratch"]
    typer.echo(
        f"CITES edges {scratch_info['edges_after']} (before {scratch_info['edges_before']}, "
        f"new {scratch_info['new_edges']}, expected {expect})"
    )
    if check := snapshot.get("degree_check"):
        typer.echo(
            f"algo.degree equals the most-cited aggregate for {check['equal']}/{check['compared']}"
            f" ({check['ranking']['source']})"
        )
    for name, ms in snapshot["timings_ms"].items():
        typer.echo(f"{name:<24}{ms:>10.1f} ms  {snapshot['errors'].get(name, 'ok')}")
    for name, ms in snapshot.get("checks_ms", {}).items():
        typer.echo(f"check {name:<18}{ms:>10.1f} ms  {snapshot['check_errors'].get(name, 'ok')}")
    typer.echo(f"Saved {out}")
    if steps.errors or (expect is not None and scratch_info["edges_after"] != expect):
        raise typer.Exit(1)


def _source_ranking(steps, settings) -> dict:
    """The most-cited ranking from the main node, or analytics.py's cache if it is down."""
    from niyam.graph import analytics, centrality
    from niyam.graph.backend import capture_reads
    from niyam.graph.hydra import BATCH_TIMEOUT, open_backend

    def live():
        with closing(open_backend()) as backend, capture_reads() as stamp:
            rows = backend.query(analytics.RANKING, timeout=BATCH_TIMEOUT)
        rules = [{"pid": r["sid"].removeprefix("passage:"), "citations": r["n"]} for r in rows]
        return {"bookmark": stamp.bookmark, "rules": rules, "from": "live"}

    ranking = steps.run("read_source_ranking", live)
    if ranking is None:
        ranking = centrality.cached_ranking(settings) or {"bookmark": None, "rules": []}
    return ranking


def _describe(ranking: dict) -> dict:
    source = "live" if ranking.get("from") == "live" else "analytics cache"
    return {"source": source, "bookmark": ranking.get("bookmark"), "file": ranking.get("from")}


def _centrality_run(steps, settings, passages, scratch, sampling_size, wait, driver):
    from niyam.graph import centrality
    from niyam.graph.hydra import stream_citations

    pairs = steps.run(
        "read_source_citations",
        lambda: [(e.from_pid, e.to_pid) for e in stream_citations(settings)],
    )
    if pairs is None:
        typer.echo(f"Reading citations failed: {steps.errors['read_source_citations']}", err=True)
        raise typer.Exit(1)
    ranking = _source_ranking(steps, settings)
    source = {
        "uri": settings.hydradb_uri,
        "relation": "REFERS_TO",
        "citations_read": len(pairs),
        "distinct_pairs": len(set(pairs)),
        "bookmark": ranking["bookmark"],
        "bookmark_from": _describe(ranking)["source"] + " most-cited read",
    }
    snapshot = centrality.compute(
        scratch,
        passages,
        pairs,
        source=source,
        ranking=ranking["rules"],
        sampling_size=sampling_size,
        wait=wait,
        steps=steps,
        hydradb_version=driver.get_server_info().agent,
    )
    if snapshot["degree_check"] is not None:
        snapshot["degree_check"]["ranking"] = _describe(ranking)
    return snapshot
