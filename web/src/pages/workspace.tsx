import * as React from "react"
import { Link, useSearchParams } from "react-router"
import { AlertTriangleIcon, CircleCheckIcon, InfoIcon, RotateCcwIcon, SlidersHorizontalIcon } from "lucide-react"
import { toast } from "sonner"

import { api, ApiError, describeError, passageRef, type AskResponse, type AsOfCheck, type CitationCheck, type ExceptionCheck } from "@/lib/api"
import { conditionKey, useAnswerSupport, type AnswerSupport } from "@/lib/answer-support"
import { exampleById, type Example } from "@/lib/examples"
import { formatUsd, retrieverLabel, ruleLabel } from "@/lib/rules"
import { cn } from "@/lib/utils"
import { AnswerGraph } from "@/components/answer-graph"
import { AskForm } from "@/components/ask-form"
import {
  AskOptions,
  DEFAULT_SETTINGS,
  LANGUAGES,
  rememberQuestion,
  settingsFromParams,
  settingsToParams,
  type AskSettings,
} from "@/components/ask-options"
import { AnswerText, buildEvidence, EvidenceMap, EvidenceTrail, type Evidence } from "@/components/evidence"
import { RunSteps, WalkDecisions, type Run } from "@/components/hydra-run"
import { MemoExport } from "@/components/memo-export"
import { DemoBadge, isDemo } from "@/components/demo-badge"
import { ConditionsChecklist, directionLabel } from "@/components/conditions"
import { RuleContextPanel } from "@/components/rule-context"
import { useHealth } from "@/components/site-chrome"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"

type Result =
  | { kind: "live"; question: string; response: AskResponse; evidence: Evidence; settings: AskSettings }
  | { kind: "recorded"; question: string; example: Example; evidence: Evidence }

const SETTINGS_KEY = "niyam-ask-settings"

function storedSettings(): AskSettings {
  try {
    // The exception check stays opt-in per question: a stored choice never turns it on.
    return { ...DEFAULT_SETTINGS, ...JSON.parse(localStorage.getItem(SETTINGS_KEY) ?? "{}"), checkExceptions: false, asOf: "" }
  } catch {
    return DEFAULT_SETTINGS
  }
}

function runOf(result: Result): Run {
  if (result.kind === "recorded") {
    return {
      recorded: true,
      retriever: "graph",
      retrievalMs: result.example.retrieval_ms,
      cited: result.evidence.cited,
      links: result.evidence.links,
      connections: [],
      walk: [],
    }
  }
  const r = result.response
  return {
    recorded: false,
    retriever: r.retriever_used,
    bookmark: r.graph_bookmark,
    consistency: r.graph_consistency,
    latencyMs: r.latency_ms,
    cited: result.evidence.cited,
    links: result.evidence.links,
    connections: r.connections ?? [],
    walk: r.walk ?? [],
    graphReads: r.graph_reads ?? [],
    requestId: r.request_id ?? null,
  }
}

