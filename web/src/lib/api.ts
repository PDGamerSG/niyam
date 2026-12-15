// Typed client for the Niyam HTTP API (docs/API.md). Every route is reached under /api:
// Vite proxies it in development, and FastAPI strips the prefix in production.

export type PathStep = {
  from_pid: string
  relation: string
  to_pid: string
  evidence?: string
  citation?: string
}

export type CitedPassage = {
  pid: string
  document_id: number | null
  passage_id: string
  quote: string
  origin: string
  path: PathStep[]
  /** The answer cites this passage as [P<tag>]. */
  tag?: number | null
}

export type Usage = {
  input_tokens: number
  output_tokens: number
  cost_usd: number
  latency_ms: number
  calls: number
}

export type AskRequest = {
  question: string
  language?: string
  retriever?: string
  k?: number
  show_paths?: boolean
  /** Look for one limiting rule before answering. Off unless asked. */
  check_exceptions?: boolean
  /** Answer from the rule text in force on this date (YYYY-MM-DD). */
  as_of?: string
  known_at?: string
}

export type CitationCheck = {
  ok: boolean
  selfgraph_ok?: boolean
  unsupported_sentences: { sentence: string; cited: string[]; missing: string[] }[]
  unknown_citations: string[]
  uncited_sentences: string[]
  unsupported_figures: { figure: string; kind: string; sentence: string }[]
  /** "pass", "review" (backed, with notes worth a look) or "fail". Older responses omit it. */
  level?: "pass" | "review" | "fail"
  warnings?: { kind: "uncited" | "sources" | "name" | "example"; sentence: string; terms: string[] }[]
}

/** One rule the adaptive walk reached from a seed, and whether it earned a place. */
export type WalkDecision = {
  pid: string
  admitted: boolean
  reason: string
  chance: number
  /** The seed rule it was reached from. */
  via: string
  direction: "cited by the seed" | "cites the seed" | string
  /** The citing words on the edge. */
  citation: string
}

/** One HydraDB read made for an answer, in order. */
export type GraphRead = {
  label: string
  kind: string
  ms: number
  rows: number
  consistency: string | null
  bookmark: string | null
  correlation_id: string
}

export type Coverage = { missing_terms: string[]; note: string }

/** Which version of each cited rule an "as of" answer read. */
export type AsOfCheck = {
  as_of: string
  known_at?: string | null
  versions_used: {
    pid: string
    label: string
    version: number
    effective_from: string | null
    effective_to: string | null
    source: string
  }[]
  unchanged: number
  dropped: number | string[]
  note: string
}

/** A dry run: citations and defined terms found in pasted rule text. Nothing is stored. */
export type Extraction = {
  mentions: {
    citation: string
    start: number
    end: number
    resolved: boolean
    targets: { pid: string; label: string; quote: string; confidence: number; resolver: string }[]
    reason: string
  }[]
  defined_terms: { term: string; start: number; end: number; defined_here: boolean; defining_pids: string[] }[]
  counts: { mentions: number; resolved: number; unresolved: number }
  note: string
}

/** A: one limiting rule the API looked for before the answer was written. */
export type ExceptionCheck = {
  status: "added" | "already_supplied" | "not_run" | "none_found"
  anchor_pid?: string | null
  candidate_pid?: string | null
  reason: string
  supplied_tag?: number | null
  displaced_pid?: string | null
}

/** B: where a cited rule sits, and how its terms are defined. */
export type RuleContext = {
  rules: {
    pid: string
    parent: { pid: string; label: string; excerpt: string } | null
    definitions: {
      term: string
      source_kind: "graph" | "glossary"
      defining_pid: string
      book: string
      quote: string
      start: number
      end: number
      scope_warning?: string | null
    }[]
  }[]
  partial: boolean
  warnings: string[]
}

/** C: conditions and exceptions found in or next to the cited rules, each quoted exactly. */
export type Condition = {
  origin_pid: string
  source_pid: string
  rule_label: string
  direction: string
  cue: string
  quote: string
  start: number
  end: number
  target_pid?: string | null
}

