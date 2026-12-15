import * as React from "react"
import Markdown from "react-markdown"
import { Link, Navigate, NavLink, useLocation, useParams } from "react-router"
import remarkGfm from "remark-gfm"

import { Table } from "@/components/ui/table"
import documents from "@/content/documents.json"
import { cn } from "@/lib/utils"

const sources = import.meta.glob<string>("../content/**/*.md", {
  query: "?raw",
  import: "default",
  eager: true,
})

const docs = documents
  .map(({ path, title }) => ({
    path,
    title,
    name: path.replace(/^docs\/|\.md$/g, "").toLowerCase(),
    source: sources[`../content/${path}`],
  }))
  .filter((doc) => doc.source)

const repository = "https://github.com/PDGamerSG/niyam/blob/main/"
const raw = "https://raw.githubusercontent.com/PDGamerSG/niyam/main/"

// The README uses HTML for its screenshot layout. Keep the images and captions as Markdown.
function readme(source: string) {
  return source.replace(/<p align="center">[\s\S]*?<\/p>|<table>[\s\S]*?<\/table>/g, (block) =>
    block
      .replace(/<img src="([^"]+)"[^>]*alt="([^"]*)"\s*>/g, "\n\n![$2]($1)\n\n")
      .replace(/<em>(.*?)<\/em>/g, "\n\n*$1*\n\n")
      .replace(/<[^>]+>/g, "")
  )
}

function docLink(path: string, href: string) {
  if (/^(?:[a-z]+:|\/\/)/i.test(href)) return href
  const url = new URL(href, repository + path)
  const target = docs.find((doc) => repository + doc.path === url.origin + url.pathname)
  return target ? `/docs/${target.name}${url.hash}` : url.href
}

function identifyHeading(heading: HTMLHeadingElement | null) {
  if (heading) {
    heading.id = heading.textContent
      .toLowerCase()
      .replace(/[^\p{L}\p{N}_ -]/gu, "")
      .replaceAll(" ", "-")
  }
}

export function DocsPage() {
  const { name } = useParams()
  const { hash } = useLocation()
  const doc = docs.find((d) => d.name === name?.toLowerCase())

  React.useEffect(() => {
    if (!hash) return
    // Let the app's route change scroll to the top before following a section link.
    const frame = requestAnimationFrame(() =>
      document.getElementById(hash.slice(1))?.scrollIntoView()
    )
    return () => cancelAnimationFrame(frame)
  }, [name, hash])

  // FastAPI serves Swagger at the bare /docs URL. Named pages work on refresh too.
  if (!doc) return <Navigate to={`/docs/readme${hash}`} replace />

  return (
    <main
      id="main"
      className="mx-auto flex w-full max-w-[1100px] flex-col gap-8 px-4 pt-6 sm:px-6 sm:pt-10"
    >
      <h1 className="heading text-[clamp(1.8rem,3vw,2.4rem)]">Documentation</h1>
      <div className="grid items-start gap-6 md:grid-cols-[12rem_minmax(0,1fr)]">
        <nav
          aria-label="Documents"
          className="grid grid-cols-2 gap-0.5 rounded-[14px] border border-border bg-card p-2 sm:grid-cols-3 md:sticky md:top-20 md:max-h-[calc(100svh-6rem)] md:grid-cols-1 md:overflow-y-auto"
        >
          {docs.map((item) => (
            <NavLink
              key={item.path}
              to={`/docs/${item.name}`}
              className={({ isActive }) =>
                cn(
                  "rounded-lg px-3 py-2 text-[0.9rem] transition-colors",
                  isActive
                    ? "bg-accent font-medium text-primary"
                    : "text-muted-foreground hover:bg-secondary/40 hover:text-foreground"
                )
              }
            >
              {item.title}
            </NavLink>
          ))}
        </nav>
        <article
          className={cn(
            "min-w-0 space-y-4 rounded-[14px] border border-border bg-card p-5 text-[0.94rem] leading-relaxed wrap-anywhere sm:p-6",
            "[&_a]:font-medium [&_a]:text-primary [&_a]:underline [&_a]:decoration-primary/30 [&_a]:underline-offset-3 [&_a:hover]:decoration-primary",
            "[&_li]:my-1.5 [&_li>p]:my-2 [&_ol]:list-decimal [&_ol]:pl-6 [&_ul]:list-disc [&_ul]:pl-6",
            "[&_blockquote]:border-l-2 [&_blockquote]:border-border [&_blockquote]:pl-4 [&_blockquote]:text-muted-foreground",
            "[&_code]:rounded [&_code]:bg-secondary/60 [&_code]:px-1 [&_code]:py-0.5 [&_code]:text-[0.88em]",
            "[&_pre]:overflow-x-auto [&_pre]:rounded-[10px] [&_pre]:bg-secondary/60 [&_pre]:p-4 [&_pre_code]:bg-transparent [&_pre_code]:p-0",
            "[&_td]:p-2.5 [&_td]:align-top [&_th]:bg-secondary/60 [&_th]:p-2.5 [&_th]:font-semibold [&_tr]:border-b [&_tr]:border-border"
          )}
        >
          <Markdown
            remarkPlugins={[remarkGfm]}
            components={{
              h1: ({ children }) => (
                <h2 ref={identifyHeading} className="heading scroll-mt-20 text-[1.55rem]">
                  {children}
                </h2>
              ),
              h2: ({ children }) => (
                <h3
                  ref={identifyHeading}
                  className="mt-8 scroll-mt-20 text-[1.25rem] font-semibold tracking-[-0.015em]"
                >
                  {children}
                </h3>
              ),
              h3: ({ children }) => (
                <h4 ref={identifyHeading} className="mt-6 scroll-mt-20 text-base font-semibold">
                  {children}
                </h4>
              ),
              h4: ({ children }) => (
                <h5 ref={identifyHeading} className="scroll-mt-20 font-semibold">
                  {children}
                </h5>
              ),
              table: ({ children }) => (
                <Table className="min-w-[28rem] text-left wrap-normal">{children}</Table>
              ),
              a: ({ href, children }) => {
                if (!href) return children
                const target = docLink(doc.path, href)
                return target.startsWith("/docs/") ? (
                  <Link to={target}>{children}</Link>
                ) : (
                  <a href={target}>{children}</a>
                )
              },
              img: ({ src, alt }) => (
                <img
                  src={typeof src === "string" ? new URL(src, raw + doc.path).href : undefined}
                  alt={alt ?? ""}
                  loading="lazy"
                  className="w-full rounded-[10px] border border-border"
                />
              ),
            }}
          >
            {doc.name === "readme" ? readme(doc.source) : doc.source}
          </Markdown>
        </article>
      </div>
    </main>
  )
}
