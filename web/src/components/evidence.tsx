import * as React from "react"
import { Link } from "react-router"
import { motion, useReducedMotion } from "motion/react"
import { ArrowUpRightIcon, CornerDownRightIcon } from "lucide-react"

import type { PathStep } from "@/lib/api"
import { answerPieces, CITATION, documentOf, evidenceQuote, ruleLabel } from "@/lib/rules"
import { cn } from "@/lib/utils"
import { RuleText } from "@/components/rule-text"
import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card"

export type EvidencePassage = {
  pid: string
  document_id: number | null
  passage_id: string
  quote: string
  origin: string
  path: PathStep[]
  tag?: number | null
}

export type Evidence = {
  /** Passages the answer cites, in the order it first cites them. */
  cited: EvidencePassage[]
  byTag: Map<number, EvidencePassage>
  /** Citation edges that join two cited passages. */
  links: PathStep[]
  /** Walk steps that reached a cited passage from one the answer does not cite. */
  reachedFrom: Map<string, PathStep>
}

/** Normalise an answer and its passages: tags, the links between cited rules, and the walk. */
export function buildEvidence(answer: string, passages: EvidencePassage[], extra: PathStep[] = []): Evidence {
  const byTag = new Map<number, EvidencePassage>()
  for (const p of passages) if (p.tag) byTag.set(p.tag, p)
  const order: EvidencePassage[] = []
  for (const piece of answerPieces(answer)) {
    if (piece.kind !== "tag") continue
    const p = byTag.get(piece.n)
    if (p && !order.includes(p)) order.push(p)
  }
  for (const p of passages) if (p.tag == null && !order.includes(p)) order.push(p)
  const ids = new Set(order.map((p) => p.pid))
  const seen = new Set<string>()
  const links: PathStep[] = []
  const reachedFrom = new Map<string, PathStep>()
  for (const step of [...extra, ...order.flatMap((p) => p.path)]) {
    if (step.relation !== "REFERS_TO" || step.from_pid === step.to_pid) continue
    const key = `${step.from_pid}>${step.to_pid}`
    if (seen.has(key)) continue
    seen.add(key)
    if (ids.has(step.from_pid) && ids.has(step.to_pid)) links.push(step)
    else if (ids.has(step.to_pid) && !reachedFrom.has(step.to_pid)) reachedFrom.set(step.to_pid, step)
  }
  return { cited: order, byTag, links, reachedFrom }
}

/** Order cited rules so each citing rule comes right before the rule it cites. */
function threadOrder(ev: Evidence) {
  const out = new Map<string, PathStep[]>()
  const incoming = new Set<string>()
  for (const l of ev.links) {
    out.set(l.from_pid, [...(out.get(l.from_pid) ?? []), l])
    incoming.add(l.to_pid)
  }
  const byPid = new Map(ev.cited.map((p) => [p.pid, p]))
  const placed = new Set<string>()
  const rows: { passage: EvidencePassage; via?: PathStep; depth: number }[] = []
  const visit = (pid: string, depth: number, via?: PathStep) => {
    if (placed.has(pid)) return
    placed.add(pid)
    const passage = byPid.get(pid)
    if (!passage) return
    rows.push({ passage, via, depth })
    for (const l of out.get(pid) ?? []) visit(l.to_pid, depth + 1, l)
  }
  for (const p of ev.cited) if (!incoming.has(p.pid)) visit(p.pid, 0)
  for (const p of ev.cited) visit(p.pid, 0)
  return rows
}

function citationPhrase(step: PathStep) {
  const s = step as PathStep & { citation?: string }
  if (s.citation) return s.citation
  const ev = (s.evidence ?? "").replace(/\s+/g, " ").trim()
  if (ev.length < 40) return ev
  // A window of text: show the citation phrase inside it when there is one.
  const phrase = [...ev.matchAll(CITATION)].map((m) => m[0]).sort((a, b) => b.length - a.length)[0]
  return phrase ?? evidenceQuote(ev)
}

function walkedPhrases(passage: EvidencePassage, links: PathStep[]) {
  return links
    .filter((l) => l.from_pid === passage.pid)
    .map((l) => (l as PathStep & { citation?: string }).citation || l.evidence || "")
}

