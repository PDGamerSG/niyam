import * as React from "react"
import { Link, useNavigate } from "react-router"
import { ArrowRightIcon, HistoryIcon } from "lucide-react"

import bench from "@/data/benchmark.json"
import { api, passageRef, type Change, type Health } from "@/lib/api"
import { EXAMPLES } from "@/lib/examples"
import { DOCUMENTS, pct, ruleLabel, ruleNumber } from "@/lib/rules"
import { useResource } from "@/lib/use-resource"
import { cn } from "@/lib/utils"
import { StaleBadge, VerdictBadge, VERDICT_LABEL } from "@/components/applicability"
import { AskForm } from "@/components/ask-form"
import { readRecent, settingsToParams, DEFAULT_SETTINGS } from "@/components/ask-options"
import { DEMO_NOTE, DemoBadge, isDemo } from "@/components/demo-badge"
import { useHealth } from "@/components/site-chrome"
import { Skeleton } from "@/components/ui/skeleton"

/** A dashboard card: a title, a link to the page behind it, and its content. */
function Card({
  title,
  to,
  action,
  className,
  children,
}: {
  title: string
  to?: string
  action?: string
  className?: string
  children: React.ReactNode
}) {
  return (
    <section className={cn("flex min-w-0 flex-col gap-4 rounded-[14px] border border-border bg-card p-5", className)}>
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="font-semibold tracking-[-0.01em]">{title}</h2>
        {to && (
          <Link to={to} className="inline-flex shrink-0 items-center gap-1 text-[0.84rem] font-medium text-primary hover:underline">
            {action ?? "Open"} <ArrowRightIcon className="size-3.5" aria-hidden />
          </Link>
        )}
      </div>
      {children}
    </section>
  )
}

function EmptyLine({ children }: { children: React.ReactNode }) {
  return <p className="rounded-[10px] border border-dashed border-border px-4 py-5 text-[0.88rem] text-muted-foreground">{children}</p>
}

function Rows({ n = 3 }: { n?: number }) {
  return (
    <div className="flex flex-col gap-2">
      {Array.from({ length: n }, (_, i) => (
        <Skeleton key={i} className="h-9 w-full" />
      ))}
    </div>
  )
}

const shortDoc = (document: string) => {
  const id = Number(/^(?:Document\s+)?(\d+)$/i.exec(document.trim())?.[1])
  const d = DOCUMENTS.find((x) => x.id === id || x.short === document || x.name === document)
  return d?.short || document
}