export type Conditions = {
  items: Condition[]
  checked: number
  skipped: number
  warnings: string[]
}

export type AskResponse = {
  answer: string
  language: string
  answer_english: string
  cited: CitedPassage[]
  paths: PathStep[]
  /** Multi-hop citation paths between cited passages. Middle passages may not be cited. */
  connections?: PathStep[][]
  citation_check?: CitationCheck | null
  graph_bookmark?: string | null
  graph_consistency?: string | null
  /** Adaptive walk decisions; empty unless the retriever is an adaptive one. */
  walk?: WalkDecision[]
  request_id?: string
  /** Every HydraDB read behind this answer, tagged with one correlation id. */
  graph_reads?: GraphRead[]
  /** Question words found nowhere in the corpus. */
  coverage?: Coverage | null
  /** Present when the question asked for check_exceptions. */
  exception_check?: ExceptionCheck | null
  /** Present when the question asked for as_of. */
  as_of_check?: AsOfCheck | null
  retriever_used: string
  degraded: boolean
  degraded_reasons: string[]
  usage: Usage
  latency_ms: number
}

export type Passage = {
  pid: string
  document_id: number
  passage_id: string
  text: string
}

export type LinkedPassage = {
  pid: string
  document_id: number | null
  passage_id: string
  text: string
  relation: string
  evidence: string
}

export type ImpactedRule = {
  pid: string
  document_id: number | null
  passage_id: string
  text: string
  hops: number
  path: PathStep[]
}

export type RuleVersion = {
  pid: string
  document_id: number | null
  passage_id: string
  version: number
  text: string
  source: string
  effective_from: string
  effective_until: string | null
  superseded_by: number | null
  previous_version: number | null
  status: "in_force" | "superseded" | "scheduled"
  recorded: boolean
  recorded_at: string | null
}

export type Change = {
  pid: string
  document_id: number | null
  passage_id: string
  kind: string
  version: number
  previous_version: number | null
  effective_date: string
  recorded_at: string
  source: string
  old_text: string
  new_text: string
}

export type ChangeSet = {
  since: string
  until: string
  by: "effective" | "recorded"
  changes: Change[]
  retired: [string, number][]
}

export type AmendmentResult = {
  pid: string
  version: number
  previous_version: number | null
  effective_date: string
  source: string
  superseded: boolean
  warnings: string[]
}

export type Check = { ok: boolean; detail: string }

export type Health = {
  hydradb?: {
    ready: boolean | null
    query_failures: number | null
    query_timeouts: number | null
    cache_bytes: number | null
    mean_query_ms: number | null
  } | null
  access?: { write_routes_protected?: boolean; ask_per_minute?: number; ask_daily_limit?: number }
  /** The dense index behind the vector-seeded retrievers. Without it they seed with keywords. */
  vector_index?: Check | null
  status: "ok" | "degraded"
  corpus: Check
  graph: Check
  llm: Check
  translator: Check
  passages: number
}

export type CitationRecord = {
  from_pid: string
  to_pid: string
  relation_id: string
  citation: string
  context: string
  resolver: string
  confidence: number | null
  evidence: { source_id: string; quote?: string | null; confidence?: number | null }[]
  status: "unreviewed" | "approved" | "rejected"
  certified_by?: string | null
  certified_at?: string | null
  reviews: { decision_id: string; reviewer: string; decision: "approve" | "reject"; note: string; at: string }[]
}

export type QueueItem = {
  from_pid: string
  to_pid: string
  relation_id: string
  citation: string
  context: string
  resolver: string
  confidence: number
}

export type Obligation = {
  id: string
  pid: string
  document_id: number | null
  passage_id: string
  actor: string
  modality: "must" | "must not" | "may" | "should"
  action: string
  condition: string
  deadline: string
  quote: string
  model: string
}

export type ObligationList = {
  pid?: string | null
  obligations: Obligation[]
  rejected: string[]
  stored: boolean
}

