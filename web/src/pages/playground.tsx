import * as React from "react"
import { Link } from "react-router"
import { SparklesIcon } from "lucide-react"

import { api, ApiError, describeError, type Extraction } from "@/lib/api"
import { DOCUMENTS } from "@/lib/rules"
import { cn } from "@/lib/utils"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"

const SAMPLE =
  "Subject to Rules 19.17.1 and 19.17.2, where an executed Payment Transaction was not authorised, a Payment Service Provider must refund the amount of the unauthorised Payment Transaction to the Payer. This Rule does not apply where the Payment Service User has acted fraudulently, and COBS Rule 19.19.1(3) applies in that case."

type Span = { start: number; end: number; kind: "resolved" | "unresolved" | "term"; index: number }

/** The pasted text with each mention and defined term marked at its offsets. */
function Highlighted({ text, result, active, onPick }: { text: string; result: Extraction; active: number | null; onPick: (i: number) => void }) {
  const spans: Span[] = [
    ...result.mentions.map((m, i) => ({ start: m.start, end: m.end, kind: m.resolved ? ("resolved" as const) : ("unresolved" as const), index: i })),
    ...result.defined_terms.map((t, i) => ({ start: t.start, end: t.end, kind: "term" as const, index: -1 - i })),
  ]
    .filter((s) => s.start >= 0 && s.end <= text.length && s.end > s.start)
    .sort((a, b) => a.start - b.start || b.end - a.end)
  const out: React.ReactNode[] = []
  let at = 0
  for (const s of spans) {
    if (s.start < at) continue // overlapping span: keep the first
    if (s.start > at) out.push(text.slice(at, s.start))
    const piece = text.slice(s.start, s.end)
    out.push(
      s.kind === "term" ? (
        <span key={`t${s.start}`} className="underline decoration-primary/60 decoration-dotted underline-offset-4" title="Defined term">
          {piece}
        </span>
      ) : (
        <button
          key={`m${s.start}`}
          type="button"
          onClick={() => onPick(s.index)}
          className={cn(
            "rounded-[3px] px-0.5",
            s.kind === "resolved" ? "cite-mark" : "border-b border-dashed border-destructive/60",
            active === s.index && "ring-2 ring-thread/60"
          )}
        >
          {piece}
        </button>
      )
    )
    at = s.end
  }
  if (at < text.length) out.push(text.slice(at))
  return <p className="rule-text text-[1rem] whitespace-pre-wrap">{out}</p>
}

