import * as React from "react"
import { Link } from "react-router"

import { api, type Centrality, type CentralityMeasure } from "@/lib/api"
import { DOCUMENTS, formatMs, ruleNumber } from "@/lib/rules"
import { useResource } from "@/lib/use-resource"
import { cn } from "@/lib/utils"
import { AnswerGraph, type GraphNode } from "@/components/answer-graph"
import { SiteFooter, SiteHeader } from "@/components/site-chrome"
import { Unavailable } from "@/pages/rule"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Skeleton } from "@/components/ui/skeleton"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

const MEASURES: { id: CentralityMeasure; label: string; title: string; body: string }[] = [
  {
    id: "pagerank",
    label: "Keystone rules",
    title: "Keystone rules",
    body: "Rules that other important rules depend on, ranked by PageRank over the citation graph. A change to one of these travels furthest.",
  },
  {
    id: "betweenness",
    label: "Bridge rules",
    title: "Bridge rules",
    body: "Rules that sit on the most citation paths between other rules, ranked by betweenness. They join parts of the rulebooks that would otherwise not meet.",
  },
  {
    id: "in_degree",
    label: "Most cited",
    title: "Most cited rules",
    body: "Rules ranked by how many other rules cite them directly.",
  },
]

function documentId(document: string): number | null {
  const n = Number(/^(?:Document\s+)?(\d+)$/i.exec(document.trim())?.[1])
  if (Number.isInteger(n) && n > 0) return n
  const d = DOCUMENTS.find((x) => x.short === document || x.name === document)
  return d?.id ?? null
}

function documentLabel(document: string) {
  const id = documentId(document)
  const d = id ? DOCUMENTS.find((x) => x.id === id) : undefined
  return { short: d?.short || document, name: d?.name ?? "" }
}

function score(measure: CentralityMeasure, r: Centrality["rules"][number]) {
  const v = measure === "pagerank" ? r.pagerank : measure === "betweenness" ? r.betweenness : r.in_degree
  return v ?? 0
}

function formatScore(measure: CentralityMeasure, v: number) {
  if (measure === "in_degree") return String(Math.round(v))
  if (v === 0) return "0"
  if (v >= 100) return Math.round(v).toLocaleString("en")
  return v >= 1 ? v.toFixed(2) : v.toPrecision(3)
}

