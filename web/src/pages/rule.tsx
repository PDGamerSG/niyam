import * as React from "react"
import { Link, useParams } from "react-router"
import { ArrowDownLeftIcon, ArrowUpRightIcon, ShieldCheckIcon, SparklesIcon } from "lucide-react"
import { toast } from "sonner"

import {
  api,
  ApiError,
  apiKey,
  describeError,
  type ImpactedRule,
  type LinkedPassage,
  type Obligation,
  type Passage,
  type RuleVersion,
} from "@/lib/api"
import { documentOf, evidenceQuote, ruleLabel } from "@/lib/rules"
import { useResource, type Resource } from "@/lib/use-resource"
import { cn } from "@/lib/utils"
import { ApplicabilityCard } from "@/components/applicability"
import { CitationLinkDialog, type LinkEnd } from "@/components/citation-link"
import { ImpactReportButton } from "@/components/impact-report"
import { Marked, RuleText } from "@/components/rule-text"
import { SiteFooter, SiteHeader } from "@/components/site-chrome"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

export function RulePage() {
  const { pid = "" } = useParams()
  const passage = useResource(`p:${pid}`, () => api.passage(pid))
  const refs = useResource(`r:${pid}`, () => api.references(pid))
  const doc = documentOf(passage.data?.document_id)
  const walked = refs.data?.references.map((r) => r.evidence).filter(Boolean) ?? []
  const self: LinkEnd | null = passage.data
    ? { pid, document_id: passage.data.document_id, passage_id: passage.data.passage_id }
    : null

  return (
    <>
      <SiteHeader />
      <main id="main" className="mx-auto w-full max-w-[1320px] px-4 pt-6 sm:px-6 sm:pt-10">
        {passage.error ? (
          <Unavailable error={passage.error} what="this rule" />
        ) : (
          <div className="grid gap-12 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
            <article className="flex min-w-0 flex-col gap-6">
              <div className="flex flex-col gap-2">
                {doc ? <p className="text-[0.9rem] text-muted-foreground">{doc.name}</p> : <Skeleton className="h-4 w-48" />}
                {passage.data ? (
                  <h1 className="heading text-[clamp(2rem,4vw,3.1rem)]">{ruleLabel(passage.data.document_id, passage.data.passage_id)}</h1>
                ) : (
                  <Skeleton className="h-10 w-64" />
                )}
                {passage.data && (
                  <div className="pt-2">
                    <ImpactReportButton pid={pid} label={ruleLabel(passage.data.document_id, passage.data.passage_id)} />
                  </div>
                )}
              </div>
              <div className="rounded-[14px] border border-border bg-card p-6 sm:p-8">
                {passage.data ? (
                  <RuleText text={passage.data.text} walked={walked} className="text-[1.08rem]" />
                ) : (
                  <div className="flex flex-col gap-3">
                    {[100, 94, 98, 70].map((w, i) => (
                      <Skeleton key={i} className="h-4" style={{ width: `${w}%` }} />
                    ))}
                  </div>
                )}
              </div>
              {passage.data && <History pid={pid} current={passage.data} />}
            </article>
            <aside className="flex min-w-0 flex-col gap-6 lg:pt-[5.4rem]">
              {passage.data && <ApplicabilityCard pid={pid} />}
              <Tabs defaultValue="cites">
                <TabsList>
                  <TabsTrigger value="cites">
                    Cites {refs.data && <span className="figure text-muted-foreground">{refs.data.references.length}</span>}
                  </TabsTrigger>
                  <TabsTrigger value="cited">Cited by</TabsTrigger>
                  <TabsTrigger value="duties">Obligations</TabsTrigger>
                </TabsList>
                <TabsContent value="cites" className="pt-4">
                  <References state={refs} self={self} />
                </TabsContent>
                <TabsContent value="cited" className="pt-4">
                  <CitedBy pid={pid} self={self} />
                </TabsContent>
                <TabsContent value="duties" className="pt-4">
                  <Obligations pid={pid} />
                </TabsContent>
              </Tabs>
            </aside>
          </div>
        )}
      </main>
      <SiteFooter />
    </>
  )
}

