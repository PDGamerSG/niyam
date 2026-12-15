import { Link } from "react-router"
import { ListChecksIcon } from "lucide-react"

import type { Condition } from "@/lib/api"
import { conditionKey, type AnswerSupport, type ReviewChoice } from "@/lib/answer-support"
import { cn } from "@/lib/utils"
import { Badge } from "@/components/ui/badge"
import { Skeleton } from "@/components/ui/skeleton"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

export const CHOICE_LABEL: Record<ReviewChoice, string> = {
  unknown: "Still unknown",
  confirmed: "Confirmed",
  ruled_out: "Ruled out",
}

const DIRECTION_LABEL: Record<string, string> = {
  self: "In a cited rule",
  inside: "In a cited rule",
  same: "In a cited rule",
  outgoing: "In a rule the cited rule refers to",
  out: "In a rule the cited rule refers to",
  incoming: "In a rule that refers to the cited rule",
  in: "In a rule that refers to the cited rule",
}

export function directionLabel(direction: string) {
  return DIRECTION_LABEL[direction] ?? direction.replace(/_/g, " ")
}

/** The quote with its cue marked, exactly as the API returned it. */
function Quote({ c }: { c: Condition }) {
  const i = c.cue ? c.quote.toLowerCase().indexOf(c.cue.toLowerCase()) : -1
  if (i < 0) return <>“{c.quote}”</>
  return (
    <>
      “{c.quote.slice(0, i)}
      <mark className="cite-mark">{c.quote.slice(i, i + c.cue.length)}</mark>
      {c.quote.slice(i + c.cue.length)}”
    </>
  )
}

/**
 * Conditions and exceptions found by phrase in the cited rules and the rules next to them.
 * They are questions for the reviewer, not findings: each one can be marked confirmed,
 * ruled out or left unknown on this device.
 */
export function ConditionsChecklist({
  support,
  cited,
  extraPid,
  labels,
}: {
  support: AnswerSupport
  cited: Set<string>
  extraPid?: string | null
  labels: Map<string, string>
}) {
  const part = support.conditions
  if (part.hidden) return null
  const items = part.data?.items ?? []
  const decided = items.filter((c) => (support.choices[conditionKey(c)] ?? "unknown") !== "unknown").length

  return (
    <section aria-labelledby="conditions" className="flex flex-col gap-4 rounded-[14px] border border-border bg-card p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h3 id="conditions" className="flex items-center gap-2 font-semibold tracking-[-0.01em]">
            <ListChecksIcon className="size-4 text-primary" aria-hidden />
            Conditions to check
          </h3>
          <p className="text-[0.84rem] text-muted-foreground">
            Phrases such as “subject to” or “does not apply” in the cited rules and the rules next to them.
            They are suggestions for review, found by wording alone, not a full legal check.
          </p>
        </div>
        {items.length > 0 && (
          <span className="figure shrink-0 text-[0.8rem] text-muted-foreground">
            {decided} of {items.length} reviewed
          </span>
        )}
      </div>

      {part.loading ? (
        <div className="flex flex-col gap-2">
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-16 w-full" />
        </div>
      ) : part.error ? (
        <p className="text-[0.86rem] text-muted-foreground">Conditions could not be loaded. The answer above is unaffected.</p>
      ) : items.length === 0 ? (
        <p className="rounded-[10px] border border-dashed border-border px-4 py-4 text-[0.88rem] text-muted-foreground">
          No matching phrase found in the rules checked.
        </p>
      ) : (
        <ol className="flex flex-col divide-y divide-border">
          {items.map((c) => {
            const k = conditionKey(c)
            const choice = support.choices[k] ?? "unknown"
            const additional = extraPid && c.origin_pid === extraPid && !cited.has(extraPid)
            const fromCited = cited.has(c.source_pid)
            return (
              <li key={k} className="flex flex-col gap-2 py-3.5 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <Link to={`/rule/${c.source_pid}`} className="font-semibold hover:underline">
                    {c.rule_label || labels.get(c.source_pid) || "A rule"}
                  </Link>
                  <span className="text-[0.8rem] text-muted-foreground">{directionLabel(c.direction)}</span>
                  {!fromCited && <Badge variant="outline">Not cited by the answer</Badge>}
                  {additional && <Badge variant="outline">Additional context from the exception check</Badge>}
                </div>
                <p className="rule-text text-[0.94rem]">
                  <Quote c={c} />
                </p>
                {c.target_pid && (
                  <p className="text-[0.8rem] text-muted-foreground">
                    Points to{" "}
                    <Link to={`/rule/${c.target_pid}`} className="text-primary hover:underline">
                      {labels.get(c.target_pid) ?? "the linked rule"}
                    </Link>
                  </p>
                )}
                <ToggleGroup
                  value={[choice]}
                  onValueChange={(v) => v[0] && support.setChoice(k, v[0] as ReviewChoice)}
                  variant="outline"
                  size="sm"
                  aria-label={`Your review of this condition in ${c.rule_label}`}
                  className="flex-wrap"
                >
                  {(Object.keys(CHOICE_LABEL) as ReviewChoice[]).map((v) => (
                    <ToggleGroupItem
                      key={v}
                      value={v}
                      className={cn(
                        v === "confirmed" && "data-pressed:border-primary data-pressed:bg-primary data-pressed:text-primary-foreground",
                        v === "ruled_out" && "data-pressed:border-foreground/40 data-pressed:bg-secondary"
                      )}
                    >
                      {CHOICE_LABEL[v]}
                    </ToggleGroupItem>
                  ))}
                </ToggleGroup>
              </li>
            )
          })}
        </ol>
      )}

      {(part.data || support.omitted > 0) && (
        <p className="border-t border-border pt-3 text-[0.78rem] text-muted-foreground">
          {part.data && (
            <>
              Checked {part.data.checked} {part.data.checked === 1 ? "rule" : "rules"}
              {part.data.skipped > 0 && `, skipped ${part.data.skipped}`}.{" "}
            </>
          )}
          {support.omitted > 0 && `${support.omitted} cited ${support.omitted === 1 ? "rule was" : "rules were"} left out: the limit is 10. `}
          {part.data?.warnings.join(" ")} Your choices stay on this device and go into the memo.
        </p>
      )}
    </section>
  )
}
