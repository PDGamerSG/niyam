import { Badge } from "@/components/ui/badge"

const MARKERS = ["(demo)", "simulated circular for the demo"]

/** Seeded example records carry "(demo)" in the reviewer or a simulated circular as the source. */
export function isDemo(...texts: (string | null | undefined)[]) {
  return texts.some((t) => t && MARKERS.some((m) => t.toLowerCase().includes(m)))
}

export function DemoBadge({ className }: { className?: string }) {
  return (
    <Badge variant="outline" className={className} title="A fictional example record for a fictional firm">
      Demo
    </Badge>
  )
}

export const DEMO_NOTE = "Records marked Demo are fictional examples for a fictional firm."
