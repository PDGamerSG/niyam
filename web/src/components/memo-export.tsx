import * as React from "react"
import { FileDownIcon } from "lucide-react"
import { toast } from "sonner"

import { api, downloadText, passageRef, type CitationRecord, type PathStep } from "@/lib/api"
import { linkKey, memoFileName, memoHtml, memoMarkdown, memoSections, type MemoInput } from "@/lib/memo"
import { ruleLabel } from "@/lib/rules"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"

type Props = Omit<MemoInput, "reviews" | "generatedAt">

/**
 * One click: an audit memo in Markdown is downloaded, and a printable page opens beside it.
 * Each citation link in the answer carries its review status, read from the API.
 */
export function MemoExport(props: Props) {
  const [busy, setBusy] = React.useState(false)

  const exportMemo = async () => {
    // Open the print window now, while the click still counts as the user's, then fill it.
    const win = window.open("", "_blank")
    setBusy(true)
    try {
      const steps = props.paths.flat()
      const edges = [...new Map(steps.map((s) => [linkKey(s.from_pid, s.to_pid), s] as const)).values()]
      const reviews = new Map<string, CitationRecord["status"] | "unknown">()
      await Promise.all(
        edges.map((s: PathStep) =>
          api
            .citation(s.from_pid, s.to_pid)
            .then((r) => reviews.set(linkKey(s.from_pid, s.to_pid), r.status))
            .catch(() => reviews.set(linkKey(s.from_pid, s.to_pid), "unknown"))
        )
      )
      const known = new Set(props.cited.map((c) => c.pid))
      const extra = new Map<string, string>()
      await Promise.all(
        [...new Set(steps.flatMap((s) => [s.from_pid, s.to_pid]))]
          .filter((pid) => !known.has(pid))
          .map((pid) =>
            passageRef(pid)
              .then((r) => extra.set(pid, ruleLabel(r.document_id, r.passage_id)))
              .catch(() => undefined)
          )
      )
      const at = new Date()
      const unique = [
        ...new Map(props.paths.map((p) => [p.map((s) => linkKey(s.from_pid, s.to_pid)).join("|"), p] as const)).values(),
      ]
      const sections = memoSections({ ...props, paths: unique, reviews, generatedAt: at }, extra)
      downloadText(memoMarkdown(sections, props.question), memoFileName(props.question, at))
      if (win) {
        win.document.open()
        win.document.write(memoHtml(sections, props.question))
        win.document.close()
      } else {
        toast.info("Memo downloaded", { description: "Allow pop-ups for this site to open the printable version too." })
      }
    } catch (error) {
      win?.close()
      toast.error("Could not build the memo", { description: String(error) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Button variant="outline" size="sm" onClick={exportMemo} disabled={busy}>
      {busy ? <Spinner data-icon="inline-start" /> : <FileDownIcon data-icon="inline-start" />}
      Export audit memo
    </Button>
  )
}
