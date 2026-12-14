import raw from "@/data/examples.json"
import type { EvidencePassage } from "@/components/evidence"

// Questions from the official ObliQA-XRef test split where keyword search alone missed
// the cited rule and the graph pipeline answered correctly. The answers were recorded by
// `make eval` (answer model claude-haiku-5-5); scripts/export_web_data.py copies them here.
export type Example = {
  item_id: string
  question: string
  short: string
  source_pid: string
  target_pid: string
  answer: string
  usage: { input_tokens?: number; output_tokens?: number; cost_usd?: number; latency_ms?: number }
  retrieval_ms: number | null
  passages: (EvidencePassage & { document: string })[]
  bm25: { answer: string; found: string[] }
  source: EvidencePassage & { document: string }
  target: EvidencePassage & { document: string }
}

const SHORT: Record<string, string> = {
  "5054ad15da0df109": "How often must a spot commodity custodian reconcile client accounts?",
  "52e3433641be550d": "What must a listing applicant hand over when the Regulator asks?",
  "7a77039d38c2ab68": "Which development banks earn a 0% risk weight as credit protection?",
  "3a5aa60bd89bfcc5": "What must an insurer record for policies still in force?",
  d88f6314a0e75736: "How does a firm turn credit exposures into risk-weighted assets?",
  "6f627f764fc8dc77": "What counts as an Offer of Securities to the public?",
}
const ORDER = Object.keys(SHORT)

type RawExample = Omit<Example, "short" | "passages"> & {
  passages: (Omit<EvidencePassage, "tag"> & { document: string })[]
}

export const EXAMPLES: Example[] = (raw as unknown as RawExample[])
  .map((e) => ({
    ...e,
    short: SHORT[e.item_id] ?? e.question,
    passages: e.passages.map((p, i) => ({ ...p, tag: i + 1 })),
  }))
  .sort((a, b) => indexOf(a.item_id) - indexOf(b.item_id))

function indexOf(id: string) {
  const i = ORDER.indexOf(id)
  return i < 0 ? ORDER.length : i
}

export function exampleById(id: string | null | undefined) {
  return EXAMPLES.find((e) => e.item_id === id)
}
