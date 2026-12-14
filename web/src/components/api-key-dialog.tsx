import * as React from "react"
import { KeyRoundIcon } from "lucide-react"
import { toast } from "sonner"

import { apiKey } from "@/lib/api"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"

/** The key for routes that change stored data: amendments, link reviews, obligation extraction. */
export function ApiKeyButton({ overlay, protectedRoutes }: { overlay?: boolean; protectedRoutes?: boolean }) {
  const [open, setOpen] = React.useState(false)
  const [value, setValue] = React.useState("")
  const [hasKey, setHasKey] = React.useState(() => Boolean(apiKey.get()))

  React.useEffect(() => {
    const show = () => {
      setValue(apiKey.get())
      setOpen(true)
    }
    const sync = () => setHasKey(Boolean(apiKey.get()))
    window.addEventListener("niyam:key-needed", show)
    window.addEventListener("niyam:key-changed", sync)
    return () => {
      window.removeEventListener("niyam:key-needed", show)
      window.removeEventListener("niyam:key-changed", sync)
    }
  }, [])

  const save = (e: React.FormEvent) => {
    e.preventDefault()
    apiKey.set(value.trim())
    setOpen(false)
    toast.success(value.trim() ? "API key saved in this browser" : "API key removed")
  }

  return (
    <>
      <Tooltip>
        <TooltipTrigger
          render={
            <Button
              variant="ghost"
              size="icon"
              aria-label={hasKey ? "Change the API key" : "Add the API key"}
              onClick={() => {
                setValue(apiKey.get())
                setOpen(true)
              }}
              className={cn("relative", overlay && "text-night-ink/70 hover:bg-white/10 hover:text-night-ink")}
            />
          }
        >
          <KeyRoundIcon />
          {hasKey && <span aria-hidden className="absolute top-1.5 right-1.5 size-1.5 rounded-full bg-thread" />}
        </TooltipTrigger>
        <TooltipContent>{hasKey ? "API key saved" : "API key for changes"}</TooltipContent>
      </Tooltip>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-md">
          <form onSubmit={save} className="flex flex-col gap-5">
            <DialogHeader>
              <DialogTitle>API key</DialogTitle>
              <DialogDescription>
                Recording an amendment, reviewing a citation link and extracting obligations change
                stored data.{" "}
                {protectedRoutes === false
                  ? "This API does not ask for a key right now, so they work without one."
                  : "When the API sets NIYAM_API_KEY, they need that key."}
              </DialogDescription>
            </DialogHeader>
            <FieldGroup>
              <Field>
                <FieldLabel htmlFor="api-key">Key</FieldLabel>
                <Input
                  id="api-key"
                  type="password"
                  autoComplete="off"
                  value={value}
                  onChange={(e) => setValue(e.target.value)}
                  placeholder="The value of NIYAM_API_KEY"
                />
                <FieldDescription>Kept in this browser only and sent with changes, never with questions.</FieldDescription>
              </Field>
            </FieldGroup>
            <DialogFooter>
              {hasKey && (
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => {
                    apiKey.set("")
                    setOpen(false)
                    toast.success("API key removed")
                  }}
                >
                  Remove key
                </Button>
              )}
              <Button type="submit">Save key</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  )
}
