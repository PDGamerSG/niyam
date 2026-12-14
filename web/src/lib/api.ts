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
}

export type AskResponse = {
  answer: string
  language: string
  answer_english: string
  cited: CitedPassage[]
  paths: PathStep[]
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
  status: "ok" | "degraded"
  corpus: Check
  graph: Check
  llm: Check
  translator: Check
  passages: number
}

export type SearchHit = {
  pid: string
  document_id: number
  document: string
  passage_id: string
  snippet: string
  match: "number" | "text"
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
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      headers: { "content-type": "application/json", ...init?.headers },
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
}
