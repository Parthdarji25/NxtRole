"use client";

import Link from "next/link";
import { useState } from "react";

import { TrustBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { FormProblem } from "@/components/ui/form-problem";
import { placeWords, salaryWords } from "@/features/jobs/format";
import { REASONS } from "@/features/jobs/NotForMe";
import type { SkipReason } from "@/features/jobs/types";
import { cn } from "@/lib/cn";
import { useAction } from "@/lib/useAction";

import type { Match, TodayActions } from "./types";

type Step = "choose" | "why" | "applied?";

/** One strong match: its facts, "Not today" and "Apply" (FR-076, FR-080, FR-081). */
export function MatchRow({
  match,
  number,
  actions,
}: {
  match: Match;
  number: number;
  actions: Pick<TodayActions, "dismiss" | "applied">;
}) {
  const [step, setStep] = useState<Step>("choose");
  const [reason, setReason] = useState<SkipReason | null>(null);
  const dismiss = useAction(() => actions.dismiss(match.id, reason));
  const applied = useAction(() => actions.applied(match.id));
  const link = match.url;

  return (
    <article
      aria-label={match.title}
      className="flex flex-wrap items-start gap-x-[18px] gap-y-3 border-b border-rule py-5"
    >
      <span aria-hidden="true" className="heading w-8 text-[26px] leading-none text-ink-3">
        {number}
      </span>
      <div className="flex min-w-0 flex-[1_1_280px] flex-col gap-1">
        <Link href={`/jobs/${match.id}`} className="heading text-[24px] leading-[1.15] text-ink">
          {match.title}
        </Link>
        <span className="text-sm text-ink-2">
          {match.company} · {placeWords(match)} · {salaryWords(match)}
        </span>
        <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[13px]">
          {match.trust && <TrustBadge level={match.trust.level} />}
          {match.reason && (
            <span
              className={cn(
                "font-semibold",
                match.reason_kind === "gap" ? "text-amber" : "text-green",
              )}
            >
              {match.reason}
            </span>
          )}
        </span>
      </div>
      <span className="min-w-11 text-right font-mono text-[13px] text-ink-2">
        {match.score}%{match.unsure && <span className="block text-amber">unsure</span>}
      </span>

      <div className="flex w-full flex-col items-end gap-2 md:w-auto">
        {step === "choose" && (
          <span className="flex items-center gap-3">
            <Button variant="text" onClick={() => setStep("why")}>
              Not today
            </Button>
            {link ? (
              <Button asChild variant="primary">
                {/* The company's own page opens in a new tab: you apply there. */}
                <a
                  href={link}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={() => setStep("applied?")}
                >
                  Apply <span aria-hidden="true">→</span>
                </a>
              </Button>
            ) : (
              <Button asChild variant="primary">
                <Link href={`/jobs/${match.id}`}>
                  Open <span aria-hidden="true">→</span>
                </Link>
              </Button>
            )}
          </span>
        )}
        {step === "applied?" && (
          <span role="group" aria-label="Did you apply?" className="flex items-center gap-3">
            <span className="text-sm font-semibold">Did you apply?</span>
            <Button variant="ink" loading={applied.busy} onClick={() => void applied.run()}>
              I applied
            </Button>
            <Button variant="text" onClick={() => setStep("choose")}>
              Not yet
            </Button>
          </span>
        )}
      </div>

      {step === "why" && (
        <div className="flex w-full flex-col gap-2 pl-[50px] max-md:pl-0">
          <span className="text-sm font-semibold">Why not today? (optional)</span>
          <div className="flex flex-wrap gap-2">
            {REASONS.map((choice) => (
              <Chip
                key={choice.value}
                look="ink"
                pressed={reason === choice.value}
                onPressedChange={(on) => setReason(on ? choice.value : null)}
              >
                {choice.label}
              </Chip>
            ))}
          </div>
          <span className="flex gap-3">
            <Button variant="ink" loading={dismiss.busy} onClick={() => void dismiss.run()}>
              Set aside for today
            </Button>
            <Button variant="text" onClick={() => setStep("choose")}>
              Keep it
            </Button>
          </span>
        </div>
      )}
      <FormProblem>{dismiss.problem ?? applied.problem}</FormProblem>
    </article>
  );
}
