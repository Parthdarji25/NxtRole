"use client";

import { Chip } from "@/components/ui/chip";
import { FormProblem } from "@/components/ui/form-problem";
import { useAction } from "@/lib/useAction";

import type { SkipReason } from "./types";

export const REASONS: ReadonlyArray<{ value: SkipReason; label: string }> = [
  { value: "location", label: "Location" },
  { value: "pay", label: "Pay too low" },
  { value: "company_type", label: "Company type" },
  { value: "role_level", label: "Role level" },
  { value: "notice_period", label: "Notice period" },
  { value: "other", label: "Other" },
];

/** "Not for me, because…" (FR-048). Choosing the same reason again takes it back. */
export function NotForMe({
  chosen,
  onChoose,
}: {
  chosen: SkipReason | null;
  onChoose: (reason: SkipReason | null) => Promise<void>;
}) {
  const action = useAction(onChoose);
  return (
    <section aria-labelledby="skip-title" className="flex flex-col gap-2.5">
      <h2 id="skip-title" className="font-semibold">
        Not for me, because…
      </h2>
      <div className="flex flex-wrap gap-2">
        {REASONS.map((reason) => (
          <Chip
            key={reason.value}
            look="ink"
            disabled={action.busy}
            pressed={chosen === reason.value}
            onPressedChange={(on) => void action.run(on ? reason.value : null)}
          >
            {reason.label}
          </Chip>
        ))}
      </div>
      <p role="status" className="text-[13px] text-ink-2">
        {chosen
          ? "Saved. This job is out of your list."
          : "The job leaves your list and your reason is saved."}
      </p>
      <FormProblem>{action.problem}</FormProblem>
    </section>
  );
}
