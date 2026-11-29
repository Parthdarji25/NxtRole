"use client";

import Link from "next/link";
import { useId } from "react";

import { FormProblem } from "@/components/ui/form-problem";
import { Switch } from "@/components/ui/switch";
import { mediumDate } from "@/lib/dates";
import { useAction } from "@/lib/useAction";

import type { CompanyInfo, Known } from "./types";

/** Who the owner knows there, from their own LinkedIn export (FR-041). */
export function JobPeople({ people }: { people: Known[] }) {
  if (people.length === 0) {
    return (
      <p className="py-2 text-sm text-ink-3">
        No one you know here yet.{" "}
        <Link href="/network" className="font-semibold">
          Import your LinkedIn connections →
        </Link>
      </p>
    );
  }
  return (
    <ul className="flex flex-col">
      {people.map((person) => (
        <li
          key={person.id}
          className="flex flex-wrap items-center gap-x-3.5 gap-y-1 border-b border-rule py-3"
        >
          <span className="flex min-w-0 flex-[1_1_200px] flex-col">
            <span className="font-semibold break-words">{person.name}</span>
            <span className="text-[13px] text-ink-2">
              {person.title ?? "Role not given"}
              {person.connected_on && ` · connected ${mediumDate(new Date(person.connected_on))}`}
            </span>
          </span>
          <Link href="/network" className="inline-flex min-h-11 items-center text-sm font-semibold">
            {person.asked_at
              ? `Asked ${mediumDate(new Date(person.asked_at))}`
              : "Ask in Network →"}
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** The company of a job: since when it is watched, its newest signal, other roles that fit
 * and the alerts switch (FR-040, FR-094). */
export function JobCompany({
  company,
  onAlerts,
}: {
  company: CompanyInfo;
  onAlerts: (on: boolean) => Promise<void>;
}) {
  const id = useId();
  const alerts = useAction(onAlerts);
  return (
    <div className="flex flex-col gap-3 text-sm">
      <p className="kicker">
        {company.watching_since
          ? `Watching since ${mediumDate(new Date(company.watching_since))}`
          : "Not watched"}
      </p>
      <p className="font-semibold">{company.name}</p>
      <p className="text-ink-2">
        {company.feed_kind && company.open_jobs !== null
          ? `${company.open_jobs} jobs in India or open to it at the last check.`
          : "No public job feed is read for this company."}
      </p>
      <div className="flex flex-col gap-1 border-t border-rule pt-3">
        <span className="kicker">Latest signal</span>
        {company.signal ? (
          <p className="break-words">
            {company.signal.url ? (
              <a href={company.signal.url} target="_blank" rel="noopener noreferrer">
                {company.signal.title} <span aria-hidden="true">↗</span>
              </a>
            ) : (
              company.signal.title
            )}{" "}
            <span className="text-ink-3">· {mediumDate(new Date(company.signal.on))}</span>
          </p>
        ) : (
          <p className="text-ink-3">Nothing new seen in public sources.</p>
        )}
      </div>
      <div className="flex flex-col gap-1 border-t border-rule pt-3">
        <span className="kicker">Open roles that fit · {company.roles.length}</span>
        {company.roles.length === 0 && <p className="text-ink-3">No other strong match now.</p>}
        <ul>
          {company.roles.map((role) => (
            <li key={role.id}>
              <Link href={`/jobs/${role.id}`} className="inline-flex min-h-11 items-center gap-2">
                <span className="break-words">{role.title}</span>
                <span className="font-mono text-xs text-ink-3">{role.score}%</span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
      {company.watch_id ? (
        <div className="flex items-center justify-between gap-4 border-t border-rule pt-3">
          <label htmlFor={id} className="font-semibold">
            Alerts for new jobs here
          </label>
          <Switch
            id={id}
            checked={company.alerts_on}
            disabled={alerts.busy}
            onCheckedChange={(on) => void alerts.run(on)}
          />
        </div>
      ) : (
        <Link href="/settings/sources" className="font-semibold">
          Watched companies →
        </Link>
      )}
      <FormProblem>{alerts.problem}</FormProblem>
    </div>
  );
}