export type Replay = {
  pid: string
  effective: string
  known_at: string
  basis: "graph" | "corpus" | "none"
  version: RuleVersion | null
  now: RuleVersion | null
  changed_since: boolean
}

export type TimelineEntry = {
  at: string
  change: string
  record_id: string
  version: number | null
  effective_date: string | null
  source: string
  text: string
}

export type CentralityMeasure = "pagerank" | "betweenness" | "in_degree"

export type Centrality = {
  computed_at: string
  hydradb_version?: string | null
  gds_version?: string | null
  method?: string | null
  source_bookmark?: string | null
  timings_ms?: Record<string, number>
  measure: CentralityMeasure
  rules: {
    rank: number
    pid: string
    document: string
    passage_id: string
    pagerank: number | null
    betweenness: number | null
    in_degree: number | null
  }[]
}

export type ImpactReportSummary = {
  counts: { dependents: number; obligations: number; changes: number }
  [key: string]: unknown
}

export type ApplicabilityVerdict = "applies" | "does_not_apply" | "partly"

export type Assessment = {
  id: string
  pid: string
  verdict: ApplicabilityVerdict
  reviewer: string
  rationale: string
  obligation_id?: string | null
  status: "active" | "completed" | "reversed"
  /** The rule changed after this assessment was made. */
  stale: boolean
  made_at: string
  superseded_by?: string | null
}

export type ApplicabilityRegister = {
  counts: { applies: number; does_not_apply: number; partly: number; stale: number }
  items: (Assessment & { document: string; passage_id: string })[]
}

export type SearchHit = {
  pid: string
  document_id: number
  document: string
  passage_id: string
  snippet: string
  match: "number" | "text"
}

const KEY_STORAGE = "niyam-api-key"

/** The key for routes that change stored data. Kept in this browser only. */
export const apiKey = {
  get(): string {
    try {
      return localStorage.getItem(KEY_STORAGE) ?? ""
    } catch {
      return ""
    }
  },
  set(value: string) {
    try {
      if (value) localStorage.setItem(KEY_STORAGE, value)
      else localStorage.removeItem(KEY_STORAGE)
    } catch {
      /* storage blocked: the key lasts until reload */
    }
    window.dispatchEvent(new Event("niyam:key-changed"))
  },
  /** Ask the header to open the key dialog. */
  prompt() {
    window.dispatchEvent(new Event("niyam:key-needed"))
  },
}

/** An API error with the status and, for 503, the part that is missing. */
export class ApiError extends Error {
  status: number
  dependency?: string

  constructor(status: number, message: string, dependency?: string) {
    super(message)
    this.status = status
    this.dependency = dependency
  }

  /** The server could not be reached at all. */
  get offline() {
    return this.status === 0
  }

  /** A write route refused the request: the API key is missing or wrong. */
  get needsKey() {
    return this.status === 401
  }

  /** Too many questions: the per-minute or daily limit was reached. */
  get limited() {
    return this.status === 429
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  const method = (init?.method ?? "GET").toUpperCase()
  const key = method !== "GET" ? apiKey.get() : ""
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      headers: {
        "content-type": "application/json",
        ...(key ? { "x-api-key": key } : {}),
        ...init?.headers,
      },
    })
  } catch {
    throw new ApiError(0, "The Niyam API is not reachable. Start it with `make api`.")
  }
  const text = await response.text()
  let body: unknown
  try {
    body = text ? JSON.parse(text) : null
  } catch {
    body = null
  }
  if (!response.ok) {
    const detail =
      body && typeof body === "object" && "detail" in body
        ? (body as { detail: unknown }).detail
        : null
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => d?.msg ?? String(d)).join("; ")
          : response.status >= 500 && !body
            ? "The Niyam API is not reachable. Start it with `make api`."
            : `Request failed with status ${response.status}`
    const dependency =
      body && typeof body === "object" && "dependency" in body
        ? String((body as { dependency: unknown }).dependency)
        : undefined
    // A dev-server proxy with nothing behind it answers 502/504 with no JSON body.
    const status = !body && [502, 503, 504].includes(response.status) ? 0 : response.status
    throw new ApiError(status, message, dependency)
  }
  return body as T
}

