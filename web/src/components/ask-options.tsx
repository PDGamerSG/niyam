import * as React from "react"
import { Link } from "react-router"
import { HistoryIcon, RotateCcwIcon } from "lucide-react"

import bench from "@/data/benchmark.json"
import { EXAMPLES } from "@/lib/examples"
import { pct, RETRIEVERS } from "@/lib/rules"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Separator } from "@/components/ui/separator"
import { Switch } from "@/components/ui/switch"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

export const LANGUAGES = [
  { id: "auto", label: "Detect from the question" },
  { id: "en", label: "English" },
  { id: "hi", label: "Hindi" },
  { id: "ta", label: "Tamil" },
  { id: "bn", label: "Bengali" },
  { id: "mr", label: "Marathi" },
  { id: "te", label: "Telugu" },
  { id: "gu", label: "Gujarati" },
  { id: "kn", label: "Kannada" },
  { id: "ml", label: "Malayalam" },
]

export type AskSettings = {
  retriever: string
  language: string
  k: number
  showPaths: boolean
  checkExceptions: boolean
  /** Answer from the rule text in force on this date (YYYY-MM-DD). Empty when off. */
  asOf: string
}
export const DEFAULT_SETTINGS: AskSettings = {
  retriever: "graph_adaptive",
  language: "auto",
  k: 10,
  showPaths: true,
  checkExceptions: false,
  asOf: "",
}

/** Settings from the address, so a shared link asks the same way. */
export function settingsFromParams(params: URLSearchParams): AskSettings {
  const k = Number(params.get("k"))
  return {
    retriever: params.get("retriever") ?? DEFAULT_SETTINGS.retriever,
    language: params.get("language") ?? DEFAULT_SETTINGS.language,
    k: Number.isInteger(k) && k >= 1 && k <= 50 ? k : DEFAULT_SETTINGS.k,
    showPaths: params.get("paths") !== "off",
    checkExceptions: params.get("exceptions") === "on",
    asOf: /^\d{4}-\d{2}-\d{2}$/.test(params.get("as_of") ?? "") ? params.get("as_of")! : "",
  }
}

export function settingsToParams(question: string, s: AskSettings) {
  const next = new URLSearchParams({ question })
  if (s.retriever !== DEFAULT_SETTINGS.retriever) next.set("retriever", s.retriever)
  if (s.language !== DEFAULT_SETTINGS.language) next.set("language", s.language)
  if (s.k !== DEFAULT_SETTINGS.k) next.set("k", String(s.k))
  if (!s.showPaths) next.set("paths", "off")
  if (s.checkExceptions) next.set("exceptions", "on")
  if (s.asOf) next.set("as_of", s.asOf)
  return next
}

// Retrievers that start from vector search. Without the dense index the API seeds them with keywords.
const VECTOR_SEEDED = new Set(["vector", "hybrid", "graph_hybrid", "graph_hybrid_adaptive", "graph_hybrid_adaptive_vec"])

const sameSettings = (a: AskSettings, b: AskSettings) =>
  a.retriever === b.retriever &&
  a.language === b.language &&
  a.k === b.k &&
  a.showPaths === b.showPaths &&
  a.checkExceptions === b.checkExceptions &&
  a.asOf === b.asOf

// Share of test questions with both rules in the top 10, where the benchmark measured it.
const BOTH = Object.fromEntries(
  Object.entries(bench.pipelines as Record<string, { metrics: Record<string, number> }>).map(([id, p]) => [
    id,
    p.metrics["Both@10"],
  ])
)

const RECENT_KEY = "niyam-recent-questions"

export function readRecent(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(RECENT_KEY) ?? "[]")
    return Array.isArray(raw) ? raw.filter((q) => typeof q === "string").slice(0, 6) : []
  } catch {
    return []
  }
}

export function rememberQuestion(question: string) {
  try {
    const next = [question, ...readRecent().filter((q) => q !== question)].slice(0, 6)
    localStorage.setItem(RECENT_KEY, JSON.stringify(next))
    window.dispatchEvent(new Event("niyam:recent-changed"))
  } catch {
    /* storage blocked: no history */
  }
}

