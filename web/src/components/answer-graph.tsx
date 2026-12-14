import * as React from "react"

import { passageRef, type PathStep } from "@/lib/api"
import { ruleLabel } from "@/lib/rules"
import { cn } from "@/lib/utils"
import { loadGraph } from "@/components/constellation"

type Graph = Awaited<ReturnType<typeof loadGraph>>

export type GraphNode = { pid: string; document_id: number | null; passage_id: string; origin?: string }

type Props = {
  /** The rules the answer cites. Empty while idle or busy. */
  nodes: GraphNode[]
  /** Citation steps between them, one hop or longer paths. */
  steps: PathStep[]
  /** Changes when a new answer arrives, to replay the reveal. */
  playKey: string
  busy?: boolean
  onSelect?: (pid: string) => void
  className?: string
}

let lookup: Promise<{ g: Graph; index: Map<string, number> }> | null = null

/** Passage index by "document id:passage id". The graph file carries no pids. */
function graphIndex() {
  lookup ??= loadGraph().then((g) => {
    const index = new Map<string, number>()
    for (let i = 0; i < g.n; i++) index.set(`${g.docs[g.doc[i]].id}:${g.ids[i]}`, i)
    return { g, index }
  })
  return lookup
}

type Placed = { pid: string; i: number; label: string; walked: boolean; cited: boolean }

const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)
const CAMERA_MS = 1100
const EDGE_MS = 520
const EDGE_GAP = 220

/**
 * The whole regulation graph, dimmed, with the answer's rules lit and the citations between
 * them drawn in. On a new answer the view flies to those rules and draws the path once.
 */
