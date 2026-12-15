import * as React from "react"
import { CheckIcon, HistoryIcon, Undo2Icon } from "lucide-react"
import { toast } from "sonner"

import { api, ApiError, apiKey, describeError, type ApplicabilityVerdict, type Assessment } from "@/lib/api"
import { useResource } from "@/lib/use-resource"
import { cn } from "@/lib/utils"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { DemoBadge, isDemo } from "@/components/demo-badge"

export const VERDICT_LABEL: Record<ApplicabilityVerdict, string> = {
  applies: "Applies to us",
  does_not_apply: "Does not apply",
  partly: "Applies in part",
}

const STATUS_LABEL: Record<Assessment["status"], string> = {
  active: "Current",
  completed: "Replaced",
  reversed: "Withdrawn",
}

const REVIEWER_KEY = "niyam-reviewer"
function storedReviewer() {
  try {
    return localStorage.getItem(REVIEWER_KEY) ?? ""
  } catch {
    return ""
  }
}
function keepReviewer(name: string) {
  try {
    localStorage.setItem(REVIEWER_KEY, name)
  } catch {
    /* storage blocked */
  }
}

export function VerdictBadge({ verdict }: { verdict: ApplicabilityVerdict }) {
  return (
    <Badge variant={verdict === "applies" ? "default" : verdict === "partly" ? "secondary" : "outline"}>
      {VERDICT_LABEL[verdict]}
    </Badge>
  )
}

export function StaleBadge() {
  return (
    <Badge variant="outline" className="border-thread/60 text-thread-ink dark:text-thread" title="The rule changed after this assessment">
      Rule changed since
    </Badge>
  )
}

function fail(error: unknown, what: string) {
  const err = error instanceof ApiError ? error : new ApiError(0, String(error))
  const { title, body } = describeError(err, what)
  toast.error(title, {
    description: body,
    action: err.needsKey ? { label: apiKey.get() ? "Change key" : "Add key", onClick: () => apiKey.prompt() } : undefined,
  })
}

const date = (iso: string) => iso.replace("T", " ").slice(0, 16)

/**
 * Does this rule apply to the firm? The current assessment, a form to record a new one, and
 * the history. Hidden while the API has no applicability route.
 */