function References({ state, self }: { state: Resource<{ references: LinkedPassage[] }>; self: LinkEnd | null }) {
  if (state.error) return <Unavailable error={state.error} what="the rules this one cites" compact />
  if (!state.data) return <ListSkeleton />
  if (state.data.references.length === 0)
    return (
      <Empty className="border border-dashed">
        <EmptyHeader>
          <EmptyTitle>This rule cites no other rule</EmptyTitle>
          <EmptyDescription>It can be read on its own. Check Cited by to see the rules that depend on it.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  return (
    <ul className="flex flex-col gap-3">
      {state.data.references.map((r) => (
        <LinkedRule
          key={r.pid}
          rule={r}
          note={r.evidence ? <>Cited as <Marked text={`“${evidenceQuote(r.evidence)}”`} walked={[r.evidence]} /></> : null}
          icon="out"
          link={self ? { from: self, to: r } : undefined}
        />
      ))}
    </ul>
  )
}

/** Rules that depend on this one, through up to three citations. */
function CitedBy({ pid, self }: { pid: string; self: LinkEnd | null }) {
  const [hops, setHops] = React.useState<1 | 2 | 3>(1)
  // HydraDB walks up to three hops. Where that route is missing, the impact route reads two.
  const state = useResource(`d:${pid}:${hops}`, () =>
    api.dependents(pid, hops).catch((error) => {
      if (error instanceof ApiError && error.status === 404 && !error.dependency && hops < 3)
        return api.impact(pid, hops as 1 | 2)
      throw error
    })
  )
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[0.9rem] text-muted-foreground">Rules to review if this one changes.</p>
        <ToggleGroup
          value={[String(hops)]}
          onValueChange={(v) => v[0] && setHops(Number(v[0]) as 1 | 2 | 3)}
          variant="outline"
          size="sm"
          aria-label="How many citations away"
        >
          <ToggleGroupItem value="1">Direct</ToggleGroupItem>
          <ToggleGroupItem value="2">2 steps</ToggleGroupItem>
          <ToggleGroupItem value="3">3 steps</ToggleGroupItem>
        </ToggleGroup>
      </div>
      {state.error ? (
        <Unavailable error={state.error} what="the rules that cite this one" compact />
      ) : !state.data ? (
        <ListSkeleton />
      ) : state.data.length === 0 ? (
        <Empty className="border border-dashed">
          <EmptyHeader>
            <EmptyTitle>No rule cites this one</EmptyTitle>
            <EmptyDescription>A change here does not reach other rules through a citation.</EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        <>
          <p className="figure text-[0.86rem] text-muted-foreground">
            {state.data.length} {state.data.length === 1 ? "rule" : "rules"}
            {hops > 1 && `, ${state.data.filter((r) => r.hops === 1).length} of them directly`}
          </p>
          <ul className={cn("flex flex-col gap-3", state.loading && "opacity-60")}>
            {state.data.map((r: ImpactedRule) => (
              <LinkedRule
                key={r.pid}
                rule={r}
                note={
                  r.hops > 1 ? (
                    `Through ${r.hops - 1} other ${r.hops === 2 ? "rule" : "rules"}`
                  ) : r.path[0]?.evidence ? (
                    <>
                      Cites it as <Marked text={`“${evidenceQuote(r.path[0].evidence)}”`} walked={[r.path[0].evidence]} />
                    </>
                  ) : null
                }
                icon="in"
                link={self && r.hops === 1 ? { from: r, to: self } : undefined}
              />
            ))}
          </ul>
        </>
      )}
    </div>
  )
}

function LinkedRule({
  rule,
  note,
  icon,
  link,
}: {
  rule: { pid: string; document_id: number | null; passage_id: string; text: string }
  note: React.ReactNode
  icon: "in" | "out"
  link?: { from: LinkEnd; to: LinkEnd }
}) {
  const [open, setOpen] = React.useState(false)
  const Icon = icon === "out" ? ArrowUpRightIcon : ArrowDownLeftIcon
  return (
    <li className="rounded-[10px] border border-border bg-card p-4 transition-colors hover:border-primary/40">
      <div className="mb-1.5 flex items-center justify-between gap-3">
        <Link to={`/rule/${rule.pid}`} className="inline-flex items-center gap-1.5 font-semibold hover:underline">
          {ruleLabel(rule.document_id, rule.passage_id)}
          <Icon className="size-3.5 text-muted-foreground" aria-hidden />
        </Link>
        {link && (
          <Button variant="ghost" size="xs" onClick={() => setOpen(true)}>
            <ShieldCheckIcon data-icon="inline-start" />
            Check link
          </Button>
        )}
      </div>
      {note && <p className="mb-2 text-[0.84rem] text-muted-foreground">{note}</p>}
      <p className="line-clamp-3 font-serif text-[0.94rem] leading-relaxed text-foreground/85">{rule.text}</p>
      {link && <CitationLinkDialog from={link.from} to={link.to} open={open} onOpenChange={setOpen} />}
    </li>
  )
}

const MODALITY: Record<Obligation["modality"], string> = {
  must: "Must",
  "must not": "Must not",
  may: "May",
  should: "Should",
}

