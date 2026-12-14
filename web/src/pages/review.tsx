import * as React from "react"
import { Link } from "react-router"
import { DownloadIcon, ShieldCheckIcon } from "lucide-react"

import { api, passageRef, type CitationRecord, type Obligation, type QueueItem } from "@/lib/api"
import { DOCUMENTS, evidenceQuote, ruleLabel, ruleNumber } from "@/lib/rules"
import { useResource } from "@/lib/use-resource"
import { cn } from "@/lib/utils"
import { StaleBadge, VERDICT_LABEL, VerdictBadge } from "@/components/applicability"
import { CitationLinkDialog, StatusBadge, type LinkEnd } from "@/components/citation-link"
import { Marked } from "@/components/rule-text"
import { SiteFooter, SiteHeader } from "@/components/site-chrome"
import { Unavailable } from "@/pages/rule"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"

export function ReviewPage() {
  // The applicability tab appears once the API has the register route.
  const probe = useResource("appl-probe", () => api.applicabilityRegister({}))
  const hasRegister = Boolean(probe.data) || (probe.error ? probe.error.status !== 404 || Boolean(probe.error.dependency) : false)
  return (
    <>
      <SiteHeader />
      <main id="main" className="mx-auto w-full max-w-[1100px] px-4 pt-6 sm:px-6 sm:pt-10">
        <div className="mb-8 flex max-w-2xl flex-col gap-2">
          <h1 className="heading text-[clamp(1.8rem,3vw,2.4rem)]">Review</h1>
          <p className="text-muted-foreground">
            The citation graph is resolved from rule text, so some links are guesses. Check the
            uncertain ones, and read the duties extracted from the rules.
          </p>
        </div>
        <Tabs defaultValue="links">
          <TabsList>
            <TabsTrigger value="links">Uncertain links</TabsTrigger>
            <TabsTrigger value="duties">Obligations register</TabsTrigger>
            {hasRegister && <TabsTrigger value="applies">Applicability</TabsTrigger>}
          </TabsList>
          <TabsContent value="links" className="pt-6">
            <LinkQueue />
          </TabsContent>
          <TabsContent value="duties" className="pt-6">
            <Register />
          </TabsContent>
          {hasRegister && (
            <TabsContent value="applies" className="pt-6">
              <ApplicabilityRegisterView />
            </TabsContent>
          )}
        </Tabs>
      </main>
      <SiteFooter />
    </>
  )
}

const PAGE = 30
const MAX = 500 // the API returns at most 500 links per request

function LinkQueue() {
  const [limit, setLimit] = React.useState(PAGE)
  const queue = useResource(`queue:${limit}`, () => api.reviewQueue(limit), { keepPrevious: true })
  const [reviewed, setReviewed] = React.useState<Record<string, CitationRecord>>({})

  if (queue.error) return <Unavailable error={queue.error} what="the review queue" />
  if (!queue.data)
    return (
      <div className="flex flex-col gap-3">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-24 w-full rounded-[14px]" />
        ))}
      </div>
    )
  if (queue.data.items.length === 0)
    return (
      <Empty className="border border-dashed py-16">
        <EmptyHeader>
          <EmptyTitle>Every uncertain link has been reviewed</EmptyTitle>
          <EmptyDescription>New links appear here when the graph is rebuilt or a rule is amended.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  const { pending, items } = queue.data
  const more = items.length < Math.min(pending, MAX)
  return (
    <div className="flex flex-col gap-4">
      <p className="figure text-[0.9rem] text-muted-foreground">
        {pending.toLocaleString("en")} links wait for review, least certain first. Showing{" "}
        {items.length.toLocaleString("en")}.
      </p>
      <ol className="flex flex-col gap-3">
        {items.map((item) => (
          <QueueRow
            key={item.relation_id}
            item={item}
            record={reviewed[item.relation_id]}
            onReviewed={(r) => setReviewed((s) => ({ ...s, [item.relation_id]: r }))}
          />
        ))}
      </ol>
      {more && (
        <Button
          variant="outline"
          className="self-center"
          disabled={queue.loading}
          onClick={() => setLimit((l) => Math.min(l + PAGE, MAX))}
        >
          {queue.loading && <Spinner data-icon="inline-start" />}
          Show {Math.min(PAGE, Math.min(pending, MAX) - items.length)} more
        </Button>
      )}
      {!more && pending > items.length && (
        <p className="text-center text-[0.86rem] text-muted-foreground">
          The first {MAX} are listed. Review these, and the next ones move up.
        </p>
      )}
    </div>
  )
}

