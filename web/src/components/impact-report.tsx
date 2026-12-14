import * as React from "react"
import { FileDownIcon } from "lucide-react"
import { toast } from "sonner"

import { api, ApiError, describeError, downloadText } from "@/lib/api"
import { useResource } from "@/lib/use-resource"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/**
 * A download of what a change to this rule touches: the rules that depend on it through up to
 * three citations, its obligations and its recorded changes. Hidden while the API has no
 * report route.
 */
export function ImpactReportButton({ pid, label }: { pid: string; label: string }) {
  const summary = useResource(`impact-summary:${pid}`, () => api.impactSummary(pid, 3))
  const [busy, setBusy] = React.useState(false)
  if (summary.error?.status === 404 && !summary.error.dependency) return null
  if (summary.error && !summary.data) return null
  const counts = summary.data?.counts

  const download = async () => {
    setBusy(true)
    try {
      const { text, name } = await api.impactMarkdown(pid, 3)
      const safe = label.replace(/[^A-Za-z0-9.]+/g, "-").replace(/^-|-$/g, "")
      downloadText(text, name ?? `niyam-impact-${safe || pid}.md`)
    } catch (error) {
      const err = error instanceof ApiError ? error : new ApiError(0, String(error))
      const { title, body } = describeError(err, "the impact report")
      toast.error(title, { description: body })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
      <Button variant="outline" size="sm" onClick={download} disabled={busy || !summary.data}>
        {busy || summary.loading ? <Spinner data-icon="inline-start" /> : <FileDownIcon data-icon="inline-start" />}
        Change impact report
      </Button>
      {counts && (
        <span className="figure text-[0.84rem] text-muted-foreground">
          {plural(counts.dependents, "dependent rule")}, {plural(counts.obligations, "obligation")},{" "}
          {plural(counts.changes, "recorded change")}
        </span>
      )}
    </div>
  )
}