/** Paste a rule and see the citations Niyam would turn into graph edges. A dry run: nothing is stored. */
export function PlaygroundPage() {
  const [text, setText] = React.useState(SAMPLE)
  const [document, setDocument] = React.useState("3")
  const [result, setResult] = React.useState<{ text: string; data: Extraction } | null>(null)
  const [error, setError] = React.useState<ApiError | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [active, setActive] = React.useState<number | null>(null)

  const run = async () => {
    if (!text.trim()) return
    setBusy(true)
    setError(null)
    setActive(null)
    try {
      const doc = DOCUMENTS.find((d) => String(d.id) === document)
      const data = await api.extract({ text, document: doc?.short || doc?.name })
      setResult({ text, data })
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, String(e)))
    } finally {
      setBusy(false)
    }
  }

  // Access control answers 401 to any POST it does not know, so a missing route can look like 401.
  const notHere = (error?.status === 404 || error?.status === 401) && !error.dependency

  return (
    <main id="main" className="mx-auto flex w-full max-w-[1100px] flex-col gap-8 px-4 pt-6 sm:px-6 sm:pt-10">
      <div className="flex max-w-3xl flex-col gap-2">
        <h1 className="heading text-[clamp(1.8rem,3vw,2.4rem)]">Citation playground</h1>
        <p className="text-muted-foreground">
          Paste a rule, or a draft one. Niyam finds each reference in it, resolves it to the rules it
          names, and shows the edges it would add to the graph. A dry run: nothing is stored.
        </p>
      </div>

      <div className="flex flex-col gap-3">
        <Textarea value={text} onChange={(e) => setText(e.target.value)} rows={6} className="font-serif text-[0.98rem]" aria-label="Rule text" />
        <div className="flex flex-wrap items-center gap-3">
          <Select value={document} onValueChange={(v) => v && setDocument(v)}>
            <SelectTrigger className="h-9 w-64" aria-label="Rulebook the text belongs to">
              <SelectValue>{(v: string) => `Read as part of ${DOCUMENTS.find((d) => String(d.id) === v)?.name ?? v}`}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                {DOCUMENTS.filter((d) => d.short && !d.short.startsWith("Doc ")).map((d) => (
                  <SelectItem key={d.id} value={String(d.id)}>
                    {d.name}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
          <Button onClick={run} disabled={busy || !text.trim()}>
            {busy ? <Spinner data-icon="inline-start" /> : <SparklesIcon data-icon="inline-start" />}
            Find the citations
          </Button>
          <span className="text-[0.8rem] text-muted-foreground">Short references like “Rule 19.17.1” resolve within the chosen rulebook.</span>
        </div>
      </div>

      {notHere ? (
        <Empty className="border border-dashed py-14">
          <EmptyHeader>
            <EmptyTitle>The playground is not on this server yet</EmptyTitle>
            <EmptyDescription>It arrives with the next API update. The rule pages already show every resolved citation.</EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : error ? (
        <p className="text-[0.9rem] text-muted-foreground">
          {describeError(error, "the citations").title}. {describeError(error, "the citations").body}
        </p>
      ) : result ? (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
          <section aria-label="Your text" className="flex flex-col gap-3 rounded-[14px] border border-border bg-card p-5">
            <dl className="figure flex flex-wrap gap-x-6 gap-y-1 text-[0.86rem]">
              <div className="flex gap-1.5">
                <dt className="text-muted-foreground">References</dt>
                <dd className="font-semibold">{result.data.counts.mentions}</dd>
              </div>
              <div className="flex gap-1.5">
                <dt className="text-muted-foreground">Resolved</dt>
                <dd className="font-semibold">{result.data.counts.resolved}</dd>
              </div>
              <div className="flex gap-1.5">
                <dt className="text-muted-foreground">Not resolved</dt>
                <dd className="font-semibold">{result.data.counts.unresolved}</dd>
              </div>
            </dl>
            <Highlighted text={result.text} result={result.data} active={active} onPick={setActive} />
            <p className="flex flex-wrap gap-4 border-t border-border pt-3 text-[0.78rem] text-muted-foreground">
              <span>
                <span className="cite-mark">marked</span>: resolved to a rule
              </span>
              <span>
                <span className="border-b border-dashed border-destructive/60">dashed</span>: not resolved
              </span>
              <span>
                <span className="underline decoration-dotted underline-offset-4">dotted</span>: a defined term
              </span>
            </p>
            {result.data.note && <p className="text-[0.8rem] text-muted-foreground">{result.data.note}</p>}
          </section>
          <section aria-label="Edges it would add" className="flex flex-col gap-3">
            <h2 className="font-semibold tracking-[-0.01em]">Edges it would add</h2>
            {result.data.mentions.length === 0 ? (
              <p className="rounded-[10px] border border-dashed border-border px-4 py-4 text-[0.88rem] text-muted-foreground">
                No reference to another rule found in this text.
              </p>
            ) : (
              <ol className="flex flex-col gap-2.5">
                {result.data.mentions.map((m, i) => (
                  <li
                    key={`${m.start}-${i}`}
                    className={cn("rounded-[10px] border bg-card p-3.5 transition-colors", active === i ? "border-thread" : "border-border")}
                  >
                    <div className="mb-1.5 flex flex-wrap items-center gap-2">
                      <span className="font-semibold">“{m.citation}”</span>
                      <Badge variant={m.resolved ? "default" : "outline"}>{m.resolved ? `${m.targets.length} ${m.targets.length === 1 ? "rule" : "rules"}` : "Not resolved"}</Badge>
                    </div>
                    {m.targets.map((t) => (
                      <div key={t.pid} className="flex flex-col gap-0.5 border-t border-border py-2 first:border-t-0 first:pt-0">
                        <div className="flex flex-wrap items-baseline justify-between gap-2 text-[0.86rem]">
                          <Link to={`/rule/${t.pid}`} className="font-medium text-primary hover:underline">
                            {t.label}
                          </Link>
                          <span className="figure text-[0.76rem] text-muted-foreground">
                            {Math.round(t.confidence * 100)}% sure, by {t.resolver}
                          </span>
                        </div>
                        <p className="rule-text line-clamp-2 text-[0.86rem] text-muted-foreground">{t.quote}</p>
                      </div>
                    ))}
                    {m.reason && <p className="text-[0.78rem] text-muted-foreground">{m.reason}</p>}
                  </li>
                ))}
              </ol>
            )}
            {result.data.defined_terms.length > 0 && (
              <div className="flex flex-col gap-1.5 rounded-[10px] border border-border bg-card p-3.5 text-[0.86rem]">
                <h3 className="font-semibold">Defined terms</h3>
                <ul className="flex flex-col gap-1">
                  {result.data.defined_terms.map((t) => (
                    <li key={`${t.term}-${t.start}`} className="flex flex-wrap items-baseline gap-x-2">
                      <span className="font-medium">{t.term}</span>
                      <span className="text-muted-foreground">
                        {t.defined_here ? "defined in this text" : t.defining_pids.length ? "defined in" : "no definition found"}
                      </span>
                      {t.defining_pids.map((pid, i) => (
                        <Link key={pid} to={`/rule/${pid}`} className="text-primary hover:underline">
                          rule {i + 1}
                        </Link>
                      ))}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        </div>
      ) : null}
    </main>
  )
}