function QueueRow({
  item,
  record,
  onReviewed,
}: {
  item: QueueItem
  record?: CitationRecord
  onReviewed: (record: CitationRecord) => void
}) {
  const [open, setOpen] = React.useState(false)
  const ends = useResource(`ends:${item.from_pid}:${item.to_pid}`, () =>
    Promise.all([passageRef(item.from_pid), passageRef(item.to_pid)])
  )
  const [from, to]: [LinkEnd, LinkEnd] = ends.data ?? [
    { pid: item.from_pid, document_id: null, passage_id: "" },
    { pid: item.to_pid, document_id: null, passage_id: "" },
  ]
  const label = (end: LinkEnd) => (end.passage_id ? ruleLabel(end.document_id, end.passage_id) : "…")
  return (
    <li className={cn("rounded-[14px] border border-border bg-card p-5", record && "opacity-70")}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          <div className="flex flex-wrap items-baseline gap-x-2 font-semibold">
            <Link to={`/rule/${item.from_pid}`} className="hover:underline">
              {label(from)}
            </Link>
            <span className="font-normal text-muted-foreground">cites</span>
            <Link to={`/rule/${item.to_pid}`} className="hover:underline">
              {label(to)}
            </Link>
          </div>
          <p className="rule-text text-[0.94rem] text-muted-foreground">
            <Marked text={`“${evidenceQuote(item.context || item.citation)}”`} walked={[item.citation]} />
          </p>
        </div>
        <div className="flex items-center gap-3">
          {record ? (
            <StatusBadge status={record.status} />
          ) : (
            <span className="figure text-[0.84rem] text-muted-foreground">{Math.round(item.confidence * 100)}% sure</span>
          )}
          <Button size="sm" variant="outline" onClick={() => setOpen(true)}>
            <ShieldCheckIcon data-icon="inline-start" />
            Review
          </Button>
        </div>
      </div>
      <CitationLinkDialog from={from} to={to} open={open} onOpenChange={setOpen} onReviewed={onReviewed} />
    </li>
  )
}

const MODALITIES = [
  { id: "any", label: "Any duty" },
  { id: "must", label: "Must" },
  { id: "must not", label: "Must not" },
  { id: "should", label: "Should" },
  { id: "may", label: "May" },
]