const q = (params: Record<string, string | number | undefined>) => {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ""
}

export const api = {
  ask: (body: AskRequest, signal?: AbortSignal) =>
    request<AskResponse>("/ask", { method: "POST", body: JSON.stringify(body), signal }),
  health: () => request<Health>("/health"),
  search: (text: string, k = 8, signal?: AbortSignal) =>
    request<SearchHit[]>(`/search${q({ q: text, k })}`, { signal }),
  passage: (pid: string) => request<Passage>(`/passages/${encodeURIComponent(pid)}`),
  references: (pid: string) =>
    request<{ pid: string; references: LinkedPassage[] }>(
      `/passages/${encodeURIComponent(pid)}/references`
    ),
  impact: (pid: string, hops: 1 | 2) =>
    request<ImpactedRule[]>(`/passages/${encodeURIComponent(pid)}/impact${q({ hops })}`),
  history: (pid: string) =>
    request<{ pid: string; versions: RuleVersion[] }>(
      `/passages/${encodeURIComponent(pid)}/history`
    ),
  asOf: (pid: string, date: string) =>
    request<RuleVersion>(`/passages/${encodeURIComponent(pid)}/as-of${q({ date })}`),
  changes: (since: string, until?: string, by: "effective" | "recorded" = "effective") =>
    request<ChangeSet>(`/changes${q({ since, until, by })}`),
  amend: (body: { pid: string; text: string; effective_date: string; source: string }) =>
    request<AmendmentResult>("/amendments", { method: "POST", body: JSON.stringify(body) }),

  // Citation graph (routes_graph)
  dependents: (pid: string, hops: 1 | 2 | 3) =>
    request<ImpactedRule[]>(`/passages/${encodeURIComponent(pid)}/dependents${q({ hops })}`),
  mostCited: (limit = 6) =>
    request<{ graph_bookmark: string | null; rules: { pid: string; citations: number }[] }>(
      `/rules/most-cited${q({ limit })}`
    ),
  paths: (from: string, to: string, maxHops = 4) =>
    request<{ paths: PathStep[][]; message: string | null }>(`/paths${q({ from, to, max_hops: maxHops })}`),

  // Trust (routes_trust)
  citation: (from: string, to: string) =>
    request<CitationRecord>(`/citations/${encodeURIComponent(from)}/${encodeURIComponent(to)}`),
  review: (from: string, to: string, body: { reviewer: string; decision: "approve" | "reject"; note: string }) =>
    request<CitationRecord>(`/citations/${encodeURIComponent(from)}/${encodeURIComponent(to)}/review`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  reviewQueue: (limit = 25) =>
    request<{ pending: number; items: QueueItem[] }>(`/citations/review-queue${q({ limit })}`),
  obligations: (pid: string) => request<ObligationList>(`/passages/${encodeURIComponent(pid)}/obligations`),
  extractObligations: (pid: string) =>
    request<ObligationList>(`/passages/${encodeURIComponent(pid)}/obligations`, { method: "POST" }),
  register: (filters: { actor?: string; modality?: string; document_id?: number; limit?: number }) =>
    request<ObligationList>(`/obligations${q(filters)}`),
  replay: (pid: string, effective: string, knownAt?: string) =>
    request<Replay>(`/passages/${encodeURIComponent(pid)}/replay${q({ effective, known_at: knownAt })}`),
  timeline: (pid: string) => request<TimelineEntry[]>(`/passages/${encodeURIComponent(pid)}/timeline`),

  extract: (body: { text: string; document?: string }, signal?: AbortSignal) =>
    request<Extraction>("/extract", { method: "POST", body: JSON.stringify(body), signal }),

  // Answer support: context and conditions for the cited rules
  ruleContext: (pids: string[], signal?: AbortSignal) =>
    request<RuleContext>(`/rule-context?${pids.map((p) => `pid=${encodeURIComponent(p)}`).join("&")}`, { signal }),
  conditions: (pids: string[], signal?: AbortSignal) =>
    request<Conditions>(`/conditions?${pids.map((p) => `pid=${encodeURIComponent(p)}`).join("&")}`, { signal }),

  // Applicability register
  applicability: (pid: string) =>
    request<{ current: Assessment | null; history: Assessment[] }>(`/passages/${encodeURIComponent(pid)}/applicability`),
  assess: (
    pid: string,
    body: { verdict: ApplicabilityVerdict; reviewer: string; rationale: string; obligation_id?: string }
  ) =>
    request<Assessment>(`/passages/${encodeURIComponent(pid)}/applicability`, { method: "POST", body: JSON.stringify(body) }),
  withdrawAssessment: (pid: string, body: { reviewer: string; reason: string }) =>
    request<Assessment | { ok: boolean }>(`/passages/${encodeURIComponent(pid)}/applicability/withdraw`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  applicabilityRegister: (filters: { verdict?: string; reviewer?: string; document?: string }) =>
    request<ApplicabilityRegister>(`/applicability${q(filters)}`),
  applicabilityExportUrl: (format: "csv" | "markdown") => `/api/applicability/export${q({ format })}`,

  // Graph insight and reports
  centrality: (measure: CentralityMeasure, limit = 20) =>
    request<Centrality>(`/rules/centrality${q({ measure, limit })}`),
  impactSummary: (pid: string, hops = 3) =>
    request<ImpactReportSummary>(`/passages/${encodeURIComponent(pid)}/impact-report${q({ hops, format: "json" })}`),
  /** The report as Markdown text, and the file name the API suggests. */
  impactMarkdown: async (pid: string, hops = 3) => {
    const response = await fetch(
      `/api/passages/${encodeURIComponent(pid)}/impact-report${q({ hops, format: "markdown" })}`
    ).catch(() => {
      throw new ApiError(0, "The Niyam API is not reachable.")
    })
    if (!response.ok) throw new ApiError(response.status, `Request failed with status ${response.status}`)
    const disposition = response.headers.get("content-disposition") ?? ""
    const name = /filename="?([^";]+)"?/i.exec(disposition)?.[1]
    return { text: await response.text(), name }
  },
}

