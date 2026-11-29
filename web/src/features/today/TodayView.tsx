"use client";

import Link from "next/link";
import { useState } from "react";

import { Screen } from "@/components/layout/screen";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { Banner, EmptyState } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { Kicker } from "@/components/ui/layout";
import { EMPTY_STATES } from "@/content/emptyStates";
import { ageWords } from "@/features/jobs/format";
import { mediumDate, shortDateTime } from "@/lib/dates";

import { MatchRow } from "./MatchRow";
import type { AiNow, Today, TodayActions } from "./types";

const TOP = 5;
const DAY = 86_400_000;

const matchesWords = (count: number) => `${count} strong ${count === 1 ? "match" : "matches"}`;

/** The sentence under the greeting, from the real counts (FR-085). */
export function leadWords(today: Today): string {
  if (!today.day) return "Your short list appears here every morning.";
  const waiting = today.matches.length;
  if (waiting > 0) {
    return `${matchesWords(waiting)} ${waiting === 1 ? "is" : "are"} waiting today.`;
  }
  if (today.dismissed > 0 || today.stats.strong > 0) return "That’s everything for today.";
  return "No strong matches today.";
}

/** Why the list is empty. */
function whyEmpty(today: Today): string {
  const { new_jobs: seen, hidden_by_rules: rules, hidden_by_safety: safety } = today.stats;
  const parts = [`NxtRole saw ${seen} new ${seen === 1 ? "job" : "jobs"} in the last day.`];
  if (rules > 0) parts.push(`Your rules hide ${rules}.`);
  if (safety > 0) parts.push(`Safety rules hide ${safety}.`);
  if (today.stats.scores_waiting > 0) {
    parts.push(`${today.stats.scores_waiting} wait for their AI score.`);
  }
  if (!today.has_profile) parts.push("Approve your profile so jobs can be scored.");
  return parts.join(" ");
}

const AI_WORDS: Record<Exclude<AiNow["status"], "normal">, { tag: string; text: string }> = {
  using_backup: { tag: "Using backup", text: "The main model is busy, so a backup is used." },
  limits_used: {
    tag: "All limits used",
    text: "Today’s free AI limit is used up. Your jobs are all here; scores finish later.",
  },
  not_set_up: { tag: "AI not set up", text: "Jobs are not scored until AI is set up." },
  privacy_not_confirmed: {
    tag: "AI paused",
    text: "Confirm Zero Data Retention before anything personal is sent to AI.",
  },
};

function AiBanner({ ai }: { ai: AiNow }) {
  if (ai.status === "normal") return null;
  const { tag, text } = AI_WORDS[ai.status];
  return (
    <Banner
      tag={tag}
      action={
        <Link href="/settings?section=ai" className="text-sm font-semibold">
          See AI models →
        </Link>
      }
    >
      {text}
      {ai.waiting > 0 && ` ${ai.waiting} scores are waiting.`}
    </Banner>
  );
}