function useRecent() {
  const [recent, setRecent] = React.useState<string[]>(readRecent)
  React.useEffect(() => {
    const sync = () => setRecent(readRecent())
    window.addEventListener("niyam:recent-changed", sync)
    return () => window.removeEventListener("niyam:recent-changed", sync)
  }, [])
  return recent
}

function Heading({ children, id }: { children: React.ReactNode; id?: string }) {
  return (
    <h2 id={id} className="text-[0.84rem] font-semibold text-foreground">
      {children}
    </h2>
  )
}

/** Everything that changes how a question is asked, plus questions to start from. */
export function AskOptions({
  settings,
  onChange,
  applied,
  onApply,
  vectorReady,
  className,
}: {
  settings: AskSettings
  onChange: (s: AskSettings) => void
  /** False when the API reports no vector index. Undefined while unknown. */
  vectorReady?: boolean
  /** The settings the shown answer used. When they differ, offer to ask again. */
  applied?: AskSettings | null
  onApply?: () => void
  className?: string
}) {
  const recent = useRecent()
  const set = (patch: Partial<AskSettings>) => onChange({ ...settings, ...patch })
  const changed = applied && !sameSettings(applied, settings)

  return (
    <div className={cn("flex flex-col gap-6", className)}>
      <section aria-labelledby="opt-retriever" className="flex flex-col gap-2.5">
        <Heading id="opt-retriever">How to find rules</Heading>
        <RadioGroup
          value={settings.retriever}
          onValueChange={(v) => set({ retriever: String(v) })}
          aria-labelledby="opt-retriever"
          className="gap-1.5"
        >
          {RETRIEVERS.map((r) => {
            const both = BOTH[r.id]
            const graph = r.id.startsWith("graph")
            return (
              <label
                key={r.id}
                className={cn(
                  "flex cursor-pointer items-start gap-2.5 rounded-[10px] border px-3 py-2.5 transition-colors",
                  settings.retriever === r.id
                    ? "border-primary/50 bg-card shadow-[0_0_0_3px_rgb(38_50_125_/_0.06)]"
                    : "border-transparent hover:bg-card/70"
                )}
              >
                <RadioGroupItem value={r.id} className="mt-0.5" />
                <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="flex items-baseline justify-between gap-2">
                    <span className="text-[0.88rem] font-medium">{r.label}</span>
                    {both != null && (
                      <span
                        className={cn("figure text-[0.76rem]", graph ? "text-thread-ink dark:text-thread" : "text-muted-foreground")}
                        title="Test questions with both rules in the top 10"
                      >
                        {pct(both, 0)}
                      </span>
                    )}
                  </span>
                  <span className="text-[0.78rem] leading-snug text-muted-foreground">{r.detail}</span>
                  {vectorReady === false && VECTOR_SEEDED.has(r.id) && (
                    <span className="text-[0.74rem] leading-snug text-thread-ink dark:text-thread">
                      Runs with keyword seeds on this server
                    </span>
                  )}
                </span>
              </label>
            )
          })}
        </RadioGroup>
        <p className="text-[0.74rem] text-muted-foreground">
          The figure is the share of test questions with both rules in the top 10.
        </p>
      </section>

      <section aria-labelledby="opt-language" className="flex flex-col gap-2">
        <Heading id="opt-language">Answer language</Heading>
        <Select value={settings.language} onValueChange={(v) => v && set({ language: v })}>
          <SelectTrigger className="h-9 w-full" aria-labelledby="opt-language">
            <SelectValue>{(v: string) => LANGUAGES.find((l) => l.id === v)?.label ?? v}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectGroup>
              {LANGUAGES.map((l) => (
                <SelectItem key={l.id} value={l.id}>
                  {l.label}
                </SelectItem>
              ))}
            </SelectGroup>
          </SelectContent>
        </Select>
        <p className="text-[0.74rem] text-muted-foreground">Indian languages are translated with Sarvam. Rule text stays in English.</p>
      </section>

      <section aria-labelledby="opt-k" className="flex flex-col gap-2">
        <Heading id="opt-k">Rules to read</Heading>
        <ToggleGroup
          value={[String(settings.k)]}
          onValueChange={(v) => v[0] && set({ k: Number(v[0]) })}
          variant="outline"
          size="sm"
          aria-labelledby="opt-k"
          className="w-full"
        >
          {[5, 10, 20].map((k) => (
            <ToggleGroupItem key={k} value={String(k)} className="flex-1">
              {k}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <p className="text-[0.74rem] text-muted-foreground">More rules give the model more context and take longer.</p>
      </section>

      <label className="flex cursor-pointer items-start justify-between gap-3">
        <span className="flex flex-col gap-0.5">
          <span className="text-[0.84rem] font-semibold">Show citation paths to the model</span>
          <span className="text-[0.74rem] text-muted-foreground">Each rule it reads is labelled with how the walk reached it.</span>
        </span>
        <Switch checked={settings.showPaths} onCheckedChange={(v) => set({ showPaths: v })} className="mt-0.5" />
      </label>

      <label className="flex cursor-pointer items-start justify-between gap-3">
        <span className="flex flex-col gap-0.5">
          <span className="text-[0.84rem] font-semibold">Check for a missing exception</span>
          <span className="text-[0.74rem] text-muted-foreground">
            Before answering, look for one rule that limits a top result. It can replace the last rule
            read. Runs with the adaptive walk and 10 rules.
          </span>
        </span>
        <Switch
          checked={settings.checkExceptions}
          onCheckedChange={(v) => set({ checkExceptions: v })}
          className="mt-0.5"
        />
      </label>

      <div className="flex flex-col gap-2">
        <label className="flex cursor-pointer items-start justify-between gap-3">
          <span className="flex flex-col gap-0.5">
            <span className="text-[0.84rem] font-semibold">As of a date</span>
            <span className="text-[0.74rem] text-muted-foreground">
              Answer from the rule text in force on that date, using recorded amendments.
            </span>
          </span>
          <Switch
            checked={Boolean(settings.asOf)}
            onCheckedChange={(v) => set({ asOf: v ? new Date().toISOString().slice(0, 10) : "" })}
            className="mt-0.5"
          />
        </label>
        {settings.asOf && (
          <input
            type="date"
            value={settings.asOf}
            onChange={(e) => e.target.value && set({ asOf: e.target.value })}
            aria-label="Answer as of this date"
            className="h-9 rounded-lg border border-input bg-card px-2.5 text-[0.88rem]"
          />
        )}
      </div>

      {changed && onApply && (
        <Button onClick={onApply} variant="outline" className="w-full">
          <RotateCcwIcon data-icon="inline-start" />
          Ask again with these options
        </Button>
      )}

      <Separator />

      <section aria-labelledby="opt-examples" className="flex flex-col gap-1.5">
        <Heading id="opt-examples">Test questions</Heading>
        <p className="mb-1 text-[0.74rem] text-muted-foreground">Recorded answers. They open without the API.</p>
        <ul className="flex flex-col">
          {EXAMPLES.map((e) => (
            <li key={e.item_id}>
              <Link
                to={`/q?example=${e.item_id}`}
                className="block rounded-md px-2 py-1.5 text-[0.84rem] leading-snug text-muted-foreground transition-colors hover:bg-card hover:text-foreground"
              >
                {e.short}
              </Link>
            </li>
          ))}
        </ul>
      </section>

      {recent.length > 0 && (
        <section aria-labelledby="opt-recent" className="flex flex-col gap-1.5">
          <Heading id="opt-recent">Your recent questions</Heading>
          <ul className="flex flex-col">
            {recent.map((q) => (
              <li key={q}>
                <Link
                  to={`/q?${settingsToParams(q, settings).toString()}`}
                  className="flex items-start gap-2 rounded-md px-2 py-1.5 text-[0.84rem] leading-snug text-muted-foreground transition-colors hover:bg-card hover:text-foreground"
                >
                  <HistoryIcon className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                  <span className="line-clamp-2">{q}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
