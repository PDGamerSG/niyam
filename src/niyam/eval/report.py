"""Render a saved evaluation summary without reloading the corpus or any models."""

from __future__ import annotations

import json
from pathlib import Path

from niyam.eval.summary import CONTROLS


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    return [
        "| " + " | ".join(cells) + " |" for cells in [headers, ["---"] * len(headers), *rows]
    ] + [""]


def _score(group: dict, key: str, *, ci: bool = False) -> str:
    if key not in group["metrics"]:
        return "n/a"
    digits = 6 if key == "cost_usd" else 2 if "_ms_" in key else 3
    value = f"{group['metrics'][key]:.{digits}f}"
    if ci:
        low, high = group["ci95"][key]
        value += f" [{low:.{digits}f}, {high:.{digits}f}]"
    return value


def _controls(summary: dict) -> list[str]:
    lines = [
        "## Matched controls",
        "",
        "Each comparison adds the graph walk to the same seeds. Wins and losses count "
        "questions where only one pipeline succeeded. The difference is walk minus control. "
        "The p-value is from an exact two-sided McNemar test on paired questions.",
        "",
    ]
    rows = []
    for test in summary["comparisons"]:
        low, high = test["ci95"]
        rows.append(
            [
                test["control"],
                test["walk"],
                test["metric"],
                str(test["count"]),
                str(test["wins"]),
                str(test["losses"]),
                f"{test['delta']:+.3f} [{low:+.3f}, {high:+.3f}]",
                f"{test['p']:.4g}",
            ]
        )
    if rows:
        lines += _table(
            ["Control", "Walk", "Metric", "N", "Wins", "Losses", "Difference [95% CI]", "p"],
            rows,
        )
    for control, walk in CONTROLS:
        if not {control, walk} <= summary["pipelines"].keys():
            lines += [f"`{control}` vs `{walk}` needs both pipelines in the same run.", ""]
    return lines