/** The week ahead. Interviews and deadlines are added from the Pipeline (a later update). */
function Week({ now }: { now: Date }) {
  const days = Array.from({ length: 7 }, (_, index) => new Date(now.getTime() + index * DAY));
  const part = (date: Date, options: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("en-GB", { ...options, timeZone: "Asia/Kolkata" }).format(date);
  return (
    <section aria-labelledby="week-title" className="flex flex-col gap-3">
      <h2 id="week-title" className="heading text-[26px] md:text-[30px]">
        This week
      </h2>
      <ol className="grid grid-cols-7 gap-1 md:gap-2">
        {days.map((date, index) => (
          <li
            key={date.toISOString()}
            className="flex flex-col items-center gap-0.5 rounded-lg border border-rule py-2"
          >
            <span className="text-[11px] text-ink-3">{part(date, { weekday: "short" })}</span>
            <span className="font-mono text-sm">{part(date, { day: "numeric" })}</span>
            {index === 0 && <span className="kicker text-[10px] text-blue">Today</span>}
          </li>
        ))}
      </ol>
      <p className="text-[13px] text-ink-2">
        Interviews, deadlines and to-dos will show here once you track applications.
      </p>
    </section>
  );
}

function Fresh({ today, now }: { today: Today; now: Date }) {
  if (today.fresh.length === 0) return null;
  return (
    <section
      aria-labelledby="fresh-title"
      className="flex flex-col gap-2 rounded-[var(--radius-panel)] border border-blue bg-blue-soft p-4 max-md:hidden"
    >
      <h2 id="fresh-title" className="kicker text-blue-ink">
        Fresh · posted in the last hour
      </h2>
      <ul>
        {today.fresh.map((match) => (
          <li key={match.id} className="flex flex-wrap justify-between gap-3 py-1 text-sm">
            <Link href={`/jobs/${match.id}`} className="font-semibold">
              {match.title} · {match.company}
            </Link>
            <span className="font-mono text-xs text-ink-2">
              {match.score}% · Posted {ageWords(match.posted_at ?? match.first_seen_at, now)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Matches({ today, actions }: { today: Today; actions: TodayActions }) {
  const [all, setAll] = useState(false);
  const shown = all ? today.matches : today.matches.slice(0, TOP);
  return (
    <section aria-labelledby="matches-title" className="flex min-w-0 flex-[999_1_520px] flex-col">
      <h2 id="matches-title" className="heading pb-2 text-[26px] md:text-[30px]">
        Strong matches today
      </h2>
      {today.matches.length === 0 ? (
        <EmptyState title="Nothing waiting">{whyEmpty(today)}</EmptyState>
      ) : (
        shown.map((match, index) => (
          <MatchRow key={match.id} match={match} number={index + 1} actions={actions} />
        ))
      )}
      {today.matches.length > TOP && (
        <Button className="mt-3 self-start" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${today.matches.length}`}
        </Button>
      )}
    </section>
  );
}

function NeedsYou({ count }: { count: number }) {
  return (
    <section aria-labelledby="needs-title" className="flex flex-col">
      <div className="flex items-baseline justify-between border-b border-rule pb-2.5">
        <h2 id="needs-title" className="heading text-[26px]">
          Needs you
        </h2>
        <span className="font-mono text-xs text-ink-3">{count}</span>
      </div>
      {count === 0 ? (
        <p className="py-3.5 text-sm text-ink-3">Nothing needs you right now.</p>
      ) : (
        <div className="flex flex-col gap-1.5 border-b border-rule py-3.5">
          <Kicker>Suggestion</Kicker>
          <span className="text-[15px]">
            {count === 1
              ? "A suggested change to your profile waits for your OK."
              : `${count} suggested changes wait for your OK.`}
          </span>
          <Link href="/onboarding?step=1" className="text-sm font-semibold">
            Review →
          </Link>
        </div>
      )}
    </section>
  );
}

/** The Today screen (FR-076 to FR-086). */
export function TodayView({
  kicker,
  title,
  today,
  ai,
  actions,
  now,
}: {
  kicker: string;
  title: string;
  today: Today;
  ai: AiNow | null;
  actions: TodayActions;
  now: Date;
}) {
  const nothingSetUp = !today.day && (!today.has_profile || today.watches === 0);
  return (
    <Screen kicker={kicker} title={title} lead={leadWords(today)}>
      {ai && <AiBanner ai={ai} />}
      {nothingSetUp ? (
        <EmptyScreenState content={EMPTY_STATES.today} />
      ) : !today.day ? (
        <EmptyState title="Your first brief is on its way">
          It is made by the next morning run. You can read your companies’ jobs on the Jobs screen
          now.
        </EmptyState>
      ) : (
        <>
          {today.made_at && (
            <p className="text-[13px] text-ink-3">
              {today.stale
                ? `From ${mediumDate(new Date(today.made_at))}: today’s brief has not been made yet.`
                : `Made ${shortDateTime(new Date(today.made_at))}.`}
            </p>
          )}
          <Fresh today={today} now={now} />
          <Week now={now} />
          <div className="flex flex-wrap items-start gap-12">
            <Matches today={today} actions={actions} />
            <aside className="flex min-w-0 flex-[1_1_300px] flex-col gap-9">
              <NeedsYou count={today.needs_you} />
            </aside>
          </div>
        </>
      )}
    </Screen>
  );
}
