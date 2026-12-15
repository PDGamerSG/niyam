import { DEMO_NOTE } from "@/components/demo-badge"
import { ApplicabilityRegisterView } from "@/pages/review"

export function RegisterPage() {
  return (
    <main id="main" className="mx-auto w-full max-w-[1100px] px-4 pt-6 sm:px-6 sm:pt-10">
      <div className="mb-8 flex max-w-2xl flex-col gap-2">
        <h1 className="heading text-[clamp(1.8rem,3vw,2.4rem)]">Applicability register</h1>
        <p className="text-muted-foreground">
          Which rules apply to the firm, who decided, and why. A call is flagged when its rule
          changed afterwards, so it can be made again against the current text.
        </p>
        <p className="text-[0.84rem] text-muted-foreground">{DEMO_NOTE}</p>
      </div>
      <ApplicabilityRegisterView />
    </main>
  )
}
