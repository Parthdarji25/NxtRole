"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { cn } from "@/lib/cn";
import { useAction } from "@/lib/useAction";

import type { Signal } from "./types";

const LOOK = {
  pass: { mark: "✓", word: "Pass", box: "bg-green-soft text-green" },
  warn: { mark: "!", word: "Check", box: "bg-amber-soft text-amber" },
  fail: { mark: "✕", word: "Red flag", box: "bg-red-soft text-red-ink" },
} as const;

const ORDER = { fail: 0, warn: 1, pass: 2 } as const;

function summary(signals: Signal[]): string {
  const flagged = signals.filter((signal) => signal.status !== "pass").length;
  if (flagged === 0) return `All ${signals.length} checks passed`;
  return `${flagged} of ${signals.length} checks need attention`;
}

/** "Wrong call? Tell us": which check was wrong, and why (FR-059). */
function Report({
  signals,
  onReport,
}: {
  signals: Signal[];
  onReport: (rule: string, note: string) => Promise<void>;
}) {
  const flagged = signals.filter((signal) => signal.status !== "pass");
  const choices = flagged.length > 0 ? flagged : signals;
  const [open, setOpen] = useState(false);
  const [rule, setRule] = useState(choices[0]?.rule ?? "");
  const [note, setNote] = useState("");
  const [saved, setSaved] = useState(false);
  const action = useAction(async () => {
    await onReport(rule, note.trim());
    setSaved(true);
    setOpen(false);
  });

  if (saved) {
    return (
      <p role="status" className="text-[13px] font-semibold text-green">
        ✓ Saved. The rule will get a test.
      </p>
    );
  }
  if (!open) {
    return (
      <Button
        variant="text"
        size="sm"
        className="self-start underline"
        onClick={() => setOpen(true)}
      >
        Wrong call? Tell us
      </Button>
    );
  }
  return (
    <form
      aria-label="Report a wrong result"
      className="flex flex-col gap-3 rounded-[var(--radius-panel)] border border-rule-2 bg-card p-4"
      onSubmit={(event) => {
        event.preventDefault();
        void action.run();
      }}
    >
      <Field label="Which check was wrong?">
        {(control) => (
          <Select
            {...control}
            value={rule}
            onChange={(event) => setRule(event.target.value)}
            className="w-full min-w-0"
          >
            {choices.map((signal) => (
              <option key={signal.rule} value={signal.rule}>
                {signal.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Why? (optional)">
        {(control) => (
          <Textarea
            {...control}
            maxLength={500}
            value={note}
            onChange={(event) => setNote(event.target.value)}
            className="min-h-16"
          />
        )}
      </Field>
      <FormProblem>{action.problem}</FormProblem>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="ink" loading={action.busy}>
          Save report
        </Button>
        <Button variant="text" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** Every check with the sentence or fact behind it (FR-055). Problems come first. */
export function TrustCheck({
  signals,
  onReport,
}: {
  signals: Signal[];
  onReport: (rule: string, note: string) => Promise<void>;
}) {
  const ordered = [...signals].sort((a, b) => ORDER[a.status] - ORDER[b.status]);
  return (
    <section aria-labelledby="trust-title" className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-baseline justify-between gap-4 pb-2">
        <h2 id="trust-title" className="heading text-[26px] md:text-[28px]">
          Trust check
        </h2>
        <span className="font-mono text-xs text-ink-3">{summary(signals)}</span>
      </div>
      <ul>
        {ordered.map((signal) => {
          const look = LOOK[signal.status];
          return (
            <li key={signal.rule} className="flex items-start gap-3.5 border-t border-rule py-3">
              <span
                aria-hidden="true"
                className={cn(
                  "inline-flex size-6 shrink-0 items-center justify-center rounded-full text-[13px] font-bold",
                  look.box,
                )}
              >
                {look.mark}
              </span>
              <span className="flex min-w-0 flex-1 flex-col gap-1">
                <span className="font-semibold">
                  {signal.label}{" "}
                  <span className="text-[13px] font-medium text-ink-3">· {look.word}</span>
                </span>
                {signal.quote && (
                  <q className="rounded-md bg-paper-2 px-3 py-1.5 text-sm break-words">
                    {signal.quote}
                  </q>
                )}
                {signal.fact && <span className="text-sm text-ink-2">{signal.fact}</span>}
              </span>
              <span className="shrink-0 font-mono text-[11px] text-ink-3">
                {signal.by === "ai" ? "AI JUDGED" : "RULE"}
              </span>
            </li>
          );
        })}
      </ul>
      <p className="pt-1.5 text-[13px] text-ink-3">
        Rules run in code. Only “specific description” is judged by AI.
      </p>
      <Report signals={signals} onReport={onReport} />
    </section>
  );
}
