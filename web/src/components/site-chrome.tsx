import * as React from "react"
import { Link, NavLink, useNavigate } from "react-router"
import { MoonIcon, SearchIcon, SunIcon } from "lucide-react"

import { api, type Health, type SearchHit } from "@/lib/api"
import { cn } from "@/lib/utils"
import { ruleLabel } from "@/lib/rules"
import { useTheme } from "@/components/theme-provider"
import { Button } from "@/components/ui/button"
import { Kbd } from "@/components/ui/kbd"
import { Popover, PopoverContent, PopoverDescription, PopoverHeader, PopoverTitle, PopoverTrigger } from "@/components/ui/popover"
import {
  CommandDialog,
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command"
import { Spinner } from "@/components/ui/spinner"
import { ApiKeyButton } from "@/components/api-key-dialog"

export function Wordmark({ className, tone = "ink" }: { className?: string; tone?: "ink" | "night" }) {
  return (
    <span className={cn("inline-flex items-baseline gap-2 select-none", className)}>
      <span
        className={cn(
          "text-[1.32rem] font-[680] tracking-[-0.04em]",
          tone === "night" ? "text-night-ink" : "text-foreground"
        )}
      >
        niyam
      </span>
      <span
        lang="hi"
        className={cn(
          "font-deva text-[1.05rem] leading-none",
          tone === "night" ? "text-thread" : "text-thread-ink dark:text-thread"
        )}
      >
        नियम
      </span>
    </span>
  )
}

const NAV = [
  { to: "/q", label: "Ask", short: "Ask" },
  { to: "/insight", label: "Insight", short: "Insight" },
  { to: "/review", label: "Review", short: "Review" },
  { to: "/history", label: "Rule changes", short: "Changes" },
  { to: "/benchmark", label: "Benchmark", short: "Results" },
]

export function SiteHeader({ overlay = false }: { overlay?: boolean }) {
  const [open, setOpen] = React.useState(false)
  const health = useHealth()
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault()
        setOpen((o) => !o)
      }
      if (e.key === "/" && !(e.target instanceof HTMLElement && e.target.closest("input,textarea,[contenteditable]"))) {
        e.preventDefault()
        setOpen(true)
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [])

  return (
    <header
      className={cn(
        "relative z-30 mx-auto flex h-16 w-full max-w-[1320px] items-center gap-6 px-4 sm:px-6",
        overlay && "text-night-ink"
      )}
    >
      <Link to="/" aria-label="Niyam home" className="rounded-md">
        <Wordmark tone={overlay ? "night" : "ink"} />
      </Link>
      <nav aria-label="Main" className="hidden items-center gap-1 md:flex">
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            className={({ isActive }) =>
              cn(
                "rounded-md px-3 py-1.5 text-[0.92rem] transition-colors",
                overlay
                  ? "text-night-ink/70 hover:text-night-ink"
                  : "text-muted-foreground hover:text-foreground",
                isActive && (overlay ? "text-night-ink" : "text-foreground")
              )
            }
          >
            {item.label}
          </NavLink>
        ))}
      </nav>
      <div className="ml-auto flex items-center gap-1.5">
        <button
          type="button"
          onClick={() => setOpen(true)}
          className={cn(
            "flex h-8 items-center gap-2 rounded-lg border px-2.5 text-[0.86rem] transition-colors",
            overlay
              ? "border-white/12 bg-white/5 text-night-ink/70 hover:bg-white/10"
              : "border-border bg-card text-muted-foreground hover:text-foreground"
          )}
        >
          <SearchIcon className="size-3.5" aria-hidden />
          <span className="hidden sm:inline">Find a rule</span>
          <Kbd className={cn("hidden sm:inline-flex", overlay && "bg-white/10 text-night-ink/70")}>⌘K</Kbd>
        </button>
        <ApiKeyButton
          overlay={overlay}
          protectedRoutes={health && health !== "offline" ? health.access?.write_routes_protected : undefined}
        />
        <HealthStatus overlay={overlay} health={health} />
        <ThemeToggle overlay={overlay} />
      </div>
      <SearchDialog open={open} onOpenChange={setOpen} />
      <nav aria-label="Main, small screens" className="fixed inset-x-3 bottom-3 z-40 flex justify-around rounded-xl border border-border bg-card/95 p-1 shadow-lg backdrop-blur md:hidden">
        {[{ to: "/", label: "Home" }, ...NAV.map((n) => ({ to: n.to, label: n.short }))].map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end
            className={({ isActive }) =>
              cn(
                "flex-1 rounded-lg px-2 py-2 text-center text-[0.82rem] text-muted-foreground",
                isActive && "bg-secondary text-foreground"
              )
            }
          >
            {item.label}
          </NavLink>
        ))}
      </nav>
    </header>
  )
}

