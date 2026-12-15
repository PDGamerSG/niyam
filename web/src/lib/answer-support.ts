import * as React from "react"

import { api, ApiError, type Conditions, type RuleContext } from "@/lib/api"

export const SUPPORT_CAP = 10

export type ReviewChoice = "unknown" | "confirmed" | "ruled_out"

export const conditionKey = (c: { source_pid: string; start: number; end: number }) => `${c.source_pid}:${c.start}:${c.end}`

type Part<T> = { data?: T; error?: ApiError; hidden: boolean; loading: boolean }

export type AnswerSupport = {
  context: Part<RuleContext>
  conditions: Part<Conditions>
  /** Pids sent to the routes: the cited rules plus any rule the exception check added, capped. */
  checked: string[]
  /** Cited rules left out because of the cap. */
  omitted: number
  choices: Record<string, ReviewChoice>
  setChoice: (key: string, choice: ReviewChoice) => void
}

const idle = <T,>(): Part<T> => ({ hidden: false, loading: false })

/**
 * Rule context (B) and conditions (C) for one answer, loaded independently. A 404 hides a part,
 * since the API does not have that route yet. Review choices stay on this device and reset when
 * the answer changes. Late responses for an earlier answer are ignored.
 */
export function useAnswerSupport(answerKey: string | null, cited: string[], extra?: string | null): AnswerSupport {
  const unique = React.useMemo(() => {
    const ids = [...new Set(cited)]
    if (extra && !ids.includes(extra)) ids.splice(Math.min(ids.length, SUPPORT_CAP - 1), 0, extra)
    return ids
  }, [cited, extra])
  const checked = unique.slice(0, SUPPORT_CAP)
  const omitted = Math.max(0, unique.length - SUPPORT_CAP)
  const pidsKey = checked.join(",")

  const [state, setState] = React.useState<{
    key: string | null
    context: Part<RuleContext>
    conditions: Part<Conditions>
    choices: Record<string, ReviewChoice>
  }>({ key: null, context: idle(), conditions: idle(), choices: {} })

  // A new answer starts with fresh parts and no choices.
  const key = answerKey && pidsKey ? `${answerKey}|${pidsKey}` : null
  if (state.key !== key) {
    setState({
      key,
      context: { hidden: false, loading: Boolean(key) },
      conditions: { hidden: false, loading: Boolean(key) },
      choices: {},
    })
  }

  React.useEffect(() => {
    if (!key) return
    const pids = pidsKey.split(",")
    const controller = new AbortController()
    const settle = <T,>(part: "context" | "conditions", run: Promise<T>) =>
      run
        .then((data) => setState((s) => (s.key === key ? { ...s, [part]: { data, hidden: false, loading: false } } : s)))
        .catch((e) => {
          if (controller.signal.aborted) return
          const error = e instanceof ApiError ? e : new ApiError(0, String(e))
          const hidden = error.status === 404 && !error.dependency
          setState((s) => (s.key === key ? { ...s, [part]: { error, hidden, loading: false } } : s))
        })
    settle("context", api.ruleContext(pids, controller.signal))
    settle("conditions", api.conditions(pids, controller.signal))
    return () => controller.abort()
  }, [key, pidsKey])

  const setChoice = React.useCallback(
    (k: string, choice: ReviewChoice) => setState((s) => ({ ...s, choices: { ...s.choices, [k]: choice } })),
    []
  )

  return {
    context: state.key === key ? state.context : idle(),
    conditions: state.key === key ? state.conditions : idle(),
    checked,
    omitted,
    choices: state.key === key ? state.choices : {},
    setChoice,
  }
}
