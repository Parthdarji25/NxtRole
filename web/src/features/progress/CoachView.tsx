"use client";

import Link from "next/link";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";

import type { Coach, Group } from "./types";

export function duration(hours: number | null): string {
  if (hours === null) return "none yet";
  if (hours < 1) return `${Math.round(hours * 60)} m`;
  if (hours < 48) {
    const minutes = Math.round(hours * 60);
    return `${Math.floor(minutes / 60)} h ${minutes % 60} m`;
  }
  return `${Math.round(hours / 24)} days`;
}

export const groupWords = (group: Group) =>
  `${group.replied} of ${group.total} · ${group.percent === null ? "too few" : `${group.percent}%`}`;

/** The highest bar fills the row; the others are drawn against it. */
const widest = (rows: Group[]) => Math.max(1, ...rows.map((row) => row.percent ?? 0));

function Section({ title, note, rows }: Coach["sections"][number]) {
  const top = widest(rows);
  return (
    <section aria-label={title} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 className="heading text-2xl">{title}</h2>
        <span className="text-[13px] text-ink-3">{note}</span>
      </div>
      <ul className="flex flex-col gap-3">
        {rows.map((row) => (
          <li
            key={row.label}
            className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3.5 gap-y-1 md:grid-cols-[190px_minmax(0,1fr)_150px]"
          >
            <span className="font-semibold">{row.label}</span>
            <span
              aria-hidden="true"
              className="h-3.5 rounded-sm bg-rule max-md:order-3 max-md:col-span-2"
            >
              <span
                className="block h-full rounded-sm bg-ink"
                style={{ width: `${((row.percent ?? 0) / top) * 100}%` }}
              />
            </span>
            <span
              className={cn(
                "text-right font-mono text-xs",
                row.percent === null ? "text-ink-3" : "text-ink",
              )}
            >
              {groupWords(row)}
            </span>
          </li>
        ))}
        {rows.length === 0 && <li className="text-sm text-ink-3">Nothing to compare yet.</li>}
      </ul>
    </section>
  );
}

export type CoachActions = {
  plan: (planned: boolean) => void;
  addRule: () => void;
  dismissRule: () => void;
};

/** The weekly coach: code counts, the words only explain (FR-122, FR-123). */
export function CoachView({
  coach,
  actions,
  busy,
}: {
  coach: Coach;
  actions: CoachActions;
  busy: boolean;
}) {
  const week = coach.week;
  const numbers = [
    { value: String(week.applied), label: "applied this week" },
    { value: String(week.replies), label: week.replies === 1 ? "reply" : "replies" },
    { value: String(week.interviews), label: "moved to interview" },
    { value: duration(week.median_hours_to_apply), label: "median time to apply" },
  ];
  return (
    <div className="flex flex-wrap items-start gap-10">
      <div className="flex min-w-0 flex-[999_1_520px] flex-col gap-8">
        {coach.sections.map((section) => (
          <Section key={section.title} {...section} />
        ))}
        <p className="border-t border-rule pt-3.5 text-[13px] text-ink-3">
          Bars show reply rate: replies ÷ applications. Code does the counting; the AI only words
          the advice. Groups under 5 applications are marked “too few”.
        </p>
      </div>
      <aside className="flex min-w-0 flex-[1_1_300px] flex-col gap-5">
        <section
          aria-labelledby="change-title"
          className="flex flex-col gap-3 rounded-[var(--radius-panel)] border border-rule-2 bg-card p-5 shadow-overlay"
        >
          <h2 id="change-title" className="kicker text-blue">
            One change for next week
          </h2>
          <p className="heading text-2xl leading-tight">{coach.advice}</p>
          <span className="text-sm text-ink-2">{coach.why}</span>
          <Button
            variant={coach.planned ? "outline" : "primary"}
            className={cn(
              coach.planned &&
                "border-green bg-green-soft text-green hover:bg-green-soft hover:text-green",
            )}
            aria-pressed={coach.planned}
            disabled={busy}
            onClick={() => actions.plan(!coach.planned)}
          >
            {coach.planned ? "✓ Added to next week" : "Add to next week"}
          </Button>
        </section>
        {coach.rule && (
          <section
            aria-labelledby="rule-title"
            className="flex flex-col gap-2.5 rounded-[var(--radius-panel)] border border-rule-2 px-5 py-4"
          >
            <h2 id="rule-title" className="kicker">
              Suggested rule · needs your OK
            </h2>
            <span className="font-semibold">{coach.rule.text}</span>
            {coach.rule.reason && <span className="text-sm text-ink-2">{coach.rule.reason}</span>}
            <div className="flex flex-wrap gap-2.5">
              <Button variant="ink" size="sm" disabled={busy} onClick={actions.addRule}>
                Add the rule
              </Button>
              <Button size="sm" disabled={busy} onClick={actions.dismissRule}>
                Not now
              </Button>
            </div>
            <Link
              href="/settings/sources"
              className="inline-flex min-h-11 items-center text-[13px] font-semibold"
            >
              All your rules →
            </Link>
          </section>
        )}
        <dl className="grid grid-cols-2 gap-2">
          {numbers.map((each) => (
            <div
              key={each.label}
              className="flex flex-col-reverse justify-end rounded-lg border border-rule bg-card p-3"
            >
              <dt className="text-xs text-ink-3">{each.label}</dt>
              <dd className="heading text-2xl">{each.value}</dd>
            </div>
          ))}
        </dl>
      </aside>
    </div>
  );
}