/** Each duty in the rule as a record: who, must do what, when, under what condition. */
function Obligations({ pid }: { pid: string }) {
  const stored = useResource(`o:${pid}`, () => api.obligations(pid))
  const [extracted, setExtracted] = React.useState<Obligation[] | null>(null)
  const [busy, setBusy] = React.useState(false)
  const list = extracted ?? stored.data?.obligations ?? []

  const extract = async () => {
    setBusy(true)
    try {
      const result = await api.extractObligations(pid)
      setExtracted(result.obligations)
      toast.success(
        result.obligations.length
          ? `${result.obligations.length} ${result.obligations.length === 1 ? "obligation" : "obligations"} recorded`
          : "No obligation found in this rule",
        { description: result.rejected.length ? `${result.rejected.length} candidate records failed the quote check.` : undefined }
      )
    } catch (error) {
      const err = error instanceof ApiError ? error : new ApiError(0, String(error))
      const { title, body } = describeError(err, "obligations")
      toast.error(title, {
        description: body,
        action: err.needsKey ? { label: apiKey.get() ? "Change key" : "Add key", onClick: () => apiKey.prompt() } : undefined,
      })
    } finally {
      setBusy(false)
    }
  }

  if (stored.error) return <Unavailable error={stored.error} what="obligations" compact />
  if (!stored.data && !extracted) return <ListSkeleton />
  if (list.length === 0)
    return (
      <Empty className="border border-dashed">
        <EmptyHeader>
          <EmptyTitle>No obligations recorded yet</EmptyTitle>
          <EmptyDescription>
            Extract them to list each duty in this rule: who must act, what they must do, and by when.
            Each record quotes the rule; a record whose quote is not in the text is dropped.
          </EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button onClick={extract} disabled={busy}>
            {busy ? <Spinner data-icon="inline-start" /> : <SparklesIcon data-icon="inline-start" />}
            {busy ? "Reading the rule" : "Extract obligations"}
          </Button>
          {busy && <p className="text-[0.82rem] text-muted-foreground">This calls the model and can take ten seconds or more.</p>}
        </EmptyContent>
      </Empty>
    )
  return (
    <ul className="flex flex-col gap-3">
      {list.map((o, i) => (
        <li key={o.id || i} className="rounded-[10px] border border-border bg-card p-4">
          <div className="mb-2 flex flex-wrap items-baseline gap-x-2 gap-y-1">
            <span className="font-semibold">{o.actor || "Unnamed party"}</span>
            <Badge variant={o.modality === "must not" ? "destructive" : o.modality === "must" ? "default" : "outline"}>
              {MODALITY[o.modality]}
            </Badge>
            <span>{o.action}</span>
          </div>
          {(o.condition || o.deadline) && (
            <dl className="mb-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-[0.86rem]">
              {o.deadline && (
                <>
                  <dt className="text-muted-foreground">By</dt>
                  <dd>{o.deadline}</dd>
                </>
              )}
              {o.condition && (
                <>
                  <dt className="text-muted-foreground">When</dt>
                  <dd>{o.condition}</dd>
                </>
              )}
            </dl>
          )}
          <p className="font-serif text-[0.9rem] text-muted-foreground">“{o.quote}”</p>
        </li>
      ))}
    </ul>
  )
}

