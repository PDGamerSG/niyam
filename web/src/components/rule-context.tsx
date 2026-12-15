import { Link } from "react-router"
import { BookOpenIcon } from "lucide-react"

import type { AnswerSupport } from "@/lib/answer-support"
import { Badge } from "@/components/ui/badge"
import { Skeleton } from "@/components/ui/skeleton"

/**
 * Where each cited rule sits and how its terms are defined. Collapsed by default: definitions
 * help reading the rules but can have a narrower scope than the rule that uses the term.
 */
export function RuleContextPanel({
  support,
  cited,
  labels,
}: {
  support: AnswerSupport
  cited: Set<string>
  labels: Map<string, string>
}) {
  const part = support.context
  if (part.hidden) return null
  const rules = (part.data?.rules ?? []).filter((r) => r.parent || r.definitions.length)
  const termCount = rules.reduce((n, r) => n + r.definitions.length, 0)

  return (
    <details className="group rounded-[14px] border border-border bg-card p-5">
      <summary className="flex cursor-pointer items-start justify-between gap-3">
        <span className="flex flex-col gap-1">
          <span className="flex items-center gap-2 font-semibold tracking-[-0.01em]">
            <BookOpenIcon className="size-4 text-primary" aria-hidden />
            Context and definitions
          </span>
          <span className="text-[0.84rem] text-muted-foreground">
            {part.loading
              ? "Reading where the cited rules sit and how their terms are defined."
              : part.error
                ? "Context could not be loaded. The answer above is unaffected."
                : rules.length === 0
                  ? "No parent text or definition found for the cited rules."
                  : `${termCount} ${termCount === 1 ? "definition" : "definitions"} for terms the cited rules use, and where each rule sits.`}
          </span>
        </span>
        <span className="shrink-0 text-[0.8rem] text-primary group-open:hidden">Show</span>
        <span className="hidden shrink-0 text-[0.8rem] text-primary group-open:inline">Hide</span>
      </summary>

      <div className="mt-4 flex flex-col gap-5">
        {part.loading && <Skeleton className="h-20 w-full" />}
        {rules.map((r) => (
          <div key={r.pid} className="flex flex-col gap-2.5 border-t border-border pt-4 first:border-t-0 first:pt-0">
            <Link to={`/rule/${r.pid}`} className="font-semibold hover:underline">
              {labels.get(r.pid) ?? "Cited rule"}
            </Link>
            {r.parent && (
              <p className="text-[0.86rem] text-muted-foreground">
                Part of{" "}
                <Link to={`/rule/${r.parent.pid}`} className="font-medium text-foreground hover:underline">
                  {r.parent.label || "its parent"}
                </Link>
                {r.parent.excerpt && <span className="rule-text"> “{r.parent.excerpt}”</span>}
              </p>
            )}
            {r.definitions.length > 0 && (
              <ul className="flex flex-col gap-2.5">
                {r.definitions.map((d) => (
                  <li key={`${d.term}-${d.defining_pid}-${d.start}`} className="rounded-[10px] bg-secondary/50 px-3.5 py-2.5">
                    <div className="mb-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[0.86rem]">
                      <span className="font-semibold">{d.term}</span>
                      <Badge variant="outline">{d.source_kind === "glossary" ? "Glossary row" : "Definition in the graph"}</Badge>
                      <Link to={`/rule/${d.defining_pid}`} className="text-[0.8rem] text-primary hover:underline">
                        {d.book ? `${d.book}, ` : ""}
                        {labels.get(d.defining_pid) ?? "defining rule"}
                      </Link>
                      {cited.has(d.defining_pid) && <Badge variant="secondary">Cited by the answer</Badge>}
                    </div>
                    <p className="rule-text text-[0.9rem]">“{d.quote}”</p>
                    {d.scope_warning && (
                      <p className="mt-1 text-[0.8rem] text-thread-ink dark:text-thread">{d.scope_warning}</p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
        {part.data && (part.data.partial || part.data.warnings.length > 0) && (
          <p className="text-[0.78rem] text-muted-foreground">
            {part.data.partial && "Some results were cut short. "}
            {part.data.warnings.join(" ")}
          </p>
        )}
      </div>
    </details>
  )
}
