import * as React from "react"

import { cn } from "@/lib/utils"

// The whole ADGM rulebook as it is: 13,015 passages, one disc per document, and every
// citation the resolver found as a line. Built by scripts/export_web_data.py.
type GraphData = {
  grid: number
  docs: { id: number; name: string; short: string; passages: number; x: number; y: number; r: number }[]
  xy: number[]
  doc: number[]
  ids: string[]
  edges: number[]
}

type Prepared = GraphData & {
  n: number
  out: number[][]
  indeg: Uint16Array
}

let graphPromise: Promise<Prepared> | null = null

export function loadGraph() {
  graphPromise ??= fetch("/data/graph.json")
    .then((r) => {
      if (!r.ok) throw new Error(`graph.json: ${r.status}`)
      return r.json() as Promise<GraphData>
    })
    .then((g) => {
      const n = g.doc.length
      const out: number[][] = Array.from({ length: n }, () => [])
      const indeg = new Uint16Array(n)
      for (let i = 0; i < g.edges.length; i += 2) {
        out[g.edges[i]].push(g.edges[i + 1])
        indeg[g.edges[i + 1]]++
      }
      return { ...g, n, out, indeg }
    })
  return graphPromise
}

type Walk = { path: number[]; start: number }
type Glow = { node: number; at: number }

const HOP_MS = 820
const GLOW_MS = 3200

type Props = {
  className?: string
  /** Where the graph sits in the panel. "right" leaves room for text on the left. */
  align?: "right" | "center"
  /** How often a new walk starts, in ms. */
  cadence?: number
  label?: string
}

