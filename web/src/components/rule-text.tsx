import { cn } from "@/lib/utils"
import { markCitations, ruleLines } from "@/lib/rules"

type Props = {
  text: string
  /** Citation phrases the graph walked. They are marked in marigold; other citations are underlined. */
  walked?: string[]
  className?: string
  /** Show at most this many lines, then an ellipsis. */
  maxLines?: number
}

/** The text of a rule, set like a statute book: clauses hang, citations are marked. */
export function RuleText({ text, walked = [], className, maxLines }: Props) {
  const all = ruleLines(text)
  const lines = maxLines ? all.slice(0, maxLines) : all
  return (
    <div className={cn("rule-text flex flex-col gap-1.5", className)}>
      {lines.map((line, i) => (
        <p key={i} className={cn(line.clause && "flex gap-[0.6em]", line.clause && /^\(?[ivx]+\)$/i.test(line.marker) && "pl-[1.4em]")}>
          {line.marker && <span className="w-[1.9em] shrink-0 text-muted-foreground">{line.marker}</span>}
          <span className="min-w-0">
            <Marked text={line.text} walked={walked} />
            {maxLines && i === lines.length - 1 && all.length > lines.length && " …"}
          </span>
        </p>
      ))}
    </div>
  )
}

export function Marked({ text, walked = [] }: { text: string; walked?: string[] }) {
  return (
    <>
      {markCitations(text, walked).map((piece, i) =>
        !piece.cite ? (
          <span key={i}>{piece.text}</span>
        ) : piece.strong ? (
          <mark key={i} className="cite-mark" data-walked>
            {piece.text}
          </mark>
        ) : (
          <span key={i} className="underline decoration-foreground/25 decoration-dotted underline-offset-[3px]">
            {piece.text}
          </span>
        )
      )}
    </>
  )
}