function Register() {
  const [actor, setActor] = React.useState("")
  const [query, setQuery] = React.useState("")
  const [modality, setModality] = React.useState("any")
  const [document, setDocument] = React.useState("any")
  const register = useResource(`reg:${query}:${modality}:${document}`, () =>
    api.register({
      actor: query || undefined,
      modality: modality === "any" ? undefined : modality,
      document_id: document === "any" ? undefined : Number(document),
      limit: 100,
    })
  )
  return (
    <div className="flex flex-col gap-5">
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          setQuery(actor.trim())
        }}
      >
        <label className="flex flex-col gap-1.5 text-[0.84rem]">
          <span className="text-muted-foreground">Who must act</span>
          <Input value={actor} onChange={(e) => setActor(e.target.value)} placeholder="Authorised Person" className="h-9 w-56" />
        </label>
        <div className="flex flex-col gap-1.5 text-[0.84rem]">
          <span className="text-muted-foreground">Duty</span>
          <Select value={modality} onValueChange={(v) => v && setModality(v)}>
            <SelectTrigger className="h-9 w-36" aria-label="Duty">
              <SelectValue>{(v: string) => MODALITIES.find((m) => m.id === v)?.label ?? v}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                {MODALITIES.map((m) => (
                  <SelectItem key={m.id} value={m.id}>
                    {m.label}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5 text-[0.84rem]">
          <span className="text-muted-foreground">Rulebook</span>
          <Select value={document} onValueChange={(v) => v && setDocument(v)}>
            <SelectTrigger className="h-9 w-56" aria-label="Rulebook">
              <SelectValue>
                {(v: string) => (v === "any" ? "Every rulebook" : DOCUMENTS.find((d) => String(d.id) === v)?.name ?? v)}
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                <SelectItem value="any">Every rulebook</SelectItem>
                {DOCUMENTS.filter((d) => d.short && !d.short.startsWith("Doc ")).map((d) => (
                  <SelectItem key={d.id} value={String(d.id)}>
                    {d.name}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
        </div>
        <Button type="submit" variant="outline" className="h-9">
          Filter
        </Button>
      </form>

      {register.error ? (
        <Unavailable error={register.error} what="the obligations register" />
      ) : !register.data ? (
        <Skeleton className="h-32 w-full rounded-[14px]" />
      ) : register.data.obligations.length === 0 ? (
        <Empty className="border border-dashed py-14">
          <EmptyHeader>
            <EmptyTitle>No obligation matches</EmptyTitle>
            <EmptyDescription>
              Obligations are extracted one rule at a time. Open a rule, choose Obligations, then
              Extract obligations. They then appear here.
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        <ul className={cn("flex flex-col divide-y divide-border rounded-[14px] border border-border bg-card", register.loading && "opacity-60")}>
          {register.data.obligations.map((o: Obligation, i) => (
            <li key={o.id || i} className="grid gap-2 p-5 md:grid-cols-[12rem_minmax(0,1fr)]">
              <Link to={`/rule/${o.pid}`} className="font-semibold hover:underline">
                {ruleLabel(o.document_id, o.passage_id)}
              </Link>
              <div className="flex flex-col gap-1">
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <span className="font-medium">{o.actor}</span>
                  <Badge variant={o.modality === "must not" ? "destructive" : o.modality === "must" ? "default" : "outline"}>
                    {o.modality[0].toUpperCase() + o.modality.slice(1)}
                  </Badge>
                  <span>{o.action}</span>
                </div>
                {(o.deadline || o.condition) && (
                  <p className="text-[0.86rem] text-muted-foreground">
                    {[o.deadline && `By ${o.deadline}`, o.condition && `When ${o.condition}`].filter(Boolean).join(". ")}
                  </p>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}


const VERDICTS = [
  { id: "any", label: "Every verdict" },
  { id: "applies", label: VERDICT_LABEL.applies },
  { id: "partly", label: VERDICT_LABEL.partly },
  { id: "does_not_apply", label: VERDICT_LABEL.does_not_apply },
]

function ApplicabilityRegisterView() {
  const [verdict, setVerdict] = React.useState("any")
  const [reviewerInput, setReviewerInput] = React.useState("")
  const [reviewer, setReviewer] = React.useState("")
  const [document, setDocument] = React.useState("any")
  const reg = useResource(
    `appl-reg:${verdict}:${reviewer}:${document}`,
    () =>
      api.applicabilityRegister({
        verdict: verdict === "any" ? undefined : verdict,
        reviewer: reviewer || undefined,
        document: document === "any" ? undefined : document,
      }),
    { keepPrevious: true }
  )
  const counts = reg.data?.counts
  const stats: { label: string; value: number | undefined; tone?: string }[] = [
    { label: VERDICT_LABEL.applies, value: counts?.applies },
    { label: VERDICT_LABEL.partly, value: counts?.partly },
    { label: VERDICT_LABEL.does_not_apply, value: counts?.does_not_apply },
    { label: "Rule changed since", value: counts?.stale, tone: "text-thread-ink dark:text-thread" },
  ]
  return (
    <div className="flex flex-col gap-5">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {stats.map((s) => (
          <div key={s.label} className="rounded-[12px] border border-border bg-card px-4 py-3">
            <dt className="text-[0.8rem] text-muted-foreground">{s.label}</dt>
            <dd className={cn("figure text-[1.6rem] font-semibold tracking-[-0.02em]", s.tone)}>
              {s.value == null ? "–" : s.value.toLocaleString("en")}
            </dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5 text-[0.84rem]">
          <span className="text-muted-foreground">Verdict</span>
          <Select value={verdict} onValueChange={(v) => v && setVerdict(v)}>
            <SelectTrigger className="h-9 w-44" aria-label="Verdict">
              <SelectValue>{(v: string) => VERDICTS.find((x) => x.id === v)?.label ?? v}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                {VERDICTS.map((v) => (
                  <SelectItem key={v.id} value={v.id}>
                    {v.label}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
        </div>
        <form
          className="flex flex-col gap-1.5 text-[0.84rem]"
          onSubmit={(e) => {
            e.preventDefault()
            setReviewer(reviewerInput.trim())
          }}
        >
          <label htmlFor="reg-reviewer" className="text-muted-foreground">
            Reviewer
          </label>
          <Input
            id="reg-reviewer"
            value={reviewerInput}
            onChange={(e) => setReviewerInput(e.target.value)}
            onBlur={() => setReviewer(reviewerInput.trim())}
            placeholder="Any reviewer"
            className="h-9 w-44"
          />
        </form>
        <div className="flex flex-col gap-1.5 text-[0.84rem]">
          <span className="text-muted-foreground">Rulebook</span>
          <Select value={document} onValueChange={(v) => v && setDocument(v)}>
            <SelectTrigger className="h-9 w-56" aria-label="Rulebook">
              <SelectValue>
                {(v: string) => (v === "any" ? "Every rulebook" : DOCUMENTS.find((d) => d.short === v || String(d.id) === v)?.name ?? v)}
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                <SelectItem value="any">Every rulebook</SelectItem>
                {DOCUMENTS.filter((d) => d.short && !d.short.startsWith("Doc ")).map((d) => (
                  <SelectItem key={d.id} value={d.short}>
                    {d.name}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
        </div>
        <div className="ml-auto flex gap-2">
          <Button variant="outline" size="sm" nativeButton={false} render={<a href={api.applicabilityExportUrl("csv")} download />}>
            <DownloadIcon data-icon="inline-start" />
            CSV
          </Button>
          <Button variant="outline" size="sm" nativeButton={false} render={<a href={api.applicabilityExportUrl("markdown")} download />}>
            <DownloadIcon data-icon="inline-start" />
            Markdown
          </Button>
        </div>
      </div>

      {reg.error && !reg.data ? (
        <Unavailable error={reg.error} what="the applicability register" />
      ) : !reg.data ? (
        <Skeleton className="h-32 w-full rounded-[14px]" />
      ) : reg.data.items.length === 0 ? (
        <Empty className="border border-dashed py-14">
          <EmptyHeader>
            <EmptyTitle>No assessment matches</EmptyTitle>
            <EmptyDescription>
              Open a rule and answer "Applies to us?" to start the register. Each call keeps who made
              it, why, and whether the rule changed afterwards.
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        <ul className={cn("flex flex-col divide-y divide-border rounded-[14px] border border-border bg-card", reg.loading && "opacity-60")}>
          {reg.data.items.map((a) => {
            const doc = DOCUMENTS.find((d) => d.short === a.document || d.name === a.document)
            return (
              <li key={a.id} className="grid gap-2 p-5 md:grid-cols-[13rem_minmax(0,1fr)_auto]">
                <Link to={`/rule/${a.pid}`} className="font-semibold hover:underline">
                  {(doc?.short || a.document) + " " + ruleNumber(a.passage_id)}
                </Link>
                <div className="flex min-w-0 flex-col gap-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <VerdictBadge verdict={a.verdict} />
                    {a.stale && <StaleBadge />}
                  </div>
                  <p className="line-clamp-2 text-[0.88rem] text-muted-foreground">{a.rationale}</p>
                </div>
                <span className="text-[0.8rem] text-muted-foreground md:text-right">
                  {a.reviewer}
                  <br />
                  {a.made_at.slice(0, 10)}
                </span>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