export function ApplicabilityCard({ pid }: { pid: string }) {
  const state = useResource(`appl:${pid}`, () => api.applicability(pid))
  const obligations = useResource(`appl-obl:${pid}`, () => api.obligations(pid))
  const [verdict, setVerdict] = React.useState<ApplicabilityVerdict | "">("")
  const [reviewer, setReviewer] = React.useState(storedReviewer)
  const [rationale, setRationale] = React.useState("")
  const [obligation, setObligation] = React.useState("none")
  const [busy, setBusy] = React.useState<"save" | "withdraw" | null>(null)
  const [editing, setEditing] = React.useState(false)
  const [withdrawing, setWithdrawing] = React.useState(false)
  const [reason, setReason] = React.useState("")
  const [showHistory, setShowHistory] = React.useState(false)

  if (state.error?.status === 404 && !state.error.dependency) return null
  if (state.error && !state.data) return null

  const current = state.data?.current ?? null
  const history = state.data?.history ?? []
  const stored = obligations.data?.obligations ?? []
  const formOpen = editing || (!current && !!state.data)

  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!verdict) return toast.error("Choose whether the rule applies.")
    if (!reviewer.trim()) return toast.error("Add your name as the reviewer.")
    if (!rationale.trim()) return toast.error("Say why, so the next reviewer can follow it.")
    setBusy("save")
    try {
      keepReviewer(reviewer.trim())
      await api.assess(pid, {
        verdict,
        reviewer: reviewer.trim(),
        rationale: rationale.trim(),
        ...(obligation !== "none" ? { obligation_id: obligation } : {}),
      })
      toast.success(`Recorded: ${VERDICT_LABEL[verdict]}`)
      setEditing(false)
      setVerdict("")
      setRationale("")
      setObligation("none")
      state.reload()
    } catch (error) {
      fail(error, "the assessment")
    } finally {
      setBusy(null)
    }
  }

  const withdraw = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!reviewer.trim() || !reason.trim()) return toast.error("Add your name and the reason for withdrawing.")
    setBusy("withdraw")
    try {
      keepReviewer(reviewer.trim())
      await api.withdrawAssessment(pid, { reviewer: reviewer.trim(), reason: reason.trim() })
      toast.success("Assessment withdrawn")
      setWithdrawing(false)
      setReason("")
      state.reload()
    } catch (error) {
      fail(error, "the withdrawal")
    } finally {
      setBusy(null)
    }
  }

  return (
    <section aria-labelledby="applies" className="flex flex-col gap-4 rounded-[14px] border border-border bg-card p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 id="applies" className="font-semibold tracking-[-0.01em]">
            Applies to us?
          </h2>
          <p className="text-[0.84rem] text-muted-foreground">The firm's own call on this rule, with who made it and why.</p>
        </div>
        {current && !formOpen && (
          <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
            Reassess
          </Button>
        )}
      </div>

      {!state.data ? (
        <Skeleton className="h-16 w-full" />
      ) : current && !formOpen ? (
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <VerdictBadge verdict={current.verdict} />
            {current.stale && <StaleBadge />}
            {isDemo(current.reviewer) && <DemoBadge />}
          </div>
          <p className="text-[0.9rem]">{current.rationale}</p>
          <p className="text-[0.8rem] text-muted-foreground">
            {current.reviewer}, {date(current.made_at)}
            {current.obligation_id && ", for one obligation of this rule"}
          </p>
          {current.stale && (
            <p className="text-[0.84rem] text-thread-ink dark:text-thread">
              The rule was amended after this call. Reassess it against the current text.
            </p>
          )}
          {!withdrawing ? (
            <button
              type="button"
              onClick={() => setWithdrawing(true)}
              className="inline-flex items-center gap-1 self-start text-[0.84rem] text-muted-foreground hover:text-foreground"
            >
              <Undo2Icon className="size-3.5" aria-hidden />
              Withdraw this assessment
            </button>
          ) : (
            <form onSubmit={withdraw} className="flex flex-col gap-2 border-t border-border pt-3">
              <FieldGroup className="gap-3">
                <Field>
                  <FieldLabel htmlFor="wd-reviewer">Reviewer</FieldLabel>
                  <Input id="wd-reviewer" value={reviewer} onChange={(e) => setReviewer(e.target.value)} />
                </Field>
                <Field>
                  <FieldLabel htmlFor="wd-reason">Reason</FieldLabel>
                  <Input id="wd-reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why it no longer holds" />
                </Field>
              </FieldGroup>
              <div className="flex justify-end gap-2">
                <Button type="button" variant="ghost" size="sm" onClick={() => setWithdrawing(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="outline" size="sm" disabled={busy !== null}>
                  {busy === "withdraw" && <Spinner data-icon="inline-start" />}
                  Withdraw
                </Button>
              </div>
            </form>
          )}
        </div>
      ) : (
        <form onSubmit={save} className="flex flex-col gap-3">
          <ToggleGroup
            value={verdict ? [verdict] : []}
            onValueChange={(v) => setVerdict((v[0] as ApplicabilityVerdict) ?? "")}
            variant="outline"
            aria-label="Does the rule apply"
            className="w-full flex-wrap"
          >
            {(Object.keys(VERDICT_LABEL) as ApplicabilityVerdict[]).map((v) => (
              <ToggleGroupItem
                key={v}
                value={v}
                className="flex-1 data-pressed:border-primary data-pressed:bg-primary data-pressed:text-primary-foreground"
              >
                {VERDICT_LABEL[v]}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <FieldGroup className="gap-3">
            <Field>
              <FieldLabel htmlFor="ap-rationale">Why</FieldLabel>
              <Textarea
                id="ap-rationale"
                rows={3}
                value={rationale}
                onChange={(e) => setRationale(e.target.value)}
                placeholder="For example: we hold no Client Accounts with Third Party Agents."
              />
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field>
                <FieldLabel htmlFor="ap-reviewer">Reviewer</FieldLabel>
                <Input id="ap-reviewer" value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="Your name" />
              </Field>
              {stored.length > 0 && (
                <Field>
                  <FieldLabel htmlFor="ap-obligation">For one obligation (optional)</FieldLabel>
                  <Select value={obligation} onValueChange={(v) => v && setObligation(v)}>
                    <SelectTrigger id="ap-obligation" className="w-full">
                      <SelectValue>
                        {(v: string) => (v === "none" ? "The whole rule" : stored.find((o) => o.id === v)?.action ?? v)}
                      </SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        <SelectItem value="none">The whole rule</SelectItem>
                        {stored
                          .filter((o) => o.id)
                          .map((o) => (
                            <SelectItem key={o.id} value={o.id}>
                              {o.actor} {o.modality} {o.action}
                            </SelectItem>
                          ))}
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>
              )}
            </div>
          </FieldGroup>
          <div className="flex justify-end gap-2">
            {current && (
              <Button type="button" variant="ghost" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            )}
            <Button type="submit" disabled={busy !== null}>
              {busy === "save" ? <Spinner data-icon="inline-start" /> : <CheckIcon data-icon="inline-start" />}
              Record assessment
            </Button>
          </div>
        </form>
      )}

      {history.length > (current ? 1 : 0) && (
        <div className="border-t border-border pt-3">
          <button
            type="button"
            onClick={() => setShowHistory((s) => !s)}
            className="inline-flex items-center gap-1.5 text-[0.84rem] font-medium text-primary hover:underline"
          >
            <HistoryIcon className="size-3.5" aria-hidden />
            {showHistory ? "Hide history" : `History (${history.length})`}
          </button>
          {showHistory && (
            <ol className="mt-3 flex flex-col">
              {history.map((a) => (
                <li key={a.id} className="relative border-l border-border py-2 pl-4">
                  <span
                    aria-hidden
                    className={cn(
                      "absolute top-3.5 -left-[4px] size-[7px] rounded-full",
                      a.status === "active" ? "bg-thread" : "bg-muted-foreground/50"
                    )}
                  />
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[0.86rem]">
                    <span className="font-medium">{VERDICT_LABEL[a.verdict]}</span>
                    <span className="text-muted-foreground">
                      {STATUS_LABEL[a.status]}, {a.reviewer}, {date(a.made_at)}
                    </span>
                    {a.stale && a.status === "active" && <StaleBadge />}
                    {isDemo(a.reviewer) && <DemoBadge />}
                  </div>
                  <p className="text-[0.84rem] text-muted-foreground">{a.rationale}</p>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </section>
  )
}
