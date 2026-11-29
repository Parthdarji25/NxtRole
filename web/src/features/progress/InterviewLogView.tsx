"use client";

import Link from "next/link";
import { useState } from "react";

import { EmptyState } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/field";
import { Segmented } from "@/components/ui/segmented";
import { cn } from "@/lib/cn";
import { mediumDate } from "@/lib/dates";

import { Resources } from "./Learn";
import { OUTCOMES, type InterviewLog, type Logs, type Question } from "./types";

export type LogActions = {
  add: () => void;
  draft: (log: InterviewLog) => void;
  saveAnswer: (question: Question, answer: string) => void;
  improved: (question: Question, improved: boolean) => void;
  keep: (proposalId: string) => void;
  dismiss: (proposalId: string) => void;
  remove: (log: InterviewLog) => void;
};

const date = (iso: string) => mediumDate(new Date(`${iso}T12:00:00+05:30`));
const toImprove = (log: InterviewLog) => log.questions.filter((each) => !each.improved).length;
const unanswered = (log: InterviewLog) =>
  log.questions.some((each) => !each.better && !each.suggestion);

function AnswerBox({
  question,
  actions,
  busy,
}: {
  question: Question;
  actions: LogActions;
  busy: boolean;
}) {
  const [said, setSaid] = useState(question.answer);
  const id = `said-${question.id}`;
  const suggestion = question.suggestion;
  const better = question.better || suggestion?.better;
  const improve = question.improve || suggestion?.improve;
  return (
    <div className="grid animate-fade-in gap-4 pb-5 md:grid-cols-2">
      <div className="flex flex-col gap-3.5">
        <div className="flex flex-col gap-1">
          <label htmlFor={id} className="kicker">
            What you said
          </label>
          <Textarea
            id={id}
            rows={3}
            maxLength={4_000}
            value={said}
            onChange={(event) => setSaid(event.target.value)}
            onBlur={() => said !== question.answer && actions.saveAnswer(question, said)}
          />
        </div>
        {improve && (
          <div className="flex flex-col gap-1">
            <span className="kicker text-red">To improve</span>
            <span className="text-sm">{improve}</span>
          </div>
        )}
        {question.resources.length > 0 && (
          <div className="flex flex-col gap-1.5">
            <span className="kicker">Resources</span>
            <Resources items={question.resources} />
          </div>
        )}
      </div>
      <div className="flex flex-col gap-3">
        {better ? (
          <div className="flex flex-col gap-1.5 rounded-[10px] bg-green-soft px-4 py-3.5">
            <span className="kicker text-green">
              {suggestion ? "A better answer · AI suggestion" : "A better answer"}
            </span>
            <span className="text-[15px] whitespace-pre-line">{better}</span>
          </div>
        ) : (
          <p className="text-sm text-ink-3">No suggested answer yet.</p>
        )}
        <div className="flex flex-wrap items-center gap-3">
          {suggestion && (
            <>
              <Button
                variant="ink"
                size="sm"
                disabled={busy}
                onClick={() => actions.keep(suggestion.proposal_id)}
              >
                Keep this answer
              </Button>
              <Button
                size="sm"
                disabled={busy}
                onClick={() => actions.dismiss(suggestion.proposal_id)}
              >
                Dismiss
              </Button>
            </>
          )}
          <Button asChild variant="primary" size="sm">
            <Link href="/prepare">Practise this</Link>
          </Button>
          <Button
            size="sm"
            disabled={busy}
            aria-pressed={question.improved}
            onClick={() => actions.improved(question, !question.improved)}
          >
            {question.improved ? "✓ Improved" : "Mark as improved"}
          </Button>
        </div>
      </div>
    </div>
  );
}

function Questions({
  log,
  actions,
  busy,
}: {
  log: InterviewLog;
  actions: LogActions;
  busy: boolean;
}) {
  const [weakOnly, setWeakOnly] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const shown = log.questions.filter((each) => !weakOnly || !each.improved);
  return (
    <>
      <Segmented
        label="Filter questions"
        className="self-start"
        value={weakOnly ? "weak" : "all"}
        onChange={(value) => setWeakOnly(value === "weak")}
        options={[
          { value: "all", label: "All" },
          { value: "weak", label: "Improve" },
        ]}
      />
      <ul>
        {shown.map((question) => (
          <li key={question.id} className="border-t border-rule">
            <button
              type="button"
              aria-expanded={open === question.id}
              onClick={() => setOpen(open === question.id ? null : question.id)}
              className="flex w-full items-start gap-3.5 py-4 text-left"
            >
              <span className="flex min-w-0 flex-1 flex-col gap-1">
                {question.topic && <span className="kicker">{question.topic}</span>}
                <span className="font-semibold">{question.text}</span>
              </span>
              <span
                className={cn(
                  "shrink-0 text-[13px] font-semibold",
                  question.improved ? "text-green" : "text-red-ink",
                )}
              >
                {question.improved ? "Improved" : "To improve"}
              </span>
              <span aria-hidden="true" className="shrink-0 text-xl leading-tight text-ink-3">
                {open === question.id ? "−" : "+"}
              </span>
            </button>
            {open === question.id && (
              <AnswerBox
                key={`${question.id}:${question.answer}`}
                question={question}
                actions={actions}
                busy={busy}
              />
            )}
          </li>
        ))}
      </ul>
      {shown.length === 0 && (
        <p className="border-t border-rule py-4 text-sm text-ink-3">
          Nothing left to improve here.
        </p>
      )}
    </>
  );
}