function History({ pid, current }: { pid: string; current: Passage }) {
  const history = useResource(`h:${pid}`, () => api.history(pid))
  const timeline = useResource(`t:${pid}`, () => api.timeline(pid))
  const [effective, setEffective] = React.useState("")
  const [knownAt, setKnownAt] = React.useState("")
  const replay = useResource(effective ? `rp:${pid}:${effective}:${knownAt}` : null, () =>
    api.replay(pid, effective, knownAt || undefined)
  )
  const versions = history.data?.versions ?? []
  const amended = versions.some((v) => v.recorded)

  return (
    <section aria-labelledby="history" className="flex flex-col gap-5 pt-4">
      <div>
        <h2 id="history" className="text-[1.08rem] font-semibold tracking-[-0.012em]">
          Versions
        </h2>
        <p className="text-[0.9rem] text-muted-foreground">
          {history.error
            ? "Rule history is not available."
            : amended
              ? "Earlier text stays on record after an amendment."
              : "No amendment is recorded. This is the text from the corpus."}
        </p>
      </div>
      {history.error && <Unavailable error={history.error} what="rule history" compact />}
      {versions.length > 0 && (
        <ol className="flex flex-col">
          {versions.map((v) => (
            <Version key={v.version} v={v} changed={v.text !== current.text} />
          ))}
        </ol>
      )}

      <div className="flex flex-col gap-3 rounded-[14px] border border-border bg-card p-5">
        <div>
          <h3 className="font-semibold">Read the rule as of a date</h3>
          <p className="text-[0.88rem] text-muted-foreground">
            The text in force on a date. Add a second date to read it as it was known then, before
            later amendments were recorded.
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1.5 text-[0.84rem]">
            <span className="text-muted-foreground">In force on</span>
            <Input type="date" value={effective} onChange={(e) => setEffective(e.target.value)} className="h-9 w-44" />
          </label>
          <label className="flex flex-col gap-1.5 text-[0.84rem]">
            <span className="text-muted-foreground">As known on (optional)</span>
            <Input
              type="date"
              value={knownAt}
              onChange={(e) => setKnownAt(e.target.value)}
              disabled={!effective}
              className="h-9 w-44"
            />
          </label>
        </div>
        {effective &&
          (replay.error ? (
            <p className="text-[0.9rem] text-muted-foreground">{describeError(replay.error, "that date").body}</p>
          ) : !replay.data ? (
            <Skeleton className="h-16 w-full" />
          ) : replay.data.basis === "none" || !replay.data.version ? (
            <p className="text-[0.9rem] text-muted-foreground">No text of this rule was in force on {effective}.</p>
          ) : (
            <div className="flex flex-col gap-2 border-t border-border pt-3">
              <p className="text-[0.84rem] text-muted-foreground">
                Version {replay.data.version.version}
                {replay.data.basis === "corpus" ? ", the corpus text" : `, ${replay.data.version.source}`}
                {knownAt && replay.data.changed_since && (
                  <span className="text-thread-ink dark:text-thread">
                    . Amendments recorded after {knownAt} change the text for that date.
                  </span>
                )}
              </p>
              <RuleText text={replay.data.version.text} className="text-[0.98rem]" />
            </div>
          ))}
      </div>

      {timeline.data && timeline.data.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="font-semibold">What the graph recorded</h3>
          <ol className="flex flex-col gap-1.5 text-[0.86rem]">
            {timeline.data.map((t) => (
              <li key={`${t.record_id}-${t.at}`} className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-3">
                <span className="figure text-muted-foreground">{t.at.slice(0, 10)}</span>
                <span>
                  {t.change.replace(/_/g, " ")}
                  {t.version != null && `, version ${t.version}`}
                  {t.source && <span className="text-muted-foreground"> ({t.source})</span>}
                </span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  )
}

function Version({ v, changed }: { v: RuleVersion; changed: boolean }) {
  const from = v.effective_from.startsWith("1970") ? "From the start" : `From ${v.effective_from.slice(0, 10)}`
  const until = v.effective_until ? ` to ${v.effective_until.slice(0, 10)}` : ""
  return (
    <li className="relative border-l border-border py-3 pl-5">
      <span
        aria-hidden
        className={cn(
          "absolute top-[1.15rem] -left-[5px] size-[9px] rounded-full border-2 bg-background",
          v.status === "in_force" ? "border-thread bg-thread" : "border-muted-foreground"
        )}
      />
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="font-semibold">Version {v.version}</span>
        <Badge variant={v.status === "in_force" ? "default" : "outline"}>
          {v.status === "in_force" ? "In force" : v.status === "superseded" ? "Superseded" : "Scheduled"}
        </Badge>
        <span className="text-[0.86rem] text-muted-foreground">
          {from}
          {until}. {v.source}
        </span>
      </div>
      {changed && <p className="mt-2 line-clamp-3 font-serif text-[0.94rem] text-foreground/80">{v.text}</p>}
    </li>
  )
}

function ListSkeleton() {
  return (
    <div className="flex flex-col gap-3">
      {[0, 1, 2].map((i) => (
        <div key={i} className="flex flex-col gap-2 rounded-[10px] border border-border bg-card p-4">
          <Skeleton className="h-4 w-28" />
          <Skeleton className="h-3.5 w-full" />
          <Skeleton className="h-3.5 w-4/5" />
        </div>
      ))}
    </div>
  )
}

export function Unavailable({ error, what, compact }: { error: ApiError; what: string; compact?: boolean }) {
  const { title, body } = describeError(error, what)
  return (
    <Alert className={cn(!compact && "max-w-2xl")}>
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription className="flex flex-col items-start gap-2">
        <span>{body}</span>
        {error.needsKey && (
          <Button size="sm" variant="outline" onClick={() => apiKey.prompt()}>
            Add the API key
          </Button>
        )}
      </AlertDescription>
    </Alert>
  )
}
