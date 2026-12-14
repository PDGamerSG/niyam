import * as React from "react"
import { Link, useSearchParams } from "react-router"
import { AlertTriangleIcon, CircleCheckIcon, InfoIcon, RotateCcwIcon } from "lucide-react"
import { toast } from "sonner"

import { api, ApiError, describeError, type AskResponse, type CitationCheck } from "@/lib/api"
import { EXAMPLES, exampleById, type Example } from "@/lib/examples"
import { formatMs, formatUsd, RETRIEVERS, retrieverLabel } from "@/lib/rules"
import { cn } from "@/lib/utils"
import { AskForm } from "@/components/ask-form"
import { AnswerText, buildEvidence, EvidenceMap, EvidenceTrail, type Evidence } from "@/components/evidence"
import { SiteFooter, SiteHeader } from "@/components/site-chrome"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"

const LANGUAGES = [
  { id: "auto", label: "Any language" },
  { id: "en", label: "English" },
  { id: "hi", label: "Hindi" },
  { id: "ta", label: "Tamil" },
  { id: "bn", label: "Bengali" },
  { id: "mr", label: "Marathi" },
  { id: "te", label: "Telugu" },
]

type Result =
  | { kind: "live"; question: string; response: AskResponse; evidence: Evidence }
  | { kind: "recorded"; question: string; example: Example; evidence: Evidence }

