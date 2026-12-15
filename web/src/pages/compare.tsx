import * as React from "react"
import { Link } from "react-router"
import { CheckIcon, XIcon } from "lucide-react"

import data from "@/data/compare.json"
import { api, ApiError, describeError, type AskResponse } from "@/lib/api"
import { formatMs, pct } from "@/lib/rules"
import { cn } from "@/lib/utils"
import { AskForm } from "@/components/ask-form"
import { checkSummary } from "@/lib/memo"
import { AnswerText, buildEvidence } from "@/components/evidence"
import { Marked } from "@/components/rule-text"
import { Badge } from "@/components/ui/badge"
import { Skeleton } from "@/components/ui/skeleton"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

type Example = (typeof data.examples)[number]

const CONTROL_LABEL: Record<string, string> = { vector: "vector RAG", hybrid: "hybrid RAG", bm25: "keyword RAG (BM25)" }
const LOW_N = 5

export function ComparePage() {
  return (
    <main id="main" className="mx-auto flex w-full max-w-[1200px] flex-col gap-14 px-4 pt-6 sm:px-6 sm:pt-10">
      <div className="flex max-w-3xl flex-col gap-3">
        <h1 className="heading text-[clamp(1.9rem,3.2vw,2.6rem)]">Niyam against RAG, question by question</h1>
        <p className="text-[1.02rem] leading-relaxed text-muted-foreground">
          The same {data.questions} test questions, the same answer model and the same judge. The only
          difference is how the rules are found: by similarity alone, or by also following the
          citations between rules in HydraDB.
        </p>
      </div>
      <Paired />
      <Examples />
      <LiveCompare />
      <ByRulebook />
    </main>
  )
}

function Paired() {
  return (
    <section aria-labelledby="paired" className="flex flex-col gap-5">
      <div className="flex flex-col gap-1">
        <h2 id="paired" className="text-[1.25rem] font-semibold tracking-[-0.015em]">
          Where the two disagree
        </h2>
        <p className="max-w-3xl text-[0.94rem] text-muted-foreground">
          Each test question graded twice. The middle columns are the questions only one of the two
          answered correctly.
        </p>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {data.paired.map((p) => {
          const total = p.both_right + p.walk_only + p.control_only + p.both_wrong
          return (
            <div key={p.control} className="flex flex-col gap-3 rounded-[14px] border border-border bg-card p-5">
              <div className="text-[0.9rem] text-muted-foreground">Niyam graph against {CONTROL_LABEL[p.control] ?? p.control}</div>
              <div className="flex items-baseline gap-3">
                <span className="figure text-[2.4rem] leading-none font-semibold tracking-[-0.04em]">{p.walk_only}</span>
                <span className="text-[0.86rem] text-muted-foreground">
                  only Niyam right, against <span className="figure font-semibold text-foreground">{p.control_only}</span> only{" "}
                  {CONTROL_LABEL[p.control]?.split(" ")[0] ?? p.control} right
                </span>
              </div>
              <div className="flex h-2.5 overflow-hidden rounded-full" aria-hidden>
                <span className="bg-secondary" style={{ width: `${(p.both_right / total) * 100}%` }} />
                <span className="bg-bar-graph" style={{ width: `${(p.walk_only / total) * 100}%` }} />
                <span className="bg-bar" style={{ width: `${(p.control_only / total) * 100}%` }} />
                <span className="bg-muted-foreground/30" style={{ width: `${(p.both_wrong / total) * 100}%` }} />
              </div>
              <dl className="figure grid grid-cols-2 gap-x-3 gap-y-0.5 text-[0.8rem] text-muted-foreground">
                <dt>Both right</dt>
                <dd className="text-right">{p.both_right}</dd>
                <dt>Both wrong</dt>
                <dd className="text-right">{p.both_wrong}</dd>
              </dl>
            </div>
          )
        })}
      </div>
    </section>
  )
}

function Verdict({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[0.76rem] font-medium",
        ok ? "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300" : "bg-destructive/10 text-destructive"
      )}
    >
      {ok ? <CheckIcon className="size-3" aria-hidden /> : <XIcon className="size-3" aria-hidden />}
      {label}
    </span>
  )
}

