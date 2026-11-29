"use client";

import { useState, type ChangeEvent } from "react";

import { Button } from "@/components/ui/button";
import { FormProblem } from "@/components/ui/form-problem";
import { fileProblem } from "@/features/offers/LetterSection";
import { api } from "@/lib/api";
import { SLOW_TIMEOUT_MILLISECONDS } from "@/lib/http";
import { useAction } from "@/lib/useAction";

import type { Ats, Parsed, ResumePage, Review } from "./types";

const CARD = "flex flex-col gap-3 rounded-[var(--radius-panel)] border border-rule bg-card p-5";

export function KeywordPanel({
  keywords,
  learn,
  busy,
}: {
  keywords: ResumePage["keywords"];
  /** "I don't have this yet": it goes to the learning plan. */
  learn: (skill: string) => void;
  busy: boolean;
}) {
  if (!keywords) {
    return (
      <section aria-label="Keyword match" className={CARD}>
        <h2 className="kicker">Keyword match</h2>
        <p className="text-sm text-ink-2">Choose a job above to compare its words with yours.</p>
      </section>
    );
  }
  const total = keywords.present.length + keywords.missing.length;
  return (
    <section aria-label="Keyword match" className={CARD}>
      <h2 className="kicker">Keyword match</h2>
      <p className="heading text-[28px]">
        {keywords.present.length} of {total} · {keywords.percent}%
      </p>
      <p className="text-[13px] text-ink-2">
        Compared with the post for {keywords.job.title} at {keywords.job.company}. Add only what is
        true.
      </p>
      <h3 className="kicker">Already in your resume</h3>
      <p className="text-sm">
        {keywords.present.length ? keywords.present.map((k) => `✓ ${k}`).join("  ") : "None yet."}
      </p>
      <h3 className="kicker">Missing</h3>
      {keywords.missing.length === 0 && <p className="text-sm">Every key term is covered.</p>}
      <ul className="flex flex-col">
        {keywords.missing.map((name) => (
          <li
            key={name}
            className="flex flex-wrap items-center justify-between gap-3 border-t border-rule py-2"
          >
            <span className="text-sm font-semibold">{name}</span>
            <Button
              size="sm"
              disabled={busy}
              aria-label={`I don’t have this yet: ${name}`}
              onClick={() => learn(name)}
            >
              I don’t have this yet
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function AtsPanel({ ats }: { ats: Ats }) {
  const fix = ats.checks.filter((check) => !check.ok);
  const passed = ats.checks.filter((check) => check.ok);
  return (
    <section aria-label="ATS check" className={CARD}>
      <h2 className="kicker">ATS check</h2>
      <p className="heading text-[40px] leading-none">
        {ats.score} <span className="text-lg text-ink-2">/ 100</span>
      </p>
      {!ats.one_page && (
        <p className="rounded-[10px] bg-amber-soft px-3 py-2 text-sm">
          Longer than one page, at about {ats.lines} lines.
        </p>
      )}
      <h3 className="kicker">Fix these first</h3>
      {fix.length === 0 && <p className="text-sm">Nothing left to fix.</p>}
      <ul className="flex flex-col gap-2">
        {fix.map((check) => (
          <li key={check.label} className="flex justify-between gap-3 text-sm">
            <span>
              <span className="font-semibold">{check.label}.</span> {check.fix}
            </span>
            {check.points > 0 && (
              <span className="shrink-0 font-mono text-xs">+{check.points}</span>
            )}
          </li>
        ))}
      </ul>
      <details>
        <summary className="min-h-11 cursor-pointer py-2 text-sm font-semibold">
          Checks passed · {passed.length}
        </summary>
        <ul className="text-sm text-ink-2">
          {passed.map((check) => (
            <li key={check.label}>✓ {check.label}</li>
          ))}
        </ul>
      </details>
      <p className="text-[13px] text-ink-3">
        No tool can promise how every hiring system ranks a resume. This checks that yours is plain
        and complete.
      </p>
    </section>
  );
}

export function ReviewPanel({
  resumeId,
  jobId,
  apply,
}: {
  resumeId: string;
  jobId: string;
  apply: (before: string, after: string) => void;
}) {
  const [review, setReview] = useState<Review | null>(null);
  const ask = useAction(async () => {
    setReview(
      await api<Review>(`/api/resume/${resumeId}/review?job_id=${jobId}`, {
        method: "POST",
        timeout: SLOW_TIMEOUT_MILLISECONDS,
      }),
    );
  });
  return (
    <section aria-label="Wording suggestions" className={CARD}>
      <h2 className="kicker">Better wording for this job</h2>
      <Button loading={ask.busy} onClick={() => void ask.run()}>
        Suggest wording
      </Button>
      <FormProblem>{ask.problem}</FormProblem>
      {review && review.suggestions.length === 0 && (
        <p className="text-sm">No change is suggested.</p>
      )}
      <ul className="flex flex-col gap-3">
        {review?.suggestions.map((each) => (
          <li key={each.before} className="flex flex-col gap-1 border-t border-rule pt-3 text-sm">
            <s className="text-ink-3">{each.before}</s>
            <span>{each.after}</span>
            <span className="text-[13px] text-ink-2">{each.why}</span>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant="ink"
                onClick={() => {
                  apply(each.before, each.after);
                  setReview({
                    ...review,
                    suggestions: review.suggestions.filter((s) => s !== each),
                  });
                }}
              >
                Accept
              </Button>
              <Button
                size="sm"
                onClick={() =>
                  setReview({
                    ...review,
                    suggestions: review.suggestions.filter((s) => s !== each),
                  })
                }
              >
                Keep mine
              </Button>
            </div>
          </li>
        ))}
      </ul>
      {review && review.left_out > 0 && (
        <p className="text-[13px] text-ink-3">
          {review.left_out} left out because your facts do not say it.
        </p>
      )}
    </section>
  );
}

export function ParsePanel() {
  const [parsed, setParsed] = useState<Parsed | null>(null);
  const [wrong, setWrong] = useState<string | null>(null);
  const read = useAction(async (file: File) => {
    setParsed(
      await api<Parsed>("/api/resume/parse", {
        method: "PUT",
        body: file,
        timeout: SLOW_TIMEOUT_MILLISECONDS,
      }),
    );
  });
  function chose(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const found = fileProblem(file);
    setWrong(found);
    if (!found) void read.run(file);
  }
  return (
    <section aria-label="What software reads from your PDF" className={CARD}>
      <h2 className="kicker">What software reads from your PDF</h2>
      <p className="text-[13px] text-ink-2">
        Save the PDF below, then choose it here. It is read and not kept.
      </p>
      <input
        type="file"
        accept=".pdf"
        aria-label="Your exported PDF"
        onChange={chose}
        disabled={read.busy}
        className="min-h-11 text-sm file:mr-3 file:min-h-11 file:rounded-lg file:border file:border-rule-2 file:bg-card file:px-4 file:font-semibold file:text-ink"
      />
      <FormProblem>{wrong ?? read.problem}</FormProblem>
      {parsed && (
        <div className="flex flex-col gap-1.5 text-sm">
          <p>Headings found: {parsed.headings.join(", ") || "none"}</p>
          <p>
            Email {parsed.email_found ? "found" : "not found"} · phone{" "}
            {parsed.phone_found ? "found" : "not found"}
          </p>
          {parsed.warnings.map((warning) => (
            <p key={warning} className="text-amber">
              {warning}
            </p>
          ))}
          <pre className="max-h-64 overflow-auto rounded-lg bg-paper-2 p-3 text-xs whitespace-pre-wrap">
            {parsed.text}
          </pre>
        </div>
      )}
    </section>
  );
}