/** The answer, with each [P#] as a chip that previews the rule it cites. */
export function AnswerText({
  text,
  evidence,
  onFocusPassage,
  className,
}: {
  text: string
  evidence: Evidence
  onFocusPassage?: (pid: string) => void
  className?: string
}) {
  const paragraphs = text.split(/\n{2,}/)
  return (
    <div className={cn("flex flex-col gap-4 text-[1.08rem] leading-[1.68] text-pretty", className)}>
      {paragraphs.map((para, i) => (
        <p key={i}>
          {answerPieces(para).map((piece, j) => {
            if (piece.kind === "text") return <React.Fragment key={j}>{renderInline(piece.text)}</React.Fragment>
            const passage = evidence.byTag.get(piece.n)
            if (!passage) {
              return (
                <span key={j} className="mx-0.5 align-[0.08em] text-[0.72em] text-muted-foreground">
                  P{piece.n}
                </span>
              )
            }
            return <TagChip key={j} passage={passage} onFocus={onFocusPassage} />
          })}
        </p>
      ))}
    </div>
  )
}

function renderInline(text: string) {
  // The model writes plain prose; keep **bold** and "quotes" readable without a markdown parser.
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : part
  )
}

function TagChip({ passage, onFocus }: { passage: EvidencePassage; onFocus?: (pid: string) => void }) {
  const walked = passage.origin && passage.origin !== "seed"
  return (
    <HoverCard>
      <HoverCardTrigger
        delay={120}
        render={
          <button
            type="button"
            onClick={() => onFocus?.(passage.pid)}
            className={cn(
              "mx-[0.15em] inline-flex translate-y-[-0.1em] items-center rounded-[5px] border px-1.5 py-px align-middle text-[0.7rem] leading-[1.35] font-semibold tracking-[-0.01em] transition-colors",
              walked
                ? "border-thread/50 bg-thread-soft text-thread-ink hover:border-thread dark:text-thread"
                : "border-border bg-secondary text-secondary-foreground hover:border-primary/40"
            )}
          />
        }
      >
        {ruleLabel(passage.document_id, passage.passage_id)}
      </HoverCardTrigger>
      <HoverCardContent side="top" className="w-[min(26rem,88vw)] p-4">
        <div className="mb-2 flex items-baseline justify-between gap-3">
          <span className="font-semibold">{ruleLabel(passage.document_id, passage.passage_id)}</span>
          <span className="text-[0.78rem] text-muted-foreground">{originLabel(passage.origin)}</span>
        </div>
        <RuleText text={passage.quote} maxLines={6} className="text-[0.92rem]" />
      </HoverCardContent>
    </HoverCard>
  )
}

export function originLabel(origin: string) {
  if (!origin || origin === "seed") return "Found by search"
  if (origin === "REFERS_TO") return "Reached by following a citation"
  if (origin.startsWith("REFERS_TO")) return "Reached by following a citation"
  return `Reached through ${origin.toLowerCase().replace(/_/g, " ")}`
}

/** The cited rules as one thread: each citing rule, the phrase that cites, then the rule it cites. */
export function EvidenceTrail({
  evidence,
  focused,
  className,
}: {
  evidence: Evidence
  focused?: string | null
  className?: string
}) {
  const rows = threadOrder(evidence)
  const reduce = useReducedMotion()
  return (
    <ol className={cn("flex flex-col", className)}>
      {rows.map(({ passage, via }, i) => {
        const from = evidence.reachedFrom.get(passage.pid)
        return (
          <li key={passage.pid} id={`ev-${passage.pid}`} className="scroll-mt-24">
            {via && (
              <div className="relative flex h-14 items-center pl-7">
                <motion.span
                  aria-hidden
                  className="absolute top-0 left-[13px] w-[2px] rounded-full bg-thread"
                  initial={reduce ? false : { height: 0 }}
                  animate={{ height: "100%" }}
                  transition={{ duration: 0.5, delay: 0.25 + i * 0.12, ease: [0.22, 1, 0.36, 1] }}
                />
                <span className="flex items-center gap-1.5 text-[0.82rem] text-thread-ink dark:text-thread">
                  <CornerDownRightIcon className="size-3.5" aria-hidden />
                  cites it as <span className="font-semibold">“{citationPhrase(via)}”</span>
                </span>
              </div>
            )}
            {!via && i > 0 && <div className="h-4" />}
            <PassageSheet
              passage={passage}
              walked={walkedPhrases(passage, evidence.links)}
              highlighted={focused === passage.pid}
              note={
                from && !via ? (
                  <>
                    Reached from a rule that cites it as{" "}
                    <span className="font-medium text-thread-ink dark:text-thread">“{citationPhrase(from)}”</span>
                  </>
                ) : undefined
              }
              index={i}
            />
          </li>
        )
      })}
    </ol>
  )
}

