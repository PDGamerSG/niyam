"""Run each pipeline on the same questions. Save a row as soon as it finishes."""

from __future__ import annotations

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from niyam.config import get_settings
from niyam.data import load_corpus, load_items
from niyam.data.download import sha256_of
from niyam.eval.metrics import BOOTSTRAP_SAMPLES, SEED
from niyam.eval.summary import summarize
from niyam.retrieve.hybrid import CANDIDATE_DEPTH, RRF_CONSTANT, HybridRetriever
from niyam.retrieve.registry import build_retriever
from niyam.types import Answerer, BenchmarkItem, Judge, Retrieval, Retriever

DEFAULT_RETRIEVERS = ("vector", "bm25", "hybrid", "graph", "graph_hybrid")
logger = logging.getLogger(__name__)


def _services() -> tuple[Answerer, Judge]:
    try:
        from niyam.answer import NoBackendError, build_answerer, build_judge
    except ImportError as exc:
        raise RuntimeError(
            "Answer backend unavailable. Install niyam.answer and configure ANTHROPIC_API_KEY "
            "or run with --no-answers."
        ) from exc
    try:
        return build_answerer(), build_judge()
    except NoBackendError as exc:
        raise RuntimeError(f"{exc} For retrieval only, run with --no-answers.") from exc


def _resume(path: Path, config: dict) -> dict[str, dict]:
    records = {}
    if not path.exists():
        return records
    with path.open("rb+") as stream:
        while line := stream.readline():
            try:
                record = json.loads(line)
            except (UnicodeDecodeError, json.JSONDecodeError):
                if line.endswith(b"\n"):
                    raise
                # A process can stop in the middle of the last write.
                stream.truncate(stream.tell() - len(line))
                break
            if not line.endswith(b"\n"):
                stream.write(b"\n")
            if record["config"] == config:
                records[record["item_id"]] = record
    return records


def _answer(item: BenchmarkItem, result: Retrieval, services: tuple[Answerer, Judge]) -> dict:
    answerer, judge = services
    start = time.perf_counter()
    answer = answerer.answer(item.question, result)
    if not answer.usage.latency_ms:
        answer.usage.latency_ms = (time.perf_counter() - start) * 1000
    grade = judge.grade(item.question, item.expected_answer, answer)
    return {"answer": answer.model_dump(), "grade": grade.model_dump()}


def _evaluate(
    retriever: Retriever,
    items: list[BenchmarkItem],
    services: tuple[Answerer, Judge] | None,
    records: dict[str, dict],
    path: Path,
    config: dict,
) -> None:
    workers = get_settings().llm_concurrency if services else 1
    k = config["k"]
    with path.open("a", encoding="utf-8") as stream, ThreadPoolExecutor(workers) as pool:

        def save(record: dict) -> None:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            stream.flush()
            records[record["item_id"]] = record

        for offset in range(0, len(items), workers):
            batch = []
            for item in items[offset : offset + workers]:
                start = time.perf_counter()
                result = retriever.retrieve(item.question, k=k)
                elapsed = (time.perf_counter() - start) * 1000
                record = {
                    "config": config,
                    "retriever": retriever.name,
                    "item_id": item.item_id,
                    "pids": result.pids,
                    "origins": [hit.origin for hit in result.passages],
                    "paths": [[step.model_dump() for step in hit.path] for hit in result.passages],
                    "retrieval": {"latency_ms": elapsed},
                    "answer": None,
                    "grade": None,
                }
                if services:
                    batch.append((item, result, record))
                else:
                    save(record)

            if services:
                futures = {
                    pool.submit(_answer, item, result, services): record
                    for item, result, record in batch
                }
                # Save successful calls even if another call in this batch failed.
                errors = []
                for future in as_completed(futures):
                    if error := future.exception():
                        errors.append(error)
                    else:
                        save(futures[future] | future.result())
                if errors:
                    raise errors[0]


def run(
    split: str = "test",
    limit: int | None = None,
    tag: str | None = None,
    retrievers: tuple[str, ...] = DEFAULT_RETRIEVERS,
    no_answers: bool = False,
    strict: bool = False,
    *,
    answerer: Answerer | None = None,
    judge: Judge | None = None,
) -> dict:
    settings = get_settings()
    tag = tag or split
    for name in (tag, *retrievers):
        if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", name):
            raise ValueError(f"Invalid tag or retriever name: {name!r}")
    if settings.top_k < 1 or (limit is not None and limit < 1):
        raise ValueError("top_k and limit must be positive")
    items = load_items(settings.corpus_dir, split)[:limit]
    if not items:
        raise ValueError(f"No questions in {split}")
    passages = load_corpus(settings.corpus_dir)
    config = {
        "split": split,
        "corpus": settings.corpus,
        "k": settings.top_k,
        "corpus_sha256": sha256_of(settings.corpus_dir / "passage_corpus.jsonl"),
        "split_sha256": sha256_of(settings.corpus_dir / f"{split}.jsonl"),
        "rrf_constant": RRF_CONSTANT,
        "candidate_depth": max(settings.top_k, CANDIDATE_DEPTH),
        "embed_model": settings.embed_model,
        "answer_model": None if no_answers else settings.answer_model,
        "judge_model": None if no_answers else settings.judge_model,
    }
    prompts = {}
    if not no_answers:
        from niyam.answer import ANSWER_PROMPT_HASH, JUDGE_PROMPT, JUDGE_PROMPT_HASH

        config.update(answer_prompt_hash=ANSWER_PROMPT_HASH, judge_prompt_hash=JUDGE_PROMPT_HASH)
        prompts["judge_prompt"] = JUDGE_PROMPT
    directory = settings.results_dir / "runs" / tag
    directory.mkdir(parents=True, exist_ok=True)
    runs = {}
    skipped = []
    services = None
    built: dict[str, Retriever] = {}
    # The hybrid factory builds both components through the registry. Reuse them.
    for name in sorted(dict.fromkeys(retrievers), key=lambda n: n != "hybrid"):
        path = directory / f"{name}.jsonl"
        records = _resume(path, config)
        pending = [item for item in items if item.item_id not in records]
        if pending:
            if not no_answers and services is None:
                services = (answerer, judge) if answerer and judge else _services()
            try:
                if name not in built:
                    built[name] = build_retriever(name, passages)
            except Exception as exc:
                if strict:
                    raise
                logger.warning("Skipping %s: %s", name, exc)
                skipped.append(name)
                continue
            retriever = built[name]
            if isinstance(retriever, HybridRetriever):
                built.update(bm25=retriever.bm25, vector=retriever.vector)
            _evaluate(retriever, pending, services, records, path, config)
        runs[name] = records
    if not runs:
        raise RuntimeError("No retrievers available. Check the warnings or retry with --strict.")
    ordered = {name: runs[name] for name in retrievers if name in runs}
    summary = {
        **config,
        **prompts,
        "tag": tag,
        "limit": limit,
        "count": len(items),
        "passages": len(passages),
        "retrievers": list(retrievers),
        "skipped": skipped,
        "bootstrap_samples": BOOTSTRAP_SAMPLES,
        "seed": SEED,
        "published_adgm_both_at_10": json.loads(
            Path(__file__).with_name("published_adgm.json").read_text(encoding="utf-8")
        ),
        **summarize(items, ordered, settings.top_k),
    }
    output = settings.results_dir / f"{tag}.json"
    tmp = output.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    tmp.replace(output)
    return summary