export function Constellation({ className, align = "right", cadence = 1000, label }: Props) {
  const wrap = React.useRef<HTMLDivElement>(null)
  const canvas = React.useRef<HTMLCanvasElement>(null)
  const [graph, setGraph] = React.useState<Prepared | null>(null)
  const [hover, setHover] = React.useState<{ x: number; y: number; node: number; width: number } | null>(null)
  const view = React.useRef({ scale: 1, ox: 0, oy: 0, w: 0, h: 0, dpr: 1 })
  const base = React.useRef<HTMLCanvasElement | null>(null)
  const grid = React.useRef<Map<number, number[]>>(new Map())

  React.useEffect(() => {
    let live = true
    loadGraph().then((g) => live && setGraph(g)).catch(() => {})
    return () => {
      live = false
    }
  }, [])

  // Static layer: citations, then passages. Redrawn only on resize.
  const drawBase = React.useCallback(
    (g: Prepared) => {
      const el = wrap.current
      if (!el) return
      const w = el.clientWidth
      const h = el.clientHeight
      const dpr = Math.min(window.devicePixelRatio || 1, 2)
      const narrow = w < 900
      const span = narrow ? Math.min(w * 1.05, h * 0.6) : Math.min(h * 1.02, w * 0.62)
      const scale = span / g.grid
      const cx = align === "right" && !narrow ? w - span / 2 - w * 0.02 : w / 2
      const cy = narrow ? h * 0.27 : h / 2
      view.current = { scale, ox: cx - span / 2, oy: cy - span / 2, w, h, dpr }

      const off = document.createElement("canvas")
      off.width = Math.round(w * dpr)
      off.height = Math.round(h * dpr)
      const ctx = off.getContext("2d")
      if (!ctx) return
      ctx.scale(dpr, dpr)
      const X = (i: number) => view.current.ox + g.xy[2 * i] * scale
      const Y = (i: number) => view.current.oy + g.xy[2 * i + 1] * scale

      // Citations inside a document: short and dense. Across documents: long arcs.
      ctx.lineWidth = 0.6
      ctx.strokeStyle = "rgba(150,162,235,0.075)"
      ctx.beginPath()
      for (let e = 0; e < g.edges.length; e += 2) {
        const a = g.edges[e]
        const b = g.edges[e + 1]
        if (g.doc[a] !== g.doc[b]) continue
        ctx.moveTo(X(a), Y(a))
        ctx.lineTo(X(b), Y(b))
      }
      ctx.stroke()
      ctx.strokeStyle = "rgba(170,180,255,0.07)"
      ctx.beginPath()
      for (let e = 0; e < g.edges.length; e += 2) {
        const a = g.edges[e]
        const b = g.edges[e + 1]
        if (g.doc[a] === g.doc[b]) continue
        const x1 = X(a), y1 = Y(a), x2 = X(b), y2 = Y(b)
        const mx = (x1 + x2) / 2, my = (y1 + y2) / 2
        const dx = x2 - x1, dy = y2 - y1
        ctx.moveTo(x1, y1)
        ctx.quadraticCurveTo(mx - dy * 0.18, my + dx * 0.18, x2, y2)
      }
      ctx.stroke()

      // Passages. A rule that many others cite is larger and brighter.
      const buckets = new Map<number, number[]>()
      const cell = 14
      for (let i = 0; i < g.n; i++) {
        const x = X(i), y = Y(i)
        const d = g.indeg[i]
        const r = d === 0 ? 0.65 : Math.min(0.85 + Math.sqrt(d) * 0.5, 3.2)
        const a = d === 0 ? 0.2 : Math.min(0.36 + d * 0.05, 0.85)
        ctx.fillStyle = `rgba(222,226,255,${a})`
        ctx.beginPath()
        ctx.arc(x, y, r, 0, Math.PI * 2)
        ctx.fill()
        const key = Math.floor(x / cell) * 10000 + Math.floor(y / cell)
        const list = buckets.get(key)
        if (list) list.push(i)
        else buckets.set(key, [i])
      }
      grid.current = buckets
      base.current = off
    },
    [align]
  )

  // Animated layer: a walk starts at a rule and follows what it cites, hop by hop.
  React.useEffect(() => {
    const g = graph
    const el = wrap.current
    const cv = canvas.current
    if (!g || !el || !cv) return
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches

    const resize = () => {
      drawBase(g)
      const { w, h, dpr } = view.current
      cv.width = Math.round(w * dpr)
      cv.height = Math.round(h * dpr)
      cv.style.width = `${w}px`
      cv.style.height = `${h}px`
    }
    resize()
    const ro = new ResizeObserver(resize)
    ro.observe(el)

    // Prefer walks that leave their rulebook: they cross the sky and read as a thread.
    const starts: number[] = []
    const crossing: number[] = []
    for (let i = 0; i < g.n; i++) {
      if (!g.out[i].length || !g.out[i].some((t) => g.out[t].length > 0)) continue
      starts.push(i)
      if (g.out[i].some((t) => g.doc[t] !== g.doc[i])) crossing.push(i)
    }

    const pickWalk = (now: number): Walk => {
      const pool = crossing.length && Math.random() < 0.6 ? crossing : starts
      const path = [pool[(Math.random() * pool.length) | 0]]
      for (let hop = 0; hop < 3; hop++) {
        const next = g.out[path[path.length - 1]].filter((t) => !path.includes(t))
        if (!next.length) break
        path.push(next[(Math.random() * next.length) | 0])
      }
      return { path, start: now }
    }

    let walks: Walk[] = []
    let glows: Glow[] = []
    let lastSpawn = -Infinity
    let raf = 0
    let visible = true

    const io = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting
      if (visible && !raf) raf = requestAnimationFrame(frame)
    })
    io.observe(el)

    function frame(now: number) {
      raf = 0
      const ctx = cv!.getContext("2d")
      if (!ctx) return
      const { dpr, scale, ox, oy } = view.current
      const X = (i: number) => ox + g!.xy[2 * i] * scale
      const Y = (i: number) => oy + g!.xy[2 * i + 1] * scale
      ctx.setTransform(1, 0, 0, 1, 0, 0)
      ctx.clearRect(0, 0, cv!.width, cv!.height)
      if (base.current) ctx.drawImage(base.current, 0, 0)
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

      if (!reduce && now - lastSpawn > cadence && walks.length < 7 && !document.hidden) {
        walks.push(pickWalk(now))
        glows.push({ node: walks[walks.length - 1].path[0], at: now })
        lastSpawn = now
      }

      ctx.globalCompositeOperation = "lighter"
      const next: Walk[] = []
      for (const walk of walks) {
        const t = (now - walk.start) / HOP_MS
        const hop = Math.floor(t)
        const f = t - hop
        // Trail of completed hops.
        for (let k = 0; k < Math.min(hop, walk.path.length - 1); k++) {
          const a = walk.path[k], b = walk.path[k + 1]
          const age = (now - (walk.start + (k + 1) * HOP_MS)) / GLOW_MS
          if (age > 1) continue
          ctx.strokeStyle = `rgba(242,172,60,${0.55 * (1 - age)})`
          ctx.lineWidth = 1.5
          ctx.beginPath()
          line(ctx, X(a), Y(a), X(b), Y(b), g!.doc[a] !== g!.doc[b])
          ctx.stroke()
        }
        if (hop < walk.path.length - 1) {
          const a = walk.path[hop], b = walk.path[hop + 1]
          const e = easeInOut(f)
          const [px, py] = point(X(a), Y(a), X(b), Y(b), e, g!.doc[a] !== g!.doc[b])
          ctx.strokeStyle = "rgba(242,172,60,0.7)"
          ctx.lineWidth = 1.3
          ctx.beginPath()
          partial(ctx, X(a), Y(a), X(b), Y(b), e, g!.doc[a] !== g!.doc[b])
          ctx.stroke()
          const grad = ctx.createRadialGradient(px, py, 0, px, py, 9)
          grad.addColorStop(0, "rgba(255,214,140,0.95)")
          grad.addColorStop(1, "rgba(242,172,60,0)")
          ctx.fillStyle = grad
          ctx.beginPath()
          ctx.arc(px, py, 9, 0, Math.PI * 2)
          ctx.fill()
          next.push(walk)
        } else if (now - walk.start < (walk.path.length - 1) * HOP_MS + GLOW_MS) {
          next.push(walk)
        }
        for (let k = 1; k <= Math.min(hop, walk.path.length - 1); k++) {
          const node = walk.path[k]
          if (!glows.some((gl) => gl.node === node && gl.at >= walk.start)) {
            glows.push({ node, at: walk.start + k * HOP_MS })
          }
        }
      }
      walks = next

      glows = glows.filter((gl) => now - gl.at < GLOW_MS)
      for (const gl of glows) {
        const age = Math.max(0, (now - gl.at) / GLOW_MS)
        const x = X(gl.node), y = Y(gl.node)
        const r = 3 + 10 * (1 - age)
        const grad = ctx.createRadialGradient(x, y, 0, x, y, r)
        grad.addColorStop(0, `rgba(255,205,120,${0.9 * (1 - age)})`)
        grad.addColorStop(1, "rgba(242,172,60,0)")
        ctx.fillStyle = grad
        ctx.beginPath()
        ctx.arc(x, y, r, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.globalCompositeOperation = "source-over"

      if (reduce) return
      if (visible) raf = requestAnimationFrame(frame)
    }
    raf = requestAnimationFrame(frame)
    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
      io.disconnect()
    }
  }, [graph, drawBase, cadence])

  const onMove = (event: React.PointerEvent) => {
    if (!graph || event.pointerType === "touch") return
    const rect = wrap.current!.getBoundingClientRect()
    const x = event.clientX - rect.left
    const y = event.clientY - rect.top
    const { scale, ox, oy } = view.current
    const cell = 14
    let best = -1
    let bestD = 64
    for (let dx = -1; dx <= 1; dx++)
      for (let dy = -1; dy <= 1; dy++) {
        const key = (Math.floor(x / cell) + dx) * 10000 + Math.floor(y / cell) + dy
        for (const i of grid.current.get(key) ?? []) {
          const px = ox + graph.xy[2 * i] * scale
          const py = oy + graph.xy[2 * i + 1] * scale
          const d = (px - x) ** 2 + (py - y) ** 2
          if (d < bestD) {
            bestD = d
            best = i
          }
        }
      }
    setHover(best >= 0 ? { x, y, node: best, width: rect.width } : null)
  }

  const hovered = hover && graph ? describe(graph, hover.node) : null

  return (
    <div
      ref={wrap}
      className={cn("absolute inset-0 overflow-hidden", className)}
      onPointerMove={onMove}
      onPointerLeave={() => setHover(null)}
      role="img"
      aria-label={
        label ??
        "The ADGM financial regulations drawn as a graph: 13,015 passages grouped by rulebook, joined by 14,134 citations."
      }
    >
      <canvas ref={canvas} className="absolute inset-0 block" />
      {hovered && hover && (
        <div
          className="pointer-events-none absolute z-10 max-w-64 rounded-md border border-white/10 bg-night-2/95 px-3 py-2 text-[13px] leading-snug text-night-ink shadow-lg shadow-black/30 backdrop-blur"
          style={{
            left: Math.min(hover.x + 14, hover.width - 260),
            top: hover.y + 14,
          }}
        >
          <div className="font-medium">{hovered.title}</div>
          <div className="text-night-ink/65">{hovered.detail}</div>
        </div>
      )}
    </div>
  )
}