export function AnswerGraph({ nodes, steps, playKey, busy, onSelect, className }: Props) {
  const wrap = React.useRef<HTMLDivElement>(null)
  const canvas = React.useRef<HTMLCanvasElement>(null)
  const [data, setData] = React.useState<{ g: Graph; index: Map<string, number> } | null>(null)
  const [placed, setPlaced] = React.useState<{ key: string; nodes: Placed[]; edges: [number, number][] } | null>(null)
  const [hover, setHover] = React.useState<{ x: number; y: number; width: number; node: Placed } | null>(null)
  const screen = React.useRef<{ node: Placed; x: number; y: number }[]>([])

  React.useEffect(() => {
    let live = true
    graphIndex().then((d) => live && setData(d)).catch(() => {})
    return () => {
      live = false
    }
  }, [])

  // Find each rule in the graph file. Rules met only inside a path are looked up by pid.
  React.useEffect(() => {
    if (!data) return
    let live = true
    const cited = new Map(nodes.map((n) => [n.pid, n]))
    const extra = [...new Set(steps.flatMap((s) => [s.from_pid, s.to_pid]))].filter((pid) => !cited.has(pid))
    Promise.all(extra.map((pid) => passageRef(pid).catch(() => null))).then((refs) => {
      if (!live) return
      const all: GraphNode[] = [...nodes, ...refs.filter((r): r is NonNullable<typeof r> => r !== null)]
      const out: Placed[] = []
      const byPid = new Map<string, number>()
      for (const n of all) {
        const i = data.index.get(`${n.document_id}:${n.passage_id}`)
        if (i === undefined || byPid.has(n.pid)) continue
        byPid.set(n.pid, i)
        out.push({
          pid: n.pid,
          i,
          label: ruleLabel(n.document_id, n.passage_id),
          walked: Boolean(n.origin && n.origin !== "seed"),
          cited: cited.has(n.pid),
        })
      }
      const seen = new Set<string>()
      const edges: [number, number][] = []
      for (const s of steps) {
        const a = byPid.get(s.from_pid)
        const b = byPid.get(s.to_pid)
        const k = `${a}>${b}`
        if (a === undefined || b === undefined || a === b || seen.has(k)) continue
        seen.add(k)
        edges.push([a, b])
      }
      setPlaced({ key: playKey, nodes: out, edges })
    })
    return () => {
      live = false
    }
  }, [data, nodes, steps, playKey])

  React.useEffect(() => {
    const el = wrap.current
    const cv = canvas.current
    if (!data || !el || !cv) return
    const { g } = data
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    const show = placed && placed.key === playKey && !busy ? placed : null
    const start = performance.now()
    let raf = 0

    const frame = (now: number) => {
      raf = 0
      const w = el.clientWidth
      const h = el.clientHeight
      const dpr = Math.min(window.devicePixelRatio || 1, 2)
      if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
        cv.width = Math.round(w * dpr)
        cv.height = Math.round(h * dpr)
        cv.style.width = `${w}px`
        cv.style.height = `${h}px`
      }
      const ctx = cv.getContext("2d")
      if (!ctx) return
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, w, h)

      // Camera: the whole graph, or the box around the answer's rules.
      const pad = 18
      const full = { x0: 0, y0: 0, x1: g.grid, y1: g.grid }
      let target = full
      if (show && show.nodes.length) {
        const xs = show.nodes.map((n) => g.xy[2 * n.i])
        const ys = show.nodes.map((n) => g.xy[2 * n.i + 1])
        const cx = (Math.min(...xs) + Math.max(...xs)) / 2
        const cy = (Math.min(...ys) + Math.max(...ys)) / 2
        const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), g.grid * 0.16) * 1.45
        target = { x0: cx - span / 2, y0: cy - span / 2, x1: cx + span / 2, y1: cy + span / 2 }
      }
      const t = show ? (reduce ? 1 : ease(Math.min(1, (now - start) / CAMERA_MS))) : 1
      const box = {
        x0: full.x0 + (target.x0 - full.x0) * t,
        y0: full.y0 + (target.y0 - full.y0) * t,
        x1: full.x1 + (target.x1 - full.x1) * t,
        y1: full.y1 + (target.y1 - full.y1) * t,
      }
      const scale = Math.min((w - pad * 2) / (box.x1 - box.x0), (h - pad * 2) / (box.y1 - box.y0))
      const ox = w / 2 - ((box.x0 + box.x1) / 2) * scale
      const oy = h / 2 - ((box.y0 + box.y1) / 2) * scale
      const X = (i: number) => ox + g.xy[2 * i] * scale
      const Y = (i: number) => oy + g.xy[2 * i + 1] * scale
      const visible = (x: number, y: number) => x > -40 && y > -40 && x < w + 40 && y < h + 40

      // The corpus, dim.
      const dim = show ? 0.6 : 1.35
      ctx.lineWidth = 0.6
      ctx.strokeStyle = `rgba(150,162,235,${0.06 * dim})`
      ctx.beginPath()
      for (let e = 0; e < g.edges.length; e += 2) {
        const a = g.edges[e], b = g.edges[e + 1]
        const x1 = X(a), y1 = Y(a), x2 = X(b), y2 = Y(b)
        if (!visible(x1, y1) && !visible(x2, y2)) continue
        ctx.moveTo(x1, y1)
        ctx.lineTo(x2, y2)
      }
      ctx.stroke()
      const r = Math.max(0.9, Math.min(2.4, scale * 9))
      for (let i = 0; i < g.n; i++) {
        const x = X(i), y = Y(i)
        if (!visible(x, y)) continue
        const d = g.indeg[i]
        ctx.fillStyle = `rgba(222,226,255,${(d === 0 ? 0.2 : Math.min(0.3 + d * 0.04, 0.7)) * dim})`
        ctx.fillRect(x - r / 2, y - r / 2, r, r)
      }

      const marks: { node: Placed; x: number; y: number }[] = []
      let pending = false
      if (show) {
        const after = now - start - (reduce ? -1e9 : CAMERA_MS * 0.75)
        // The citations between the answer's rules, drawn one after another.
        show.edges.forEach(([a, b], k) => {
          const p = Math.max(0, Math.min(1, (after - k * EDGE_GAP) / EDGE_MS))
          if (p < 1) pending = true
          if (p <= 0) return
          const x1 = X(a), y1 = Y(a), x2 = X(b), y2 = Y(b)
          const mx = (x1 + x2) / 2 - (y2 - y1) * 0.16
          const my = (y1 + y2) / 2 + (x2 - x1) * 0.16
          ctx.strokeStyle = "rgba(242,172,60,0.95)"
          ctx.lineWidth = 2
          ctx.beginPath()
          ctx.moveTo(x1, y1)
          const n = 24
          for (let s = 1; s <= n * p; s++) {
            const u = s / n, v = 1 - u
            ctx.lineTo(v * v * x1 + 2 * v * u * mx + u * u * x2, v * v * y1 + 2 * v * u * my + u * u * y2)
          }
          ctx.stroke()
          if (p >= 1) {
            // Arrowhead at the cited rule.
            const u = 0.9, v = 0.1
            const ax = v * v * x1 + 2 * v * u * mx + u * u * x2
            const ay = v * v * y1 + 2 * v * u * my + u * u * y2
            const ang = Math.atan2(y2 - ay, x2 - ax)
            ctx.fillStyle = "rgba(242,172,60,0.95)"
            ctx.beginPath()
            ctx.moveTo(x2 - Math.cos(ang) * 7, y2 - Math.sin(ang) * 7)
            ctx.lineTo(x2 - Math.cos(ang) * 14 - Math.sin(ang) * 4.5, y2 - Math.sin(ang) * 14 + Math.cos(ang) * 4.5)
            ctx.lineTo(x2 - Math.cos(ang) * 14 + Math.sin(ang) * 4.5, y2 - Math.sin(ang) * 14 - Math.cos(ang) * 4.5)
            ctx.fill()
          }
        })

        const glow = reduce ? 1 : Math.max(0, Math.min(1, (now - start - CAMERA_MS * 0.55) / 500))
        if (glow < 1) pending = true
        ctx.font = "600 12px 'Schibsted Grotesk Variable', system-ui, sans-serif"
        ctx.textBaseline = "middle"
        // Labels take the first spot around their rule that no earlier label covers.
        const taken: { x: number; y: number; w: number; h: number }[] = show.nodes.map((n) => ({
          x: X(n.i) - 6,
          y: Y(n.i) - 6,
          w: 12,
          h: 12,
        }))
        const place = (x: number, y: number, tw: number) => {
          const spots = [
            [10, -11], [10, 11], [-10 - tw, -11], [-10 - tw, 11],
            [10, -27], [10, 27], [-10 - tw, -27], [-10 - tw, 27], [-tw / 2, -24], [-tw / 2, 24],
          ]
          for (const [dx, dy] of spots) {
            const box = { x: x + dx - 4, y: y + dy - 9, w: tw + 8, h: 18 }
            if (box.x < 2 || box.x + box.w > w - 2 || box.y < 2 || box.y + box.h > h - 24) continue
            const clash = taken.some((t) => box.x < t.x + t.w && box.x + box.w > t.x && box.y < t.y + t.h && box.y + box.h > t.y)
            if (!clash) {
              taken.push(box)
              return [x + dx, y + dy]
            }
          }
          return null
        }
        show.nodes.forEach((node) => {
          const x = X(node.i), y = Y(node.i)
          const color = node.walked ? "242,172,60" : "232,234,247"
          const size = node.cited ? 5 : 3.5
          const halo = ctx.createRadialGradient(x, y, 0, x, y, 18)
          halo.addColorStop(0, `rgba(${color},${0.55 * glow})`)
          halo.addColorStop(1, `rgba(${color},0)`)
          ctx.fillStyle = halo
          ctx.beginPath()
          ctx.arc(x, y, 18, 0, Math.PI * 2)
          ctx.fill()
          ctx.fillStyle = `rgba(${color},${glow})`
          ctx.beginPath()
          ctx.arc(x, y, size, 0, Math.PI * 2)
          ctx.fill()
          if (!node.cited) {
            ctx.strokeStyle = `rgba(${color},${glow})`
            ctx.lineWidth = 1.2
            ctx.beginPath()
            ctx.arc(x, y, size + 3, 0, Math.PI * 2)
            ctx.stroke()
          }
          if (node.cited && glow > 0) {
            const tw = ctx.measureText(node.label).width
            const spot = place(x, y, tw)
            if (spot) {
              const [lx, ly] = spot
              ctx.fillStyle = `rgba(14,19,52,${0.82 * glow})`
              ctx.fillRect(lx - 4, ly - 9, tw + 8, 18)
              ctx.fillStyle = `rgba(${color},${glow})`
              ctx.fillText(node.label, lx, ly)
            }
          }
          marks.push({ node, x, y })
        })
      }
      screen.current = marks
      if (show && !reduce && (t < 1 || pending)) raf = requestAnimationFrame(frame)
    }

    raf = requestAnimationFrame(frame)
    const ro = new ResizeObserver(() => {
      if (!raf) raf = requestAnimationFrame(frame)
    })
    ro.observe(el)
    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
    }
  }, [data, placed, playKey, busy])

  const hit = (e: React.PointerEvent) => {
    const rect = wrap.current!.getBoundingClientRect()
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top
    let best: (typeof screen.current)[number] | null = null
    let bestD = 18 * 18
    for (const m of screen.current) {
      const d = (m.x - x) ** 2 + (m.y - y) ** 2
      if (d < bestD) {
        bestD = d
        best = m
      }
    }
    return best ? { x, y, width: rect.width, node: best.node } : null
  }

  const shown = placed && placed.key === playKey && !busy ? placed : null
  return (
    <div
      ref={wrap}
      className={cn("relative overflow-hidden", hover && "cursor-pointer", className)}
      onPointerMove={(e) => e.pointerType !== "touch" && setHover(hit(e))}
      onPointerLeave={() => setHover(null)}
      onClick={(e) => {
        const h = hit(e as unknown as React.PointerEvent)
        if (h?.node.cited) onSelect?.(h.node.pid)
      }}
      role="img"
      aria-label={
        shown && shown.nodes.length
          ? `The answer's rules in the regulation graph: ${shown.nodes.filter((n) => n.cited).map((n) => n.label).join(", ")}, with ${shown.edges.length} citations between them.`
          : "The ADGM regulation graph: 13,015 rules and the citations between them."
      }
    >
      <canvas ref={canvas} className="absolute inset-0 block" />
      {hover && (
        <div
          className="pointer-events-none absolute z-10 rounded-md border border-white/10 bg-night-2/95 px-2.5 py-1.5 text-[12px] text-night-ink shadow-lg"
          style={{ left: Math.min(hover.x + 12, hover.width - 200), top: hover.y + 12 }}
        >
          <span className="font-semibold">{hover.node.label}</span>
          <span className="text-night-ink/65">
            {hover.node.cited ? (hover.node.walked ? ", reached by the walk" : ", found by search") : ", on the path between cited rules"}
          </span>
        </div>
      )}
    </div>
  )
}
