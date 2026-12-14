import * as React from "react"
import { Link } from "react-router"
import { ShieldCheckIcon } from "lucide-react"

import { api, passageRef, type CitationRecord, type Obligation, type QueueItem } from "@/lib/api"
import { DOCUMENTS, evidenceQuote, ruleLabel } from "@/lib/rules"
import { useResource } from "@/lib/use-resource"
import { cn } from "@/lib/utils"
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
          </TabsList>
          <TabsContent value="links" className="pt-6">
            <LinkQueue />
          </TabsContent>
          <TabsContent value="duties" className="pt-6">
            <Register />
          </TabsContent>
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