function ThemeToggle({ overlay }: { overlay: boolean }) {
  const { theme, setTheme } = useTheme()
  const dark =
    theme === "dark" ||
    (theme === "system" && typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches)
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={dark ? "Use light theme" : "Use dark theme"}
      onClick={() => setTheme(dark ? "light" : "dark")}
      className={cn(overlay && "text-night-ink/70 hover:bg-white/10 hover:text-night-ink")}
    >
      {dark ? <SunIcon /> : <MoonIcon />}
    </Button>
  )
}

const PARTS: { key: keyof Pick<Health, "corpus" | "graph" | "llm" | "translator">; label: string; needed: string }[] = [
  { key: "corpus", label: "Regulation text", needed: "Needed for everything" },
  { key: "graph", label: "Citation graph (HydraDB)", needed: "Without it, questions use keyword search" },
  { key: "llm", label: "Answer model", needed: "Needed to answer questions" },
  { key: "translator", label: "Indian languages (Sarvam)", needed: "English works without it" },
]

export function useHealth() {
  const [health, setHealth] = React.useState<Health | null | "offline">(null)
  React.useEffect(() => {
    let live = true
    const load = () =>
      api
        .health()
        .then((h) => live && setHealth(h))
        .catch(() => live && setHealth("offline"))
    load()
    const id = window.setInterval(load, 30000)
    return () => {
      live = false
      window.clearInterval(id)
    }
  }, [])
  return health
}

