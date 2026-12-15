import * as React from "react"
import { Combobox } from "@base-ui/react/combobox"
import { ArrowRightIcon, RouteIcon } from "lucide-react"
import { Link } from "react-router"

import { Marked } from "@/components/rule-text"
import { Button } from "@/components/ui/button"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import {
  api,
  ApiError,
  describeError,
  type Passage,
  type PathStep,
  type SearchHit,
} from "@/lib/api"
import { ruleLabel } from "@/lib/rules"

type Rule = { label: string; pid: string }

const EXAMPLES: [Rule, Rule][] = [
  [
    { label: "COBS 20.12.3", pid: "ddd7b7c2-8a0a-43d4-ab4e-f9dec2d2b012" },
    { label: "COBS 20.12.2", pid: "74fba309-e803-4091-943a-510cb845f259" },
  ],
  [
    { label: "COBS 8.2.2", pid: "a957fb33-ff4c-44e4-a2e7-06196b2f6b66" },
    { label: "MKT 4.3.4", pid: "cf9e8a5b-15e4-4e95-b905-6d9f4399270a" },
  ],
  [
    { label: "MKT 4.4.2", pid: "1e1c0168-59f6-439b-bcc2-d705199eeb4a" },
    { label: "MKT 9.7.5", pid: "3f609871-988e-4e0c-921f-6e1066c630f6" },
  ],
]

const PID = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i

function useRule(onEdit: () => void) {
  const [input, setInput] = React.useState<Rule>({ label: "", pid: "" })
  const [results, setResults] = React.useState<{
    query: string
    hits: SearchHit[]
    error?: string
  }>()
  const query = input.pid ? "" : input.label.trim()

  React.useEffect(() => {
    if (!query) return
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      api
        .search(query, 8, controller.signal)
        .then((hits) => {
          if (!controller.signal.aborted) setResults({ query, hits })
        })
        .catch((error) => {
          if (!controller.signal.aborted) setResults({ query, hits: [], error: error.message })
        })
    }, 160)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [query])

  const current = results?.query === query ? results : undefined
  const hits = current?.hits ?? []
  // A unique rule number can be submitted directly. For words or ambiguous numbers, ask for a pick.
  const numbered = hits.filter((hit) => hit.match === "number")
  const pid = input.pid || (numbered.length === 1 ? numbered[0].pid : "")
  const change = (rule: Rule) => {
    onEdit()
    setInput(rule)
  }
  return { input, pid, query, hits, error: current?.error, loading: !current, change }
}

function RulePicker({
  label,
  rule,
  disabled,
}: {
  label: string
  rule: ReturnType<typeof useRule>
  disabled: boolean
}) {
  const id = React.useId()
  const [open, setOpen] = React.useState(false)
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Label htmlFor={id}>{label}</Label>
      <Combobox.Root<SearchHit>
        disabled={disabled}
        open={open && Boolean(rule.query)}
        onOpenChange={setOpen}
        items={rule.hits}
        filter={null}
        autoHighlight
        inputValue={rule.input.label}
        onInputValueChange={(text, { reason }) => {
          // Keep a typed rule number when the list closes on Tab.
          if (reason !== "input-change") return
          const raw = text.trim()
          const pid = PID.test(raw) ? raw.toLowerCase() : raw.match(/^pid:\s*(\S+)$/i)?.[1]
          rule.change({ label: text, pid: pid ?? "" })
        }}
        itemToStringLabel={(hit) => ruleLabel(hit.document_id, hit.passage_id)}
        onValueChange={(hit) => {
          if (hit) rule.change({ label: ruleLabel(hit.document_id, hit.passage_id), pid: hit.pid })
        }}
      >
        <Combobox.Input
          id={id}
          render={<Input className="h-9" />}
          placeholder="Rule number, words or pid"
          maxLength={300}
        />
        <Combobox.Portal>
          <Combobox.Positioner sideOffset={4} className="z-50 w-(--anchor-width)">
            <Combobox.Popup className="max-h-[min(22rem,var(--available-height))] overflow-y-auto rounded-lg bg-popover p-1 text-sm text-popover-foreground shadow-md ring-1 ring-foreground/10">
              <Combobox.Empty className="p-3 text-muted-foreground empty:hidden">
                {rule.loading
                  ? "Searching…"
                  : rule.error || "No matches. Try a rule number or fewer words."}
              </Combobox.Empty>
              <Combobox.List>
                {(hit: SearchHit) => (
                  <Combobox.Item
                    key={hit.pid}
                    value={hit}
                    className="flex cursor-pointer flex-col gap-0.5 rounded-md px-3 py-2 data-highlighted:bg-accent"
                  >
                    <span className="font-medium">
                      {ruleLabel(hit.document_id, hit.passage_id)}
                    </span>
                    <span className="line-clamp-2 text-[0.82rem] text-muted-foreground">
                      {hit.snippet}
                    </span>
                  </Combobox.Item>
                )}
              </Combobox.List>
            </Combobox.Popup>
          </Combobox.Positioner>
        </Combobox.Portal>
      </Combobox.Root>
    </div>
  )
}

