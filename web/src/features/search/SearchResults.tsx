"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { TrustBadge, type TrustLevel } from "@/components/ui/badge";
import { QUIET_EMPTY } from "@/content/emptyStates";
import { api } from "@/lib/api";
import { reasonFor } from "@/lib/useAction";

export type SearchJob = {
  id: string;
  title: string;
  company: string;
  city: string | null;
  remote_type: string;
  salary_text: string | null;
  trust: { level: TrustLevel; reason: string } | null;
  score: number | null;
};

export type SearchNote = {
  kind: "card" | "interview";
  source_id: string;
  company: string;
  role: string;
  snippet: string;
  href: string;
};

export type SearchCompany = { id: string; name: string; open_jobs: number };

type Answer = {
  jobs: SearchJob[];
  companies: SearchCompany[];
  notes: SearchNote[];
  by_meaning: boolean;
};

type State =
  | { for: string; status: "ready"; answer: Answer }
  | { for: string; status: "error"; message: string };

/** The wait after the last letter before searching. */
const PAUSE_MILLISECONDS = 250;

function where(job: SearchJob): string {
  const place = job.remote_type === "remote" ? "Remote" : (job.city ?? "Location not stated");
  const score = job.score === null ? "" : ` · ${job.score}% match`;
  return `${job.company} · ${place}${score}`;
}

/** The results under the search box (FR-211): jobs, companies and the owner's notes. */
export function SearchResults({ query, onChosen }: { query: string; onChosen: () => void }) {
  const words = query.trim().replace(/\s+/g, " ");
  const [state, setState] = useState<State | null>(null);

  useEffect(() => {
    if (words.length < 2) return;
    // An answer for words typed over since is thrown away.
    let current = true;
    const timer = setTimeout(() => {
      api<Answer>(`/api/search?q=${encodeURIComponent(words)}`)
        .then((answer) => current && setState({ for: words, status: "ready", answer }))
        .catch(
          (error: unknown) =>
            current && setState({ for: words, status: "error", message: reasonFor(error) }),
        );
    }, PAUSE_MILLISECONDS);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [words]);

  const note = (text: string) => (
    <p role="status" className="px-4 py-6 text-sm text-ink-3">
      {text}
    </p>
  );
  if (words.length < 2) return note(QUIET_EMPTY.searchHint);
  if (!state || state.for !== words) return note(QUIET_EMPTY.searching);
  if (state.status === "error") return note(state.message);

  const { jobs, companies, notes, by_meaning: byMeaning } = state.answer;
  const total = jobs.length + companies.length + notes.length;
  const count = `${total} ${total === 1 ? "result" : "results"} for “${words}”`;
  return (
    <div className="flex max-h-[60vh] flex-col overflow-y-auto px-2 pt-2 pb-3.5">
      <p role="status" className="kicker px-2.5 py-2">
        {total === 0 ? QUIET_EMPTY.search : count}
      </p>
      <ul>
        {jobs.map((job) => (
          <li key={job.id}>
            <Link
              href={`/jobs/${job.id}`}
              onClick={onChosen}
              className="flex min-h-11 items-start gap-3 rounded-[10px] p-2.5 text-ink no-underline hover:bg-card hover:text-ink"
            >
              <span className="kicker w-[70px] shrink-0 pt-1">Job</span>
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="font-semibold break-words">{job.title}</span>
                <span className="text-[13px] text-ink-2">{where(job)}</span>
              </span>
              {job.trust && (
                <span className="shrink-0 pt-0.5">
                  <TrustBadge level={job.trust.level} />
                </span>
              )}
            </Link>
          </li>
        ))}
        {companies.map((company) => (
          <li key={company.id}>
            <Link
              href={`/companies/${company.id}`}
              onClick={onChosen}
              className="flex min-h-11 items-start gap-3 rounded-[10px] p-2.5 text-ink no-underline hover:bg-card hover:text-ink"
            >
              <span className="kicker w-[70px] shrink-0 pt-1">Company</span>
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="font-semibold break-words">{company.name}</span>
                <span className="text-[13px] text-ink-2">
                  {company.open_jobs} {company.open_jobs === 1 ? "job" : "jobs"}
                </span>
              </span>
            </Link>
          </li>
        ))}
        {notes.map((note) => (
          <li key={`${note.kind}:${note.source_id}`}>
            <Link
              href={note.href}
              onClick={onChosen}
              className="flex min-h-11 items-start gap-3 rounded-[10px] p-2.5 text-ink no-underline hover:bg-card hover:text-ink"
            >
              <span className="kicker w-[70px] shrink-0 pt-1">Note</span>
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="font-semibold break-words">
                  {[note.company, note.role].filter(Boolean).join(" · ")}
                </span>
                <span className="text-[13px] break-words text-ink-2">{note.snippet}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {!byMeaning && <p className="px-2.5 pt-2 text-xs text-ink-3">{QUIET_EMPTY.wordsOnly}</p>}
    </div>
  );
}
