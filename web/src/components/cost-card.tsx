import { cn } from "@/lib/utils"

// cost.json arrives with the answer-cost run; until then this card stays hidden.
const optional = import.meta.glob<{ default: unknown }>("../data/cost.json", { eager: true })
const cost = optional["../data/cost.json"]?.default as
  | {
      pipelines?: {
        pipeline: string
        input_tokens_mean: number
        cost_per_question_usd: number
        cost_per_correct_usd: number
        accuracy: number
      }[]
      note?: string
    }
  | undefined

const NAME: Record<string, string> = {
  vector: "Vector RAG",
  bm25: "Keyword RAG (BM25)",
  hybrid: "Hybrid RAG",
  graph: "Niyam graph",
  graph_hybrid: "Niyam graph, hybrid seeds",
  graph_adaptive: "Niyam graph, adaptive walk",
  graph_hybrid_adaptive: "Niyam, hybrid seeds, adaptive walk",
  graph_hybrid_adaptive_vec: "Niyam, adaptive walk with vector input",
}

const usd = (v: number) => (v < 0.01 ? `$${v.toFixed(4)}` : `$${v.toFixed(3)}`)
const change = (a: number, b: number) => (a / b - 1) * 100
const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}%`

/** What an answer costs, per question and per correct answer. Hidden until cost.json exists. */
export function CostCard() {
  const rows = cost?.pipelines?.filter((p) => p.cost_per_question_usd > 0) ?? []
  if (rows.length === 0) return null
  const graph = rows.find((r) => r.pipeline === "graph")
  const vector = rows.find((r) => r.pipeline === "vector")
  return (
    <section aria-labelledby="cost" className="mt-16 flex flex-col gap-5">
      <div className="flex flex-col gap-1">
        <h2 id="cost" className="text-[1.25rem] font-semibold tracking-[-0.015em]">
          Cost per correct answer
        </h2>
        <p className="max-w-3xl text-[0.94rem] text-muted-foreground">
          Model cost for the answer call only. Retrieval makes no paid call in any pipeline.
        </p>
      </div>
      {graph && vector && (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            {[
              { label: "Input tokens per question", v: change(graph.input_tokens_mean, vector.input_tokens_mean) },
              { label: "Cost per question", v: change(graph.cost_per_question_usd, vector.cost_per_question_usd) },
              { label: "Cost per correct answer", v: change(graph.cost_per_correct_usd, vector.cost_per_correct_usd) },
            ].map((m) => (
              <div key={m.label} className="rounded-[14px] border border-border bg-card p-5">
                <div className="text-[0.86rem] text-muted-foreground">{m.label}, graph against vector RAG</div>
                <div className="figure mt-1 text-[2rem] font-semibold tracking-[-0.03em]">{signed(m.v)}</div>
              </div>
            ))}
          </div>
          <p className="max-w-3xl text-[0.9rem] text-muted-foreground">
            The graph reads more text, so each question costs a little more. Because more of its answers
            are correct, each correct answer costs less.
          </p>
        </>
      )}
      <div className="overflow-x-auto rounded-[14px] border border-border bg-card">
        <table className="w-full text-[0.88rem]">
          <thead>
            <tr className="border-b border-border text-left text-muted-foreground">
              <th className="px-4 py-2.5 font-medium">Pipeline</th>
              <th className="px-4 py-2.5 text-right font-medium">Input tokens</th>
              <th className="px-4 py-2.5 text-right font-medium">Per question</th>
              <th className="px-4 py-2.5 text-right font-medium">Correct</th>
              <th className="px-4 py-2.5 text-right font-medium">Per correct answer</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.pipeline} className="border-b border-border last:border-b-0">
                <td className={cn("px-4 py-2.5", r.pipeline.startsWith("graph") && "font-semibold")}>{NAME[r.pipeline] ?? r.pipeline}</td>
                <td className="figure px-4 py-2.5 text-right">{Math.round(r.input_tokens_mean).toLocaleString("en")}</td>
                <td className="figure px-4 py-2.5 text-right">{usd(r.cost_per_question_usd)}</td>
                <td className="figure px-4 py-2.5 text-right">{(r.accuracy * 100).toFixed(1)}%</td>
                <td className="figure px-4 py-2.5 text-right">{usd(r.cost_per_correct_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {cost?.note && <p className="text-[0.8rem] text-muted-foreground">{cost.note}</p>}
    </section>
  )
}