function describe(g: Prepared, i: number) {
  const doc = g.docs[g.doc[i]]
  const book = doc.short || doc.name
  const cites = g.out[i].length
  const cited = g.indeg[i]
  const parts = [
    cites ? `cites ${cites} ${cites === 1 ? "rule" : "rules"}` : "cites no other rule",
    cited ? `cited by ${cited}` : "",
  ].filter(Boolean)
  return {
    title: `${book} ${g.ids[i].replace(/\.$/, "")}`,
    detail: `${doc.name}. This passage ${parts.join(", ")}.`,
  }
}

function easeInOut(t: number) {
  return t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2
}

function control(x1: number, y1: number, x2: number, y2: number) {
  const mx = (x1 + x2) / 2, my = (y1 + y2) / 2
  return [mx - (y2 - y1) * 0.18, my + (x2 - x1) * 0.18]
}

function point(x1: number, y1: number, x2: number, y2: number, t: number, curved: boolean) {
  if (!curved) return [x1 + (x2 - x1) * t, y1 + (y2 - y1) * t]
  const [cx, cy] = control(x1, y1, x2, y2)
  const u = 1 - t
  return [u * u * x1 + 2 * u * t * cx + t * t * x2, u * u * y1 + 2 * u * t * cy + t * t * y2]
}

function line(ctx: CanvasRenderingContext2D, x1: number, y1: number, x2: number, y2: number, curved: boolean) {
  ctx.moveTo(x1, y1)
  if (!curved) return ctx.lineTo(x2, y2)
  const [cx, cy] = control(x1, y1, x2, y2)
  ctx.quadraticCurveTo(cx, cy, x2, y2)
}

function partial(ctx: CanvasRenderingContext2D, x1: number, y1: number, x2: number, y2: number, t: number, curved: boolean) {
  ctx.moveTo(x1, y1)
  const steps = 16
  for (let s = 1; s <= steps; s++) {
    const [x, y] = point(x1, y1, x2, y2, (t * s) / steps, curved)
    ctx.lineTo(x, y)
  }
}
