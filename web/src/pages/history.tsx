import * as React from "react"
import { Link } from "react-router"
import { PlusIcon } from "lucide-react"
import { toast } from "sonner"

import { api, ApiError, apiKey, describeError, type Change, type SearchHit } from "@/lib/api"
import { ruleLabel } from "@/lib/rules"
import { useResource } from "@/lib/use-resource"
import { cn } from "@/lib/utils"
import { Unavailable } from "@/pages/rule"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { DemoBadge, isDemo } from "@/components/demo-badge"

const today = () => new Date().toISOString().slice(0, 10)
const yearAgo = () => {
  const d = new Date()
  d.setFullYear(d.getFullYear() - 1)
  return d.toISOString().slice(0, 10)
}

export function HistoryPage() {
  const [since, setSince] = React.useState(yearAgo)
  const [until, setUntil] = React.useState(() => {
    const d = new Date()
    d.setFullYear(d.getFullYear() + 1)
    return d.toISOString().slice(0, 10)
  })
  const [by, setBy] = React.useState<"effective" | "recorded">("effective")
  const changes = useResource(`c:${since}:${until}:${by}`, () => api.changes(since, until, by))

  return (
    <>
      <main id="main" className="mx-auto w-full max-w-[1100px] px-4 pt-6 sm:px-6 sm:pt-10">
        <div className="mb-10 flex flex-col gap-6 md:flex-row md:items-end md:justify-between">
          <div className="flex max-w-2xl flex-col gap-2">
            <h1 className="heading text-[clamp(1.8rem,3vw,2.4rem)]">Rule changes</h1>
            <p className="text-muted-foreground">
              When a circular amends a rule, Niyam keeps the old text, links it to the new one and
              answers as of any date. List the amendments in a period, or record a new one.
            </p>
          </div>
          <AmendDialog onRecorded={changes.reload} />
        </div>

        <div className="mb-6 flex flex-wrap items-end gap-4">
          <label className="flex flex-col gap-1.5 text-[0.86rem]">
            <span className="text-muted-foreground">From</span>
            <Input type="date" value={since} onChange={(e) => e.target.value && setSince(e.target.value)} className="h-9 w-44" />
          </label>
          <label className="flex flex-col gap-1.5 text-[0.86rem]">
            <span className="text-muted-foreground">To</span>
            <Input type="date" value={until} onChange={(e) => e.target.value && setUntil(e.target.value)} className="h-9 w-44" />
          </label>
          <div className="flex flex-col gap-1.5 text-[0.86rem]">
            <span className="text-muted-foreground">Dates by</span>
            <ToggleGroup value={[by]} onValueChange={(v) => v[0] && setBy(v[0] as typeof by)} variant="outline" aria-label="Which date to filter on">
              <ToggleGroupItem value="effective">When it takes effect</ToggleGroupItem>
              <ToggleGroupItem value="recorded">When it was recorded</ToggleGroupItem>
            </ToggleGroup>
          </div>
        </div>

        {changes.error ? (
          <Unavailable error={changes.error} what="rule changes" />
        ) : !changes.data ? (
          <div className="flex flex-col gap-4">
            {[0, 1].map((i) => (
              <Skeleton key={i} className="h-36 w-full rounded-[14px]" />
            ))}
          </div>
        ) : changes.data.changes.length === 0 ? (
          <Empty className="border border-dashed py-16">
            <EmptyHeader>
              <EmptyTitle>No amendment in this period</EmptyTitle>
              <EmptyDescription>
                Widen the dates, or record an amendment from a circular. The rule keeps its earlier
                text, so questions about past dates still get the old answer.
              </EmptyDescription>
            </EmptyHeader>
            <EmptyContent>
              <AmendDialog onRecorded={changes.reload} />
            </EmptyContent>
          </Empty>
        ) : (
          <ol className={cn("flex flex-col gap-4", changes.loading && "opacity-60")}>
            {changes.data.changes.map((c) => (
              <ChangeCard key={`${c.pid}-${c.version}`} change={c} />
            ))}
          </ol>
        )}
      </main>
    </>
  )
}

function ChangeCard({ change }: { change: Change }) {
  return (
    <li className="rounded-[14px] border border-border bg-card p-6">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-3">
        <div className="flex items-baseline gap-3">
          <Link to={`/rule/${change.pid}`} className="font-semibold hover:underline">
            {ruleLabel(change.document_id, change.passage_id)}
          </Link>
          <span className="text-[0.86rem] text-muted-foreground">
            version {change.previous_version ?? "–"} to {change.version}
          </span>
        </div>
        <span className="flex items-center gap-2 text-[0.86rem] text-muted-foreground">
          {isDemo(change.source) && <DemoBadge />}
          {change.source}, effective {change.effective_date.slice(0, 10)}
        </span>
      </div>
      <WordDiff before={change.old_text} after={change.new_text} />
    </li>
  )
}

/** A word-level diff: removed words struck through, added words marked. */
function WordDiff({ before, after }: { before: string; after: string }) {
  const parts = diffWords(before ?? "", after ?? "")
  return (
    <p className="rule-text">
      {parts.map((p, i) =>
        p.type === "same" ? (
          <span key={i}>{p.text}</span>
        ) : p.type === "del" ? (
          <del key={i} className="text-destructive/80 decoration-destructive/60">
            {p.text}
          </del>
        ) : (
          <ins key={i} className="cite-mark no-underline">
            {p.text}
          </ins>
        )
      )}
    </p>
  )
}

