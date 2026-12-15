import bench from "@/data/benchmark.json"
import compare from "@/data/compare.json"
import { pct } from "@/lib/rules"
import { cn } from "@/lib/utils"

// Optional result files: present once their runs finish. import.meta.glob returns nothing for a
// file that does not exist, so the build never depends on them.
const optional = import.meta.glob<{ default: unknown }>("../data/{models,abstention}.json", { eager: true })
const models = optional["../data/models.json"]?.default as
  | { models?: { model?: string; name?: string; pipeline?: string; accuracy: number; questions?: number }[]; note?: string }
  | undefined
const abstention = optional["../data/abstention.json"]?.default as
  | {
      questions?: number
      refused?: number
      rate?: number
      answered?: number
      note?: string
      model?: string
      pipelines?: {
        pipeline: string
        refused_out_of_corpus: number
        out_of_corpus: number
        false_refusals: number
        controls: number
      }[]
    }
  | undefined

const PIPELINE_NAME: Record<string, string> = {
  vector: "Vector RAG",
  bm25: "Keyword RAG (BM25)",
  hybrid: "Hybrid RAG",
  graph: "Niyam graph",
  graph_hybrid: "Niyam graph, hybrid seeds",
  graph_adaptive: "Niyam graph, adaptive walk",
  graph_hybrid_adaptive: "Niyam, hybrid seeds, adaptive walk",
  graph_hybrid_adaptive_vec: "Niyam, adaptive walk with vector input",
}

const ROWS: { id: string; label: string; graph: boolean }[] = [
  { id: "vector", label: "Vector RAG", graph: false },
  { id: "bm25", label: "Keyword RAG (BM25)", graph: false },
  { id: "hybrid", label: "Hybrid RAG", graph: false },
  { id: "graph", label: "Niyam graph", graph: true },
  { id: "graph_adaptive", label: "Niyam graph, adaptive walk", graph: true },
  { id: "graph_hybrid_adaptive_vec", label: "Niyam, adaptive walk with vector input", graph: true },
]

