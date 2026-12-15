import * as React from "react"
import { Link } from "react-router"
import { CheckIcon, XIcon } from "lucide-react"
import { toast } from "sonner"

import { api, ApiError, apiKey, describeError, type CitationRecord } from "@/lib/api"
import { evidenceQuote, ruleLabel } from "@/lib/rules"
import { useResource } from "@/lib/use-resource"
import { Marked } from "@/components/rule-text"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import { DemoBadge, isDemo } from "@/components/demo-badge"

export type LinkEnd = { pid: string; document_id: number | null; passage_id: string }

const REVIEWER_STORAGE = "niyam-reviewer"

function storedReviewer() {
  try {
    return localStorage.getItem(REVIEWER_STORAGE) ?? ""
  } catch {
    return ""
  }
}

export function StatusBadge({ status }: { status: CitationRecord["status"] }) {
  if (status === "approved") return <Badge>Approved</Badge>
  if (status === "rejected") return <Badge variant="destructive">Rejected</Badge>
  return <Badge variant="outline">Not reviewed</Badge>
}

/** One citation link: the words that make it, how sure the resolver was, and its review trail. */
export function CitationLinkDialog({
  from,
  to,
  open,
  onOpenChange,
  onReviewed,
}: {
  from: LinkEnd
  to: LinkEnd
  open: boolean
  onOpenChange: (open: boolean) => void
  onReviewed?: (record: CitationRecord) => void
}) {
  const record = useResource(open ? `c:${from.pid}:${to.pid}` : null, () => api.citation(from.pid, to.pid))
  const [reviewer, setReviewer] = React.useState(storedReviewer)
  const [note, setNote] = React.useState("")
  const [busy, setBusy] = React.useState<"approve" | "reject" | null>(null)
  const [saved, setSaved] = React.useState<CitationRecord | null>(null)
  const data = saved ?? record.data

  const review = async (decision: "approve" | "reject") => {
    if (!reviewer.trim()) {
      toast.error("Add your name as the reviewer first.")
      return
    }
    setBusy(decision)
    try {
      try {
        localStorage.setItem(REVIEWER_STORAGE, reviewer.trim())
      } catch {
        /* storage blocked */
      }
      const updated = await api.review(from.pid, to.pid, { reviewer: reviewer.trim(), decision, note: note.trim() })
      setSaved(updated)
      setNote("")
      onReviewed?.(updated)
      toast.success(decision === "approve" ? "Link approved" : "Link rejected", {
        description: `${ruleLabel(from.document_id, from.passage_id)} to ${ruleLabel(to.document_id, to.passage_id)}`,
      })
    } catch (error) {
      const err = error instanceof ApiError ? error : new ApiError(0, String(error))
      const { title, body } = describeError(err, "the review")
      toast.error(title, {
        description: body,
        action: err.needsKey ? { label: apiKey.get() ? "Change key" : "Add key", onClick: () => apiKey.prompt() } : undefined,
      })
    } finally {
      setBusy(null)
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o)
        if (!o) setSaved(null)
      }}
    >
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>
            {ruleLabel(from.document_id, from.passage_id)} cites {ruleLabel(to.document_id, to.passage_id)}
          </DialogTitle>
          <DialogDescription>
            The link was resolved from the rule text. Approve it if it points at the right rule, or
            reject it if it does not.
          </DialogDescription>
        </DialogHeader>
        {record.error && !data ? (
          <p className="text-[0.9rem] text-muted-foreground">{describeError(record.error, "this link").body}</p>
        ) : !data ? (
          <div className="flex flex-col gap-2">
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="h-16 w-full" />
          </div>
        ) : (
          <div className="flex flex-col gap-5">
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-5 gap-y-2 text-[0.9rem]">
              <dt className="text-muted-foreground">Cited as</dt>
              <dd className="font-medium">“{data.citation || "a reference"}”</dd>
              <dt className="text-muted-foreground">Status</dt>
              <dd>
                <StatusBadge status={data.status} />
              </dd>
              <dt className="text-muted-foreground">Confidence</dt>
              <dd className="figure">
                {data.confidence == null ? "Not scored" : `${Math.round(data.confidence * 100)}%`}
                {data.confidence != null && data.confidence < 0.9 && (
                  <span className="text-muted-foreground"> (resolved by {data.resolver || "rule"}, worth a look)</span>
                )}
              </dd>
            </dl>
            {data.context && (
              <blockquote className="rule-text rounded-[10px] border border-border bg-muted/40 px-4 py-3 text-[0.94rem]">
                <Marked text={evidenceQuote(data.context)} walked={[data.citation]} />
              </blockquote>
            )}
            <div className="flex gap-4 text-[0.88rem]">
              <Link to={`/rule/${from.pid}`} className="text-primary hover:underline" onClick={() => onOpenChange(false)}>
                Open {ruleLabel(from.document_id, from.passage_id)}
              </Link>
              <Link to={`/rule/${to.pid}`} className="text-primary hover:underline" onClick={() => onOpenChange(false)}>
                Open {ruleLabel(to.document_id, to.passage_id)}
              </Link>
            </div>
            {data.reviews.length > 0 && (
              <section aria-label="Review trail" className="flex flex-col gap-2">
                <h3 className="text-[0.9rem] font-semibold">Review trail</h3>
                <ol className="flex flex-col gap-2">
                  {data.reviews.map((r) => (
                    <li key={r.decision_id} className="text-[0.86rem]">
                      {isDemo(r.reviewer) && <DemoBadge className="mr-1.5" />}
                      <span className="font-medium">{r.reviewer}</span>{" "}
                      {r.decision === "approve" ? "approved" : "rejected"} it on {r.at.slice(0, 10)}
                      {r.note && <span className="text-muted-foreground">: {r.note}</span>}
                    </li>
                  ))}
                </ol>
              </section>
            )}
            <FieldGroup className="border-t border-border pt-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field>
                  <FieldLabel htmlFor="reviewer">Reviewer</FieldLabel>
                  <Input id="reviewer" value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="Your name" />
                </Field>
                <Field>
                  <FieldLabel htmlFor="review-note">Note</FieldLabel>
                  <Input id="review-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional" />
                </Field>
              </div>
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => review("reject")} disabled={busy !== null}>
                  {busy === "reject" ? <Spinner data-icon="inline-start" /> : <XIcon data-icon="inline-start" />}
                  Reject link
                </Button>
                <Button onClick={() => review("approve")} disabled={busy !== null}>
                  {busy === "approve" ? <Spinner data-icon="inline-start" /> : <CheckIcon data-icon="inline-start" />}
                  Approve link
                </Button>
              </div>
            </FieldGroup>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
