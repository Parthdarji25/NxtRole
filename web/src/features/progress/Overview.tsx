"use client";

import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { EmptyState } from "@/components/states/states";
import { EMPTY_STATES } from "@/content/emptyStates";
import { cn } from "@/lib/cn";

import type { Funnel, Group, Overview } from "./types";

/** Fewer than this and a share says nothing. */
export const ENOUGH = 5;

export function share(part: number, applied: number): string {
  if (applied < ENOUGH) return "too few for a rate";
  return `${Math.round((part * 100) / applied)}% of applied`;
}

function steps(funnel: Funnel, days: number) {
  return [
    { label: "Applied", value: funnel.applied, note: `in the last ${days} days` },
    { label: "Replied", value: funnel.replied, note: share(funnel.replied, funnel.applied) },
    {
      label: "Interviews",
      value: funnel.interviews,
      note: share(funnel.interviews, funnel.applied),
    },
    { label: "Offers", value: funnel.offers, note: share(funnel.offers, funnel.applied) },
  ];
}

export function Bars({ rows }: { rows: Group[] }) {
  return (
    <ul className="flex flex-col gap-2">
      {rows.map((row) => (
        <li
          key={row.label}
          className="grid grid-cols-[minmax(0,130px)_1fr_auto] items-center gap-3 text-[13px]"
        >
          <span className="text-ink-2">{row.label}</span>
          <span aria-hidden="true" className="block h-2.5 rounded-sm bg-rule">
            <span
              className="block h-full rounded-sm bg-ink"
              style={{ width: `${row.percent ?? 0}%` }}
            />
          </span>
          <span className="font-mono text-xs">
            {row.percent === null ? "too few" : `${row.percent}%`}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** The funnel and what is working, from the owner's own applications (FR-121). */
export function OverviewView({ overview }: { overview: Overview }) {
  if (overview.applications === 0) {
    return <EmptyScreenState content={EMPTY_STATES.progress} />;
  }
  return (
    <>
      <section aria-label="Funnel" className="grid grid-cols-2 border-b border-rule md:grid-cols-4">
        {steps(overview.funnel, overview.days).map((step, index) => (
          <div
            key={step.label}
            className={cn(
              "flex flex-col gap-1 py-4 pr-4",
              index > 0 && "md:border-l md:border-rule md:pl-5",
            )}
          >
            <span className="kicker">{step.label}</span>
            <span className="heading text-[56px] leading-none md:text-[80px]">{step.value}</span>
            <span className="text-[13px] text-ink-2">{step.note}</span>
          </div>
        ))}
      </section>
      <section aria-labelledby="working-title" className="flex flex-col">
        <h2 id="working-title" className="kicker pb-2.5">
          What’s working
        </h2>
        {overview.findings.length === 0 ? (
          <EmptyState title="Too early to say">
            A pattern needs two groups of at least five applications with different reply rates.
            Keep applying and logging replies.
          </EmptyState>
        ) : (
          overview.findings.map((finding) => (
            <div key={finding.headline} className="flex flex-wrap gap-10 border-t border-rule py-6">
              <div className="flex min-w-0 flex-[1_1_360px] flex-col gap-2">
                <p className="heading text-[24px] leading-tight md:text-[28px]">
                  {finding.headline}
                </p>
                <span className="text-sm text-ink-2">{finding.detail}</span>
              </div>
              <div className="flex min-w-0 flex-[1_1_300px] flex-col justify-center">
                <Bars rows={finding.bars} />
              </div>
            </div>
          ))
        )}
      </section>
    </>
  );
}