function HealthStatus({ overlay, health }: { overlay: boolean; health: Health | null | "offline" }) {
  const state =
    health === null ? "checking" : health === "offline" ? "offline" : health.status === "ok" ? "ok" : "degraded"
  const label = {
    checking: "Checking the API",
    offline: "API offline",
    ok: "All parts running",
    degraded: "Some parts missing",
  }[state]
  return (
    <Popover>
      <PopoverTrigger
        render={
          <Button
            variant="ghost"
            size="icon"
            aria-label={label}
            className={cn(overlay && "hover:bg-white/10")}
          />
        }
      >
        <span
          className={cn(
            "size-2 rounded-full",
            state === "ok" && "bg-emerald-500",
            state === "degraded" && "bg-thread",
            state === "offline" && "bg-destructive",
            state === "checking" && "animate-pulse bg-muted-foreground"
          )}
        />
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80">
        <PopoverHeader>
          <PopoverTitle>{label}</PopoverTitle>
          <PopoverDescription>
            {health === "offline"
              ? "The web app could not reach the API. Start it with make api, on port 8080."
              : "What the API can use right now."}
          </PopoverDescription>
        </PopoverHeader>
        {health && health !== "offline" && (
          <ul className="flex flex-col gap-2.5 pt-1">
            {PARTS.map((part) => {
              const check = health[part.key]
              return (
                <li key={part.key} className="flex gap-2.5 text-[0.86rem]">
                  <span className={cn("mt-1.5 size-1.5 shrink-0 rounded-full", check.ok ? "bg-emerald-500" : "bg-thread")} />
                  <div className="min-w-0">
                    <div className="font-medium">{part.label}</div>
                    <div className="text-muted-foreground">{check.ok ? check.detail : part.needed}</div>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
        {health && health !== "offline" && (health.hydradb || health.access) && (
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 border-t border-border pt-3 text-[0.8rem]">
            {health.hydradb?.mean_query_ms != null && (
              <>
                <dt className="text-muted-foreground">HydraDB mean query</dt>
                <dd className="figure text-right">{health.hydradb.mean_query_ms.toFixed(1)} ms</dd>
              </>
            )}
            {health.hydradb?.query_timeouts != null && (
              <>
                <dt className="text-muted-foreground">Query timeouts</dt>
                <dd className="figure text-right">{health.hydradb.query_timeouts}</dd>
              </>
            )}
            {health.access && (
              <>
                <dt className="text-muted-foreground">Changes need a key</dt>
                <dd className="text-right">{health.access.write_routes_protected ? "Yes" : "No"}</dd>
                <dt className="text-muted-foreground">Questions a minute</dt>
                <dd className="figure text-right">{health.access.ask_per_minute || "No limit"}</dd>
              </>
            )}
          </dl>
        )}
      </PopoverContent>
    </Popover>
  )
}

function SearchDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const navigate = useNavigate()
  const [query, setQuery] = React.useState("")
  const [hits, setHits] = React.useState<SearchHit[]>([])
  const [state, setState] = React.useState<"idle" | "loading" | "error">("idle")
  const [message, setMessage] = React.useState("")

  const timer = React.useRef<number | undefined>(undefined)
  const pending = React.useRef<AbortController | null>(null)
  const change = (value: string) => {
    setQuery(value)
    window.clearTimeout(timer.current)
    pending.current?.abort()
    const text = value.trim()
    if (!text) {
      setHits([])
      setState("idle")
      return
    }
    const controller = new AbortController()
    pending.current = controller
    setState("loading")
    timer.current = window.setTimeout(() => {
      api
        .search(text, 10, controller.signal)
        .then((h) => {
          setHits(h)
          setState("idle")
        })
        .catch((e) => {
          if (controller.signal.aborted) return
          setMessage(e.message)
          setState("error")
        })
    }, 160)
  }

  const go = (path: string) => {
    onOpenChange(false)
    change("")
    navigate(path)
  }

  return (
    <CommandDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Find a rule"
      description="Search by rule number, such as COBS 19.17.2, or by words in the rule."
      className="sm:max-w-xl"
    >
      <Command shouldFilter={false}>
        <CommandInput
          value={query}
          onValueChange={change}
          placeholder="Rule number or words, such as COBS 19.17.2 or client money"
        />
        <CommandList className="max-h-[min(60vh,440px)]">
          {state === "loading" && hits.length === 0 && (
            <div className="flex items-center gap-2 px-4 py-6 text-sm text-muted-foreground">
              <Spinner /> Searching 13,015 rules
            </div>
          )}
          {state === "error" && <div className="px-4 py-6 text-sm text-muted-foreground">{message}</div>}
          {query.trim() && state === "idle" && <CommandEmpty>No rule matches. Try fewer words or a rule number.</CommandEmpty>}
          {!query.trim() && (
            <CommandGroup heading="Go to">
              <CommandItem onSelect={() => go("/q")}>Ask a question</CommandItem>
              <CommandItem onSelect={() => go("/review")}>Review citation links and obligations</CommandItem>
              <CommandItem onSelect={() => go("/benchmark")}>Benchmark results</CommandItem>
              <CommandItem onSelect={() => go("/history")}>Rule changes</CommandItem>
            </CommandGroup>
          )}
          {hits.length > 0 && (
            <CommandGroup heading={hits[0].match === "number" ? "Rules" : "Rules that mention it"}>
              {hits.map((hit) => (
                <CommandItem key={hit.pid} value={hit.pid} onSelect={() => go(`/rule/${hit.pid}`)} className="flex-col items-start gap-0.5 py-2.5">
                  <span className="font-medium">{ruleLabel(hit.document_id, hit.passage_id)}</span>
                  <span className="line-clamp-2 text-[0.82rem] text-muted-foreground">{hit.snippet}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          )}
        </CommandList>
      </Command>
    </CommandDialog>
  )
}

export function SiteFooter() {
  return (
    <footer className="mx-auto mt-24 w-full max-w-[1320px] px-4 pb-28 sm:px-6 md:pb-12">
      <div className="flex flex-col gap-8 border-t border-border pt-8 md:flex-row md:items-start md:justify-between">
        <div className="flex max-w-md flex-col gap-3">
          <Wordmark />
          <p className="text-[0.9rem] text-muted-foreground">
            Niyam is Hindi for rule. It answers compliance questions from the rule a search finds and
            the rules that rule cites.
          </p>
        </div>
        <div className="grid grid-cols-2 gap-x-12 gap-y-2 text-[0.9rem] sm:grid-cols-3">
          <Link className="text-muted-foreground hover:text-foreground" to="/q">Ask</Link>
          <Link className="text-muted-foreground hover:text-foreground" to="/benchmark">Benchmark</Link>
          <Link className="text-muted-foreground hover:text-foreground" to="/review">Review</Link>
          <Link className="text-muted-foreground hover:text-foreground" to="/insight">Insight</Link>
          <Link className="text-muted-foreground hover:text-foreground" to="/history">Rule changes</Link>
          <a className="text-muted-foreground hover:text-foreground" href="/api/docs">API reference</a>
          <a className="text-muted-foreground hover:text-foreground" href="https://github.com/hydra-db/hydradb">HydraDB</a>
          <a className="text-muted-foreground hover:text-foreground" href="https://huggingface.co/datasets/RegNLP/ObliQA-XRef">ObliQA-XRef</a>
        </div>
      </div>
      <p className="mt-8 max-w-3xl text-[0.8rem] text-muted-foreground">
        The ADGM regulations and the ObliQA-XRef benchmark belong to their owners. Answers are
        research output, not legal advice. Check the quoted rule before you rely on it.
      </p>
    </footer>
  )
}
