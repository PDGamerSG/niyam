"""Summarize the two recorded ADGM test runs without a model or database.

Run with uv run python scripts/measure_cost.py from a checkout with both sets
of JSONL files, or point --runs and --adaptive-runs at the two directories.
"""

import argparse
import json
from math import fsum
from pathlib import Path
from statistics import mean, median, quantiles

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
BASE = ("vector", "bm25", "hybrid", "graph", "graph_hybrid")
ADAPTIVE = ("graph_adaptive", "graph_hybrid_adaptive")
# Same prompt and 502 hybrid questions, from results/test-answers.notes.md.
API_HYBRID_INPUT_MEAN = 2930
WEB_FIELDS = (
    "pipeline",
    "input_tokens_mean",
    "cost_per_question_usd",
    "cost_per_correct_usd",
    "accuracy",
)
NOTE = (
    "Claude CLI answer calls only, including CLI overhead. Costs use the benchmark's "
    "list prices and exclude grading. Cost per correct answer includes the cost of "
    "wrong answers. Each pipeline sent 10 passages per question."
)


def summarize(rows: list[dict]) -> dict:
    usage = [row["answer"]["usage"] for row in rows]
    inputs = [u["input_tokens"] for u in usage]
    outputs = [u["output_tokens"] for u in usage]
    latency = [u["latency_ms"] for u in usage]
    total = fsum(u["cost_usd"] for u in usage)
    correct = sum(row["grade"]["correct"] for row in rows)
    if not correct:
        raise ValueError("Cost per correct answer is undefined with no correct answers")
    return {
        "questions": len(rows),
        "correct": correct,
        "accuracy": correct / len(rows),
        "input_tokens_mean": mean(inputs),
        "input_tokens_median": median(inputs),
        "output_tokens_mean": mean(outputs),
        "output_tokens_median": median(outputs),
        "latency_ms_mean": mean(latency),
        "latency_ms_median": median(latency),
        "latency_ms_p95": quantiles(latency, n=100, method="inclusive")[94],
        "total_cost_usd": total,
        "cost_per_question_usd": total / len(rows),
        "cost_per_correct_usd": total / correct,
    }


def measure(runs: Path, adaptive_runs: Path) -> dict:
    published = json.loads((RESULTS / "test-answers.json").read_text(encoding="utf-8"))
    fields = (
        "split_sha256",
        "corpus_sha256",
        "k",
        "answer_model",
        "judge_model",
        "answer_prompt_hash",
        "judge_prompt_hash",
    )
    metrics = {}
    vector_ids = set()
    for name in (*BASE, *ADAPTIVE):
        path = (runs if name in BASE else adaptive_runs) / f"{name}.jsonl"
        with path.open(encoding="utf-8") as stream:
            rows = [json.loads(line) for line in stream if line.strip()]
        ids = {row["item_id"] for row in rows}
        if len(ids) != len(rows) or len(ids) != published["count"]:
            raise ValueError(f"{path}: expected {published['count']} unique test questions")
        if name == "vector":
            vector_ids = ids
        elif ids != vector_ids:
            raise ValueError(f"{path}: questions differ from vector")
        for row in rows:
            if (
                row["retriever"] != name
                or any(row["config"][key] != published[key] for key in fields)
                or len(row["pids"]) != published["k"]
                or len(set(row["pids"])) != published["k"]
                or not row["answer"]
                or row["answer"]["model"] != published["answer_model"]
                or not isinstance((row["grade"] or {}).get("correct"), bool)
            ):
                raise ValueError(f"{path}: invalid or mismatched record {row['item_id']}")
        metrics[name] = summarize(rows)

    overhead = metrics["hybrid"]["input_tokens_mean"] - API_HYBRID_INPUT_MEAN
    for values in metrics.values():
        for stat in ("mean", "median"):
            values[f"estimated_prompt_tokens_{stat}"] = values[f"input_tokens_{stat}"] - overhead

    pipelines = []
    for name, values in metrics.items():
        differences = {
            key: round(100 * (value / metrics["vector"][key] - 1), 4)
            for key, value in values.items()
            if key != "questions"
        }
        pipelines.append({"pipeline": name, **values, "vs_vector_pct": differences})
    return {
        "note": NOTE,
        "answer_model": published["answer_model"],
        "answer_prompt_hash": published["answer_prompt_hash"],
        "runs": ["test-answers", "test-answers-adaptive"],
        "api_hybrid_input_tokens_mean": API_HYBRID_INPUT_MEAN,
        "estimated_cli_overhead_tokens": overhead,
        "method": (
            "Estimated CLI overhead is the hybrid CLI input mean minus the hybrid API "
            "input mean. Subtract this constant from each pipeline's input mean and median "
            "to estimate prompt tokens. Costs use unadjusted usage. Latency covers the "
            "answer call only. Percent changes use vector as the baseline."
        ),
        "pipelines": pipelines,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=RESULTS / "runs/test-answers")
    parser.add_argument(
        "--adaptive-runs", type=Path, default=RESULTS / "runs/test-answers-adaptive"
    )
    args = parser.parse_args()
    report = measure(args.runs, args.adaptive_runs)
    web = {
        "pipelines": [{k: row[k] for k in WEB_FIELDS} for row in report["pipelines"]],
        "note": NOTE,
    }
    for path, data in (
        (RESULTS / "test-cost.json", report),
        (ROOT / "web/src/data/cost.json", web),
    ):
        path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(f"Wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
