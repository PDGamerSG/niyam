import documents from "@/data/documents.json"

export type DocumentInfo = { id: number; name: string; short: string; passages: number }

const byId = new Map<number, DocumentInfo>(
  (documents as DocumentInfo[]).map((d) => [d.id, d])
)

export const DOCUMENTS = documents as DocumentInfo[]

export function documentOf(id: number | null | undefined): DocumentInfo | undefined {
  return id == null ? undefined : byId.get(id)
}

/** "COBS" for a rulebook with a short name, otherwise its full name. */
export function documentLabel(id: number | null | undefined) {
  const doc = documentOf(id)
  if (!doc) return id == null ? "Unknown document" : `Document ${id}`
  return doc.short || doc.name
}

/** Passage ids carry the document's structure: "Part 6.Chapter 1.59." becomes "Part 6, Chapter 1, 59". */
export function ruleNumber(passageId: string) {
  return passageId
    .replace(/\.$/, "")
    // Some ids carry a stray closing bracket from list numbering: "153)".
    .replace(/^([^(]*)\)$/, "$1")
    .replace(/\.(?=\()/g, "")
    .replace(/\.Guidance\.?/i, " Guidance ")
    .replace(/\.(?=(Part|Chapter|Schedule|Section)\b)/g, ", ")
    .replace(/(Part \d+|Chapter \d+|Schedule \d+)\./g, "$1, ")
    .trim()
}

/** "COBS 19.17.2" */
export function ruleLabel(documentId: number | null | undefined, passageId: string) {
  return `${documentLabel(documentId)} ${ruleNumber(passageId)}`.trim()
}

export const RETRIEVERS = [
  { id: "graph", label: "Graph", detail: "Keyword seeds, then follow citations" },
  { id: "graph_hybrid", label: "Graph, hybrid seeds", detail: "Keyword and vector seeds, then follow citations" },
  { id: "graph_adaptive", label: "Graph, adaptive walk", detail: "Keeps a cited rule only when it is likely relevant" },
  { id: "graph_hybrid_adaptive", label: "Graph, hybrid seeds, adaptive walk", detail: "Hybrid seeds and the adaptive walk" },
  {
    id: "graph_hybrid_adaptive_vec",
    label: "Graph, hybrid seeds, adaptive walk with vector input",
    detail: "The adaptive walk also weighs how close each cited rule is to the question",
  },
  { id: "hybrid", label: "Hybrid", detail: "Keyword and vector search, no citations" },
  { id: "bm25", label: "Keyword (BM25)", detail: "Keyword search only" },
  { id: "vector", label: "Vector", detail: "Embedding search only" },
] as const

export function retrieverLabel(id: string) {
  return RETRIEVERS.find((r) => r.id === id)?.label ?? id
}

// Citation phrases, close to the resolver in src/niyam/graph/citations.py.
const BOOKS = DOCUMENTS.map((d) => d.short)
  .filter((s) => s && !s.startsWith("Doc "))
  .sort((a, b) => b.length - a.length)
  .map((s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
  .join("|")
const NUM = String.raw`A?\d+[a-z]?(?:\.\d+[a-z]?)*(?:\.?\((?:\d+[a-z]?|[a-z]|[ivx]{2,5})\))*`
const KIND = String.raw`(?:Rules?|Sections?|Subsections?|Chapters?|Parts?|Paragraphs?|Articles?|Schedules?|Appendix|Appendices)`
export const CITATION = new RegExp(
  String.raw`\b(?:(?:${BOOKS})\s+)?(?:${KIND}\s+${NUM}|(?:${BOOKS})\s+${NUM}|\d+\.\d+\.\d+(?:\.\d+)*(?:\(\w+\))*)` +
    String.raw`(?:\s*(?:,|and|or|to)\s*(?:${NUM}))*`,
  "gi"
)

export type TextPiece = { text: string; cite: boolean; strong: boolean }

/** Split rule text into plain runs and citation phrases. `strong` marks a phrase the graph walked. */
export function markCitations(text: string, walked: string[] = []): TextPiece[] {
  const pieces: TextPiece[] = []
  let last = 0
  const lowered = walked.map((w) => w.toLowerCase())
  for (const match of text.matchAll(CITATION)) {
    const start = match.index ?? 0
    if (start > last) pieces.push({ text: text.slice(last, start), cite: false, strong: false })
    const phrase = match[0]
    const p = phrase.toLowerCase()
    const strong = lowered.some((w) => w && (w.includes(p) || p.includes(w)))
    pieces.push({ text: phrase, cite: true, strong })
    last = start + phrase.length
  }
  if (last < text.length) pieces.push({ text: text.slice(last), cite: false, strong: false })
  return pieces
}

/** Lines of a rule, with clause markers like "(a)" detected so they can hang. */
export function ruleLines(text: string) {
  const raw = text
    .split(/\n+/)
    .map((line) => line.trim())
    .filter(Boolean)
  // A clause marker often sits on its own line, with the clause text on the next.
  const joined: string[] = []
  for (const line of raw) {
    const prev = joined[joined.length - 1]
    if (prev !== undefined && /^(\((?:[a-z]{1,4}|\d+[a-z]?)\)|[a-z]\)|\d+\))$/i.test(prev)) joined[joined.length - 1] = `${prev} ${line}`
    else joined.push(line)
  }
  return joined.map((line) => {
      const clause = /^(\((?:[a-z]{1,4}|\d+[a-z]?)\)|[a-z]\)|\d+\))\s*\t?\s*(.*)$/i.exec(line)
      return clause
        ? { marker: clause[1], text: clause[2], clause: true }
        : { marker: "", text: line.replace(/\t/g, " "), clause: false }
    })
}

/** Split an answer into text and [P#] tags. */
export function answerPieces(text: string) {
  const pieces: ({ kind: "text"; text: string } | { kind: "tag"; n: number })[] = []
  let last = 0
  for (const m of text.matchAll(/\[\s*P\s*\d{1,3}(?:\s*[,;]\s*P?\s*\d{1,3})*\s*\]/gi)) {
    const start = m.index ?? 0
    if (start > last) pieces.push({ kind: "text", text: text.slice(last, start) })
    for (const n of m[0].match(/\d{1,3}/g) ?? []) pieces.push({ kind: "tag", n: Number(n) })
    last = start + m[0].length
  }
  if (last < text.length) pieces.push({ kind: "text", text: text.slice(last) })
  return pieces
}

export const formatMs = (ms: number) =>
  ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : ms < 10 ? `${ms.toFixed(1)} ms` : `${Math.round(ms)} ms`

export const formatUsd = (usd: number) =>
  usd === 0 ? "$0" : usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(3)}`

export const pct = (x: number, digits = 1) => `${(x * 100).toFixed(digits)}%`

/**
 * The graph keeps a window of text around each citation. Cut it at word boundaries so
 * it reads as a quotation: "…as required under COBS Rule 15.9.1…".
 */
export function evidenceQuote(evidence: string) {
  const flat = evidence.replace(/\s+/g, " ").trim()
  if (flat.length < 40) return flat
  const start = flat.indexOf(" ")
  const end = flat.lastIndexOf(" ")
  const body = start > 0 && end > start ? flat.slice(start + 1, end) : flat
  return `…${body.replace(/^[,;:.)\]]\s*/, "")}…`
}
