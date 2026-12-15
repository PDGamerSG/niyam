import bench from "@/data/benchmark.json"
import { CostCard } from "@/components/cost-card"
import { ResultsSummary } from "@/components/results-summary"
import { formatMs, pct } from "@/lib/rules"
import { cn } from "@/lib/utils"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"

type PipelineId = keyof typeof bench.pipelines

const PIPELINES: { id: PipelineId; label: string; detail: string; graph: boolean }[] = [
  { id: "vector", label: "Vector search", detail: "bge-base-en-v1.5 embeddings", graph: false },
  { id: "bm25", label: "Keyword search", detail: "BM25", graph: false },
  { id: "hybrid", label: "Hybrid", detail: "BM25 and vector, rank fusion", graph: false },
  { id: "graph", label: "Graph", detail: "Keyword seeds, citation walk in HydraDB", graph: true },
  { id: "graph_hybrid", label: "Graph, hybrid seeds", detail: "Hybrid seeds, citation walk in HydraDB", graph: true },
  { id: "graph_adaptive", label: "Graph, adaptive walk", detail: "Keyword seeds, walked rules admitted by a scorer", graph: true },
  { id: "graph_hybrid_adaptive", label: "Graph, hybrid seeds, adaptive walk", detail: "Hybrid seeds, walked rules admitted by a scorer", graph: true },
  { id: "graph_hybrid_adaptive_vec", label: "Graph, hybrid seeds, adaptive walk with vector input", detail: "The scorer also reads vector similarity to the question", graph: true },
]

const METRICS: { key: string; label: string; help: string; time?: boolean }[] = [
  { key: "accuracy", label: "Answer accuracy", help: "Answers the judge graded correct against the reference answer" },
  { key: "Both@10", label: "Both rules", help: "The citing rule and the cited rule are both in the top 10" },
  { key: "Recall@10", label: "Recall", help: "Share of the two gold rules found in the top 10" },
  { key: "SRC-only@10", label: "Citing rule only", help: "Found the citing rule, missed the cited one" },
  { key: "TGT-only@10", label: "Cited rule only", help: "Found the cited rule, missed the citing one" },
  { key: "Neither@10", label: "Neither", help: "Found neither rule" },
  { key: "nDCG@10", label: "nDCG", help: "Rank-weighted gain over the top 10" },
  { key: "retrieval_ms_p50", label: "Median time", help: "Retrieval latency, median", time: true },
  { key: "retrieval_ms_p95", label: "95th pct time", help: "Retrieval latency, 95th percentile", time: true },
]

const metric = (id: PipelineId, key: string) =>
  (bench.pipelines[id].metrics as Record<string, number>)[key]
const ci = (id: PipelineId, key: string) =>
  (bench.pipelines[id].ci95 as Record<string, number[]>)[key]