export function InsightPage() {
  const [measure, setMeasure] = React.useState<CentralityMeasure>("pagerank")
  const state = useResource(`cent:${measure}`, () => api.centrality(measure, 20), { keepPrevious: true })
  const info = MEASURES.find((m) => m.id === measure)!
  const data = state.data
  const notComputed = state.error?.status === 404 && !state.error.dependency

  const nodes: GraphNode[] = React.useMemo(
    () =>
      (data?.rules ?? []).map((r) => ({
        pid: r.pid,
        document_id: documentId(r.document),
        passage_id: r.passage_id,
        origin: r.rank <= 3 ? "walk" : "seed",
      })),
    [data]
  )

  return (
    <>
      <SiteHeader />
      <main id="main" className="mx-auto w-full max-w-[1320px] px-4 pt-6 sm:px-6 sm:pt-10">
        <div className="mb-8 flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
          <div className="flex max-w-2xl flex-col gap-2">
            <h1 className="heading text-[clamp(1.9rem,3.2vw,2.6rem)]">Which rules hold the rulebooks together</h1>
            <p className="text-muted-foreground">
              HydraDB runs graph algorithms over the citation graph itself, so the rules a compliance
              team should watch most closely fall out of the structure, not from a keyword list.
            </p>
          </div>
          <ToggleGroup
            value={[measure]}
            onValueChange={(v) => v[0] && setMeasure(v[0] as CentralityMeasure)}
            variant="outline"
            aria-label="Rank rules by"
          >
            {MEASURES.map((m) => (
              <ToggleGroupItem key={m.id} value={m.id} className="data-pressed:bg-primary data-pressed:text-primary-foreground">
                {m.label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </div>

        {notComputed ? (
          <Empty className="border border-dashed py-16">
            <EmptyHeader>
              <EmptyTitle>Not computed yet</EmptyTitle>
              <EmptyDescription>
                The rankings appear here once the API has run PageRank and betweenness over the
                citation graph in HydraDB.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : state.error && !data ? (
          <Unavailable error={state.error} what="the rule rankings" />
        ) : (
          <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <section aria-labelledby="ranking" className="flex min-w-0 flex-col gap-4">
              <div>
                <h2 id="ranking" className="text-[1.15rem] font-semibold tracking-[-0.012em]">
                  {info.title}
                </h2>
                <p className="text-[0.92rem] text-muted-foreground">{info.body}</p>
              </div>
              {!data ? (
                <div className="flex flex-col gap-2">
                  {Array.from({ length: 8 }, (_, i) => (
                    <Skeleton key={i} className="h-12 w-full" />
                  ))}
                </div>
              ) : (
                <Ranking data={data} measure={measure} loading={state.loading} />
              )}
            </section>
            <section aria-label="Where these rules sit" className="flex min-w-0 flex-col gap-3 lg:sticky lg:top-6 lg:self-start">
              <div className="relative h-[340px] overflow-hidden rounded-[22px] bg-night sm:h-[440px]">
                <AnswerGraph nodes={nodes} steps={[]} playKey={`${measure}:${data?.computed_at ?? ""}`} busy={!data} className="absolute inset-0" />
                <p className="pointer-events-none absolute inset-x-4 bottom-3 text-[0.76rem] text-night-ink/60">
                  The top {nodes.length || 20} in the graph of all 13,015 rules. The top three are marked in marigold.
                </p>
              </div>
              {data && <Provenance data={data} />}
            </section>
          </div>
        )}
      </main>
      <SiteFooter />
    </>
  )
}

function Ranking({ data, measure, loading }: { data: Centrality; measure: CentralityMeasure; loading: boolean }) {
  const top = Math.max(...data.rules.map((r) => score(measure, r)), 1e-12)
  return (
    <ol className={cn("flex flex-col divide-y divide-border rounded-[14px] border border-border bg-card", loading && "opacity-60")}>
      {data.rules.map((r) => {
        const doc = documentLabel(r.document)
        const v = score(measure, r)
        return (
          <li key={r.pid} className="grid grid-cols-[2rem_minmax(0,1fr)_auto] items-center gap-3 px-4 py-3">
            <span className={cn("figure text-[0.9rem]", r.rank <= 3 ? "font-semibold text-thread-ink dark:text-thread" : "text-muted-foreground")}>
              {r.rank}
            </span>
            <div className="flex min-w-0 flex-col gap-1">
              <Link to={`/rule/${r.pid}`} className="line-clamp-2 font-semibold hover:underline">
                {doc.short} {ruleNumber(r.passage_id)}
              </Link>
              <span className="h-1 overflow-hidden rounded-full bg-secondary">
                <span className="block h-full rounded-full bg-bar" style={{ width: `${Math.max(2, (v / top) * 100)}%` }} />
              </span>
            </div>
            <div className="flex flex-col items-end text-right">
              <span className="figure text-[0.9rem] font-medium">{formatScore(measure, v)}</span>
              {measure !== "in_degree" && r.in_degree != null && (
                <span className="figure text-[0.76rem] text-muted-foreground">cited by {r.in_degree}</span>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

const ALGO_TIMINGS = ["gds_pagerank", "gds_betweenness", "algo_degree", "gds_project"]

function Provenance({ data }: { data: Centrality }) {
  const timings = Object.entries(data.timings_ms ?? {})
  const algo = timings.filter(([k]) => ALGO_TIMINGS.includes(k))
  const shown = algo.length ? algo : timings.slice(0, 3)
  const versions = [data.hydradb_version && `HydraDB ${data.hydradb_version}`, data.gds_version && `GDS ${data.gds_version}`]
    .filter(Boolean)
    .join(", ")
  return (
    <div className="flex flex-col gap-1.5 rounded-[14px] border border-border bg-card p-4 text-[0.84rem] text-muted-foreground">
      <p>
        Computed by HydraDB <code className="font-mono text-foreground">gds.pageRank</code> and{" "}
        <code className="font-mono text-foreground">gds.betweenness</code> over the citation edges only, on{" "}
        {data.computed_at.replace("T", " ").slice(0, 16)} UTC.
      </p>
      {shown.length > 0 && (
        <p className="figure">{shown.map(([k, v]) => `${k.replace(/_/g, " ")} ${formatMs(v)}`).join(", ")}.</p>
      )}
      {(versions || data.method || data.source_bookmark || timings.length > shown.length) && (
        <details className="group">
          <summary className="cursor-pointer text-[0.82rem] font-medium text-primary hover:underline">How it was computed</summary>
          <div className="mt-2 flex flex-col gap-2">
            {versions && <p>{versions}</p>}
            {data.method && <p className="leading-relaxed">{data.method}</p>}
            {data.source_bookmark && (
              <p>
                Source graph state <code className="font-mono break-all text-foreground">{data.source_bookmark}</code>
              </p>
            )}
            {timings.length > 0 && (
              <dl className="figure grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-0.5">
                {timings.map(([k, v]) => (
                  <React.Fragment key={k}>
                    <dt>{k.replace(/_/g, " ")}</dt>
                    <dd className="text-right">{formatMs(v)}</dd>
                  </React.Fragment>
                ))}
              </dl>
            )}
          </div>
        </details>
      )}
    </div>
  )
}
