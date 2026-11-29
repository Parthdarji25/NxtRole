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
import type { AiNow, Need, NextInterview, Today, TodayActions } from "./types";
import { isoDay, Week } from "./Week";

const TOP = 5;
const DAY = 86_400_000;
const NEED_NAMES: Record<Need["kind"], string> = {
  offer: "Offer",
  follow_up: "Follow-up",
  suggestion: "Suggestion",
  pack: "Application pack",
  referral: "Referral",
  network: "Network",
  email: "Email",
  calendar: "Calendar",
};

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

function NeedsYou({ needs }: { needs: Need[] }) {
  return (
    <section aria-labelledby="needs-title" className="flex flex-col">
      <div className="flex items-baseline justify-between border-b border-rule pb-2.5">
        <h2 id="needs-title" className="heading text-[26px]">
          Needs you
        </h2>
        <span className="font-mono text-xs text-ink-3">{needs.length}</span>
      </div>
      {needs.length === 0 ? (
        <p className="py-3.5 text-sm text-ink-3">Nothing needs you right now.</p>
      ) : (
        <ul>
          {needs.map((need) => (
            <li
              key={`${need.kind}:${need.text}`}
              className="flex flex-col gap-1.5 border-b border-rule py-3.5"
            >
              <Kicker>{NEED_NAMES[need.kind]}</Kicker>
              <span className="text-[15px]">{need.text}</span>
              <Link
                href={need.href}
                className="inline-flex min-h-8 items-center self-start text-sm font-semibold"
              >
                {need.action} →
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function dayWords(starts: Date, now: Date): string {
  if (isoDay(starts) === isoDay(now)) return "Today";
  return isoDay(starts) === isoDay(new Date(now.getTime() + DAY)) ? "Tomorrow" : "Coming up";
}

function NextUp({ interview, now }: { interview: NextInterview; now: Date }) {
  return (
    <section
      aria-labelledby="next-title"
      className="flex flex-col gap-3 rounded-[var(--radius-panel)] border border-rule bg-card p-5 shadow-overlay"
    >
      <span className="kicker text-red">
        {dayWords(new Date(interview.starts_at), now)} · {interview.when}
      </span>
      <h2 id="next-title" className="heading text-[28px] leading-tight">
        {interview.company}
        <span className="block text-ink-2">
          Round {interview.number} · {interview.round}
        </span>
      </h2>
      <Link
        href={`/pipeline?card=${interview.application_id}`}
        className="inline-flex min-h-11 items-center font-semibold"
      >
        Open the card →
      </Link>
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
  // Interviews, offers, follow-ups and to-dos show even before there is a brief.
  const planned =
    today.needs.length > 0 ||
    today.next_interview !== null ||
    today.week.some((day) => day.items.length > 0);
  const week = <Week days={today.week} nextWeek={today.next_week} now={now} tick={actions.tick} />;
  const aside = (
    <aside className="flex min-w-0 flex-[1_1_300px] flex-col gap-9">
      {today.next_interview && <NextUp interview={today.next_interview} now={now} />}
      <NeedsYou needs={today.needs} />
    </aside>
  );
  return (
    <Screen kicker={kicker} title={title} lead={leadWords(today)}>
      {ai && <AiBanner ai={ai} />}
      {!today.day ? (
        <>
          {planned && week}
          {planned && <div className="flex flex-wrap items-start">{aside}</div>}
          {nothingSetUp ? (
            <EmptyScreenState content={EMPTY_STATES.today} />
          ) : (
            <EmptyState title="Your first brief is on its way">
              It is made by the next morning run. You can read your companies’ jobs on the Jobs
              screen now.
            </EmptyState>
          )}
        </>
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
          {week}
          <div className="flex flex-wrap items-start gap-12">
            <Matches today={today} actions={actions} />
            {aside}
          </div>
        </>
      )}
    </Screen>
  );
}
