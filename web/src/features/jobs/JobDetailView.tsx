"use client";

import Link from "next/link";
import { TrustBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FormProblem } from "@/components/ui/form-problem";
import { Kicker, Panel } from "@/components/ui/layout";
import { BackLink } from "@/components/layout/screen";
import { cn } from "@/lib/cn";
import { mediumDate, shortDateTime } from "@/lib/dates";
import { useAction } from "@/lib/useAction";

import { JobCompany, JobPeople } from "./Company";
import { Description } from "./Description";
import { FitSection, LabelButtons, RuleNotice } from "./Fit";
import { experienceWords, placeWords, postedWords, salaryWords, sourceWords } from "./format";
import { NotForMe } from "./NotForMe";
import { TrustCheck } from "./TrustCheck";
import type { JobDetail, Label, SkipReason } from "./types";

export type JobActions = {
  save: (saved: boolean) => Promise<void>;
  skip: (reason: SkipReason | null) => Promise<void>;
  keep: () => Promise<void>;
  hideSimilar: () => Promise<void>;
  /** Takes a hidden job back into the list. */
  show: () => Promise<void>;
  report: (rule: string, note: string) => Promise<void>;
  label: (label: Label | null) => Promise<void>;
  /** The owner applied on the company's own page. */
  applied: () => Promise<void>;
  /** Starts an application pack and opens it. */
  pack: () => Promise<void>;
  /** Alerts for new jobs of this company. */
  alerts: (on: boolean) => Promise<void>;
};

const LEVEL_NOTES = {
  high: "No warning signs found.",
  check: "Look at the notes below before you spend time on it.",
  risky: "This has the signs of a job scam.",
} as const;