export function BenchmarkPage() {
  return (
    <>
      <main id="main" className="mx-auto w-full max-w-[1100px] px-4 pt-6 sm:px-6 sm:pt-10">
        <div className="flex max-w-3xl flex-col gap-3">
          <h1 className="heading text-[clamp(1.9rem,3.4vw,2.7rem)]">Benchmark results</h1>
          <p className="text-[1.04rem] leading-relaxed text-muted-foreground">
            ObliQA-XRef asks {bench.count} test questions about the ADGM financial regulations.
            Each is anchored in a real citation between two passages: the citing passage alone
            cannot answer it. Every pipeline reads the same {bench.passages.toLocaleString("en")}{" "}
            passages and returns {bench.k}. Settings were tuned on the dev split; test ran once afterwards.
          </p>
        </div>

        <div className="mt-14">
          <ResultsSummary />
        </div>

        <CostCard />

        <section aria-labelledby="both" className="mt-16">
          <h2 id="both" className="text-[1.25rem] font-semibold tracking-[-0.015em]">
            Both rules in the top 10
          </h2>
          <p className="mt-1 mb-6 text-[0.94rem] text-muted-foreground">
            The whisker on each bar is the 95% bootstrap interval ({"2,000"} resamples).
          </p>
          <BothChart />
        </section>

        <section aria-labelledby="controls" className="mt-16">
          <h2 id="controls" className="text-[1.25rem] font-semibold tracking-[-0.015em]">
            The same seeds, with and without the walk
          </h2>
          <p className="mt-1 mb-6 max-w-3xl text-[0.94rem] text-muted-foreground">
            Each pair uses identical search seeds. The only difference is the citation walk, so the
            gain belongs to the graph. Won and lost count the questions that changed outcome.
          </p>
          <div className="grid gap-4 sm:grid-cols-2">
            {bench.comparisons
              .slice()
              .reverse()
              .map((c) => (
                <div key={c.control} className="rounded-[14px] border border-border bg-card p-6">
                  <div className="text-[0.9rem] text-muted-foreground">
                    {label(c.control)} to {label(c.walk)}
                  </div>
                  <div className="figure mt-3 text-[2.6rem] leading-none font-semibold tracking-[-0.035em]">
                    +{(c.delta * 100).toFixed(1)} <span className="text-[1.1rem] font-medium text-muted-foreground">points</span>
                  </div>
                  <dl className="figure mt-5 grid grid-cols-3 gap-3 text-[0.88rem]">
                    <div>
                      <dt className="text-muted-foreground">Won</dt>
                      <dd className="font-semibold">{c.wins}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">Lost</dt>
                      <dd className="font-semibold">{c.losses}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">McNemar p</dt>
                      <dd className="font-semibold">{c.p.toExponential(1)}</dd>
                    </div>
                  </dl>
                  <p className="mt-3 text-[0.82rem] text-muted-foreground">
                    95% interval of the gain: {(c.ci95[0] * 100).toFixed(1)} to {(c.ci95[1] * 100).toFixed(1)} points
                  </p>
                </div>
              ))}
          </div>
        </section>

        <section aria-labelledby="all" className="mt-16">
          <h2 id="all" className="text-[1.25rem] font-semibold tracking-[-0.015em]">
            Every metric
          </h2>
          <p className="mt-1 mb-6 text-[0.94rem] text-muted-foreground">Top 10 results, official test split, {bench.count} questions.</p>
          <div className="overflow-x-auto rounded-[14px] border border-border bg-card">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="min-w-44 pl-5">Pipeline</TableHead>
                  {METRICS.map((m) => (
                    <TableHead key={m.key} className="text-right whitespace-nowrap last:pr-5">
                      <Tooltip>
                        <TooltipTrigger render={<span className="cursor-help underline decoration-dotted underline-offset-4" />}>
                          {m.label}
                        </TooltipTrigger>
                        <TooltipContent>{m.help}</TooltipContent>
                      </Tooltip>
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {PIPELINES.map((p) => (
                  <TableRow key={p.id}>
                    <TableCell className={cn("pl-5", p.graph && "font-semibold")}>
                      {p.label}
                      <div className="text-[0.78rem] font-normal text-muted-foreground">{p.detail}</div>
                    </TableCell>
                    {METRICS.map((m) => {
                      const v = metric(p.id, m.key)
                      return (
                        <TableCell key={m.key} className={cn("figure text-right last:pr-5", p.graph && m.key === "Both@10" && "font-semibold")}>
                          {v == null ? "–" : m.time ? formatMs(v) : m.key.startsWith("nDCG") ? v.toFixed(3) : pct(v)}
                        </TableCell>
                      )
                    })}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </section>

        <section aria-labelledby="published" className="mt-16">
          <h2 id="published" className="text-[1.25rem] font-semibold tracking-[-0.015em]">
            Against the benchmark authors' numbers
          </h2>
          <p className="mt-1 mb-6 max-w-3xl text-[0.94rem] text-muted-foreground">
            Both rules in the top 10, by how the question was generated. The authors' rows are the
            figures they published for ADGM; they come from a different run and are shown for
            orientation, not as a matched comparison.
          </p>
          <div className="overflow-x-auto rounded-[14px] border border-border bg-card">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-5">Pipeline</TableHead>
                  <TableHead className="text-right">DPEL questions</TableHead>
                  <TableHead className="pr-5 text-right">SCHEMA questions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {Object.entries(bench.published).map(([name, v]) => (
                  <TableRow key={name}>
                    <TableCell className="pl-5 text-muted-foreground">Published: {publishedLabel(name)}</TableCell>
                    <TableCell className="figure text-right text-muted-foreground">{pct(v.DPEL)}</TableCell>
                    <TableCell className="figure pr-5 text-right text-muted-foreground">{pct(v.SCHEMA)}</TableCell>
                  </TableRow>
                ))}
                {PIPELINES.filter((p) => p.graph).map((p) => {
                  const by = bench.pipelines[p.id].by_method as Record<string, number>
                  return (
                    <TableRow key={p.id}>
                      <TableCell className="pl-5 font-semibold">Niyam: {p.label}</TableCell>
                      <TableCell className="figure text-right font-semibold">{pct(by.DPEL)}</TableCell>
                      <TableCell className="figure pr-5 text-right font-semibold">{pct(by.SCHEMA)}</TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
          <p className="mt-6 max-w-3xl text-[0.86rem] text-muted-foreground">
            The benchmark's reference answers are synthetic and validated by its authors' pipeline,
            not written by lawyers. Answer accuracy uses one answer model and prompt for every
            pipeline and one judge. The adaptive walk ran later, while other jobs loaded the same
            HydraDB node, so its retrieval times are not shown.
          </p>
        </section>
      </main>
    </>
  )
}

function label(id: string) {
  return PIPELINES.find((p) => p.id === id)?.label ?? id
}

function publishedLabel(name: string) {
  return (
    {
      bm25: "BM25",
      ft_e5: "Fine-tuned E5",
      rrf_bm25_e5: "BM25 and E5, rank fusion",
      bm25_xref_expand: "BM25 with citation expansion",
      rrf_xref_expand: "Rank fusion with citation expansion",
    } as Record<string, string>
  )[name] ?? name
}

function BothChart() {
  return (
    <figure className="rounded-[14px] border border-border bg-card p-5 sm:p-7">
      <figcaption className="sr-only">
        Share of test questions with both rules in the top 10, with 95% intervals. The table below has every value.
      </figcaption>
      <div className="flex flex-col">
        {PIPELINES.map((p) => {
          const v = metric(p.id, "Both@10")
          const [lo, hi] = ci(p.id, "Both@10")
          return (
            <Tooltip key={p.id}>
              <TooltipTrigger
                render={
                  <div className="group grid grid-cols-[minmax(0,1fr)_4rem] items-center gap-x-4 gap-y-1.5 rounded-md py-3 sm:grid-cols-[12rem_minmax(0,1fr)_4rem]" />
                }
              >
                <div className={cn("text-[0.94rem] max-sm:col-span-2", p.graph ? "font-semibold" : "text-muted-foreground")}>
                  {p.label}
                </div>
                <div className="relative h-4">
                  <div className="absolute inset-y-0 left-0 w-full rounded-[4px] bg-secondary/70" />
                  <div
                    className={cn("absolute inset-y-0 left-0 rounded-[4px] transition-opacity group-hover:opacity-85", p.graph ? "bg-bar-graph" : "bg-bar")}
                    style={{ width: `${v * 100}%` }}
                  />
                  <div
                    aria-hidden
                    className="absolute top-1/2 h-[2px] -translate-y-1/2 bg-foreground/70"
                    style={{ left: `${lo * 100}%`, width: `${(hi - lo) * 100}%` }}
                  />
                  <div aria-hidden className="absolute top-0.5 bottom-0.5 w-[2px] bg-foreground/70" style={{ left: `${lo * 100}%` }} />
                  <div aria-hidden className="absolute top-0.5 bottom-0.5 w-[2px] bg-foreground/70" style={{ left: `calc(${hi * 100}% - 2px)` }} />
                </div>
                <div className={cn("figure text-right", p.graph ? "font-semibold" : "text-muted-foreground")}>{pct(v)}</div>
              </TooltipTrigger>
              <TooltipContent side="top">
                {p.label}: {pct(v)} (95% interval {pct(lo)} to {pct(hi)}). Median retrieval {formatMs(metric(p.id, "retrieval_ms_p50"))}.
              </TooltipContent>
            </Tooltip>
          )
        })}
      </div>
      <div className="mt-3 grid grid-cols-[minmax(0,1fr)_4rem] gap-4 text-[0.78rem] text-muted-foreground sm:grid-cols-[12rem_minmax(0,1fr)_4rem]">
        <span className="max-sm:hidden" />
        <div className="figure flex justify-between">
          <span>0%</span>
          <span>50%</span>
          <span>100%</span>
        </div>
      </div>
    </figure>
  )
}