function Examples() {
  const [id, setId] = React.useState(data.examples[0]?.item_id)
  const ex = data.examples.find((e) => e.item_id === id) ?? data.examples[0]
  if (!ex) return null
  return (
    <section aria-labelledby="examples" className="flex flex-col gap-5">
      <div className="flex flex-col gap-1">
        <h2 id="examples" className="text-[1.25rem] font-semibold tracking-[-0.015em]">
          Side by side: the same question, two answers
        </h2>
        <p className="max-w-3xl text-[0.94rem] text-muted-foreground">
          Recorded answers from the published test run, graded against the benchmark's reference answer.
          In each, vector RAG never retrieved the rule the answer depends on.
        </p>
      </div>
      <ToggleGroup
        value={[ex.item_id]}
        onValueChange={(v) => v[0] && setId(v[0])}
        variant="outline"
        className="-mx-4 flex w-[calc(100%+2rem)] flex-nowrap overflow-x-auto px-4 pb-1 sm:mx-0 sm:w-full sm:flex-wrap sm:overflow-visible sm:px-0"
        aria-label="Example questions"
      >
        {data.examples.map((e, i) => (
          <ToggleGroupItem
            key={e.item_id}
            value={e.item_id}
            className="shrink-0 rounded-full px-3 data-pressed:border-primary data-pressed:bg-primary data-pressed:text-primary-foreground"
          >
            Question {i + 1}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
      <ExampleView key={ex.item_id} ex={ex} />
    </section>
  )
}

function ExampleView({ ex }: { ex: Example }) {
  const answer = (t: string) => t.replace(/\[P\d+\]/g, "").replace(/\*\*/g, "").trim()
  return (
    <div className="flex flex-col gap-5">
      <blockquote className="max-w-4xl text-[1.12rem] leading-snug font-medium text-balance">{ex.question}</blockquote>
      <div className="grid gap-4 lg:grid-cols-2">
        <article className="flex flex-col gap-3 rounded-[14px] border border-dashed border-border bg-card/60 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold">Vector RAG</h3>
            <Verdict ok={ex.vector.correct} label={ex.vector.correct ? "Graded right" : "Graded wrong"} />
          </div>
          <p className="line-clamp-[12] text-[0.92rem] leading-relaxed whitespace-pre-line text-muted-foreground">{answer(ex.vector.answer)}</p>
          <p className="mt-auto border-t border-border pt-3 text-[0.8rem] text-muted-foreground">
            Judge: {ex.vector.judge}
            {!ex.vector.found_cited_rule && <> Its top 10 rules did not include {ex.cited_rule.label}.</>}
          </p>
        </article>
        <article className="flex flex-col gap-3 rounded-[14px] border border-primary/30 bg-card p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold">Niyam graph</h3>
            <Verdict ok={ex.graph.correct} label={ex.graph.correct ? "Graded right" : "Graded wrong"} />
          </div>
          <p className="line-clamp-[12] text-[0.92rem] leading-relaxed whitespace-pre-line">{answer(ex.graph.answer)}</p>
          <p className="mt-auto border-t border-border pt-3 text-[0.8rem] text-muted-foreground">
            Judge: {ex.graph.judge}
            {ex.graph.found_cited_rule && ex.graph.cited_rule_rank != null && (
              <> The cited rule reached the answer at rank {ex.graph.cited_rule_rank}.</>
            )}
          </p>
        </article>
      </div>
      <div className="flex flex-col rounded-[14px] border border-border bg-card p-5">
        <h3 className="mb-3 text-[0.9rem] font-semibold">The citation the graph followed</h3>
        <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] md:items-start">
          <RuleQuote rule={ex.citing_rule} role="The citing rule" walked={ex.citation} note={ex.vector.found_citing_rule ? "Vector RAG found this one" : undefined} />
          <div className="flex items-center justify-center gap-2 text-[0.82rem] text-thread-ink md:flex-col md:pt-10 dark:text-thread">
            <span className="hidden h-px w-10 bg-thread md:block" aria-hidden />
            cites it as “{ex.citation}”
            <span className="hidden h-px w-10 bg-thread md:block" aria-hidden />
          </div>
          <RuleQuote rule={ex.cited_rule} role="The cited rule" note="Vector RAG never retrieved it" />
        </div>
      </div>
    </div>
  )
}

function RuleQuote({
  rule,
  role,
  walked,
  note,
}: {
  rule: { pid: string; label: string; quote: string }
  role: string
  walked?: string
  note?: string
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5 rounded-[10px] bg-secondary/40 p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <Link to={`/rule/${rule.pid}`} className="font-semibold hover:underline">
          {rule.label.replace(/\.$/, "")}
        </Link>
        <span className="text-[0.76rem] text-muted-foreground">{role}</span>
      </div>
      <p className="rule-text line-clamp-6 text-[0.9rem]">
        <Marked text={rule.quote} walked={walked ? [walked] : []} />
      </p>
      {note && <p className="text-[0.76rem] text-muted-foreground">{note}</p>}
    </div>
  )
}

type Side = { response?: AskResponse; error?: ApiError; loading: boolean }

const SIDES = [
  { id: "graph_adaptive", title: "Niyam graph (adaptive walk)" },
  { id: "bm25", title: "Keyword RAG (BM25)" },
] as const

/** One question, two live answers. Each click sends exactly one request per side. */
function LiveCompare() {
  const [question, setQuestion] = React.useState("")
  const [sides, setSides] = React.useState<Record<string, Side>>({})
  const controller = React.useRef<AbortController | null>(null)
  const busy = Object.values(sides).some((s) => s.loading)

  const ask = (q: string) => {
    controller.current?.abort()
    const c = new AbortController()
    controller.current = c
    setSides(Object.fromEntries(SIDES.map((s) => [s.id, { loading: true }])))
    for (const side of SIDES) {
      api
        .ask({ question: q, retriever: side.id, k: 10 }, c.signal)
        .then((response) => setSides((all) => ({ ...all, [side.id]: { response, loading: false } })))
        .catch((e) => {
          if (c.signal.aborted) return
          setSides((all) => ({ ...all, [side.id]: { error: e instanceof ApiError ? e : new ApiError(0, String(e)), loading: false } }))
        })
    }
  }

  return (
    <section aria-labelledby="live" className="flex flex-col gap-5">
      <div className="flex flex-col gap-1">
        <h2 id="live" className="text-[1.25rem] font-semibold tracking-[-0.015em]">
          Try it live
        </h2>
        <p className="max-w-3xl text-[0.94rem] text-muted-foreground">
          One question, asked twice: once with the citation walk, once with keyword search alone. Same
          model, same prompt. This server has no vector index, so the plain RAG side is keyword RAG.
        </p>
      </div>
      <AskForm
        value={question}
        onValueChange={setQuestion}
        onSubmit={ask}
        busy={busy}
        placeholder="For example: when do we have to refund an unauthorised payment?"
      />
      {Object.keys(sides).length > 0 && (
        <div className="grid gap-4 lg:grid-cols-2">
          {SIDES.map((side) => (
            <LiveSide key={side.id} title={side.title} side={sides[side.id] ?? { loading: false }} />
          ))}
        </div>
      )}
    </section>
  )
}

function LiveSide({ title, side }: { title: string; side: Side }) {
  const r = side.response
  const evidence = React.useMemo(
    () => (r ? buildEvidence(r.answer_english, r.cited, [...r.paths, ...(r.connections ?? []).flat()]) : null),
    [r]
  )
  const level = r?.citation_check ? checkSummary(r.citation_check).level : null
  return (
    <article className="flex min-w-0 flex-col gap-3 rounded-[14px] border border-border bg-card p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">{title}</h3>
        {r && (
          <span className="figure text-[0.8rem] text-muted-foreground">
            {formatMs(r.latency_ms)}
            {r.retriever_used !== (title.startsWith("Niyam") ? "graph_adaptive" : "bm25") && `, ran as ${r.retriever_used}`}
          </span>
        )}
      </div>
      {side.loading ? (
        <div className="flex flex-col gap-2">
          {[95, 100, 80, 90].map((w, i) => (
            <Skeleton key={i} className="h-4" style={{ width: `${w}%` }} />
          ))}
        </div>
      ) : side.error ? (
        <p className="text-[0.9rem] text-muted-foreground">
          {describeError(side.error, "an answer").title}. {describeError(side.error, "an answer").body}
        </p>
      ) : r && evidence ? (
        <>
          <AnswerText text={r.answer_english} evidence={evidence} className="text-[0.95rem]" />
          <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3 text-[0.8rem] text-muted-foreground">
            {level && (
              <Badge variant={level === "fail" ? "destructive" : level === "review" ? "secondary" : "default"}>
                Answer check: {level === "pass" ? "pass" : level === "review" ? "pass with notes" : "fail"}
              </Badge>
            )}
            <span>
              Cites {evidence.cited.length} {evidence.cited.length === 1 ? "rule" : "rules"}
              {evidence.cited.filter((p) => p.origin && p.origin !== "seed").length > 0 &&
                `, ${evidence.cited.filter((p) => p.origin && p.origin !== "seed").length} reached through a citation`}
            </span>
          </div>
        </>
      ) : null}
    </article>
  )
}

function ByRulebook() {
  const rows = [...data.by_rulebook].sort((a, b) => b.questions - a.questions)
  const tally = data.rulebook_tally
  return (
    <section aria-labelledby="rulebooks" className="flex flex-col gap-5">
      <div className="flex flex-col gap-1">
        <h2 id="rulebooks" className="text-[1.25rem] font-semibold tracking-[-0.015em]">
          Accuracy by rulebook
        </h2>
        <p className="max-w-3xl text-[0.94rem] text-muted-foreground">
          {tally.map((t) => `Against ${CONTROL_LABEL[t.control] ?? t.control}, the graph wins ${t.won} of ${t.rulebooks} rulebooks, ties ${t.tied} and loses ${t.lost}.`).join(" ")}{" "}
          Rulebooks with fewer than {LOW_N} questions are marked low n: one question moves them a lot.
        </p>
      </div>
      <div className="flex flex-wrap gap-4 text-[0.8rem] text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-bar-graph" aria-hidden /> Niyam graph
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-bar" aria-hidden /> Vector RAG
        </span>
      </div>
      <figure className="rounded-[14px] border border-border bg-card p-4 sm:p-6">
        <figcaption className="sr-only">Share of questions answered correctly, by rulebook, for the graph and vector RAG</figcaption>
        <ol className="flex flex-col">
          {rows.map((r) => {
            const g = r.accuracy.graph
            const v = r.accuracy.vector
            const low = r.questions < LOW_N
            return (
              <li
                key={r.document_id}
                className={cn("grid grid-cols-[minmax(0,1fr)_3.5rem] items-center gap-x-3 gap-y-1 border-b border-border py-2.5 last:border-b-0 sm:grid-cols-[13rem_minmax(0,1fr)_3.5rem]", low && "opacity-70")}
              >
                <div className="flex min-w-0 items-center gap-2 text-[0.86rem] max-sm:col-span-2">
                  <span className="truncate font-medium">{r.rulebook}</span>
                  <span className="figure shrink-0 text-[0.76rem] text-muted-foreground">{r.questions} q</span>
                  {low && <Badge variant="outline">low n</Badge>}
                </div>
                <div className="flex flex-col gap-1" title={`Graph ${pct(g)}, vector ${pct(v)}`}>
                  <span className="h-2 rounded-full bg-bar-graph" style={{ width: `${g * 100}%` }} />
                  <span className="h-2 rounded-full bg-bar" style={{ width: `${v * 100}%` }} />
                </div>
                <div className="figure text-right text-[0.8rem] leading-tight">
                  <div className="font-semibold">{pct(g, 0)}</div>
                  <div className="text-muted-foreground">{pct(v, 0)}</div>
                </div>
              </li>
            )
          })}
        </ol>
      </figure>
      <p className="text-[0.8rem] text-muted-foreground">Source: {data.source}.</p>
    </section>
  )
}
