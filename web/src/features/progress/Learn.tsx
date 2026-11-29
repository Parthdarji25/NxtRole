"use client";

import Link from "next/link";

import { Button } from "@/components/ui/button";
import { lakh } from "@/features/pipeline/money";

import type { Cold, Learn, Resource } from "./types";

export function Resources({ items }: { items: Resource[] }) {
  if (items.length === 0) return null;
  return (
    <span className="flex flex-wrap gap-x-4 gap-y-1">
      {items.map((item) => (
        <span key={item.url} className="text-sm">
          <a
            href={item.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-8 items-center font-semibold"
          >
            {item.label} ↗
          </a>{" "}
          <span className="text-xs text-ink-3">{item.source}</span>
        </span>
      ))}
    </span>
  );
}

/** Where a figure sits between the lowest and highest shown, as a share of the bar. */
const place = (value: number, from: number, to: number) =>
  Math.min(100, Math.max(0, ((value - from) / Math.max(1, to - from)) * 100));

export function marketWords(market: Learn["market"]): string | null {
  const { target, median } = market;
  if (target === null || median === null) return null;
  const where = target > median ? "above" : target < median ? "below" : "at";
  return `Your lowest pay, ${lakh(target)}, is ${where} the median.`;
}

function Market({ market }: { market: Learn["market"] }) {
  const title = [
    "Your market",
    ...market.titles.slice(0, 2),
    `${market.postings} ${market.postings === 1 ? "posting" : "postings"}`,
  ];
  const known = market.low !== null && market.median !== null && market.high !== null;
  const from = known ? Math.min(market.low!, market.target ?? market.low!) * 0.8 : 0;
  const to = known ? Math.max(market.high!, market.target ?? market.high!) * 1.2 : 1;
  const words = marketWords(market);
  return (
    <section aria-label="Your market" className="flex flex-col gap-3">
      <h2 className="kicker">{title.join(" · ")}</h2>
      {known ? (
        <>
          <p className="heading text-[36px] leading-none md:text-[44px]">
            {lakh(market.low!)} to {lakh(market.high!)}{" "}
            <span className="text-xl text-ink-2">typical · median {lakh(market.median!)}</span>
          </p>
          <div aria-hidden="true" className="relative h-7">
            <div className="absolute inset-x-0 top-3 h-1.5 rounded-sm bg-rule" />
            <div
              className="absolute top-3 h-1.5 rounded-sm bg-blue"
              style={{
                left: `${place(market.low!, from, to)}%`,
                width: `${place(market.high!, from, to) - place(market.low!, from, to)}%`,
              }}
            />
            {market.target !== null && (
              <div
                className="absolute top-1 h-5 w-[3px] bg-red"
                style={{ left: `${place(market.target, from, to)}%` }}
              />
            )}
          </div>
          {words && <p className="text-[13px] text-ink-2">{words}</p>}
        </>
      ) : (
        <p className="text-sm text-ink-2">
          Too few postings state their pay to show a typical figure. Five are needed.
        </p>
      )}
    </section>
  );
}

/** "What to learn": the skills your matches ask for that you lack (FR-125, FR-126). */
export function LearnView({
  learn,
  cold,
  plan,
  close,
  busy,
}: {
  learn: Learn;
  cold: Cold[];
  plan: (skill: string, planned: boolean) => void;
  close: (card: Cold) => void;
  busy: boolean;
}) {
  return (
    <div className="flex flex-wrap items-start gap-12">
      <section aria-label="Worth learning next" className="flex min-w-0 flex-[1_1_360px] flex-col">
        <h2 className="kicker pb-2.5">Worth learning next</h2>
        {learn.skills.length === 0 && (
          <p className="border-t border-rule py-3.5 text-sm text-ink-2">
            {learn.matches === 0
              ? "Once jobs are scored against your profile, the skills they ask for and you lack show here."
              : "Your best matches ask for nothing your profile lacks."}
          </p>
        )}
        <ul>
          {learn.skills.map((skill) => (
            <li
              key={skill.name}
              className="flex flex-wrap items-center gap-4 border-t border-rule py-3.5"
            >
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="heading text-[22px]">{skill.name}</span>
                <span className="text-[13px] text-ink-2">
                  In {skill.percent}% of your {learn.matches} matches · {skill.jobs}{" "}
                  {skill.jobs === 1 ? "job" : "jobs"}
                </span>
                <Resources items={skill.resources} />
              </span>
              <Button
                size="sm"
                disabled={busy}
                aria-pressed={skill.planned}
                aria-label={`${skill.planned ? "In your plan" : "Add to plan"}: ${skill.name}`}
                onClick={() => plan(skill.name, !skill.planned)}
              >
                {skill.planned ? "✓ In your plan" : "Add to plan"}
              </Button>
            </li>
          ))}
        </ul>
        {learn.topics.length > 0 && (
          <div className="flex flex-col pt-6">
            <h2 className="kicker pb-2.5">From your interviews</h2>
            <ul>
              {learn.topics.map((topic) => (
                <li key={topic.topic} className="flex flex-col border-t border-rule py-3">
                  <span className="font-semibold">{topic.topic}</span>
                  <span className="text-[13px] text-ink-2">{topic.why}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
      <div className="flex min-w-0 flex-[1_1_360px] flex-col gap-8">
        <Market market={learn.market} />
        <section aria-label="Going cold" className="flex flex-col">
          <h2 className="kicker pb-2.5">Going cold</h2>
          {cold.length === 0 && (
            <p className="border-t border-rule py-3.5 text-sm text-ink-2">
              No application has been quiet for longer than usual.
            </p>
          )}
          <ul>
            {cold.map((card) => (
              <li
                key={card.application_id}
                className="flex flex-wrap items-center gap-3 border-t border-rule py-3.5"
              >
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="font-semibold">{card.company}</span>
                  <span className="text-[13px] text-ink-2">{card.note}</span>
                </span>
                {card.action === "follow_up" ? (
                  <Link
                    href="/follow-ups"
                    className="inline-flex min-h-11 items-center text-[13px] font-semibold"
                  >
                    Review follow-up
                  </Link>
                ) : (
                  <Button
                    size="sm"
                    disabled={busy}
                    aria-label={`Close as ghosted: ${card.company}`}
                    onClick={() => close(card)}
                  >
                    Close as ghosted
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
