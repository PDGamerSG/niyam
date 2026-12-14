import * as React from "react"

import { ApiError } from "@/lib/api"

export type Resource<T> = {
  data?: T
  error?: ApiError
  loading: boolean
  reload: () => void
}

/** Load something once per key. The previous result stays visible while the next one loads. */
export function useResource<T>(key: string | null, load: () => Promise<T>): Resource<T> {
  const [tick, setTick] = React.useState(0)
  const current = key === null ? null : `${key}#${tick}`
  const [state, setState] = React.useState<{ key: string | null; data?: T; error?: ApiError }>({ key: null })
  const loader = React.useRef(load)
  React.useLayoutEffect(() => {
    loader.current = load
  })

  React.useEffect(() => {
    if (current === null) return
    let live = true
    loader
      .current()
      .then((data) => live && setState({ key: current, data }))
      .catch((error) => {
        if (!live) return
        const err = error instanceof ApiError ? error : new ApiError(0, String(error))
        setState((s) => ({ key: current, data: s.data, error: err }))
      })
    return () => {
      live = false
    }
  }, [current])

  const settled = state.key === current
  const sameKey = state.key !== null && state.key.slice(0, state.key.lastIndexOf("#")) === key
  return {
    data: !sameKey || (settled && state.error) ? undefined : state.data,
    error: settled ? state.error : undefined,
    loading: current !== null && !settled,
    reload: () => setTick((t) => t + 1),
  }
}
