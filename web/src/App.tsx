import * as React from "react"
import { BrowserRouter, Link, Route, Routes, useLocation } from "react-router"

import { AppShell } from "@/components/app-shell"

import { SiteFooter, SiteHeader } from "@/components/site-chrome"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { HomePage } from "@/pages/home"

const WorkspacePage = React.lazy(() =>
  import("@/pages/workspace").then((m) => ({ default: m.WorkspacePage }))
)
const RulePage = React.lazy(() =>
  import("@/pages/rule").then((m) => ({ default: m.RulePage }))
)
const BenchmarkPage = React.lazy(() =>
  import("@/pages/benchmark").then((m) => ({ default: m.BenchmarkPage }))
)
const InsightPage = React.lazy(() =>
  import("@/pages/insight").then((m) => ({ default: m.InsightPage }))
)
const ReviewPage = React.lazy(() =>
  import("@/pages/review").then((m) => ({ default: m.ReviewPage }))
)
const ComparePage = React.lazy(() => import("@/pages/compare").then((m) => ({ default: m.ComparePage })))
const PlaygroundPage = React.lazy(() => import("@/pages/playground").then((m) => ({ default: m.PlaygroundPage })))
const TracePage = React.lazy(() =>
  import("@/pages/trace").then((m) => ({ default: m.TracePage }))
)
const DocsPage = React.lazy(() =>
  import("@/pages/docs").then((m) => ({ default: m.DocsPage }))
)
const DashboardPage = React.lazy(() =>
  import("@/pages/dashboard").then((m) => ({ default: m.DashboardPage }))
)
const RegisterPage = React.lazy(() =>
  import("@/pages/register").then((m) => ({ default: m.RegisterPage }))
)
const HistoryPage = React.lazy(() =>
  import("@/pages/history").then((m) => ({ default: m.HistoryPage }))
)

const TITLES: [RegExp, string][] = [
  [/^\/dashboard/, "Overview"],
  [/^\/register/, "Register"],
  [/^\/compare/, "Compare"],
  [/^\/playground/, "Playground"],
  [/^\/trace/, "Trace a citation"],
  [/^\/docs/, "Documentation"],
  [/^\/q/, "Ask"],
  [/^\/rule\//, "Rule"],
  [/^\/benchmark/, "Benchmark"],
  [/^\/history/, "Rule changes"],
  [/^\/review/, "Review"],
  [/^\/insight/, "Insight"],
]

function RouteEffects() {
  const { pathname } = useLocation()
  React.useEffect(() => {
    window.scrollTo({ top: 0 })
    const title = TITLES.find(([re]) => re.test(pathname))?.[1]
    document.title = title
      ? `${title}, Niyam`
      : "Niyam: compliance answers that follow the citations"
  }, [pathname])
  return null
}

function NotFound() {
  return (
    <>
      <SiteHeader />
      <main
        id="main"
        className="mx-auto flex w-full max-w-[1100px] flex-col gap-4 px-4 pt-24 sm:px-6"
      >
        <h1 className="heading text-[2.4rem]">No page here</h1>
        <p className="max-w-lg text-muted-foreground">
          The address may be mistyped. Search for a rule with ⌘K, or start from
          a question.
        </p>
        <Link
          to="/dashboard"
          className="font-medium text-primary hover:underline"
        >
          Open the dashboard
        </Link>
      </main>
      <SiteFooter />
    </>
  )
}

export function App() {
  return (
    <BrowserRouter>
      <TooltipProvider delay={250}>
        <a
          href="#main"
          className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
        >
          Skip to content
        </a>
        <RouteEffects />
        <React.Suspense fallback={<div className="min-h-svh" />}>
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route element={<AppShell />}>
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/q" element={<WorkspacePage />} />
              <Route path="/rule/:pid" element={<RulePage />} />
              <Route path="/insight" element={<InsightPage />} />
              <Route path="/review" element={<ReviewPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/history" element={<HistoryPage />} />
              <Route path="/benchmark" element={<BenchmarkPage />} />
              <Route path="/compare" element={<ComparePage />} />
              <Route path="/playground" element={<PlaygroundPage />} />
              <Route path="/trace" element={<TracePage />} />
              <Route path="/docs/:name?" element={<DocsPage />} />
            </Route>
            <Route path="*" element={<NotFound />} />
          </Routes>
        </React.Suspense>
        <Toaster position="bottom-right" />
      </TooltipProvider>
    </BrowserRouter>
  )
}
