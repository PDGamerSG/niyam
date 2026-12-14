"""Measure retrieval on Hindi questions that were translated back to English.

Uses the ObliQA-XRef dev split only (never test):

1. Pick `--n` dev questions with a fixed seed.
2. Translate each into Hindi with the project's LLM client (any backend; the
   measurement in docs/MULTILINGUAL.md used the local Claude CLI with
   claude-haiku-5-5). Results go through the client's disk cache.
3. Translate each Hindi question back to English with Sarvam through
   `niyam.i18n.Translator.to_english(text, "hi")`, as `/ask` does. Results are
   cached in a JSON file, so a rerun makes no Sarvam call. At most
   `--max-sarvam` calls are made. With `--cli-back` the CLI does this step instead.
4. Score Both@10 and Recall@10 on the English and back-translated questions for
   each retriever. Two query rewrites that were tried and not adopted are scored
   too (spelling, and spelling plus defined terms), and so is the fix `/ask`
   uses: hybrid seeds for `graph_adaptive` (`niyam.i18n.retrieval`).

    uv run python scripts/measure_translated.py translate
    uv run python scripts/measure_translated.py measure --retrievers graph,hybrid

Only SARVAM_API_KEY is read from `--env-file`. Retrievers that walk the graph read
HydraDB and never write to it. Caches go to `--cache-dir` (default
`$NIYAM_DATA_DIR/translated`), which is outside the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from niyam.config import get_settings
from niyam.data import load_corpus, load_items
from niyam.eval.metrics import retrieval_metrics
from niyam.types import BenchmarkItem

SEED = 2026
HINDI_MODEL = "claude-haiku-5-5"
HINDI_SYSTEM = (
    "Translate the user's text from English into Hindi. "
    "Reply with the Hindi translation only, nothing else."
)
BACK_SYSTEM = (
    "Translate the user's text from Hindi into English. "
    "Reply with the English translation only, nothing else."
)
DEFAULT_RETRIEVERS = ("graph", "graph_adaptive", "hybrid", "graph_hybrid")


def pick_items(n: int, seed: int = SEED) -> list[BenchmarkItem]:
    items = load_items(get_settings().corpus_dir, "dev")
    return sorted(random.Random(seed).sample(items, n), key=lambda item: item.item_id)


def load_key(env_file: Path | None, name: str = "SARVAM_API_KEY") -> str:
    """Read one variable from the environment or from one line of an env file."""
    if os.environ.get(name):
        return os.environ[name]
    if env_file and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name:
                return value.strip().strip("'\"")
    return ""


class JsonCache:
    """A small key to value JSON file, saved after every write."""

    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, dict] = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        )

    def get(self, key: str) -> dict | None:
        return self.data.get(key)

    def put(self, key: str, value: dict) -> None:
        self.data[key] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def translate(args: argparse.Namespace) -> list[dict]:
    """Hindi and back-translated English for each picked question. Cached."""
    from niyam.answer.llm import LLMClient

    items = pick_items(args.n, args.seed)
    cache_dir: Path = args.cache_dir
    client = LLMClient(cache_dir=cache_dir / "llm")

    def to_hindi(item: BenchmarkItem) -> str:
        return client.complete(HINDI_SYSTEM, item.question, HINDI_MODEL, max_tokens=1024).text

    with ThreadPoolExecutor(args.workers) as pool:
        hindi = [text.strip() for text in pool.map(to_hindi, items)]
    print(f"hindi: {client.stats.live_calls} live CLI calls, {client.stats.cache_hits} cached")

    back_cache = JsonCache(cache_dir / "back_translations.json")
    translator = None
    sarvam_calls = 0
    cli_back = args.cli_back

    def back_with_cli(text: str) -> str:
        return client.complete(BACK_SYSTEM, text, HINDI_MODEL, max_tokens=1024).text.strip()

    rows = []
    for item, hi in zip(items, hindi, strict=True):
        key = _digest(hi)
        hit = back_cache.get(key)
        if hit is None or (cli_back and hit["by"] != "cli"):
            if cli_back:
                hit = {"english": back_with_cli(hi), "by": "cli"}
            else:
                if sarvam_calls >= args.max_sarvam:
                    sys.exit(f"stopped: the limit of {args.max_sarvam} Sarvam calls is reached")
                if translator is None:
                    from niyam.i18n import Translator

                    key_value = load_key(args.env_file)
                    if not key_value:
                        sys.exit("SARVAM_API_KEY is not set; pass --env-file or use --cli-back")
                    translator = Translator(key_value)
                sarvam_calls += 1
                english, lang = translator.to_english(hi, "hi")
                hit = {"english": english, "by": "sarvam", "lang": lang}
            back_cache.put(key, hit)
        rows.append(
            {
                "item_id": item.item_id,
                "english": item.question,
                "hindi": hi,
                "back": hit["english"],
                "back_by": hit["by"],
            }
        )
    print(f"back-translation: {sarvam_calls} live Sarvam calls this run")
    (cache_dir / "questions.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return rows


def _score(item: BenchmarkItem, pids: list[str], k: int) -> tuple[float, float]:
    m = retrieval_metrics(item, pids, k)
    return m[f"Both@{k}"], m[f"Recall@{k}"]


def measure(args: argparse.Namespace) -> None:
    from niyam.i18n.retrieval import HYBRID_SEEDS
    from niyam.i18n.terms import FastEmbedEncoder, Spelling, TermRewriter
    from niyam.retrieve.registry import build_retriever

    rows = json.loads((args.cache_dir / "questions.json").read_text(encoding="utf-8"))
    by_id = {item.item_id: item for item in pick_items(args.n, args.seed)}
    passages = load_corpus(get_settings().corpus_dir)
    spelling = Spelling(passages)
    back = [row["back"] for row in rows]
    spelled = [spelling(text) for text in back]
    variants = {"english": [row["english"] for row in rows], "back": back, "back+spell": spelled}
    if not args.no_terms:
        encoder = FastEmbedEncoder(cache_dir=args.cache_dir)
        settings = json.loads(args.rewrite or "{}")
        rewriter = TermRewriter.from_passages(passages, encoder, **settings)
        variants["back+spell+terms"] = [rewriter.rewrite(text) for text in spelled]
    built: dict = {}

    def retriever_for(name: str):
        if name not in built:
            built[name] = build_retriever(name, passages)
            if hasattr(built[name], "bm25") and hasattr(built[name], "vector"):
                built.update(bm25=built[name].bm25, vector=built[name].vector)
        return built[name]

    def run(name: str, questions: list[str]) -> list[tuple[float, float]]:
        retriever = retriever_for(name)
        return [
            _score(by_id[row["item_id"]], retriever.retrieve(question, args.k).pids, args.k)
            for row, question in zip(rows, questions, strict=True)
        ]

    def mean(scores: list[tuple[float, float]]) -> list[float]:
        return [round(sum(s[0] for s in scores) / len(scores), 3),
                round(sum(s[1] for s in scores) / len(scores), 3)]  # fmt: skip

    table = []
    for name in args.retrievers.split(","):
        scores = {variant: run(name, questions) for variant, questions in variants.items()}
        # The wired fix: a translated question asked with `name` is served by this retriever.
        served = HYBRID_SEEDS.get(name, name)
        scores["back, served"] = scores["back"] if served == name else run(served, back)
        before, after = scores["back"], scores["back, served"]
        line = {
            "retriever": name,
            "served": served,
            **{variant: mean(values) for variant, values in scores.items()},
            "fix_wins": sum(a[0] > b[0] for a, b in zip(after, before, strict=True)),
            "fix_losses": sum(a[0] < b[0] for a, b in zip(after, before, strict=True)),
        }
        table.append(line)
        cells = "  ".join(f"{v}: {line[v][0]:.3f}/{line[v][1]:.3f}" for v in scores)
        print(f"{name} (translated served by {served}): {cells}  "
              f"fix wins {line['fix_wins']} losses {line['fix_losses']}", flush=True)  # fmt: skip
    out = args.cache_dir / "measure.json"
    out.write_text(json.dumps(table, indent=1), encoding="utf-8")
    print(f"Both@{args.k}/Recall@{args.k} written to {out}")


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("stage", choices=("translate", "measure"))
    parser.add_argument("--n", type=int, default=60)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-sarvam", type=int, default=60)
    parser.add_argument("--cli-back", action="store_true", help="back-translate with the LLM")
    parser.add_argument("--env-file", type=Path, default=None)
    parser.add_argument("--cache-dir", type=Path, default=settings.data_dir / "translated")
    parser.add_argument("--retrievers", default=",".join(DEFAULT_RETRIEVERS))
    parser.add_argument("--rewrite", default="", help="JSON of TermRewriter settings")
    parser.add_argument("--no-terms", action="store_true", help="skip the defined-term rewrite")
    args = parser.parse_args()
    if args.stage == "translate":
        translate(args)
    else:
        measure(args)


if __name__ == "__main__":
    main()