/** What was asked, and how to answer next time (FR-124, FR-127). */
export function InterviewLogView({
  data,
  actions,
  busy,
  notice,
}: {
  data: Logs;
  actions: LogActions;
  busy: boolean;
  /** Why answers could not be drafted, if so. */
  notice: string | null;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  const chosen = data.logs.find((log) => log.id === picked) ?? data.logs[0];
  if (!chosen) {
    return (
      <EmptyState
        title="No interviews logged yet"
        action={
          <Button variant="primary" onClick={actions.add}>
            + Log an interview
          </Button>
        }
      >
        After an interview, write down what they asked. NxtRole drafts a better answer for each
        question and shows what to practise.
      </EmptyState>
    );
  }
  return (
    <section aria-label="Interview log" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1.5">
          <span className="kicker">
            Interview log · {data.companies} {data.companies === 1 ? "company" : "companies"} ·{" "}
            {data.questions} {data.questions === 1 ? "question" : "questions"}
          </span>
          <h2 className="heading text-[28px] leading-tight md:text-[36px]">
            What they asked, and how to answer next time
          </h2>
        </div>
        <Button variant="ink" onClick={actions.add}>
          + Log an interview
        </Button>
      </div>
      {notice && (
        <p role="status" className="rounded-[10px] bg-amber-soft px-3.5 py-2.5 text-sm">
          {notice}
        </p>
      )}
      {data.patterns.length > 0 && (
        <div className="flex flex-col gap-3 rounded-[var(--radius-panel)] border border-rule bg-card px-5 py-4">
          <h3 className="kicker text-red">Improve next · patterns across your interviews</h3>
          <ul className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {data.patterns.map((weak) => (
              <li key={weak.topic} className="flex flex-col gap-1">
                <span className="heading text-[21px]">{weak.topic}</span>
                <span className="text-[13px] text-ink-2">{weak.why}</span>
                <Link
                  href="/prepare"
                  className="inline-flex min-h-8 items-center text-[13px] font-semibold"
                >
                  Practise in a mock interview →
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex flex-wrap overflow-hidden rounded-[var(--radius-panel)] border border-rule">
        <ul
          aria-label="Interviews"
          className="flex min-w-0 flex-[1_1_240px] flex-col md:max-w-[300px] md:border-r md:border-rule"
        >
          {data.logs.map((log) => (
            <li key={log.id} className="border-b border-rule">
              <button
                type="button"
                aria-pressed={log.id === chosen.id}
                onClick={() => setPicked(log.id)}
                className={cn(
                  "flex w-full flex-col gap-1 px-4 py-3.5 text-left",
                  log.id === chosen.id && "bg-card shadow-[inset_3px_0_0_var(--color-blue)]",
                )}
              >
                <span className="flex items-baseline justify-between gap-2">
                  <span className="font-semibold">{log.company}</span>
                  <span className="text-[13px] text-ink-2">{OUTCOMES[log.outcome]}</span>
                </span>
                <span className="text-[13px] text-ink-2">
                  {[log.role, date(log.held_on)].filter(Boolean).join(" · ")}
                </span>
                <span className="kicker text-[11px]">
                  {log.questions.length} {log.questions.length === 1 ? "question" : "questions"} ·{" "}
                  {toImprove(log)} to improve
                </span>
              </button>
            </li>
          ))}
        </ul>
        <div className="flex min-w-0 flex-[999_1_420px] flex-col gap-4 bg-card px-5 py-6 md:px-7">
          <div className="flex flex-col gap-1.5">
            <span className="kicker">
              {[chosen.round, date(chosen.held_on), OUTCOMES[chosen.outcome]]
                .filter(Boolean)
                .join(" · ")}
            </span>
            <h3 className="heading text-[34px] leading-tight">{chosen.company}</h3>
          </div>
          {chosen.feedback && (
            <div className="flex flex-col gap-0.5 rounded-[10px] bg-paper-2 px-3.5 py-3">
              <span className="kicker">What they said</span>
              <span className="text-sm whitespace-pre-line">{chosen.feedback}</span>
            </div>
          )}
          {unanswered(chosen) && (
            <Button className="self-start" loading={busy} onClick={() => actions.draft(chosen)}>
              Draft answers
            </Button>
          )}
          <Questions key={chosen.id} log={chosen} actions={actions} busy={busy} />
          <button
            type="button"
            disabled={busy}
            onClick={() => actions.remove(chosen)}
            className="hit-target self-start text-[13px] text-ink-3 underline"
          >
            Delete this interview
          </button>
        </div>
      </div>
    </section>
  );
}