export function PassageSheet({
  passage,
  walked = [],
  highlighted,
  note,
  index = 0,
  collapsedLines = 7,
  role,
}: {
  passage: EvidencePassage
  walked?: string[]
  highlighted?: boolean
  note?: React.ReactNode
  index?: number
  collapsedLines?: number
  /** Replaces the origin label, for example "The rule that cites". */
  role?: string
}) {
  const [open, setOpen] = React.useState(false)
  const reduce = useReducedMotion()
  const reached = passage.origin && passage.origin !== "seed"
  const lines = passage.quote.split(/\n+/).filter(Boolean).length
  const long = lines > collapsedLines || passage.quote.length > 700
  const doc = documentOf(passage.document_id)
  return (
    <motion.article
      initial={reduce ? false : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, delay: 0.08 * index, ease: [0.22, 1, 0.36, 1] }}
      className={cn(
        "relative rounded-[10px] border bg-card p-5 transition-[box-shadow,border-color] duration-300",
        reached ? "border-thread/45" : "border-border",
        highlighted && "border-thread shadow-[0_0_0_4px_var(--thread-soft)]"
      )}
    >
      <header className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <div className="flex items-baseline gap-2">
          {passage.tag != null && (
            <span className="figure text-[0.78rem] text-muted-foreground">P{passage.tag}</span>
          )}
          <Link
            to={`/rule/${passage.pid}`}
            className="group inline-flex items-center gap-1 font-semibold tracking-[-0.01em] hover:underline"
          >
            {ruleLabel(passage.document_id, passage.passage_id)}
            <ArrowUpRightIcon className="size-3.5 opacity-40 group-hover:opacity-100" aria-hidden />
          </Link>
        </div>
        <span className={cn("text-[0.8rem]", reached ? "text-thread-ink dark:text-thread" : "text-muted-foreground")}>
          {role ?? originLabel(passage.origin)}
        </span>
      </header>
      {doc && doc.short && <div className="-mt-2 mb-3 text-[0.8rem] text-muted-foreground">{doc.name}</div>}
      {note && <p className="mb-3 text-[0.84rem] text-muted-foreground">{note}</p>}
      <RuleText text={passage.quote} walked={walked} maxLines={open ? undefined : collapsedLines} />
      {long && (
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          className="mt-3 text-[0.84rem] font-medium text-primary hover:underline"
        >
          {open ? "Show less" : "Show the whole rule"}
        </button>
      )}
    </motion.article>
  )
}

/** A small map of the cited rules: who cites whom. */
export function EvidenceMap({ evidence, onSelect }: { evidence: Evidence; onSelect?: (pid: string) => void }) {
  const rows = threadOrder(evidence)
  if (rows.length === 0) return null
  const maxDepth = Math.max(...rows.map((r) => r.depth))
  const columns = maxDepth + 1
  const byDepth = new Map<number, typeof rows>()
  for (const r of rows) byDepth.set(r.depth, [...(byDepth.get(r.depth) ?? []), r])
  const tallest = Math.max(...[...byDepth.values()].map((c) => c.length))
  const W = 560
  const rowH = 46
  const H = Math.max(rowH * tallest + 16, 80)
  const colW = W / columns
  const pos = new Map<string, { x: number; y: number }>()
  for (const [depth, col] of byDepth) {
    col.forEach((r, i) => {
      const y = (H - col.length * rowH) / 2 + i * rowH + rowH / 2
      pos.set(r.passage.pid, { x: depth * colW + 12, y })
    })
  }
  const boxW = Math.min(colW - 40, 190)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="Which cited rules cite each other">
      {evidence.links.map((l) => {
        const a = pos.get(l.from_pid)
        const b = pos.get(l.to_pid)
        if (!a || !b) return null
        const x1 = a.x + boxW
        const x2 = b.x
        const mid = (x1 + x2) / 2
        return (
          <path
            key={`${l.from_pid}-${l.to_pid}`}
            d={x2 > x1 ? `M${x1},${a.y} C${mid},${a.y} ${mid},${b.y} ${x2},${b.y}` : `M${a.x + boxW / 2},${a.y + 14} L${b.x + boxW / 2},${b.y - 14}`}
            fill="none"
            stroke="var(--thread)"
            strokeWidth={1.6}
          />
        )
      })}
      {rows.map(({ passage }) => {
        const p = pos.get(passage.pid)!
        const reached = passage.origin && passage.origin !== "seed"
        return (
          <g
            key={passage.pid}
            transform={`translate(${p.x},${p.y - 15})`}
            className="cursor-pointer"
            onClick={() => onSelect?.(passage.pid)}
          >
            <rect
              width={boxW}
              height={30}
              rx={7}
              fill={reached ? "var(--thread-soft)" : "var(--card)"}
              stroke={reached ? "var(--thread)" : "var(--border)"}
            />
            <text x={10} y={19.5} fontSize={12.5} fontWeight={600} fill="currentColor">
              {truncate(ruleLabel(passage.document_id, passage.passage_id), Math.floor(boxW / 7.2))}
            </text>
          </g>
        )
      })}
    </svg>
  )
}

function truncate(s: string, n: number) {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s
}