export function WorkspacePage() {
  const [params, setParams] = useSearchParams()
  const key = params.toString()
  const example = exampleById(params.get("example"))
  const asked = example ? null : params.get("question")
  const [question, setQuestion] = React.useState(params.get("question") ?? example?.question ?? "")
  const [settings, setSettingsState] = React.useState<AskSettings>(() =>
    params.get("question") ? settingsFromParams(params) : storedSettings()
  )
  const [live, setLive] = React.useState<{ key: string; result?: Result; error?: ApiError } | null>(null)
  const [focused, setFocused] = React.useState<string | null>(null)
  const [sheet, setSheet] = React.useState(false)
  const controller = React.useRef<AbortController | null>(null)

  const setSettings = (s: AskSettings) => {
    setSettingsState(s)
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(s))
    } catch {
      /* storage blocked: settings last for this visit */
    }
  }

  // When the address changes (an example link, a recent question, back and forward), follow it.
  const [shownKey, setShownKey] = React.useState(key)
  if (shownKey !== key) {
    setShownKey(key)
    setQuestion(params.get("question") ?? example?.question ?? "")
    if (params.get("question")) setSettingsState(settingsFromParams(params))
  }

  const recorded = React.useMemo<Result | null>(
    () =>
      example
        ? { kind: "recorded", question: example.question, example, evidence: buildEvidence(example.answer, example.passages) }
        : null,
    [example]
  )

  const run = React.useCallback((runKey: string, q: string, s: AskSettings) => {
    controller.current?.abort()
    const c = new AbortController()
    controller.current = c
    api
      .ask(
        {
          question: q,
          retriever: s.retriever,
          language: s.language,
          k: s.k,
          show_paths: s.showPaths,
          ...(s.checkExceptions ? { check_exceptions: true } : {}),
          ...(s.asOf ? { as_of: s.asOf } : {}),
        },
        c.signal
      )
      .then((response) => {
        const evidence = buildEvidence(response.answer_english, response.cited, [
          ...response.paths,
          ...(response.connections ?? []).flat(),
        ])
        setLive({ key: runKey, result: { kind: "live", question: q, response, evidence, settings: s } })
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
  React.useEffect(() => {
    if (!asked) {
      controller.current?.abort()
      return
    }
    run(runKey, asked, settingsFromParams(params))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runKey])

  const busy = Boolean(asked) && live?.key !== runKey
  const error = !busy && live?.key === runKey ? live.error ?? null : null
  const result = recorded ?? (!busy && live?.key === runKey ? live.result ?? null : null)
  const runInfo = React.useMemo(() => (result ? runOf(result) : null), [result])
  // Context and conditions load for live answers only; recorded examples stay as recorded.
  const citedPids = React.useMemo(() => result?.evidence.cited.map((p) => p.pid) ?? [], [result])
  const extraPid = result?.kind === "live" ? result.response.exception_check?.candidate_pid ?? null : null
  const support = useAnswerSupport(result?.kind === "live" ? runKey : null, citedPids, extraPid)
  const labels = React.useMemo(
    () => new Map((result?.evidence.cited ?? []).map((p) => [p.pid, ruleLabel(p.document_id, p.passage_id)] as const)),
    [result]
  )
  const graphSteps = React.useMemo(
    () => (runInfo ? [...runInfo.links, ...runInfo.connections.flat()] : []),
    [runInfo]
  )

  const submit = (q: string, s: AskSettings = settings) => {
    rememberQuestion(q)
    setSheet(false)
    const next = settingsToParams(q, s)
    if (next.toString() === key) setAttempt((a) => a + 1)
    else setParams(next)
  }

  const focus = (pid: string) => {
    setFocused(pid)
    document.getElementById(`ev-${pid}`)?.scrollIntoView({ behavior: "smooth", block: "center" })
    window.setTimeout(() => setFocused((f) => (f === pid ? null : f)), 1800)
  }

  const health = useHealth()
  const vectorReady = health && health !== "offline" && health.vector_index ? health.vector_index.ok : undefined
  const applied = result?.kind === "live" ? result.settings : null
  const options = (
    <AskOptions
      settings={settings}
      onChange={setSettings}
      applied={applied}
      onApply={result ? () => submit(result.question) : undefined}
      vectorReady={vectorReady}
    />
  )

  return (
    <>
      <main id="main" className="mx-auto grid w-full max-w-[1440px] gap-8 px-4 pt-4 sm:px-6 xl:grid-cols-[16rem_minmax(0,1fr)] xl:gap-10 xl:pt-6">
        <aside
          aria-label="Question options"
          className="hidden xl:sticky xl:top-[4.5rem] xl:block xl:max-h-[calc(100svh-5.5rem)] xl:self-start xl:overflow-y-auto xl:pr-1 xl:pb-8"
        >
          {options}
        </aside>

        <div className="flex min-w-0 flex-col gap-8">
          <section
            aria-labelledby="ask-title"
            className="relative isolate overflow-hidden rounded-[22px] bg-night text-night-ink"
          >
            <div className="flex flex-col gap-5 p-5 sm:p-7">
              <div className="flex items-start justify-between gap-4">
                <div className="flex flex-col gap-1.5">
                  <h1 id="ask-title" className="heading text-[clamp(1.6rem,2.6vw,2.2rem)]">
                    Ask the ADGM rulebooks
                  </h1>
                  <p className="max-w-[38rem] text-[0.95rem] text-night-ink/65">
                    Niyam searches 13,015 rules, follows their citations in HydraDB, and answers with each rule quoted.
                  </p>
                </div>
                <Sheet open={sheet} onOpenChange={setSheet}>
                  <SheetTrigger
                    render={
                      <Button
                        variant="outline"
                        size="sm"
                        className="shrink-0 border-white/15 bg-white/5 text-night-ink hover:bg-white/10 hover:text-night-ink xl:hidden"
                      />
                    }
                  >
                    <SlidersHorizontalIcon data-icon="inline-start" />
                    Options
                  </SheetTrigger>
                  <SheetContent side="left" className="w-[88vw] overflow-y-auto bg-background p-5 sm:max-w-sm">
                    <SheetHeader className="p-0 pb-2">
                      <SheetTitle>Question options</SheetTitle>
                      <SheetDescription>They apply to your next question.</SheetDescription>
                    </SheetHeader>
                    {options}
                  </SheetContent>
                </Sheet>
              </div>
              <AskForm
                tone="night"
                value={question}
                onValueChange={setQuestion}
                onSubmit={(q) => submit(q)}
                busy={busy}
                autoFocus={!question}
                placeholder="Ask about the ADGM rulebooks, for example: how often must a custodian reconcile client accounts?"
              >
                <OptionChips settings={settings} onOpen={() => setSheet(true)} />
              </AskForm>
            </div>

            <div className="grid border-t border-white/10 xl:grid-cols-[minmax(0,1fr)_20rem]">
              <div className="relative h-[300px] sm:h-[360px]">
                <AnswerGraph
                  nodes={result?.evidence.cited ?? []}
                  steps={graphSteps}
                  playKey={result ? `${result.kind}:${result.question}:${runKey}` : "idle"}
                  busy={busy}
                  onSelect={focus}
                  className="absolute inset-0"
                />
                <GraphCaption busy={busy} result={result} />
              </div>
              <div className="border-t border-white/10 p-5 xl:border-t-0 xl:border-l sm:p-6">
                {busy ? (
                  <BusySteps />
                ) : runInfo ? (
                  <RunSteps run={runInfo} />
                ) : (
                  <IdleSteps />
                )}
              </div>
            </div>
          </section>

          {error && <AskError error={error} onRetry={() => submit(question)} />}

          <div className="grid gap-10 xl:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)] xl:gap-12">
            <div className="flex min-w-0 flex-col gap-6">
              {busy && <AnswerSkeleton />}
              {!busy && result && (
                <AnswerPanel
                  result={result}
                  onFocus={focus}
                  onAskLive={() => submit(result.question)}
                  support={support}
                  labels={labels}
                />
              )}
              {!busy && runInfo && runInfo.walk.length > 0 && <WalkDecisions walk={runInfo.walk} />}
              {!busy && !result && !error && <StartHint />}
            </div>
            <aside aria-label="Rules behind the answer" className="min-w-0">
              {busy ? (
                <TrailSkeleton />
              ) : result && result.evidence.cited.length > 0 ? (
                <div className="flex flex-col gap-6">
                  <div className="flex flex-col gap-1">
                    <h2 className="text-[1.08rem] font-semibold tracking-[-0.012em]">Rules behind the answer</h2>
                    <p className="text-[0.9rem] text-muted-foreground">{threadSummary(result.evidence)}</p>
                  </div>
                  {result.evidence.links.length > 0 && (
                    <div className="rounded-[10px] border border-border bg-card/60 p-3">
                      <EvidenceMap evidence={result.evidence} onSelect={focus} />
                    </div>
                  )}
                  <EvidenceTrail evidence={result.evidence} focused={focused} />
                </div>
              ) : null}
            </aside>
          </div>
        </div>
      </main>
    </>
  )
}

/** The current options, shown in the question box. On small screens they open the options sheet. */
function OptionChips({ settings, onOpen }: { settings: AskSettings; onOpen: () => void }) {
  const chips = [
    retrieverLabel(settings.retriever),
    settings.language === "auto" ? null : LANGUAGES.find((l) => l.id === settings.language)?.label,
    `${settings.k} rules`,
    settings.asOf ? `As of ${settings.asOf}` : null,
    settings.checkExceptions ? "Exception check" : null,
  ].filter(Boolean)
  return (
    <button
      type="button"
      onClick={onOpen}
      className="flex min-w-0 flex-wrap items-center gap-1.5 rounded-lg text-left xl:pointer-events-none"
      aria-label="Change the question options"
    >
      {chips.map((c) => (
        <span key={c} className="rounded-md bg-white/8 px-2 py-1 text-[0.78rem] text-night-ink/75">
          {c}
        </span>
      ))}
    </button>
  )
}

function GraphCaption({ busy, result }: { busy: boolean; result: Result | null }) {
  return (
    <div className="pointer-events-none absolute inset-x-4 bottom-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-[0.76rem] text-night-ink/60">
      <span>
        {busy
          ? "Searching and walking the graph"
          : result
            ? "The answer's rules in the full graph. Select one to read it."
            : "All 13,015 rules and 14,134 citations. Your answer lights up here."}
      </span>
      {result && (
        <span className="flex items-center gap-3">
          <span className="flex items-center gap-1.5">
            <span className="size-2 rounded-full bg-night-ink" aria-hidden /> Found by search
          </span>
          <span className="flex items-center gap-1.5">
            <span className="size-2 rounded-full bg-thread" aria-hidden /> Reached by the walk
          </span>
        </span>
      )}
    </div>
  )
}

function IdleSteps() {
  return (
    <div className="flex flex-col gap-3 text-[0.84rem] leading-snug text-night-ink/70">
      <p className="font-semibold text-night-ink">What happens when you ask</p>
      <ol className="flex flex-col gap-2.5">
        {[
          "Keyword search finds the rules that match your words.",
          "HydraDB follows their citations to the rules they depend on.",
          "The model answers from both, and every sentence is checked against the rules it cites.",
        ].map((t, i) => (
          <li key={t} className="flex gap-2.5">
            <span className="figure text-night-ink/45">{i + 1}</span>
            <span>{t}</span>
          </li>
        ))}
      </ol>
    </div>
  )
}

function BusySteps() {
  return (
    <div className="flex flex-col gap-3 text-[0.84rem] text-night-ink/70" aria-live="polite">
      <p className="flex items-center gap-2 font-semibold text-night-ink">
        <Spinner className="size-4" /> Working on it
      </p>
      <p>Searching, following citations, then writing and checking the answer. This takes a few seconds.</p>
    </div>
  )
}

function StartHint() {
  return (
    <div className="flex flex-col gap-2 rounded-[14px] border border-dashed border-border p-6 text-[0.94rem] text-muted-foreground">
      <p className="font-medium text-foreground">Ask a question, or open a test question from the options.</p>
      <p>
        The answer appears here with each rule it cites. On the right, the rules are quoted in full,
        and a thread shows the words where one rule cites another.
      </p>
    </div>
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

function AnswerPanel({
  result,
  onFocus,
  onAskLive,
  support,
  labels,
}: {
  result: Result
  onFocus: (pid: string) => void
  onAskLive: () => void
  support: AnswerSupport
  labels: Map<string, string>
}) {
  const cited = new Set(result.evidence.cited.map((p) => p.pid))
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
      {live?.coverage?.note && (
        <p className="flex items-start gap-2 px-1 text-[0.88rem] text-muted-foreground">
          <InfoIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>
            {live.coverage.note}
            {live.coverage.missing_terms.length > 0 && (
              <>
                {" "}
                Not in the rulebooks: {live.coverage.missing_terms.map((t) => `“${t}”`).join(", ")}.
              </>
            )}
          </span>
        </p>
      )}
      {abstained && (
        <Alert>
          <InfoIcon />
          <AlertTitle>The retrieved rules do not answer this</AlertTitle>
          <AlertDescription>
            Niyam would rather say so than guess. Try naming the rulebook or the activity, or
            switch the search to Graph with hybrid seeds in the options.
          </AlertDescription>
        </Alert>
      )}
      <div className="rounded-[14px] border border-border bg-card p-6 sm:p-7">
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-[0.86rem] font-semibold text-muted-foreground">Answer</h2>
          <MemoExport
            question={result.question}
            answer={live ? live.answer_english : result.kind === "recorded" ? result.example.answer : ""}
            check={live?.citation_check ?? null}
            cited={result.evidence.cited}
            paths={[...result.evidence.links.map((l) => [l]), ...(live?.connections ?? [])]}
            retriever={live ? live.retriever_used : "graph"}
            model={live ? (live as AskResponse & { model?: string }).model ?? null : null}
            latencyMs={live?.latency_ms ?? null}
            bookmark={live?.graph_bookmark ?? null}
            consistency={live?.graph_consistency ?? null}
            requestId={live?.request_id ?? null}
            recorded={result.kind === "recorded"}
            exceptionCheck={live?.exception_check ?? null}
            conditions={(support.conditions.data?.items ?? []).map((c) => ({
              label: c.rule_label || labels.get(c.source_pid) || c.source_pid,
              sourcePid: c.source_pid,
              direction: directionLabel(c.direction),
              cue: c.cue,
              quote: c.quote,
              choice: support.choices[conditionKey(c)] ?? "unknown",
            }))}
            definitions={(support.context.data?.rules ?? []).flatMap((r) =>
              r.definitions.map((d) => ({
                rule: labels.get(r.pid) ?? r.pid,
                term: d.term,
                source: d.source_kind,
                book: d.book,
                definingPid: d.defining_pid,
                quote: d.quote,
                scopeWarning: d.scope_warning ?? null,
              }))
            )}
          />
        </div>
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
      {live?.as_of_check && <AsOfNote check={live.as_of_check} />}
      {live?.exception_check && <ExceptionCheckNote check={live.exception_check} labels={labels} />}
      {live?.citation_check && <AnswerCheckPanel check={live.citation_check} />}
      <AnswerMeta result={result} />
      {live && (
        <>
          <ConditionsChecklist support={support} cited={cited} extraPid={live.exception_check?.candidate_pid} labels={labels} />
          <RuleContextPanel support={support} cited={cited} labels={labels} />
        </>
      )}
    </section>
  )
}

function AnswerMeta({ result }: { result: Result }) {
  const usage = result.kind === "live" ? result.response.usage : result.example.usage
  const tokens = (usage.input_tokens ?? 0) + (usage.output_tokens ?? 0)
  if (!tokens && !usage.cost_usd) return null
  return (
    <dl className="flex flex-wrap gap-x-8 gap-y-2 px-1 text-[0.86rem]">
      {tokens > 0 && (
        <div className="flex gap-2">
          <dt className="text-muted-foreground">Model tokens</dt>
          <dd className="figure font-medium">{tokens.toLocaleString("en")}</dd>
        </div>
      )}
      {usage.cost_usd != null && usage.cost_usd > 0 && (
        <div className="flex gap-2">
          <dt className="text-muted-foreground">Model cost</dt>
          <dd className="figure font-medium">{formatUsd(usage.cost_usd)}</dd>
        </div>
      )}
      {result.kind === "live" && result.response.language !== "en" && (
        <div className="flex gap-2">
          <dt className="text-muted-foreground">Language</dt>
          <dd className="font-medium">{result.response.language}</dd>
        </div>
      )}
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
        {error.offline && <span className="text-[0.82rem] opacity-80">The test questions in the options work without it.</span>}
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

function AnswerSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-busy aria-label="Answering">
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


const EXCEPTION_TITLE: Record<ExceptionCheck["status"], string> = {
  added: "Exception check: a limiting rule was added",
  already_supplied: "Exception check: the limiting rule was already read",
  none_found: "Exception check: no limiting rule found",
  not_run: "Exception check did not run",
}

/** What the opt-in exception check did before the answer was written. */
function ExceptionCheckNote({ check, labels }: { check: ExceptionCheck; labels: Map<string, string> }) {
  const pids = [check.anchor_pid, check.candidate_pid, check.displaced_pid].filter((p): p is string => Boolean(p))
  const [found, setFound] = React.useState<Record<string, string>>({})
  React.useEffect(() => {
    let live = true
    Promise.all(
      pids.map((pid) =>
        passageRef(pid)
          .then((r) => [pid, ruleLabel(r.document_id, r.passage_id)] as const)
          .catch(() => [pid, ""] as const)
      )
    ).then((pairs) => live && setFound(Object.fromEntries(pairs)))
    return () => {
      live = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pids.join(",")])
  const name = (pid?: string | null) => (pid ? labels.get(pid) || found[pid] || "a rule" : "")
  const rule = (pid?: string | null) =>
    pid ? (
      <Link to={`/rule/${pid}`} className="font-medium text-foreground hover:underline">
        {name(pid)}
      </Link>
    ) : null
  return (
    <div
      className={cn(
        "flex flex-col gap-1 rounded-[10px] border px-4 py-3 text-[0.88rem]",
        check.status === "added" ? "border-thread/50 bg-thread-soft/40" : "border-border bg-card"
      )}
    >
      <p className="font-medium">{EXCEPTION_TITLE[check.status] ?? `Exception check: ${check.status}`}</p>
      <p className="text-muted-foreground">
        {check.status === "added" && (
          <>
            {rule(check.candidate_pid)} may limit {rule(check.anchor_pid)}. It was read before the answer was written
            {check.supplied_tag != null && <> as P{check.supplied_tag}</>}
            {check.displaced_pid && <>, in place of {rule(check.displaced_pid)}</>}.{" "}
          </>
        )}
        {check.status === "already_supplied" && (
          <>
            {rule(check.candidate_pid)}, which may limit {rule(check.anchor_pid)}, was already among the rules read.{" "}
          </>
        )}
        {check.reason}
      </p>
    </div>
  )
}


/** Which version of each cited rule an "as of" answer read. */
function AsOfNote({ check }: { check: AsOfCheck }) {
  const day = (d: string | null) => (d ? d.slice(0, 10) : null)
  const dropped = Array.isArray(check.dropped) ? check.dropped.length : check.dropped
  return (
    <div className="flex flex-col gap-2 rounded-[10px] border border-primary/25 bg-card px-4 py-3 text-[0.88rem]">
      <p className="font-medium">
        Answered as of {day(check.as_of)}
        {check.known_at && <span className="font-normal text-muted-foreground">, as known on {day(check.known_at)}</span>}
      </p>
      {check.versions_used.length > 0 && (
        <ul className="flex flex-col gap-1.5">
          {check.versions_used.map((v) => (
            <li key={`${v.pid}-${v.version}`} className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <Link to={`/rule/${v.pid}`} className="font-medium hover:underline">
                {v.label}
              </Link>
              <span className="text-muted-foreground">
                version {v.version}
                {v.effective_from && !v.effective_from.startsWith("1970") ? `, in force from ${day(v.effective_from)}` : ", the original text"}
                {v.effective_to && ` until ${day(v.effective_to)}`}
                {v.source && `. ${v.source}`}
              </span>
              {isDemo(v.source) && <DemoBadge />}
            </li>
          ))}
        </ul>
      )}
      <p className="text-[0.82rem] text-muted-foreground">
        {check.unchanged > 0 && `${check.unchanged} cited ${check.unchanged === 1 ? "rule has" : "rules have"} no recorded amendment and read as the corpus text. `}
        {dropped ? `${dropped} ${dropped === 1 ? "rule was" : "rules were"} left out because no text was in force then. ` : ""}
        {check.note}
      </p>
    </div>
  )
}
