import * as React from "react"
import { Link, useParams } from "react-router"
import { ArrowDownLeftIcon, ArrowUpRightIcon } from "lucide-react"

import { api, ApiError, type ImpactedRule, type LinkedPassage, type RuleVersion } from "@/lib/api"
import { documentOf, evidenceQuote, ruleLabel } from "@/lib/rules"
import { useResource } from "@/lib/use-resource"
import { cn } from "@/lib/utils"
import { Marked, RuleText } from "@/components/rule-text"
import { SiteFooter, SiteHeader } from "@/components/site-chrome"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

export function RulePage() {
  const { pid = "" } = useParams()
  const passage = useResource(`p:${pid}`, () => api.passage(pid))
  const refs = useResource(`r:${pid}`, () => api.references(pid))
  const doc = documentOf(passage.data?.document_id)
  const walked = refs.data?.references.map((r) => r.evidence).filter(Boolean) ?? []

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
              {passage.data && <History pid={pid} current={passage.data.text} />}
            </article>
            <aside className="flex min-w-0 flex-col gap-4 lg:pt-[5.4rem]">
              <Tabs defaultValue="cites">
                <TabsList>
                  <TabsTrigger value="cites">
                    Cites {refs.data && <span className="figure text-muted-foreground">{refs.data.references.length}</span>}
                  </TabsTrigger>
                  <TabsTrigger value="cited">Cited by</TabsTrigger>
                </TabsList>
                <TabsContent value="cites" className="pt-4">
                  <References state={refs} />
                </TabsContent>
                <TabsContent value="cited" className="pt-4">
                  <Impact pid={pid} />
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

function References({ state }: { state: ReturnType<typeof useResource<{ references: LinkedPassage[] }>> }) {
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
          pid={r.pid}
          documentId={r.document_id}
          passageId={r.passage_id}
          text={r.text}
          note={r.evidence ? <>Cited as <Marked text={`“${evidenceQuote(r.evidence)}”`} walked={[r.evidence]} /></> : null}
          icon="out"
        />
      ))}
    </ul>
  )
}

function Impact({ pid }: { pid: string }) {
  const [hops, setHops] = React.useState<1 | 2>(1)
  const state = useResource(`i:${pid}:${hops}`, () => api.impact(pid, hops))
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[0.9rem] text-muted-foreground">Rules to review if this one changes.</p>
        <ToggleGroup
          value={[String(hops)]}
          onValueChange={(v) => v[0] && setHops(Number(v[0]) as 1 | 2)}
          variant="outline"
          size="sm"
          aria-label="How far to look"
        >
          <ToggleGroupItem value="1">Direct</ToggleGroupItem>
          <ToggleGroupItem value="2">Two steps</ToggleGroupItem>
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
        <ul className={cn("flex flex-col gap-3", state.loading && "opacity-60")}>
          {state.data.map((r: ImpactedRule) => (
            <LinkedRule
              key={r.pid}
              pid={r.pid}
              documentId={r.document_id}
              passageId={r.passage_id}
              text={r.text}
              note={r.hops > 1 ? "Through one other rule" : r.path[0]?.evidence ? <>Cites it as <Marked text={`“${evidenceQuote(r.path[0].evidence)}”`} walked={[r.path[0].evidence]} /></> : null}
              icon="in"
            />
          ))}
        </ul>
      )}
    </div>
  )
}

function LinkedRule({
  pid,
  documentId,
  passageId,
  text,
  note,
  icon,
}: {
  pid: string
  documentId: number | null
  passageId: string
  text: string
  note: React.ReactNode
  icon: "in" | "out"
}) {
  const Icon = icon === "out" ? ArrowUpRightIcon : ArrowDownLeftIcon
  return (
    <li>
      <Link to={`/rule/${pid}`} className="group block rounded-[10px] border border-border bg-card p-4 transition-colors hover:border-primary/40">
        <div className="mb-1.5 flex items-center justify-between gap-3">
          <span className="font-semibold group-hover:underline">{ruleLabel(documentId, passageId)}</span>
          <Icon className="size-4 text-muted-foreground" aria-hidden />
        </div>
        {note && <p className="mb-2 text-[0.84rem] text-muted-foreground">{note}</p>}
        <p className="line-clamp-3 font-serif text-[0.94rem] leading-relaxed text-foreground/85">{text}</p>
      </Link>
    </li>
  )
}

function History({ pid, current }: { pid: string; current: string }) {
  const history = useResource(`h:${pid}`, () => api.history(pid))
  const [date, setDate] = React.useState("")
  const asOf = useResource(date ? `a:${pid}:${date}` : null, () => api.asOf(pid, date))
  const versions = history.data?.versions ?? []
  const amended = versions.some((v) => v.recorded)

  return (
    <section aria-labelledby="history" className="flex flex-col gap-4 pt-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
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
        <label className="flex items-center gap-2 text-[0.88rem]">
          <span className="text-muted-foreground">In force on</span>
          <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="h-8 w-40" />
        </label>
      </div>
      {date && (
        <div className="rounded-[10px] border border-border bg-card p-4">
          {asOf.error ? (
            <p className="text-[0.9rem] text-muted-foreground">
              {asOf.error.status === 404 ? `No text of this rule was in force on ${date}.` : asOf.error.message}
            </p>
          ) : asOf.data ? (
            <>
              <p className="mb-2 text-[0.86rem] text-muted-foreground">
                Version {asOf.data.version}, {asOf.data.source}
              </p>
              <RuleText text={asOf.data.text} />
            </>
          ) : (
            <Skeleton className="h-4 w-2/3" />
          )}
        </div>
      )}
      {history.error && <Unavailable error={history.error} what="rule history" compact />}
      {versions.length > 0 && (
        <ol className="flex flex-col">
          {versions.map((v) => (
            <Version key={v.version} v={v} changed={v.text !== current} />
          ))}
        </ol>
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
  const title = error.offline
    ? "The API is not running"
    : error.status === 404
      ? "Not found"
      : error.dependency
        ? `The ${error.dependency === "graph" ? "citation graph" : error.dependency} is not available`
        : `Could not load ${what}`
  const body = error.offline
    ? `Start it with make api to load ${what}.`
    : error.dependency === "graph"
      ? "Start HydraDB with make hydradb. Questions still work with keyword search."
      : error.message
  return (
    <Alert className={cn(!compact && "max-w-2xl")}>
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>{body}</AlertDescription>
    </Alert>
  )
}