export function WorkspacePage() {
  const [params, setParams] = useSearchParams()
  const key = params.toString()
  const example = exampleById(params.get("example"))
  const [question, setQuestion] = React.useState(params.get("question") ?? example?.question ?? "")
  const [retriever, setRetriever] = React.useState(params.get("retriever") ?? "graph")
  const [language, setLanguage] = React.useState(params.get("language") ?? "auto")
  const [live, setLive] = React.useState<{ key: string; result?: Result; error?: ApiError } | null>(null)
  const [focused, setFocused] = React.useState<string | null>(null)
  const controller = React.useRef<AbortController | null>(null)

  // When the address changes (an example link, back and forward), show its question.
  const [shownKey, setShownKey] = React.useState(key)
  if (shownKey !== key) {
    setShownKey(key)
    setQuestion(params.get("question") ?? example?.question ?? "")
  }

  const recorded = React.useMemo<Result | null>(
    () =>
      example
        ? {
            kind: "recorded",
            question: example.question,
            example,
            evidence: buildEvidence(example.answer, example.passages),
          }
        : null,
    [example]
  )

  const run = React.useCallback((runKey: string, q: string, opts: { retriever: string; language: string }) => {
    controller.current?.abort()
    const c = new AbortController()
    controller.current = c
    api
      .ask({ question: q, retriever: opts.retriever, language: opts.language, k: 10 }, c.signal)
      .then((response) => {
        const evidence = buildEvidence(response.answer_english, response.cited, [
          ...response.paths,
          ...(response.connections ?? []).flat(),
        ])
        setLive({ key: runKey, result: { kind: "live", question: q, response, evidence } })
        if (response.degraded) toast.warning("Answered with a fallback. See the note above the answer.")
      })
      .catch((e) => {
        if (c.signal.aborted) return
        setLive({ key: runKey, error: e instanceof ApiError ? e : new ApiError(0, String(e)) })
      })
  }, [])

  // A question in the address is asked live; a recorded example needs no request.
  const [attempt, setAttempt] = React.useState(0)
  const runKey = `${key}#${attempt}`
  const askedQuestion = example ? null : params.get("question")
  React.useEffect(() => {
    if (!askedQuestion) {
      controller.current?.abort()
      return
    }
    run(runKey, askedQuestion, {
      retriever: params.get("retriever") ?? "graph",
      language: params.get("language") ?? "auto",
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runKey])

  const busy = Boolean(askedQuestion) && live?.key !== runKey
  const error = !busy && live?.key === runKey ? live.error ?? null : null
  const result = recorded ?? (!busy && live?.key === runKey ? live.result ?? null : null)

  const submit = (q: string) => {
    const next = new URLSearchParams({ question: q })
    if (retriever !== "graph") next.set("retriever", retriever)
    if (language !== "auto") next.set("language", language)
    if (next.toString() === key) setAttempt((a) => a + 1)
    else setParams(next)
  }

  const focus = (pid: string) => {
    setFocused(pid)
    document.getElementById(`ev-${pid}`)?.scrollIntoView({ behavior: "smooth", block: "center" })
    window.setTimeout(() => setFocused((f) => (f === pid ? null : f)), 1800)
  }

  return (
    <>
      <SiteHeader />
      <main id="main" className="mx-auto w-full max-w-[1320px] px-4 pt-6 sm:px-6 sm:pt-10">
        <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:gap-12">
          <div className="flex min-w-0 flex-col gap-8">
            <div className="flex flex-col gap-2">
              <h1 className="heading text-[clamp(1.8rem,3vw,2.4rem)]">Ask the ADGM rulebooks</h1>
              <p className="max-w-xl text-muted-foreground">
                Niyam finds the rules that match your question, follows the rules they cite, and
                answers with each rule quoted.
              </p>
            </div>
            <AskForm value={question} onValueChange={setQuestion} onSubmit={submit} busy={busy} autoFocus={!question}>
              <Select value={retriever} onValueChange={(v) => v && setRetriever(v)}>
                <SelectTrigger size="sm" className="h-8 border-transparent bg-secondary text-[0.84rem]" aria-label="How to find rules">
                  <SelectValue>{(v: string) => retrieverLabel(v)}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    {RETRIEVERS.map((r) => (
                      <SelectItem key={r.id} value={r.id}>
                        <div className="flex flex-col">
                          <span>{r.label}</span>
                          <span className="text-[0.78rem] text-muted-foreground">{r.detail}</span>
                        </div>
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
              <Select value={language} onValueChange={(v) => v && setLanguage(v)}>
                <SelectTrigger size="sm" className="h-8 border-transparent bg-secondary text-[0.84rem]" aria-label="Answer language">
                  <SelectValue>{(v: string) => LANGUAGES.find((l) => l.id === v)?.label ?? v}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    {LANGUAGES.map((l) => (
                      <SelectItem key={l.id} value={l.id}>
                        {l.label}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
            </AskForm>

            {error && <AskError error={error} onRetry={() => submit(question)} />}
            {busy && <AnswerSkeleton />}
            {!busy && result && <AnswerPanel result={result} onFocus={focus} onAskLive={() => submit(result.question)} />}
            {!busy && !result && !error && <Suggestions />}
          </div>

          <aside aria-label="Rules behind the answer" className="min-w-0 lg:sticky lg:top-6 lg:max-h-[calc(100svh-3rem)] lg:self-start lg:overflow-y-auto lg:pb-10">
            {busy ? (
              <TrailSkeleton />
            ) : result && result.evidence.cited.length > 0 ? (
              <div className="flex flex-col gap-6">
                <div className="flex flex-col gap-1">
                  <h2 className="text-[1.08rem] font-semibold tracking-[-0.012em]">Rules behind the answer</h2>
                  <p className="text-[0.9rem] text-muted-foreground">
                    {threadSummary(result.evidence)}
                  </p>
                </div>
                {result.evidence.links.length > 0 && (
                  <div className="rounded-[10px] border border-border bg-card/60 p-3">
                    <EvidenceMap evidence={result.evidence} onSelect={focus} />
                  </div>
                )}
                <EvidenceTrail evidence={result.evidence} focused={focused} />
              </div>
            ) : (
              <TrailEmpty />
            )}
          </aside>
        </div>
      </main>
      <SiteFooter />
    </>
  )
}

function threadSummary(ev: Evidence) {
  const n = ev.cited.length
  const reached = ev.cited.filter((p) => p.origin && p.origin !== "seed").length
  const rules = `${n} ${n === 1 ? "rule" : "rules"}`
  if (!reached && !ev.links.length) return `The answer cites ${rules}, all found by search.`
  const parts = [`The answer cites ${rules}.`]
  if (reached) parts.push(`${reached} of them ${reached === 1 ? "was" : "were"} reached by following a citation.`)
  if (ev.links.length) parts.push("The thread shows which rule cites which.")
  return parts.join(" ")
}

function AnswerPanel({ result, onFocus, onAskLive }: { result: Result; onFocus: (pid: string) => void; onAskLive: () => void }) {
  const live = result.kind === "live" ? result.response : null
  const translated = live && live.language !== "en" && live.answer !== live.answer_english
  const abstained = /^\s*\**\s*INSUFFICIENT/i.test(live?.answer_english ?? "")
  return (
    <section aria-label="Answer" className="flex flex-col gap-5">
      {result.kind === "recorded" && (
        <Alert>
          <InfoIcon />
          <AlertTitle>Recorded answer from the benchmark run</AlertTitle>
          <AlertDescription>
            This question is from the ObliQA-XRef test set. The answer was recorded with the graph
            pipeline and graded correct against the reference answer.{" "}
            <button type="button" onClick={onAskLive} className="font-medium text-primary underline-offset-4 hover:underline">
              Ask it live
            </button>
          </AlertDescription>
        </Alert>
      )}
      {live?.degraded && (
        <Alert>
          <AlertTriangleIcon />
          <AlertTitle>Answered with a fallback</AlertTitle>
          <AlertDescription>
            <ul className="list-disc pl-4">
              {live.degraded_reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}
      {abstained && (
        <Alert>
          <InfoIcon />
          <AlertTitle>The retrieved rules do not answer this</AlertTitle>
          <AlertDescription>
            Niyam would rather say so than guess. Try naming the rulebook or the activity, or
            switch the search to Graph with hybrid seeds.
          </AlertDescription>
        </Alert>
      )}
      <div className="rounded-[14px] border border-border bg-card p-6 sm:p-7">
        {translated && (
          <>
            <AnswerText text={live!.answer} evidence={result.evidence} onFocusPassage={onFocus} className="mb-6" />
            <details className="group mb-2 text-[0.9rem]">
              <summary className="cursor-pointer text-muted-foreground hover:text-foreground">Show the English answer</summary>
              <AnswerText text={live!.answer_english} evidence={result.evidence} onFocusPassage={onFocus} className="mt-3 text-[0.98rem]" />
            </details>
          </>
        )}
        {!translated && (
          <AnswerText
            text={result.kind === "live" ? result.response.answer_english : result.example.answer}
            evidence={result.evidence}
            onFocusPassage={onFocus}
          />
        )}
      </div>
      {live?.citation_check && <AnswerCheckPanel check={live.citation_check} />}
      <AnswerMeta result={result} />
    </section>
  )
}

function AnswerMeta({ result }: { result: Result }) {
  const items: { label: string; value: string }[] = []
  if (result.kind === "live") {
    const r = result.response
    items.push({ label: "Search", value: retrieverLabel(r.retriever_used) })
    items.push({ label: "Time", value: formatMs(r.latency_ms) })
    if (r.usage.calls) {
      items.push({ label: "Tokens", value: `${(r.usage.input_tokens + r.usage.output_tokens).toLocaleString("en")}` })
      items.push({ label: "Cost", value: formatUsd(r.usage.cost_usd) })
    }
    if (r.language !== "en") items.push({ label: "Language", value: r.language })
  } else {
    const e = result.example
    items.push({ label: "Search", value: "Graph" })
    if (e.retrieval_ms != null) items.push({ label: "Retrieval", value: formatMs(e.retrieval_ms) })
    if (e.usage.input_tokens != null)
      items.push({ label: "Tokens", value: ((e.usage.input_tokens ?? 0) + (e.usage.output_tokens ?? 0)).toLocaleString("en") })
    if (e.usage.cost_usd != null) items.push({ label: "Cost", value: formatUsd(e.usage.cost_usd) })
  }
  return (
    <dl className="flex flex-wrap gap-x-8 gap-y-2 px-1 text-[0.86rem]">
      {items.map((i) => (
        <div key={i.label} className="flex gap-2">
          <dt className="text-muted-foreground">{i.label}</dt>
          <dd className="figure font-medium">{i.value}</dd>
        </div>
      ))}
    </dl>
  )
}

function AskError({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const { title, body } = error.dependency === "translator"
    ? { title: "Translation is not available", body: "Set SARVAM_API_KEY for the API, or ask in English." }
    : error.status === 422
      ? { title: "The question could not be read", body: error.message }
      : describeError(error, "an answer")
  return (
    <Alert variant={error.limited ? "default" : "destructive"}>
      <AlertTriangleIcon />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription className="flex flex-col items-start gap-2">
        <span>{body}</span>
        {error.offline && <span className="text-[0.82rem] opacity-80">The recorded examples below work without it.</span>}
        <Button size="sm" variant="outline" onClick={onRetry}>
          <RotateCcwIcon data-icon="inline-start" />
          Try again
        </Button>
      </AlertDescription>
    </Alert>
  )
}

const WARNING_LABEL: Record<string, string> = {
  uncited: "Cites no rule",
  sources: "About what the sources say",
  name: "Uses a term the cited rule does not, though another retrieved rule does",
  example: "A number in an example that no cited rule holds",
}

/** The API checks every answer against its sources: sentences without support, figures not in a cited rule. */
function AnswerCheckPanel({ check }: { check: CitationCheck }) {
  const problems = [
    ...check.unsupported_sentences.map((u) => ({ label: "Not backed by the rule it cites", text: u.sentence })),
    ...check.unsupported_figures.map((f) => ({ label: `The ${f.kind} ${f.figure} is not in a cited rule`, text: f.sentence })),
    ...check.unknown_citations.map((c) => ({ label: "Cites a passage that was not retrieved", text: c })),
  ]
  const notes = check.warnings
    ? check.warnings.filter((w) => w.kind !== "sources").map((w) => ({ label: WARNING_LABEL[w.kind] ?? w.kind, text: w.sentence }))
    : check.uncited_sentences.map((t) => ({ label: "Cites no rule", text: t }))
  const level = check.level ?? (!check.ok ? "fail" : notes.length > 0 ? "review" : "pass")

  if (level === "pass") {
    return (
      <div className="flex items-start gap-2.5 rounded-[10px] border border-border bg-card px-4 py-3 text-[0.9rem]">
        <CircleCheckIcon className="mt-0.5 size-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden />
        <p>
          <span className="font-medium">Checked against the sources.</span>{" "}
          <span className="text-muted-foreground">Every sentence cites a rule, and every figure appears in a cited rule.</span>
        </p>
      </div>
    )
  }
  if (level === "review") {
    return (
      <details className="group rounded-[10px] border border-border bg-card px-4 py-3 text-[0.9rem]">
        <summary className="flex cursor-pointer items-start gap-2.5">
          <CircleCheckIcon className="mt-0.5 size-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden />
          <span>
            <span className="font-medium">Checked against the sources.</span>{" "}
            <span className="text-muted-foreground">
              Every cited claim and figure is in a cited rule. {notes.length} {notes.length === 1 ? "note" : "notes"} worth a look.
            </span>
          </span>
        </summary>
        <CheckList items={notes} />
      </details>
    )
  }
  const items = [...problems, ...notes]
  return (
    <details className="group rounded-[10px] border border-thread/50 bg-thread-soft/40 px-4 py-3 text-[0.9rem]" open={problems.length <= 3}>
      <summary className="flex cursor-pointer items-start gap-2.5 font-medium">
        <AlertTriangleIcon className="mt-0.5 size-4 shrink-0 text-thread-ink dark:text-thread" aria-hidden />
        <span>
          {problems.length === 0
            ? "The answer cites no rule. Treat it as unsupported."
            : `${problems.length} ${problems.length === 1 ? "part" : "parts"} of the answer need checking against the rules`}
        </span>
      </summary>
      <CheckList items={items} />
    </details>
  )
}

function CheckList({ items }: { items: { label: string; text: string }[] }) {
  if (items.length === 0) return null
  return (
    <ul className="mt-3 flex flex-col gap-3 pl-6">
      {items.map((p, i) => (
        <li key={i} className="flex flex-col gap-0.5">
          <span className="text-[0.8rem] text-thread-ink dark:text-thread">{p.label}</span>
          <span className="text-muted-foreground">“{p.text}”</span>
        </li>
      ))}
    </ul>
  )
}

function Suggestions() {
  return (
    <section aria-labelledby="suggestions" className="flex flex-col gap-3">
      <h2 id="suggestions" className="text-[0.94rem] font-semibold">
        Start from a test question
      </h2>
      <p className="text-[0.9rem] text-muted-foreground">
        Each opens a recorded answer at once. You can ask it live from there.
      </p>
      <ul className="flex flex-col">
        {EXAMPLES.map((e) => (
          <li key={e.item_id}>
            <Link
              to={`/q?example=${e.item_id}`}
              className="group flex items-baseline justify-between gap-4 border-b border-border py-3.5 text-[0.98rem] transition-colors hover:text-primary"
            >
              <span>{e.short}</span>
              <span className="shrink-0 text-[0.8rem] text-muted-foreground group-hover:text-primary">
                {e.passages.length} rules
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}

function AnswerSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-busy aria-label="Answering">
      <p className="text-[0.9rem] text-muted-foreground">Searching, following citations, then writing the answer. This takes a few seconds.</p>
      <div className="flex flex-col gap-3 rounded-[14px] border border-border bg-card p-7">
        {[92, 100, 86, 97, 64].map((w, i) => (
          <Skeleton key={i} className="h-4" style={{ width: `${w}%` }} />
        ))}
      </div>
    </div>
  )
}

function TrailSkeleton() {
  return (
    <div className="flex flex-col gap-4">
      {[0, 1, 2].map((i) => (
        <div key={i} className={cn("flex flex-col gap-2.5 rounded-[10px] border border-border bg-card p-5", i === 1 && "ml-6")}>
          <Skeleton className="h-4 w-32" />
          <Skeleton className="h-3.5 w-full" />
          <Skeleton className="h-3.5 w-11/12" />
          <Skeleton className="h-3.5 w-3/4" />
        </div>
      ))}
    </div>
  )
}

function TrailEmpty() {
  return (
    <div className="flex flex-col gap-3 rounded-[14px] border border-dashed border-border p-6 text-[0.94rem] text-muted-foreground">
      <p className="font-medium text-foreground">The rules behind an answer appear here.</p>
      <p>
        Each rule is quoted in full. When one rule cites another, a thread joins them and shows
        the words that make the citation.
      </p>
    </div>
  )
}