/** The page of one job: its trust check, words, history and what you can do. */
export function JobDetailView({
  job,
  actions,
  now,
}: {
  job: JobDetail;
  actions: JobActions;
  now: Date;
}) {
  const level = job.trust?.level ?? "check";
  const risky = level === "risky" && !job.state.kept_despite_risky;
  const save = useAction(actions.save);
  const keep = useAction(actions.keep);
  const hide = useAction(actions.hideSimilar);
  const show = useAction(actions.show);
  const applied = useAction(actions.applied);
  const pack = useAction(actions.pack);
  // A post with red flags, or one added by hand, has no page known to be the company's.
  const known = level !== "risky" && !job.added_by_you;
  const problem =
    save.problem ?? keep.problem ?? hide.problem ?? show.problem ?? applied.problem ?? pack.problem;
  const link = job.apply_url ?? job.url;
  const others = job.sightings.length - 1;

  return (
    <>
      <BackLink label="Jobs" href="/jobs" />
      <header className="flex flex-col gap-2.5 md:border-b-2 md:border-ink md:pb-[22px]">
        <Kicker>
          {postedWords(job, now)} · {sourceWords(job)}
          {job.closed_at ? " · Closed" : ""}
        </Kicker>
        <h1 className="heading text-[32px] leading-[1.05] break-words md:text-[48px]">
          {job.title}
        </h1>
        <p className="text-ink-2 md:text-lg">
          {job.company} · {placeWords(job)} · {salaryWords(job)} · {experienceWords(job)}
        </p>
        <div className="flex flex-wrap items-center gap-2.5 pt-1">
          <TrustBadge level={level} />
          <span className="text-ink-2">
            {LEVEL_NOTES[level]}
            {job.state.kept_despite_risky && " You chose to keep it."}
          </span>
        </div>
      </header>

      <RuleNotice rules={job.hidden_by_rules} />

      {/*
        A phone is one column: the columns dissolve ("contents") and "order" places the
        buttons where its mock has them, first for a normal job and after the flags for a risky one.
      */}
      <div className="flex flex-col gap-8 lg:flex-row lg:items-start lg:gap-10">
        <div className="contents lg:flex lg:min-w-0 lg:flex-[999_1_0] lg:flex-col lg:gap-8">
          {risky ? (
            <section className="flex flex-col gap-2 rounded-[var(--radius-panel)] border border-red bg-red-soft p-5">
              <span className="kicker text-red-ink">Not scored · not sent to AI</span>
              <h2 className="text-lg font-semibold">
                Don’t pay anything, and don’t share Aadhaar, PAN or bank details.
              </h2>
              <p className="text-sm text-ink-2">
                Risky jobs skip the AI. You can still keep it if you know the company.
              </p>
            </section>
          ) : (
            <div className="flex flex-col gap-4">
              <FitSection fit={job.fit} />
              <LabelButtons chosen={job.label} onChoose={actions.label} />
            </div>
          )}

          <TrustCheck signals={job.signals} onReport={actions.report} />

          <section aria-labelledby="words-title" className="flex flex-col gap-2.5 max-lg:order-2">
            <h2 id="words-title" className="heading text-[22px]">
              Description
            </h2>
            {job.notice_requirement && (
              <p className="text-sm font-semibold">{job.notice_requirement}</p>
            )}
            <Description text={job.description} />
          </section>

          <section aria-labelledby="people-title" className="flex flex-col gap-2 max-lg:order-2">
            <h2 id="people-title" className="heading text-[22px]">
              People you know
            </h2>
            <JobPeople people={job.people} />
          </section>

          <section aria-labelledby="company-title" className="flex flex-col gap-2.5 max-lg:order-2">
            <h2 id="company-title" className="heading text-[22px]">
              The company
            </h2>
            <JobCompany company={job.company_info} onAlerts={actions.alerts} />
          </section>

          <Panel className="flex flex-col gap-2.5 max-lg:order-2">
            <h2 className="heading text-xl">Duplicates and history</h2>
            <p className="text-sm">
              {others > 0 ? `Listed ${job.sightings.length} times, shown once.` : "Listed once."}{" "}
              {job.repost_count > 0 &&
                `Reposted ${job.repost_count} ${job.repost_count === 1 ? "time" : "times"}.`}
            </p>
            <p className="text-sm text-ink-2">
              {job.closed_at
                ? `Closed. It was listed for ${job.days_open} days.`
                : `Open for ${job.days_open} ${job.days_open === 1 ? "day" : "days"} that NxtRole knows of.`}{" "}
              First seen {mediumDate(new Date(job.first_seen_at))}.
            </p>
          </Panel>
        </div>

        <aside className="contents lg:flex lg:min-w-0 lg:max-w-[340px] lg:flex-[1_1_300px] lg:flex-col lg:gap-5">
          <Panel
            raised
            className={cn("flex flex-col gap-3", risky ? "max-lg:order-1" : "max-lg:order-first")}
          >
            <Kicker>Next step</Kicker>
            {link && !risky && (
              <Button asChild variant="primary" size="lg">
                <a href={link} target="_blank" rel="noopener noreferrer">
                  {known ? "Open the official job page" : "Open the posting"}{" "}
                  <span aria-hidden="true">↗</span>
                </a>
              </Button>
            )}
            {!risky && !job.closed_at && (
              <Button loading={pack.busy} onClick={() => void pack.run()}>
                Make application pack
              </Button>
            )}
            {!risky && (
              <Button asChild>
                <Link href={`/companies/${job.company_id}`}>Research the company</Link>
              </Button>
            )}
            {job.state.hidden && (
              <>
                <p role="status" className="text-sm font-semibold">
                  ✓ Hidden from your list.
                </p>
                <Button loading={show.busy} onClick={() => void show.run()}>
                  Show it again
                </Button>
              </>
            )}
            {risky && !job.state.hidden && (
              <Button variant="ink" loading={hide.busy} onClick={() => void hide.run()}>
                {job.similar > 0 ? "Hide it and similar posts" : "Hide this post"}
              </Button>
            )}
            {risky && (
              <Button loading={keep.busy} onClick={() => void keep.run()}>
                I know this company, keep it
              </Button>
            )}
            {!risky &&
              (job.applied_at ? (
                <p role="status" className="text-sm font-semibold">
                  ✓ Applied on {mediumDate(new Date(job.applied_at))}.
                </p>
              ) : (
                <Button loading={applied.busy} onClick={() => void applied.run()}>
                  I applied
                </Button>
              ))}
            <Button
              loading={save.busy}
              aria-pressed={job.state.saved}
              onClick={() => void save.run(!job.state.saved)}
            >
              {job.state.saved ? "✓ Saved" : "Save"}
            </Button>
            {risky && link && (
              <a
                href={link}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex min-h-11 items-center text-sm font-semibold text-ink-2"
              >
                Open the posting ↗
              </a>
            )}
            <FormProblem>{problem}</FormProblem>
          </Panel>

          <div className="max-lg:order-3">
            <NotForMe
              chosen={job.state.skipped ? job.state.skip_reason : null}
              onChoose={actions.skip}
            />
          </div>

          <section className="flex flex-col gap-1.5 border-t border-rule pt-4 max-lg:order-3">
            <Kicker>Sources of this page</Kicker>
            <ul className="flex flex-col gap-1 text-sm text-ink-2">
              {job.sightings.map((seen) => (
                <li key={`${seen.source}-${seen.seen_at}-${seen.url}`} className="break-words">
                  {seen.source} · checked {shortDateTime(new Date(seen.seen_at))}
                </li>
              ))}
            </ul>
          </section>
        </aside>
      </div>
    </>
  );
}