/** Save text as a file the viewer downloads. */
export function downloadText(text: string, name: string, type = "text/markdown;charset=utf-8") {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const a = document.createElement("a")
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 2000)
}

/** A title and next step for any API error, in the interface's words. */
export function describeError(error: ApiError, what: string): { title: string; body: string } {
  if (error.offline) return { title: "The API is not running", body: `Start it with make api to load ${what}.` }
  if (error.needsKey)
    return {
      title: "This needs the API key",
      body: "The API protects routes that change stored data. Add the key with the key button in the header, then try again.",
    }
  if (error.limited) return { title: "Too many questions for now", body: `${capital(error.message)}. Wait a minute, then ask again.` }
  if (error.status === 404) return { title: "Not found", body: capital(error.message) }
  if (error.dependency === "graph")
    return { title: "The citation graph is not available", body: "Start HydraDB with make hydradb. Questions still work with keyword search." }
  if (error.dependency === "LLM")
    return { title: "The model is not available", body: "Configure an answer backend for the API (ANTHROPIC_API_KEY or NIYAM_LLM_BACKEND), then restart it." }
  if (error.dependency) return { title: `The ${error.dependency} is not available`, body: capital(error.message) }
  return { title: `Could not load ${what}`, body: capital(error.message) }
}

const capital = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s)

const refs = new Map<string, Promise<{ pid: string; document_id: number | null; passage_id: string }>>()

/** A passage's rulebook and number, fetched once per page load. */
export function passageRef(pid: string) {
  let found = refs.get(pid)
  if (!found) {
    found = api.passage(pid).then((p) => ({ pid, document_id: p.document_id, passage_id: p.passage_id }))
    found.catch(() => refs.delete(pid))
    refs.set(pid, found)
  }
  return found
}