/** Answer accuracy on the official test split, and the optional extra runs when present. */
export function ResultsSummary() {
  const pipelines = bench.pipelines as Record<string, { metrics: Record<string, number> }>
  const rows = ROWS.filter((r) => pipelines[r.id]?.metrics.accuracy != null)
  const modelRows = models?.models?.filter((m) => typeof m.accuracy === "number") ?? []
  const rate =
    abstention && (abstention.rate ?? (abstention.questions ? (abstention.refused ?? 0) / abstention.questions : undefined))
  const refusalRows = abstention?.pipelines?.filter((p) => p.out_of_corpus > 0) ?? []
  return (
    <section aria-labelledby="results" className="flex flex-col gap-5">
      <div className="flex flex-col gap-1">
        <h2 id="results" className="text-[1.25rem] font-semibold tracking-[-0.015em]">
          Answers graded correct
        </h2>
        <p className="max-w-3xl text-[0.94rem] text-muted-foreground">
          Share of the {bench.count} test questions whose answer the judge graded correct against the
          reference. Same answer model and prompt for every pipeline; only retrieval differs.
        </p>
      </div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,0.6fr)]">
        <figure className="rounded-[14px] border border-border bg-card p-5 sm:p-6">
          <figcaption className="sr-only">Answer accuracy by pipeline</figcaption>
          <ol className="flex flex-col">
            {rows.map((r) => {
              const v = pipelines[r.id].metrics.accuracy
              return (
                <li key={r.id} className="grid grid-cols-[minmax(0,1fr)_4rem] items-center gap-x-4 gap-y-1 py-2.5 sm:grid-cols-[15rem_minmax(0,1fr)_4rem]">
                  <span className={cn("text-[0.92rem] max-sm:col-span-2", r.graph ? "font-semibold" : "text-muted-foreground")}>{r.label}</span>
                  <span className="h-3 overflow-hidden rounded-[4px] bg-secondary/70">
                    <span className={cn("block h-full rounded-[4px]", r.graph ? "bg-bar-graph" : "bg-bar")} style={{ width: `${v * 100}%` }} />
                  </span>
                  <span className={cn("figure text-right", r.graph ? "font-semibold" : "text-muted-foreground")}>{pct(v)}</span>
                </li>
              )
            })}
          </ol>
        </figure>
        <div className="flex flex-col gap-4">
          {compare.rulebook_tally.map((t) => (
            <div key={t.control} className="rounded-[14px] border border-border bg-card p-5">
              <div className="text-[0.86rem] text-muted-foreground">Rulebooks, graph against {t.control === "vector" ? "vector RAG" : t.control === "hybrid" ? "hybrid RAG" : t.control}</div>
              <div className="figure mt-1 text-[1.6rem] font-semibold tracking-[-0.03em]">
                {t.won} won <span className="text-[1rem] font-normal text-muted-foreground">, {t.tied} tied, {t.lost} lost</span>
              </div>
              <div className="text-[0.8rem] text-muted-foreground">of {t.rulebooks} rulebooks with test questions</div>
            </div>
          ))}
        </div>
      </div>

      {(modelRows.length > 0 || rate != null) && (
        <div className="grid gap-4 md:grid-cols-2">
          {modelRows.length > 0 && (
            <div className="flex flex-col gap-2 rounded-[14px] border border-border bg-card p-5">
              <h3 className="font-semibold">With another answer model</h3>
              <ul className="flex flex-col gap-1.5 text-[0.9rem]">
                {modelRows.map((m, i) => (
                  <li key={i} className="flex items-baseline justify-between gap-3">
                    <span className="text-muted-foreground">
                      {m.model ?? m.name}
                      {m.pipeline && `, ${m.pipeline}`}
                    </span>
                    <span className="figure font-semibold">{pct(m.accuracy)}</span>
                  </li>
                ))}
              </ul>
              {models?.note && <p className="text-[0.8rem] text-muted-foreground">{models.note}</p>}
            </div>
          )}
          {rate != null && (
            <div className="flex flex-col gap-2 rounded-[14px] border border-border bg-card p-5">
              <h3 className="font-semibold">Refusing questions the rulebooks do not answer</h3>
              <div className="figure text-[1.8rem] font-semibold tracking-[-0.03em]">{pct(rate)}</div>
              <p className="text-[0.84rem] text-muted-foreground">
                {abstention?.questions != null && `${abstention.refused ?? Math.round(rate * abstention.questions)} of ${abstention.questions} out-of-corpus questions refused. `}
                {abstention?.note}
              </p>
            </div>
          )}
        </div>
      )}

      {refusalRows.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="font-semibold">Refusals by pipeline</h3>
          <p className="max-w-3xl text-[0.86rem] text-muted-foreground">
            Questions the rulebooks do not answer should be refused; control questions they do answer
            should not be. A false refusal is a control question refused.
          </p>
          <div className="overflow-x-auto rounded-[14px] border border-border bg-card">
            <table className="w-full text-[0.88rem]">
              <thead>
                <tr className="border-b border-border text-left text-muted-foreground">
                  <th className="px-4 py-2.5 font-medium">Pipeline</th>
                  <th className="px-4 py-2.5 text-right font-medium">Out-of-corpus refused</th>
                  <th className="px-4 py-2.5 text-right font-medium">False refusals</th>
                </tr>
              </thead>
              <tbody>
                {refusalRows.map((p) => (
                  <tr key={p.pipeline} className="border-b border-border last:border-b-0">
                    <td className={cn("px-4 py-2.5", p.pipeline.startsWith("graph") && "font-semibold")}>
                      {PIPELINE_NAME[p.pipeline] ?? p.pipeline}
                    </td>
                    <td className="figure px-4 py-2.5 text-right">
                      {p.refused_out_of_corpus} of {p.out_of_corpus}{" "}
                      <span className="text-muted-foreground">({pct(p.refused_out_of_corpus / p.out_of_corpus, 0)})</span>
                    </td>
                    <td className="figure px-4 py-2.5 text-right">
                      {p.false_refusals} of {p.controls}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  )
}