export function DashboardPage() {
  const navigate = useNavigate()
  const health = useHealth()
  const register = useResource("dash-register", () => api.applicabilityRegister({}))
  const changes = useResource("dash-changes", () => api.changes("1990-01-01", "2100-01-01", "effective"))
  const queue = useResource("dash-queue", () => api.reviewQueue(4))
  const keystones = useResource("dash-keystones", () => api.centrality("pagerank", 5))
  const cited = useResource("dash-cited", async () => {
    const r = await api.mostCited(5)
    return Promise.all(r.rules.map(async (x) => ({ ...x, ref: await passageRef(x.pid) })))
  })
  const recent = React.useMemo(() => readRecent().slice(0, 4), [])

  const demoSeen =
    (register.data?.items ?? []).some((a) => isDemo(a.reviewer)) ||
    (changes.data?.changes ?? []).some((c) => isDemo(c.source))

  return (
    <main id="main" className="mx-auto flex w-full max-w-[1320px] flex-col gap-6 px-4 pt-6 sm:px-6 sm:pt-8">
      <div className="flex flex-col gap-4 rounded-[22px] bg-night p-5 text-night-ink sm:p-7">
        <div className="flex flex-col gap-1.5">
          <h1 className="heading text-[clamp(1.6rem,2.6vw,2.2rem)]">Compliance overview</h1>
          <p className="max-w-2xl text-[0.95rem] text-night-ink/65">
            The ADGM rulebooks as a citation graph in HydraDB: ask a question, see which rules apply
            to the firm, what changed, and which rules everything else leans on.
          </p>
        </div>
        <AskForm
          tone="night"
          onSubmit={(q) => navigate(`/q?${settingsToParams(q, DEFAULT_SETTINGS).toString()}`)}
          placeholder="Ask about the ADGM rulebooks"
        />
        {demoSeen && <p className="text-[0.82rem] text-night-ink/60">{DEMO_NOTE}</p>}
      </div>

      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
        <GraphHealth health={health} />
        <BenchmarkHeadline />
        <RegisterCard state={register} />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <ChangesCard changes={changes.data?.changes} error={!!changes.error} loading={!changes.data && !changes.error} />
        <Card title="Rules everything else leans on" to="/insight" action="Insight">
          <div className="grid gap-5 sm:grid-cols-2">
            <div className="flex flex-col gap-2">
              <h3 className="text-[0.8rem] font-medium text-muted-foreground">Keystone rules (PageRank)</h3>
              {keystones.data ? (
                <ol className="flex flex-col gap-1.5">
                  {keystones.data.rules.slice(0, 5).map((r) => (
                    <li key={r.pid} className="flex items-baseline gap-2 text-[0.88rem]">
                      <span className="figure w-4 text-muted-foreground">{r.rank}</span>
                      <Link to={`/rule/${r.pid}`} className="truncate font-medium hover:underline">
                        {shortDoc(r.document)} {ruleNumber(r.passage_id)}
                      </Link>
                    </li>
                  ))}
                </ol>
              ) : keystones.error ? (
                <EmptyLine>Not computed on this server yet.</EmptyLine>
              ) : (
                <Rows n={4} />
              )}
            </div>
            <div className="flex flex-col gap-2">
              <h3 className="text-[0.8rem] font-medium text-muted-foreground">Most cited</h3>
              {cited.data ? (
                <ol className="flex flex-col gap-1.5">
                  {cited.data.map((r, i) => (
                    <li key={r.pid} className="flex items-baseline gap-2 text-[0.88rem]">
                      <span className="figure w-4 text-muted-foreground">{i + 1}</span>
                      <Link to={`/rule/${r.pid}`} className="min-w-0 flex-1 truncate font-medium hover:underline">
                        {ruleLabel(r.ref.document_id, r.ref.passage_id)}
                      </Link>
                      <span className="figure shrink-0 text-[0.8rem] text-muted-foreground">{r.citations}</span>
                    </li>
                  ))}
                </ol>
              ) : cited.error ? (
                <EmptyLine>The citation graph is not reachable right now.</EmptyLine>
              ) : (
                <Rows n={4} />
              )}
            </div>
          </div>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Links waiting for review" to="/review" action="Review">
          {queue.data ? (
            queue.data.items.length === 0 ? (
              <EmptyLine>Every uncertain citation link has been reviewed.</EmptyLine>
            ) : (
              <>
                <p className="figure text-[2rem] leading-none font-semibold tracking-[-0.03em]">
                  {queue.data.pending.toLocaleString("en")}
                  <span className="ml-2 text-[0.86rem] font-normal tracking-normal text-muted-foreground">
                    resolved with less than full confidence
                  </span>
                </p>
                <ul className="flex flex-col gap-1.5 text-[0.86rem]">
                  {queue.data.items.slice(0, 3).map((it) => (
                    <li key={it.relation_id} className="flex items-baseline justify-between gap-3">
                      <span className="truncate text-muted-foreground">“{it.citation}”</span>
                      <span className="figure shrink-0 text-[0.8rem] text-muted-foreground">{Math.round(it.confidence * 100)}%</span>
                    </li>
                  ))}
                </ul>
              </>
            )
          ) : queue.error ? (
            <EmptyLine>The review queue is not reachable right now.</EmptyLine>
          ) : (
            <Rows />
          )}
        </Card>
        <Card title="Your recent questions" to="/q" action="Ask">
          {recent.length === 0 ? (
            <EmptyLine>Questions you ask appear here, on this device only.</EmptyLine>
          ) : (
            <ul className="flex flex-col gap-1">
              {recent.map((q) => (
                <li key={q}>
                  <Link
                    to={`/q?${settingsToParams(q, DEFAULT_SETTINGS).toString()}`}
                    className="flex items-start gap-2 rounded-md px-1 py-1.5 text-[0.88rem] text-muted-foreground hover:bg-secondary/60 hover:text-foreground"
                  >
                    <HistoryIcon className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                    <span className="line-clamp-2">{q}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Start here" to="/q" action="All questions">
          <p className="-mt-2 text-[0.8rem] text-muted-foreground">Test questions with recorded answers. They open at once.</p>
          <ul className="flex flex-col gap-1">
            {EXAMPLES.slice(0, 4).map((e) => (
              <li key={e.item_id}>
                <Link
                  to={`/q?example=${e.item_id}`}
                  className="block rounded-md px-1 py-1.5 text-[0.88rem] leading-snug hover:bg-secondary/60 hover:text-primary"
                >
                  {e.short}
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </main>
  )
}

function GraphHealth({ health }: { health: Health | null | "offline" }) {
  const g = bench.graph
  const h = health && health !== "offline" ? health : null
  const rows: [string, string, boolean | null][] = [
    ["Rules", (h?.passages || g.nodes.Passage).toLocaleString("en"), null],
    ["Citations", g.edges.REFERS_TO.toLocaleString("en"), null],
    ["HydraDB", h ? (h.hydradb?.ready === false || !h.graph.ok ? "Not reachable" : "Ready") : health === "offline" ? "API offline" : "Checking", h ? h.graph.ok && h.hydradb?.ready !== false : null],
  ]
  if (h?.hydradb?.mean_query_ms != null) rows.push(["Mean graph query", `${h.hydradb.mean_query_ms.toFixed(1)} ms`, null])
  if (h?.vector_index) rows.push(["Vector index", h.vector_index.ok ? "Built" : "Keyword seeds only", h.vector_index.ok])
  if (h?.access) rows.push(["Changes need a key", h.access.write_routes_protected ? "Yes" : "No", null])
  return (
    <Card title="The regulation graph">
      <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-2 text-[0.9rem]">
        {rows.map(([k, v, ok]) => (
          <React.Fragment key={k}>
            <dt className="text-muted-foreground">{k}</dt>
            <dd className="figure flex items-center justify-end gap-1.5 font-medium">
              {ok !== null && <span className={cn("size-1.5 rounded-full", ok ? "bg-emerald-500" : "bg-thread")} aria-hidden />}
              {v}
            </dd>
          </React.Fragment>
        ))}
      </dl>
    </Card>
  )
}

function BenchmarkHeadline() {
  const pipelines = bench.pipelines as Record<string, { metrics: Record<string, number> }>
  const graph = pipelines.graph_adaptive ?? pipelines.graph
  const vector = pipelines.vector
  const name = pipelines.graph_adaptive ? "Graph, adaptive walk" : "Graph"
  return (
    <Card title="Both rules found" to="/benchmark" action="Benchmark">
      <div className="flex items-end gap-6">
        <div>
          <div className="figure text-[2.6rem] leading-none font-semibold tracking-[-0.04em]">{pct(graph.metrics["Both@10"])}</div>
          <div className="mt-1 text-[0.82rem] text-muted-foreground">{name}</div>
        </div>
        <div>
          <div className="figure text-[1.5rem] leading-none font-semibold tracking-[-0.03em] text-muted-foreground">
            {pct(vector.metrics["Both@10"])}
          </div>
          <div className="mt-1 text-[0.82rem] text-muted-foreground">Vector search</div>
        </div>
      </div>
      <p className="text-[0.84rem] text-muted-foreground">
        Share of the {bench.count} ObliQA-XRef test questions with both the citing and the cited rule in the top 10.
      </p>
    </Card>
  )
}

function RegisterCard({ state }: { state: ReturnType<typeof useResource<Awaited<ReturnType<typeof api.applicabilityRegister>>>> }) {
  if (state.error) {
    return (
      <Card title="Applicability register" to="/register" action="Register">
        <EmptyLine>
          {state.error.status === 404 ? "The register is not on this server yet." : "The register is not reachable right now."}
        </EmptyLine>
      </Card>
    )
  }
  const data = state.data
  const counts = data?.counts
  const total = counts ? counts.applies + counts.partly + counts.does_not_apply : 0
  return (
    <Card title="Applicability register" to="/register" action="Register">
      {!data ? (
        <Rows />
      ) : total === 0 ? (
        <EmptyLine>No rule has been assessed yet. Open a rule and answer "Applies to us?".</EmptyLine>
      ) : (
        <>
          <div className="flex h-2.5 overflow-hidden rounded-full bg-secondary" aria-hidden>
            <span className="bg-bar" style={{ width: `${(counts!.applies / total) * 100}%` }} />
            <span className="bg-bar/50" style={{ width: `${(counts!.partly / total) * 100}%` }} />
          </div>
          <dl className="grid grid-cols-3 gap-2 text-[0.8rem]">
            {(["applies", "partly", "does_not_apply"] as const).map((k) => (
              <div key={k}>
                <dt className="text-muted-foreground">{VERDICT_LABEL[k]}</dt>
                <dd className="figure text-[1.2rem] font-semibold">{counts![k]}</dd>
              </div>
            ))}
          </dl>
          {counts!.stale > 0 && (
            <p className="text-[0.84rem] text-thread-ink dark:text-thread">
              {counts!.stale} {counts!.stale === 1 ? "call needs" : "calls need"} a fresh look: the rule changed after it was made.
            </p>
          )}
          <ul className="flex flex-col gap-2 border-t border-border pt-3">
            {data.items.slice(0, 3).map((a) => (
              <li key={a.id} className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[0.86rem]">
                <Link to={`/rule/${a.pid}`} className="font-medium hover:underline">
                  {shortDoc(a.document)} {ruleNumber(a.passage_id)}
                </Link>
                <VerdictBadge verdict={a.verdict} />
                {a.stale && <StaleBadge />}
                {isDemo(a.reviewer) && <DemoBadge />}
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  )
}

function ChangesCard({ changes, error, loading }: { changes?: Change[]; error: boolean; loading: boolean }) {
  const latest = [...(changes ?? [])].sort((a, b) => b.effective_date.localeCompare(a.effective_date)).slice(0, 4)
  return (
    <Card title="Recent rule changes" to="/history" action="Rule changes">
      {loading ? (
        <Rows />
      ) : error ? (
        <EmptyLine>Rule history is not reachable right now.</EmptyLine>
      ) : latest.length === 0 ? (
        <EmptyLine>No amendment is recorded. When a circular amends a rule, record it under Rule changes.</EmptyLine>
      ) : (
        <ol className="flex flex-col divide-y divide-border">
          {latest.map((c) => (
            <li key={`${c.pid}-${c.version}`} className="flex flex-col gap-1 py-2.5 first:pt-0">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <Link to={`/rule/${c.pid}`} className="font-medium hover:underline">
                  {ruleLabel(c.document_id, c.passage_id)}
                </Link>
                <span className="text-[0.8rem] text-muted-foreground">
                  version {c.version}, effective {c.effective_date.slice(0, 10)}
                </span>
                {isDemo(c.source) && <DemoBadge />}
              </div>
              <p className="line-clamp-2 text-[0.84rem] text-muted-foreground">{c.source}</p>
            </li>
          ))}
        </ol>
      )}
    </Card>
  )
}
