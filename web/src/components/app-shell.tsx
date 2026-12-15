import * as React from "react"
import { Link, NavLink, Outlet, useLocation } from "react-router"
import {
  BarChart3Icon,
  BookOpenIcon,
  ClipboardCheckIcon,
  ColumnsIcon,
  FlaskConicalIcon,
  HistoryIcon,
  LayoutDashboardIcon,
  MenuIcon,
  MessageSquareTextIcon,
  NetworkIcon,
  RouteIcon,
  ShieldCheckIcon,
  type LucideIcon,
} from "lucide-react"

import { cn } from "@/lib/utils"
import { HeaderTools, Wordmark } from "@/components/site-chrome"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet"

export const APP_NAV: { to: string; label: string; icon: LucideIcon; end?: boolean }[] = [
  { to: "/dashboard", label: "Overview", icon: LayoutDashboardIcon, end: true },
  { to: "/q", label: "Ask", icon: MessageSquareTextIcon },
  { to: "/insight", label: "Insight", icon: NetworkIcon },
  { to: "/review", label: "Review", icon: ShieldCheckIcon },
  { to: "/register", label: "Register", icon: ClipboardCheckIcon },
  { to: "/history", label: "Rule changes", icon: HistoryIcon },
  { to: "/compare", label: "Compare", icon: ColumnsIcon },
  { to: "/benchmark", label: "Benchmark", icon: BarChart3Icon },
  { to: "/playground", label: "Playground", icon: FlaskConicalIcon },
  { to: "/trace", label: "Trace", icon: RouteIcon },
  { to: "/docs/", label: "Documentation", icon: BookOpenIcon },
]

function NavItems({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <ul className="flex flex-col gap-0.5">
      {APP_NAV.map((item) => (
        <li key={item.to}>
          <NavLink
            to={item.to}
            end={item.end}
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-2.5 rounded-lg px-3 py-2 text-[0.92rem] transition-colors",
                isActive
                  ? "bg-card font-medium text-foreground shadow-[0_0_0_1px_var(--border)]"
                  : "text-muted-foreground hover:bg-card/60 hover:text-foreground"
              )
            }
          >
            {({ isActive }) => (
              <>
                <item.icon className={cn("size-4", isActive ? "text-primary" : "opacity-70")} aria-hidden />
                {item.label}
              </>
            )}
          </NavLink>
        </li>
      ))}
    </ul>
  )
}

function SidebarFoot() {
  return (
    <div className="flex flex-col gap-2 px-3 text-[0.78rem] leading-snug text-muted-foreground">
      <a href="/api/docs" className="hover:text-foreground">
        API reference
      </a>
      <p>Answers are research output, not legal advice. Check the quoted rule before you rely on it.</p>
    </div>
  )
}

/** The app's frame: navigation on the left (a sheet on small screens), tools on top. */
export function AppShell() {
  const [open, setOpen] = React.useState(false)
  const { pathname } = useLocation()
  const current = APP_NAV.find((n) => (n.end ? pathname === n.to : pathname.startsWith(n.to)))
  return (
    <div className="min-h-svh lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
      <aside
        aria-label="App"
        className="sticky top-0 hidden h-svh flex-col gap-6 border-r border-border bg-secondary/40 py-5 lg:flex"
      >
        <Link to="/" aria-label="Niyam home" className="mx-3 rounded-md px-3">
          <Wordmark />
        </Link>
        <nav aria-label="Main" className="overflow-y-auto px-3">
          <NavItems />
        </nav>
        <div className="mt-auto">
          <SidebarFoot />
        </div>
      </aside>
      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-border bg-background/85 px-4 backdrop-blur sm:px-6">
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger render={<Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation" />}>
              <MenuIcon />
            </SheetTrigger>
            <SheetContent side="left" className="w-72 gap-6 bg-background p-5">
              <SheetHeader className="p-0">
                <SheetTitle>
                  <Link to="/" onClick={() => setOpen(false)} aria-label="Niyam home">
                    <Wordmark />
                  </Link>
                </SheetTitle>
                <SheetDescription className="sr-only">Pages of the Niyam app</SheetDescription>
              </SheetHeader>
              <nav aria-label="Main, small screens" className="overflow-y-auto">
                <NavItems onNavigate={() => setOpen(false)} />
              </nav>
              <div className="mt-auto">
                <SidebarFoot />
              </div>
            </SheetContent>
          </Sheet>
          <Link to="/" aria-label="Niyam home" className="lg:hidden">
            <Wordmark />
          </Link>
          {current && <span className="hidden text-[0.92rem] font-medium text-muted-foreground lg:inline">{current.label}</span>}
          <div className="ml-auto">
            <HeaderTools compact />
          </div>
        </header>
        <div className="flex-1 pb-16">
          <React.Suspense fallback={<div className="min-h-[50svh]" />}>
            <Outlet />
          </React.Suspense>
        </div>
      </div>
    </div>
  )
}