function diffWords(a: string, b: string) {
  const x = a.split(/(\s+)/)
  const y = b.split(/(\s+)/)
  const n = x.length
  const m = y.length
  if (n * m > 400000) return [{ type: "del" as const, text: a }, { type: "add" as const, text: b }]
  const dp = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1))
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--) dp[i][j] = x[i] === y[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1])
  const out: { type: "same" | "del" | "add"; text: string }[] = []
  const push = (type: "same" | "del" | "add", text: string) => {
    const last = out[out.length - 1]
    if (last && last.type === type) last.text += text
    else out.push({ type, text })
  }
  let i = 0
  let j = 0
  while (i < n && j < m) {
    if (x[i] === y[j]) {
      push("same", x[i])
      i++
      j++
    } else if (dp[i + 1][j] >= dp[i][j + 1]) push("del", x[i++])
    else push("add", y[j++])
  }
  while (i < n) push("del", x[i++])
  while (j < m) push("add", y[j++])
  return out
}

function AmendDialog({ onRecorded }: { onRecorded: () => void }) {
  const [open, setOpen] = React.useState(false)
  const [query, setQuery] = React.useState("")
  const [hits, setHits] = React.useState<SearchHit[]>([])
  const [rule, setRule] = React.useState<SearchHit | null>(null)
  const [text, setText] = React.useState("")
  const [date, setDate] = React.useState(today)
  const [source, setSource] = React.useState("")
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (rule || !query.trim()) return
    const c = new AbortController()
    const id = window.setTimeout(() => {
      api.search(query, 6, c.signal).then(setHits).catch(() => {})
    }, 180)
    return () => {
      c.abort()
      window.clearTimeout(id)
    }
  }, [query, rule])

  const pick = async (hit: SearchHit) => {
    setRule(hit)
    setQuery(ruleLabel(hit.document_id, hit.passage_id))
    try {
      const p = await api.passage(hit.pid)
      setText(p.text)
    } catch {
      setText(hit.snippet)
    }
  }

  const reset = () => {
    setQuery("")
    setRule(null)
    setText("")
    setSource("")
    setDate(today())
    setError(null)
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!rule) return setError("Choose the rule that changes.")
    setBusy(true)
    setError(null)
    try {
      const result = await api.amend({ pid: rule.pid, text, effective_date: date, source })
      toast.success(`Amendment recorded: ${ruleLabel(rule.document_id, rule.passage_id)} version ${result.version}`, {
        description: result.superseded ? `Version ${result.previous_version} is kept as superseded.` : undefined,
      })
      setOpen(false)
      reset()
      onRecorded()
    } catch (err) {
      const e2 = err instanceof ApiError ? err : new ApiError(0, String(err))
      if (e2.needsKey) {
        setError("This change needs the API key. Add it with the key button, then record again.")
        apiKey.prompt()
      } else setError(describeError(e2, "the amendment").body)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => { setOpen(o); if (!o) reset() }}>
      <DialogTrigger render={<Button />}>
        <PlusIcon data-icon="inline-start" />
        Record an amendment
      </DialogTrigger>
      <DialogContent className="sm:max-w-xl">
        <form onSubmit={submit} className="flex flex-col gap-5">
          <DialogHeader>
            <DialogTitle>Record an amendment</DialogTitle>
            <DialogDescription>
              The new text takes effect on the date you give. The current text stays on record as
              the earlier version.
            </DialogDescription>
          </DialogHeader>
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="amend-rule">Rule</FieldLabel>
              <Input
                id="amend-rule"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value)
                  setRule(null)
                }}
                placeholder="Rule number, such as COBS 15.9.1"
                autoComplete="off"
              />
              {hits.length > 0 && !rule && query.trim() && (
                <ul className="mt-1 flex max-h-48 flex-col overflow-y-auto rounded-lg border border-border">
                  {hits.map((h) => (
                    <li key={h.pid}>
                      <button
                        type="button"
                        onClick={() => pick(h)}
                        className="flex w-full flex-col items-start gap-0.5 px-3 py-2 text-left hover:bg-muted"
                      >
                        <span className="text-[0.9rem] font-medium">{ruleLabel(h.document_id, h.passage_id)}</span>
                        <span className="line-clamp-1 text-[0.8rem] text-muted-foreground">{h.snippet}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Field>
            <Field>
              <FieldLabel htmlFor="amend-text">New text</FieldLabel>
              <Textarea id="amend-text" value={text} onChange={(e) => setText(e.target.value)} rows={6} required className="font-serif" />
              <FieldDescription>Edit the current text to show the change.</FieldDescription>
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field>
                <FieldLabel htmlFor="amend-date">Takes effect on</FieldLabel>
                <Input id="amend-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
              </Field>
              <Field>
                <FieldLabel htmlFor="amend-source">Source</FieldLabel>
                <Input id="amend-source" value={source} onChange={(e) => setSource(e.target.value)} placeholder="Circular 7/2025" required />
              </Field>
            </div>
            {error && <FieldError>{error}</FieldError>}
          </FieldGroup>
          <DialogFooter>
            <Button type="submit" disabled={busy || !rule || !text.trim() || !source.trim()}>
              {busy && <Spinner data-icon="inline-start" />}
              Record amendment
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
