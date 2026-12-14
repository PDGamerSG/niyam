import * as React from "react"
import { Link } from "react-router"
import { CheckIcon, CopyIcon, MinusIcon } from "lucide-react"
import { toast } from "sonner"

import { passageRef, type GraphRead, type PathStep, type WalkDecision } from "@/lib/api"
import { formatMs, retrieverLabel, ruleLabel } from "@/lib/rules"
import { cn } from "@/lib/utils"
import type { EvidencePassage } from "@/components/evidence"

export type Run = {
  recorded: boolean
  retriever: string
  bookmark?: string | null
  consistency?: string | null
  latencyMs?: number | null
  retrievalMs?: number | null
  cited: EvidencePassage[]
  links: PathStep[]
  connections: PathStep[][]
  walk: WalkDecision[]
  graphReads?: GraphRead[]
  requestId?: string | null
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** What the graph did for one answer, step by step, in the words of the person reading it. */
export function RunSteps({ run, className }: { run: Run; className?: string }) {
  const seeds = run.cited.filter((p) => !p.origin || p.origin === "seed").length
  const walked = run.cited.length - seeds
  // Paths of one hop repeat the direct citations; only longer ones add something.
  const longer = run.connections.filter((p) => p.length > 1)
  const longest = longer.reduce((m, p) => Math.max(m, p.length), 0)
  const graphUsed = run.retriever.startsWith("graph")
  const admitted = run.walk.filter((w) => w.admitted).length

  const steps: { title: string; body: React.ReactNode; on: boolean }[] = [
    {
      title: "Search",
      body: (
        <>
          {retrieverLabel(run.retriever)}. {plural(seeds, "cited rule")} came straight from the search.
        </>
      ),
      on: true,
    },
    {
      title: "Walk the citations",
      body: graphUsed ? (
        <>
          {walked
            ? `${plural(walked, "cited rule")} came from following citations in HydraDB.`
            : "No cited rule needed the walk this time."}
          {run.walk.length > 0 && ` The adaptive walk kept ${admitted} of ${run.walk.length} candidates.`}
        </>
      ) : (
        "This search does not use the graph."
      ),
      on: graphUsed && walked > 0,
    },
    {
      title: "Connect the answer's rules",
      body:
        run.links.length || longer.length ? (
          <>
            {plural(run.links.length, "citation")} join the cited rules directly
            {longer.length > 0 && (
              <>
                , and {plural(longer.length, "longer path")} of up to {longest} hops link them through other rules
              </>
            )}
            .
          </>
        ) : (
          "The cited rules do not cite each other."
        ),
      on: run.links.length + longer.length > 0,
    },
  ]

  return (
    <div className={cn("flex flex-col gap-5", className)}>
      <ol className="flex flex-col">
        {steps.map((s, i) => (
          <li key={s.title} className="relative flex gap-3 pb-4 last:pb-0">
            {i < steps.length - 1 && <span aria-hidden className="absolute top-4 left-[4.5px] h-full w-px bg-white/12" />}
            <span
              aria-hidden
              className={cn("relative mt-1.5 size-[10px] shrink-0 rounded-full border-2", s.on ? "border-thread bg-thread" : "border-night-ink/40 bg-night")}
            />
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="text-[0.86rem] font-semibold text-night-ink">{s.title}</span>
              <span className="text-[0.82rem] leading-snug text-night-ink/70">{s.body}</span>
            </div>
          </li>
        ))}
      </ol>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 border-t border-white/10 pt-4 text-[0.8rem]">
        {run.recorded ? (
          <>
            <dt className="text-night-ink/55">Source</dt>
            <dd className="text-night-ink/85">Recorded in the benchmark run</dd>
          </>
        ) : (
          <>
            <dt className="text-night-ink/55">Read mode</dt>
            <dd className="text-night-ink/85">
              {run.consistency ? (
                <span title="HydraDB consistency for the graph reads behind this answer">{run.consistency}</span>
              ) : (
                "No graph read"
              )}
            </dd>
            {run.bookmark && (
              <>
                <dt className="text-night-ink/55">Graph state</dt>
                <dd className="flex min-w-0 items-center gap-1.5">
                  <code className="truncate font-mono text-[0.74rem] text-night-ink/85" title={run.bookmark}>
                    {run.bookmark}
                  </code>
                  <CopyButton value={run.bookmark} />
                </dd>
              </>
            )}
          </>
        )}
        {run.retrievalMs != null && (
          <>
            <dt className="text-night-ink/55">Retrieval</dt>
            <dd className="figure text-night-ink/85">{formatMs(run.retrievalMs)}</dd>
          </>
        )}
        {run.latencyMs != null && (
          <>
            <dt className="text-night-ink/55">Whole answer</dt>
            <dd className="figure text-night-ink/85">{formatMs(run.latencyMs)}</dd>
          </>
        )}
      </dl>
      {run.bookmark && (
        <p className="text-[0.74rem] leading-snug text-night-ink/50">
          The graph state is a HydraDB bookmark: it names the exact version of the graph this answer read.
        </p>
      )}
      {run.graphReads && run.graphReads.length > 0 && <GraphReads reads={run.graphReads} requestId={run.requestId} />}
    </div>
  )
}

/** Every HydraDB read behind the answer, in order, as a small timeline. */
function GraphReads({ reads, requestId }: { reads: GraphRead[]; requestId?: string | null }) {
  const total = reads.reduce((t, r) => t + r.ms, 0)
  const longest = Math.max(...reads.map((r) => r.ms), 1)
  const correlation = reads.find((r) => r.correlation_id)?.correlation_id
  return (
    <section aria-labelledby="graph-reads" className="flex flex-col gap-2.5 border-t border-white/10 pt-4">
      <div className="flex items-baseline justify-between gap-3">
        <h3 id="graph-reads" className="text-[0.84rem] font-semibold text-night-ink">
          HydraDB reads
        </h3>
        <span className="figure text-[0.76rem] text-night-ink/55">
          {reads.length} in {formatMs(total)}
        </span>
      </div>
      <ol className="flex flex-col gap-2">
        {reads.map((r, i) => (
          <li key={`${r.label}-${i}`} className="flex flex-col gap-1">
            <div className="flex items-baseline justify-between gap-2 text-[0.78rem]">
              <span className="min-w-0 truncate text-night-ink/85" title={r.label}>
                {r.label}
              </span>
              <span className="figure shrink-0 text-night-ink/55">
                {formatMs(r.ms)}, {plural(r.rows, "row")}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <span className="h-1 flex-1 overflow-hidden rounded-full bg-white/8">
                <span className="block h-full rounded-full bg-thread/80" style={{ width: `${Math.max(3, (r.ms / longest) * 100)}%` }} />
              </span>
              <code className="shrink-0 font-mono text-[0.68rem] text-night-ink/50">{r.kind}</code>
            </div>
          </li>
        ))}
      </ol>
      {(correlation || requestId) && (
        <p className="text-[0.72rem] leading-snug text-night-ink/50">
          Every read for this answer carries the correlation id{" "}
          <code className="font-mono text-night-ink/70">{correlation || requestId}</code>.
        </p>
      )}
    </section>
  )
}

function CopyButton({ value }: { value: string }) {
  const [done, setDone] = React.useState(false)
  return (
    <button
      type="button"
      aria-label="Copy the graph state"
      className="shrink-0 rounded p-1 text-night-ink/60 hover:bg-white/10 hover:text-night-ink"
      onClick={() => {
        navigator.clipboard?.writeText(value).then(
          () => {
            setDone(true)
            window.setTimeout(() => setDone(false), 1400)
          },
          () => toast.error("Could not copy. Select the text instead.")
        )
      }}
    >
      {done ? <CheckIcon className="size-3.5" /> : <CopyIcon className="size-3.5" />}
    </button>
  )
}

function useLabels(pids: string[]) {
  const [labels, setLabels] = React.useState<Record<string, string>>({})
  const key = pids.join(",")
  React.useEffect(() => {
    let live = true
    Promise.all(
      key
        .split(",")
        .filter(Boolean)
        .map((pid) =>
          passageRef(pid)
            .then((r) => [pid, ruleLabel(r.document_id, r.passage_id)] as const)
            .catch(() => [pid, ""] as const)
        )
    ).then((pairs) => live && setLabels(Object.fromEntries(pairs)))
    return () => {
      live = false
    }
  }, [key])
  return labels
}

/** The adaptive walk's choices: which cited rules it kept, which it left out, and why. */
export function WalkDecisions({ walk }: { walk: WalkDecision[] }) {
  const [all, setAll] = React.useState(false)
  const labels = useLabels([...new Set(walk.flatMap((w) => [w.pid, w.via]))])
  if (walk.length === 0) return null
  const shown = all ? walk : walk.slice(0, 6)
  const kept = walk.filter((w) => w.admitted).length
  return (
    <section aria-labelledby="walk" className="flex flex-col gap-3 rounded-[14px] border border-border bg-card p-5">
      <div>
        <h3 id="walk" className="font-semibold tracking-[-0.01em]">
          How the adaptive walk chose
        </h3>
        <p className="text-[0.86rem] text-muted-foreground">
          It followed citations from the search results to {plural(walk.length, "rule")} and kept {kept}. A walked rule takes a place
          in the top results only when its chance of helping beats the search result it would replace.
        </p>
      </div>
      <ul className="flex flex-col divide-y divide-border">
        {shown.map((w) => (
          <li key={`${w.via}-${w.pid}`} className="grid grid-cols-[1.25rem_minmax(0,1fr)_auto] gap-x-2.5 py-2.5">
            <span
              aria-label={w.admitted ? "Kept" : "Left out"}
              className={cn(
                "mt-0.5 flex size-5 items-center justify-center rounded-full",
                w.admitted ? "bg-thread-soft text-thread-ink dark:text-thread" : "bg-muted text-muted-foreground"
              )}
            >
              {w.admitted ? <CheckIcon className="size-3" /> : <MinusIcon className="size-3" />}
            </span>
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="text-[0.9rem]">
                <Link to={`/rule/${w.pid}`} className="font-semibold hover:underline">
                  {labels[w.pid] || "A rule"}
                </Link>{" "}
                <span className="text-muted-foreground">
                  {w.direction === "cites the seed" ? "cites" : "cited by"} search result {labels[w.via] || ""}
                  {w.citation && <> as “{w.citation}”</>}
                </span>
              </span>
              <span className="text-[0.78rem] text-muted-foreground">{w.reason}</span>
            </div>
            <span className="figure text-[0.82rem] text-muted-foreground" title="Estimated chance that the rule helps answer">
              {w.chance < 0.1 ? (w.chance * 100).toFixed(1) : Math.round(w.chance * 100)}%
            </span>
          </li>
        ))}
      </ul>
      {walk.length > 6 && (
        <button type="button" onClick={() => setAll((a) => !a)} className="self-start text-[0.86rem] font-medium text-primary hover:underline">
          {all ? "Show fewer" : `Show all ${walk.length}`}
        </button>
      )}
    </section>
  )
}