async function trace(from: string, to: string, hops: number) {
  const { paths, message } = await api.paths(from, to, hops)
  const pids = new Set(paths.flat().flatMap((step) => [step.from_pid, step.to_pid]))
  // Paths can share rules. Keep the thread and its links even if one quote fails to load.
  const passages = new Map<string, Passage>()
  await Promise.all(
    Array.from(pids, async (pid) => {
      const passage = await api.passage(pid).catch(() => null)
      if (passage) passages.set(pid, passage)
    })
  )
  return { paths, message, passages }
}

// Keep the citing words in view even when they come late in a long passage.
function excerpt(text: string, citation: string) {
  const flat = text.replace(/\s+/g, " ").trim()
  const index = flat.toLowerCase().indexOf(citation.toLowerCase())
  const start = index > 130 ? flat.lastIndexOf(" ", index - 110) + 1 : 0
  const end = flat.indexOf(" ", start + 260)
  return (start ? "…" : "") + (end < 0 ? flat.slice(start) : flat.slice(start, end) + "…")
}

function Thread({
  path,
  passages,
  number,
}: {
  path: PathStep[]
  passages: Map<string, Passage>
  number: number
}) {
  const pids = [path[0].from_pid, ...path.map((step) => step.to_pid)]
  return (
    <section className="rounded-[14px] border border-border bg-card p-5">
      <h2 className="mb-4 flex items-baseline gap-2 font-semibold tracking-[-0.01em]">
        Path {number}
        <span className="figure text-[0.82rem] font-normal text-muted-foreground">
          {path.length} {path.length === 1 ? "hop" : "hops"}
        </span>
      </h2>
      <ol>
        {pids.map((pid, i) => {
          const passage = passages.get(pid)
          const step = path[i]
          const words = step?.citation || step?.evidence || ""
          return (
            <li key={pid} className="relative pl-6 wrap-anywhere">
              {step && (
                <span
                  aria-hidden
                  className="absolute top-3 bottom-[-0.75rem] left-1 w-px bg-thread"
                />
              )}
              <span
                aria-hidden
                className="absolute top-2 left-0 size-[9px] rounded-full bg-thread"
              />
              <Link
                className="font-semibold text-primary hover:underline"
                to={`/rule/${encodeURIComponent(pid)}`}
              >
                {passage ? ruleLabel(passage.document_id, passage.passage_id) : pid}
              </Link>
              {passage ? (
                <p className="rule-text mt-1 max-w-3xl text-[0.94rem]">
                  <Marked text={excerpt(passage.text, words)} walked={[words]} />
                </p>
              ) : (
                <p className="text-sm text-muted-foreground">Could not load the rule text.</p>
              )}
              {step && (
                <div className="flex flex-wrap items-baseline gap-x-2 py-4 text-[0.86rem] text-thread-ink dark:text-thread">
                  <span className="font-mono text-xs">{step.relation}</span>
                  {words && <span>“{words}”</span>}
                </div>
              )}
            </li>
          )
        })}
      </ol>
    </section>
  )
}

