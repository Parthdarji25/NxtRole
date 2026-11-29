"use client";

import Link from "next/link";

import { Chip } from "@/components/ui/chip";
import { FormProblem } from "@/components/ui/form-problem";
import { cn } from "@/lib/cn";
import { useAction } from "@/lib/useAction";

import type { Fit, JobDetail, JobItem, Label } from "./types";

/** The score beside a job in the list. */
export function ScoreMark({ job }: { job: Pick<JobItem, "score" | "unsure" | "score_pending"> }) {
  if (job.score !== null) {
    return (
      <span className="font-mono text-xs text-ink-2">
        {job.score}%{job.unsure && <span className="text-amber"> · unsure</span>}
      </span>
    );
  }
  if (job.score_pending) {
    return <span className="font-mono text-xs text-ink-3">score pending</span>;
  }
  return null;
}

const NOTES: Record<Exclude<Fit["status"], "scored">, string> = {
  pending: "AI score pending. It finishes on the next scoring run.",
  not_scored: "Not scored yet. NxtRole scores the closest jobs when scoring runs.",
  no_profile: "Approve your profile first, and NxtRole can score jobs against it.",
  risky: "Risky jobs are not scored.",
};

function Waiting({ status }: { status: Exclude<Fit["status"], "scored"> }) {
  return (
    <p className="text-ink-3">
      {NOTES[status]}
      {status === "no_profile" && (
        <>
          {" "}
          <Link href="/onboarding?step=1" className="font-semibold">
            Set up your profile
          </Link>
        </>
      )}
    </p>
  );
}

function twice(fit: Fit): string {
  const verdict = fit.unsure ? "unsure" : "steady";
  return `scored twice: ${fit.score_a} and ${fit.score_b} · ${verdict}`;
}

const MARKS = {
  good: { mark: "✓", words: "Speaks for it", tone: "bg-green-soft text-green" },
  gap: { mark: "!", words: "Speaks against it", tone: "bg-amber-soft text-amber" },
} as const;

function Mark({ kind }: { kind: "good" | "gap" }) {
  const { mark, words, tone } = MARKS[kind];
  return (
    <span
      className={cn(
        "flex size-[26px] shrink-0 items-center justify-center rounded-full text-sm font-bold",
        tone,
      )}
    >
      <span aria-hidden="true">{mark}</span>
      <span className="sr-only">{words}:</span>
    </span>
  );
}

function Caveats({ fit }: { fit: Fit }) {
  return (
    <>
      {fit.reasons.length === 0 && (
        <p className="text-sm text-ink-2">
          No reason passed the quote check, so treat this score with care.
        </p>
      )}
      {fit.older_profile && (
        <p className="text-sm text-ink-2">
          Scored for an earlier version of your profile. The next run scores it again.
        </p>
      )}
    </>
  );
}

/** "Why it fits" on a job's page (FR-065, FR-066). */
export function FitSection({ fit }: { fit: Fit }) {
  return (
    <section aria-labelledby="fit-title" className="flex flex-col gap-3.5">
      <div className="flex flex-wrap items-baseline justify-between gap-4">
        <h2 id="fit-title" className="heading text-[26px] md:text-[28px]">
          Why it fits
        </h2>
        {fit.status === "scored" && (
          <span className="flex items-baseline gap-3">
            <span className="heading text-[40px] leading-none">
              {fit.score}
              <span className="sr-only"> out of 100</span>
            </span>
            <span className="font-mono text-xs text-ink-3">{twice(fit)}</span>
          </span>
        )}
      </div>
      {fit.status !== "scored" ? (
        <div className="border-y border-rule py-4">
          <Waiting status={fit.status} />
        </div>
      ) : (
        <>
          {fit.reasons.map((reason) => (
            <article
              key={reason.quote}
              className="flex gap-3.5 rounded-[var(--radius-panel)] border border-rule bg-card px-[18px] py-4"
            >
              <Mark kind={reason.kind} />
              <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                <span className="font-semibold">{reason.point}</span>
                <blockquote className="rounded-md bg-paper-2 px-3 py-1.5 text-sm break-words">
                  “{reason.quote}”
                </blockquote>
                <span className="text-[13px] text-ink-3">From the job post</span>
              </div>
            </article>
          ))}
          <Caveats fit={fit} />
          <p className="text-sm text-ink-2">
            {fit.missing_skills.length > 0 && (
              <>
                <strong>Missing:</strong> {fit.missing_skills.join(", ")}.{" "}
              </>
            )}
            Every quote above was checked word for word against the job post.
          </p>
        </>
      )}
    </section>
  );
}

/** The short form beside the list on desktop. */
export function FitSummary({ job }: { job: JobDetail }) {
  const fit = job.fit;
  if (fit.status !== "scored") return <Waiting status={fit.status} />;
  return (
    <div className="flex flex-wrap items-start gap-7">
      <div className="flex flex-col items-start">
        <span className="heading text-[84px] leading-[0.9] text-blue">{fit.score}</span>
        <span className="kicker">% match{fit.unsure ? " · unsure" : ""}</span>
      </div>
      <div className="flex flex-[1_1_280px] flex-col">
        <ul>
          {fit.reasons.map((reason) => (
            <li key={reason.quote} className="flex gap-3 border-b border-rule py-2.5 text-[15px]">
              <Mark kind={reason.kind} />
              <span className="text-ink-2">{reason.point}</span>
            </li>
          ))}
        </ul>
        <Caveats fit={fit} />
      </div>
    </div>
  );
}

const LABELS: ReadonlyArray<{ value: Label; words: string }> = [
  { value: "good", words: "Good fit" },
  { value: "not_for_me", words: "Not a fit" },
];

/** The owner's own judgement, used to test the scores (FR-069, D-060). */
export function LabelButtons({
  chosen,
  onChoose,
}: {
  chosen: Label | null;
  onChoose: (label: Label | null) => Promise<void>;
}) {
  const action = useAction(onChoose);
  return (
    <div className="flex flex-col gap-2">
      <div role="group" aria-label="Your answer" className="flex flex-wrap gap-2">
        {LABELS.map((label) => (
          <Chip
            key={label.value}
            look="ink"
            disabled={action.busy}
            pressed={chosen === label.value}
            onPressedChange={(on) => void action.run(on ? label.value : null)}
          >
            {label.words}
          </Chip>
        ))}
      </div>
      <p className="text-[13px] text-ink-3">
        Your answers test how well the scores match you. The job stays in your list.
      </p>
      <FormProblem>{action.problem}</FormProblem>
    </div>
  );
}

export function RuleNotice({ rules }: { rules: JobDetail["hidden_by_rules"] }) {
  if (rules.length === 0) return null;
  return (
    <p className="rounded-[var(--radius-panel)] border border-rule-2 bg-card px-4 py-3 text-sm">
      <strong>Hidden by your rules:</strong> {rules.map((rule) => rule.text).join("; ")}.{" "}
      <Link href="/settings/sources" className="font-semibold">
        Change your rules
      </Link>
    </p>
  );
}