def render(summary: dict) -> str:
    pipelines = summary["pipelines"]
    k = summary["k"]
    both, recall = f"Both@{k}", f"Recall@{k}"
    split, tag = summary["split"], summary["tag"]
    lines = [
        f"# ObliQA-XRef | {summary['corpus'].upper()} | {split}",
        "",
        f"Run [`{tag}`](../results/{tag}.json) covers {summary['count']:,} questions "
        f"and {summary['passages']:,} passages. Reference answers are synthetic, not "
        "written by lawyers. The benchmark's judge marks each test answer as supported "
        "by its two passages.",
        "",
    ]
    if split != "test" or summary["limit"]:
        lines += ["This run is for development or a smoke check. Report the full test split.", ""]
    if summary["skipped"]:
        lines += ["Skipped " + ", ".join(summary["skipped"]) + ". See run warnings.", ""]
    if not summary["answer_model"]:
        lines += [
            "Retrieval only. Answer accuracy, answer cost and total latency were not measured.",
            "",
        ]
    else:
        lines += [
            f"Every pipeline used `{summary['answer_model']}` with the same prompt. "
            f"The judge `{summary['judge_model']}` compared answers with the references. "
            f"Prompt hashes are `{summary['answer_prompt_hash']}` for answers "
            f"and `{summary['judge_prompt_hash']}` for grading.",
            "",
        ]
    lines += [
        "## Results per question",
        "",
        f"Brackets give 95% percentile bootstrap intervals over questions "
        f"({summary['bootstrap_samples']:,} samples, seed {summary['seed']}). "
        "Cost is the mean answer call cost in USD. Total time adds retrieval and answer "
        "latency. Both exclude grading, queue time and index construction.",
        "",
    ]
    keys = [
        "accuracy",
        both,
        recall,
        "cost_usd",
        "retrieval_ms_p50",
        "retrieval_ms_p95",
        "total_ms_p50",
        "total_ms_p95",
    ]
    lines += _table(
        [
            "Pipeline",
            "Accuracy",
            both,
            recall,
            "USD",
            "Retrieval p50 ms",
            "Retrieval p95 ms",
            "Total p50 ms",
            "Total p95 ms",
        ],
        [[name, *[_score(p, key, ci=True) for key in keys]] for name, p in pipelines.items()],
    )
    if summary["answer_model"]:
        lines += _table(
            ["Pipeline", "Judge cost for the run (USD)"],
            [[name, f"{p['judge_cost_usd']:.6f}"] for name, p in pipelines.items()],
        )
    lines += _controls(summary)
    lines += [
        "## Evidence pairs",
        "",
        f"{recall} is the fraction of the gold pair found. {both} requires both passages. "
        "PairMRR averages the reciprocal of the later rank in the returned list, with zero "
        "for an incomplete pair. MAP and nDCG use binary relevance.",
        "",
    ]
    diagnostics = [
        both,
        f"SRC-only@{k}",
        f"TGT-only@{k}",
        f"Neither@{k}",
        "PairMRR",
        "MAP@10",
        "nDCG@10",
    ]
    lines += _table(
        ["Pipeline", *diagnostics],
        [[name, *[_score(p, key) for key in diagnostics]] for name, p in pipelines.items()],
    )
    for attr, label in (("method", "Method"), ("difficulty_tier", "Difficulty tier")):
        lines += [f"## {label}", ""]
        lines += _table(
            [label, "Pipeline", "N", "Accuracy", both, recall],
            [
                [
                    group,
                    name,
                    str(part["count"]),
                    _score(part, "accuracy"),
                    _score(part, both),
                    _score(part, recall),
                ]
                for name, p in pipelines.items()
                for group, part in p[f"by_{attr}"].items()
            ],
        )
    lines += [
        "## Published ADGM Both@10",
        "",
        "The [benchmark authors](https://github.com/RegNLP/ObliQA-XRef) expanded retrieval "
        "using their own resolved links. Niyam extracts links from corpus text alone. "
        "These published values are separate from the measurements above.",
        "",
    ]
    lines += _table(
        ["Retriever", "DPEL", "SCHEMA"],
        [
            [name, f"{values['DPEL']:.3f}", f"{values['SCHEMA']:.3f}"]
            for name, values in summary["published_adgm_both_at_10"].items()
        ],
    )
    lines += [
        "## Protocol",
        "",
        f"Choose settings on dev only and report on the official test split. Each pipeline "
        f"searches the same passage text and returns up to {k} passages per question. "
        "Retrieval runs sequentially. Answer runs share one answerer, model and prompt. "
        "The benchmark pairs are used only for scoring.",
        "",
        f"Vector search ranks by exact cosine similarity with `{summary['embed_model']}`. "
        "English BGE queries use the retrieval instruction. Each passage gets one vector. "
        "The default BGE model truncates inputs at 512 tokens, including the longest ADGM "
        "passage (152,049 characters before text cleanup). Hybrid uses reciprocal rank "
        "fusion of BM25 and vector search "
        f"({summary['candidate_depth']} candidates each, rank constant {summary['rrf_constant']}).",
        "",
        "## How to reproduce",
        "",
        "Run `make setup` with Python 3.12. For the full answer benchmark, configure "
        "an [answer backend](ANSWERING.md), start Docker and run `make eval`. "
        "The following commands "
        "reproduce this report from the project root.",
        "",
        "```sh",
    ]
    cmd = f"uv run niyam eval run --split {split} --tag {tag}"
    if summary["limit"]:
        cmd += f" --limit {summary['limit']}"
    if not summary["answer_model"]:
        cmd += " --no-answers"
    else:
        lines += [
            f"export NIYAM_ANSWER_MODEL='{summary['answer_model']}'",
            f"export NIYAM_JUDGE_MODEL='{summary['judge_model']}'",
        ]
    cmd += " --retrievers " + ",".join(summary["retrievers"])
    lines += [
        f"export NIYAM_CORPUS={summary['corpus']} NIYAM_TOP_K={k}",
        f"export NIYAM_EMBED_MODEL='{summary['embed_model']}'",
        "make data",
    ]
    if {"graph", "graph_hybrid"} & set(summary["retrievers"]):
        lines.append("make graph")
    lines += [
        "uv run niyam index build",
        cmd,
        f"uv run niyam eval report --tag {tag}",
        "```",
        "",
        f"Completed questions resume from `results/runs/{tag}/`. Use a fresh tag to "
        "remeasure latency or after changing retrieval code or prompts. Timing varies by host.",
        "",
        "`make eval` runs every published run from scratch into `results/rerun/` (set "
        "`EVAL_DIR` to change it), leaves the committed files in `results/` as they are, and "
        "prints each committed number next to the rerun number. `make eval LIMIT=25` sends "
        "the first 25 questions of each split through the same path.",
        "",
    ]
    return "\n".join(lines)


def write_report(path: Path, output: Path) -> None:
    """Write the report. Notes kept next to the summary are appended unchanged.

    `results/<tag>.notes.md` is for facts about a run that the result files cannot
    hold, such as which model backend served it.
    """
    summary = json.loads(path.read_text(encoding="utf-8"))
    text = render(summary)
    notes = path.with_suffix(".notes.md")
    if notes.exists():
        text = text.rstrip("\n") + "\n\n## Notes on this run\n\n" + notes.read_text("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
