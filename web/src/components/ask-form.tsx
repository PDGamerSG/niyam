import * as React from "react"
import { ArrowUpIcon } from "lucide-react"

import { cn } from "@/lib/utils"
import { Spinner } from "@/components/ui/spinner"

type Props = {
  defaultValue?: string
  value?: string
  onValueChange?: (value: string) => void
  onSubmit: (question: string) => void
  busy?: boolean
  tone?: "night" | "paper"
  placeholder?: string
  autoFocus?: boolean
  children?: React.ReactNode
  className?: string
}

/** The question box. Enter asks; Shift+Enter adds a line. */
export function AskForm({
  defaultValue = "",
  value,
  onValueChange,
  onSubmit,
  busy,
  tone = "paper",
  placeholder = "Ask about the ADGM rulebooks, for example: may a client still claim a refund after the notice period?",
  autoFocus,
  children,
  className,
}: Props) {
  const [inner, setInner] = React.useState(defaultValue)
  const text = value ?? inner
  const set = (v: string) => (onValueChange ? onValueChange(v) : setInner(v))
  const ref = React.useRef<HTMLTextAreaElement>(null)

  React.useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = "0px"
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`
  }, [text])

  const submit = (e?: React.FormEvent) => {
    e?.preventDefault()
    const q = text.trim()
    if (q && !busy) onSubmit(q)
  }

  const night = tone === "night"
  return (
    <form
      onSubmit={submit}
      className={cn(
        "group/ask relative flex flex-col rounded-2xl border transition-[border-color,box-shadow]",
        night
          ? "border-white/14 bg-white/[0.07] backdrop-blur-md focus-within:border-thread/70 focus-within:shadow-[0_0_0_4px_rgb(242_172_60_/_0.14)]"
          : "border-border bg-card shadow-[0_1px_0_rgb(22_27_61_/_0.03)] focus-within:border-primary/50 focus-within:shadow-[0_0_0_4px_rgb(38_50_125_/_0.08)]",
        className
      )}
    >
      <label htmlFor="question" className="sr-only">
        Your question
      </label>
      <textarea
        id="question"
        ref={ref}
        rows={1}
        value={text}
        autoFocus={autoFocus}
        onChange={(e) => set(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            submit()
          }
        }}
        placeholder={placeholder}
        className={cn(
          "min-h-[3.25rem] w-full resize-none bg-transparent px-4 pt-3.5 pb-1 text-[1.02rem] leading-relaxed outline-none focus-visible:outline-none",
          night ? "text-night-ink placeholder:text-night-ink/45" : "placeholder:text-muted-foreground/80"
        )}
      />
      <div className="flex items-center gap-2 px-2.5 pt-1 pb-2.5">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">{children}</div>
        <button
          type="submit"
          disabled={!text.trim() || busy}
          aria-label="Ask"
          className={cn(
            "inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl px-3.5 text-[0.92rem] font-semibold transition-[background-color,opacity,transform] active:translate-y-px disabled:opacity-45",
            night ? "bg-thread text-night hover:bg-[#f6bb57]" : "bg-primary text-primary-foreground hover:bg-primary/90"
          )}
        >
          {busy ? <Spinner className="size-4" /> : <ArrowUpIcon className="size-4" aria-hidden />}
          Ask
        </button>
      </div>
    </form>
  )
}
