import * as React from "react"
import { Link, useNavigate } from "react-router"
import { motion, useReducedMotion } from "motion/react"
import { ArrowRightIcon } from "lucide-react"

import bench from "@/data/benchmark.json"
import { EXAMPLES, type Example } from "@/lib/examples"
import { api, passageRef } from "@/lib/api"
import { documentOf, pct, ruleLabel } from "@/lib/rules"
import { cn } from "@/lib/utils"
import { AskForm } from "@/components/ask-form"
import { Constellation, loadGraph } from "@/components/constellation"
import { AnswerText, buildEvidence, PassageSheet } from "@/components/evidence"
import { SiteFooter, SiteHeader } from "@/components/site-chrome"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

export function HomePage() {
  return (
    <>
      <Hero />
      <main id="main">
        <WorkedExample />
        <Results />
        <HowItWorks />
        <MostCited />
        <Closing />
      </main>
      <SiteFooter />
    </>
  )
}

function Hero() {
  const navigate = useNavigate()
  const reduce = useReducedMotion()
  const ask = (q: string) => navigate(`/q?question=${encodeURIComponent(q)}`)
  const fade = (delay: number) =>
    reduce
      ? {}
      : {
          initial: { opacity: 0, y: 14 },
          animate: { opacity: 1, y: 0 },
          transition: { duration: 0.7, delay, ease: [0.22, 1, 0.36, 1] as const },
        }
  return (
    <div className="p-2 sm:p-3">
      <section
        aria-labelledby="hero-title"
        className="relative isolate flex min-h-[min(94svh,900px)] flex-col overflow-hidden rounded-[22px] bg-night text-night-ink sm:rounded-[28px]"
      >
        <Constellation className="-z-10" />
        {/* Shade the left side so the text stays readable over the graph. */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 -z-10 bg-[linear-gradient(to_right,var(--night)_0%,rgb(14_19_52_/_0.88)_32%,transparent_62%)] max-[900px]:bg-[linear-gradient(to_top,var(--night)_52%,rgb(14_19_52_/_0.82)_68%,transparent_92%)] dark:bg-[linear-gradient(to_right,var(--night)_0%,rgb(8_11_34_/_0.88)_32%,transparent_62%)]"
        />
        <SiteHeader overlay />
        <div className="pointer-events-none mx-auto flex w-full max-w-[1320px] flex-1 flex-col justify-end px-5 pb-8 sm:px-8 sm:pb-12">
          <div className="pointer-events-auto flex max-w-[40rem] flex-col gap-6">
            <motion.h1 id="hero-title" className="display text-[clamp(2.35rem,6.4vw,5.4rem)]" {...fade(0.05)}>
              The answer is often in the rule it cites.
            </motion.h1>
            <motion.p className="max-w-[34rem] text-[1.08rem] leading-relaxed text-night-ink/75" {...fade(0.15)}>
              Financial rules point at each other: “subject to Rule 19.17.1”, “as defined in
              Section 102”. Niyam searches the ADGM rulebooks, follows each citation to the rule it
              names, and answers with both rules quoted.
            </motion.p>
            <motion.div className="flex flex-col gap-3" {...fade(0.25)}>
              <AskForm tone="night" onSubmit={ask} placeholder="Ask about the ADGM rulebooks" />
              <div className="hidden flex-wrap gap-1.5 sm:flex">
                {EXAMPLES.slice(0, 3).map((e) => (
                  <Link
                    key={e.item_id}
                    to={`/q?example=${e.item_id}`}
                    className="rounded-full border border-white/12 px-3 py-1 text-[0.84rem] text-night-ink/70 transition-colors hover:border-thread/60 hover:text-night-ink"
                  >
                    {e.short}
                  </Link>
                ))}
              </div>
            </motion.div>
          </div>
          <Legend />
        </div>
      </section>
    </div>
  )
}

function Legend() {
  const g = bench.graph
  return (
    <dl className="pointer-events-auto mt-10 grid w-fit grid-cols-3 gap-x-8 gap-y-1 text-[0.82rem] text-night-ink/60 md:absolute md:right-8 md:bottom-12 md:mt-0">
      <div className="flex flex-col">
        <dt className="flex items-center gap-1.5">
          <span className="size-1.5 rounded-full bg-night-ink/80" aria-hidden /> Rules
        </dt>
        <dd className="figure text-[1.05rem] font-semibold text-night-ink">{g.nodes.Passage.toLocaleString("en")}</dd>
      </div>
      <div className="flex flex-col">
        <dt className="flex items-center gap-1.5">
          <span className="h-px w-3 bg-night-ink/60" aria-hidden /> Citations
        </dt>
        <dd className="figure text-[1.05rem] font-semibold text-night-ink">{g.edges.REFERS_TO.toLocaleString("en")}</dd>
      </div>
      <div className="flex flex-col">
        <dt className="flex items-center gap-1.5">
          <span className="h-[2px] w-3 rounded bg-thread" aria-hidden /> A walk
        </dt>
        <dd className="text-[0.86rem] text-night-ink/80">rule to cited rule</dd>
      </div>
    </dl>
  )
}

function Section({
  id,
  title,
  lede,
  children,
  className,
}: {
  id: string
  title: React.ReactNode
  lede?: React.ReactNode
  children: React.ReactNode
  className?: string
}) {
  return (
    <section aria-labelledby={id} className={cn("mx-auto w-full max-w-[1320px] px-4 pt-28 sm:px-6 sm:pt-36", className)}>
      <div className="mb-12 grid gap-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] md:items-end">
        <h2 id={id} className="heading max-w-[18ch] text-[clamp(2rem,4vw,3.25rem)]">
          {title}
        </h2>
        {lede && <div className="max-w-[36rem] text-[1.04rem] leading-relaxed text-muted-foreground">{lede}</div>}
      </div>
      {children}
    </section>
  )
}

function WorkedExample() {
  const [id, setId] = React.useState(EXAMPLES[0]?.item_id ?? "")
  const example = EXAMPLES.find((e) => e.item_id === id) ?? EXAMPLES[0]
  if (!example) return null
  return (
    <Section
      id="half"
      title="Search finds half of the answer."
      lede={
        <p>
          These questions come from the ObliQA-XRef test set. Each needs two rules joined by a
          citation. Keyword search returns one of them and misses the other. Niyam follows the
          citation between them, in either direction, and reads both.
        </p>
      }
    >
      <ToggleGroup
        value={[example.item_id]}
        onValueChange={(v) => v[0] && setId(v[0])}
        variant="outline"
        spacing={2}
        className="-mx-4 mb-8 flex w-[calc(100%+2rem)] flex-nowrap overflow-x-auto px-4 pb-1 sm:mx-0 sm:w-full sm:flex-wrap sm:overflow-visible sm:px-0"
        aria-label="Example questions"
      >
        {EXAMPLES.map((e) => (
          <ToggleGroupItem
            key={e.item_id}
            value={e.item_id}
            className="h-auto max-w-[16rem] shrink-0 rounded-full px-3.5 py-1.5 text-left text-[0.86rem] whitespace-normal sm:max-w-[22rem] data-pressed:border-primary data-pressed:bg-primary data-pressed:text-primary-foreground"
          >
            {e.short}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
      <ExampleView key={example.item_id} example={example} />
    </Section>
  )
}

function ExampleView({ example }: { example: Example }) {
  const reduce = useReducedMotion()
  const walkStep = example.passages
    .flatMap((p) => p.path)
    .find((s) => s.from_pid === example.source.pid && s.to_pid === example.target.pid)
  const citation =
    (walkStep as { citation?: string } | undefined)?.citation ??
    example.passages.find((p) => p.pid === example.target.pid)?.path[0]?.evidence ??
    ""
  const source = example.passages.find((p) => p.pid === example.source.pid) ?? example.source
  const target = example.passages.find((p) => p.pid === example.target.pid) ?? example.target
  const evidence = buildEvidence(example.answer, example.passages)
  const missed = (pid: string) => !example.bm25.found.includes(pid)
  const missedNote = "Keyword search did not find this rule in its top 10. The answer depends on it."
  return (
    <div className="grid gap-10 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] lg:gap-14">
      <div className="flex flex-col gap-8">
        <figure className="flex flex-col gap-3">
          <figcaption className="text-[0.86rem] text-muted-foreground">The question</figcaption>
          <blockquote className="text-[1.3rem] leading-snug font-medium tracking-[-0.012em] text-balance">
            {example.question}
          </blockquote>
        </figure>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
          <div className="flex flex-col gap-2 rounded-[10px] border border-dashed border-border p-4">
            <div className="text-[0.86rem] font-semibold">Keyword search alone</div>
            <p className="line-clamp-6 text-[0.92rem] leading-relaxed text-muted-foreground">
              {example.bm25.answer.replace(/\[P\d+\]/g, "")}
            </p>
            <p className="mt-auto text-[0.82rem] text-muted-foreground">
              Its top 10 rules did not include{" "}
              {[source, target]
                .filter((p) => missed(p.pid))
                .map((p) => ruleLabel(p.document_id, p.passage_id))
                .join(" or ")}
              .
            </p>
          </div>
          <div className="flex flex-col gap-2 rounded-[10px] border border-primary/25 bg-card p-4">
            <div className="text-[0.86rem] font-semibold">Niyam</div>
            <AnswerText text={firstParagraph(example.answer)} evidence={evidence} className="text-[0.92rem] leading-relaxed [&_p]:line-clamp-6" />
            <Link
              to={`/q?example=${example.item_id}`}
              className="mt-auto inline-flex items-center gap-1 pt-1 text-[0.86rem] font-medium text-primary hover:underline"
            >
              Read the full answer <ArrowRightIcon className="size-3.5" aria-hidden />
            </Link>
          </div>
        </div>
      </div>
      <div className="relative flex flex-col">
        <PassageSheet
          passage={{ ...source, tag: null }}
          role="The rule that cites"
          walked={citation ? [citation] : []}
          collapsedLines={6}
          note={missed(source.pid) ? missedNote : undefined}
        />
        <div className="relative flex h-20 items-center pl-9">
          <motion.span
            aria-hidden
            className="absolute top-0 left-[19px] w-[2px] origin-top rounded-full bg-thread"
            initial={reduce ? false : { scaleY: 0 }}
            whileInView={{ scaleY: 1 }}
            viewport={{ once: true, margin: "-20% 0px" }}
            transition={{ duration: 0.7, ease: [0.22, 1, 0.36, 1] }}
            style={{ height: "100%" }}
          />
          <p className="text-[0.88rem] text-thread-ink dark:text-thread">
            {citation ? (
              <>
                Joined by the citation <span className="font-semibold">“{citation}”</span>. Niyam follows it.
              </>
            ) : (
              "Niyam follows the citation."
            )}
          </p>
        </div>
        <PassageSheet
          passage={{ ...target, tag: null, origin: "REFERS_TO" }}
          role="The rule it cites"
          collapsedLines={6}
          note={missed(target.pid) ? missedNote : undefined}
        />
      </div>
    </div>
  )
}

function firstParagraph(text: string) {
  return text.split(/\n{2,}/)[0]
}

const PIPELINES: { id: keyof typeof bench.pipelines; label: string; graph: boolean }[] = [
  { id: "vector", label: "Vector search", graph: false },
  { id: "bm25", label: "Keyword search (BM25)", graph: false },
  { id: "hybrid", label: "Hybrid: keyword and vector", graph: false },
  { id: "graph", label: "Graph: keyword seeds and citation walk", graph: true },
  { id: "graph_hybrid", label: "Graph with hybrid seeds", graph: true },
  { id: "graph_adaptive", label: "Graph, adaptive walk", graph: true },
  { id: "graph_hybrid_adaptive", label: "Graph, hybrid seeds, adaptive walk", graph: true },
  { id: "graph_hybrid_adaptive_vec", label: "Graph, adaptive walk with vector input", graph: true },
]

function Results() {
  const reduce = useReducedMotion()
  const control = bench.comparisons.find((c) => c.control === "bm25")!
  return (
    <Section
      id="results"
      title="Both rules in the top ten, 96% of the time."
      lede={
        <p>
          On the {bench.count} test questions, we count how often the top 10 results hold both the
          rule that cites and the rule it cites. A citation-dependent question cannot be answered
          in full without both. Every pipeline reads the same {bench.passages.toLocaleString("en")} passages.
        </p>
      }
    >
      <div className="grid gap-12 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,0.65fr)]">
        <figure className="flex flex-col gap-1">
          <figcaption className="sr-only">Share of test questions with both rules in the top 10, by pipeline</figcaption>
          {PIPELINES.map((p, i) => {
            const v = bench.pipelines[p.id].metrics["Both@10"]
            return (
              <div key={p.id} className="grid grid-cols-[minmax(0,1fr)_4.5rem] items-center gap-4 border-b border-border py-3.5 last:border-b-0 sm:grid-cols-[16rem_minmax(0,1fr)_4.5rem]">
                <div className={cn("text-[0.94rem] max-sm:col-span-2", p.graph ? "font-semibold" : "text-muted-foreground")}>{p.label}</div>
                <div className="h-3 overflow-hidden rounded-full bg-secondary">
                  <motion.div
                    className={cn("h-full rounded-full", p.graph ? "bg-bar-graph" : "bg-bar")}
                    initial={reduce ? false : { width: 0 }}
                    whileInView={{ width: `${v * 100}%` }}
                    viewport={{ once: true, margin: "-15% 0px" }}
                    transition={{ duration: 0.9, delay: i * 0.08, ease: [0.22, 1, 0.36, 1] }}
                    style={reduce ? { width: `${v * 100}%` } : undefined}
                  />
                </div>
                <div className={cn("figure text-right text-[1.02rem]", p.graph ? "font-semibold" : "text-muted-foreground")}>{pct(v)}</div>
              </div>
            )
          })}
        </figure>
        <div className="flex flex-col gap-6 lg:border-l lg:border-border lg:pl-10">
          <div>
            <div className="figure text-[3.4rem] leading-none font-semibold tracking-[-0.04em]">
              {control.wins}<span className="text-muted-foreground"> / {control.losses}</span>
            </div>
            <p className="mt-3 text-[0.96rem] leading-relaxed text-muted-foreground">
              Questions won and lost when the same keyword search adds the citation walk. Both
              rules in the top 10 rises by {(control.delta * 100).toFixed(1)} points (McNemar
              p = {control.p.toExponential(1)}).
            </p>
          </div>
          <p className="text-[0.96rem] leading-relaxed text-muted-foreground">
            The graph is built from the rule text alone: {bench.graph.edges.REFERS_TO.toLocaleString("en")} citations resolved from{" "}
            {bench.graph.mentions.toLocaleString("en")} mentions. The benchmark's answer pairs are never used to build it.
          </p>
          <Link to="/benchmark" className="inline-flex items-center gap-1 text-[0.94rem] font-medium text-primary hover:underline">
            See every metric and confidence interval <ArrowRightIcon className="size-4" aria-hidden />
          </Link>
        </div>
      </div>
    </Section>
  )
}

const STEPS = [
  {
    title: "Text to graph",
    body: "Each passage becomes a node in HydraDB. SelfGraph writes the rulebook hierarchy, every resolved citation with the phrase that made it, and defined terms.",
  },
  {
    title: "Seed",
    body: "Keyword search finds the passages that look like the question.",
  },
  {
    title: "Walk",
    body: "From each seed, Niyam follows citation edges to the rules it cites and back to the rules that cite it, then ranks them with the seeds.",
  },
  {
    title: "Answer",
    body: "The model answers from the seeds and the cited rules, and returns the path between them with the quoted source.",
  },
  {
    title: "Keep history",
    body: "When a circular amends a rule, both versions stay. Ask what was in force on a date, or list what changed.",
  },
]

function HowItWorks() {
  return (
    <Section
      id="how"
      title="Five steps, from rulebook text to a quoted answer."
      lede={<p>Retrieval makes no paid API call. Only the final answer uses a model.</p>}
    >
      <ol className="grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-5">
        {STEPS.map((step, i) => (
          <li key={step.title} className="relative flex flex-col gap-3 pt-6">
            <span aria-hidden className="absolute top-0 left-0 h-px w-full bg-border" />
            <span
              aria-hidden
              className={cn(
                "absolute -top-[5px] left-0 size-[11px] rounded-full border-2 bg-background",
                i === 2 ? "border-thread bg-thread" : "border-primary"
              )}
            />
            <div className="flex items-baseline gap-2">
              <span className="figure text-[0.86rem] text-muted-foreground">{i + 1}</span>
              <h3 className="text-[1.08rem] font-semibold tracking-[-0.012em]">{step.title}</h3>
            </div>
            <p className="text-[0.94rem] leading-relaxed text-muted-foreground">{step.body}</p>
          </li>
        ))}
      </ol>
    </Section>
  )
}

type Hub = { pid?: string; label: string; doc: string; count: number }

/** Live counts from HydraDB; the shipped graph file when the API is not running. */
async function loadHubs(): Promise<{ hubs: Hub[]; live: boolean }> {
  try {
    const ranking = await api.mostCited(6)
    const hubs = await Promise.all(
      ranking.rules.map(async (r) => {
        const ref = await passageRef(r.pid)
        return {
          pid: r.pid,
          label: ruleLabel(ref.document_id, ref.passage_id),
          doc: documentOf(ref.document_id)?.name ?? "",
          count: r.citations,
        }
      })
    )
    return { hubs, live: true }
  } catch {
    const g = await loadGraph()
    const order = Array.from({ length: g.n }, (_, i) => i)
      .sort((a, b) => g.indeg[b] - g.indeg[a])
      .slice(0, 6)
    return {
      hubs: order.map((i) => {
        const d = g.docs[g.doc[i]]
        return { label: ruleLabel(d.id, g.ids[i]), doc: d.name, count: g.indeg[i] }
      }),
      live: false,
    }
  }
}

function MostCited() {
  const [hubs, setHubs] = React.useState<Hub[] | null>(null)
  React.useEffect(() => {
    let live = true
    loadHubs()
      .then((r) => live && setHubs(r.hubs))
      .catch(() => live && setHubs([]))
    return () => {
      live = false
    }
  }, [])
  const max = hubs?.[0]?.count ?? 1
  return (
    <Section
      id="impact"
      title="Change one rule, and see every rule that leans on it."
      lede={
        <p>
          The citation graph also runs backwards. Open any rule to list the rules that cite it,
          directly or through one other rule. These are the most cited rules in the corpus.
        </p>
      }
    >
      {hubs && hubs.length > 0 && (
        <ul className="grid gap-x-10 sm:grid-cols-2">
          {hubs.map((h) => (
            <li key={h.label} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-4 border-b border-border py-4">
              <div className="min-w-0">
                {h.pid ? (
                  <Link to={`/rule/${h.pid}`} className="font-semibold hover:underline">
                    {h.label}
                  </Link>
                ) : (
                  <div className="font-semibold">{h.label}</div>
                )}
                <div className="truncate text-[0.86rem] text-muted-foreground">{h.doc}</div>
              </div>
              <div className="flex items-center gap-3">
                <span className="hidden h-1.5 w-28 overflow-hidden rounded-full bg-secondary sm:block">
                  <span className="block h-full rounded-full bg-primary/60" style={{ width: `${(h.count / max) * 100}%` }} />
                </span>
                <span className="figure w-24 text-right text-[0.92rem]">
                  cited by <span className="font-semibold">{h.count}</span>
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-8">
        <Link to="/history" className="inline-flex items-center gap-1 text-[0.94rem] font-medium text-primary hover:underline">
          Record an amendment and list what changed <ArrowRightIcon className="size-4" aria-hidden />
        </Link>
      </div>
    </Section>
  )
}

function Closing() {
  const navigate = useNavigate()
  return (
    <section aria-labelledby="closing" className="mx-auto w-full max-w-[1320px] px-4 pt-28 sm:px-6 sm:pt-36">
      <div className="relative overflow-hidden rounded-[22px] bg-night px-5 py-14 text-night-ink sm:rounded-[28px] sm:px-12 sm:py-20">
        <div className="relative z-10 mx-auto flex max-w-2xl flex-col gap-6 text-center">
          <h2 id="closing" className="heading text-[clamp(1.9rem,3.6vw,2.9rem)]">
            Ask the rulebooks a question.
          </h2>
          <p className="text-night-ink/70">
            Answers quote the rules they rely on, and show the citation that connects them.
          </p>
          <AskForm tone="night" onSubmit={(q) => navigate(`/q?question=${encodeURIComponent(q)}`)} className="text-left" />
        </div>
      </div>
    </section>
  )
}