export function TracePage() {
  const [hops, setHops] = React.useState(4)
  const [result, setResult] = React.useState<Awaited<ReturnType<typeof trace>>>()
  const [error, setError] = React.useState<ApiError>()
  const [busy, setBusy] = React.useState(false)
  const reset = () => {
    setResult(undefined)
    setError(undefined)
  }
  const from = useRule(reset)
  const to = useRule(reset)

  const run = async (source: string, target: string, limit: number) => {
    reset()
    setBusy(true)
    try {
      setResult(await trace(source, target, limit))
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, String(e)))
    } finally {
      setBusy(false)
    }
  }
  const problem = error && describeError(error, "the citation paths")

  return (
    <main
      id="main"
      className="mx-auto flex w-full max-w-[1100px] flex-col gap-8 px-4 pt-6 sm:px-6 sm:pt-10"
    >
      <div className="flex max-w-3xl flex-col gap-2">
        <h1 className="heading text-[clamp(1.8rem,3vw,2.4rem)]">Trace a citation</h1>
        <p className="text-muted-foreground">
          HydraDB’s <code>algo.SPpaths</code> follows the citation graph from the first rule to the
          second.
        </p>
      </div>
      <form
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault()
          if (from.pid && to.pid && !busy) run(from.pid, to.pid, hops)
        }}
      >
        <div className="grid items-end gap-3 sm:grid-cols-2 md:grid-cols-[1fr_1fr_auto_auto]">
          <RulePicker label="From" rule={from} disabled={busy} />
          <RulePicker label="To" rule={to} disabled={busy} />
          <div className="flex flex-col gap-2">
            <Label htmlFor="hops">Hop limit</Label>
            <Select
              disabled={busy}
              value={hops}
              onValueChange={(value) => {
                if (value) {
                  reset()
                  setHops(value)
                }
              }}
            >
              <SelectTrigger id="hops" className="w-full min-w-24 data-[size=default]:h-9">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectGroup>
                  {[1, 2, 3, 4].map((n) => (
                    <SelectItem key={n} value={n}>
                      {n}
                    </SelectItem>
                  ))}
                </SelectGroup>
              </SelectContent>
            </Select>
          </div>
          <Button type="submit" size="lg" disabled={busy || !from.pid || !to.pid}>
            {busy ? <Spinner /> : <RouteIcon aria-hidden />} Trace
          </Button>
        </div>
        <p className="text-[0.82rem] text-muted-foreground">
          Enter a rule number such as COBS 19.17.1, pick a match by its words or paste a passage ID.
          Each citation counts as one hop.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[0.86rem] font-medium">Try a pair</span>
          {EXAMPLES.map(([source, target]) => (
            <Button
              type="button"
              variant="outline"
              size="sm"
              key={source.pid}
              disabled={busy}
              onClick={() => {
                from.change(source)
                to.change(target)
                setHops(4)
                run(source.pid, target.pid, 4)
              }}
            >
              {source.label} <ArrowRightIcon aria-label="to" /> {target.label}
            </Button>
          ))}
        </div>
      </form>
      <div aria-live="polite" className="flex flex-col gap-5">
        {problem && (
          <p role="alert" className="text-[0.9rem] text-muted-foreground">
            {problem.title}. {problem.body}
          </p>
        )}
        {result?.paths.length === 0 && (
          <Empty className="border py-14">
            <EmptyHeader>
              <EmptyTitle>{result.message}</EmptyTitle>
              <EmptyDescription>
                {hops < 4
                  ? "Try a higher hop limit or reverse the two rules."
                  : "Try reversing the two rules."}
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        )}
        {result?.paths.map((path, i) => (
          <Thread key={i} path={path} passages={result.passages} number={i + 1} />
        ))}
      </div>
    </main>
  )
}
