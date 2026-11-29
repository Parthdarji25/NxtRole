"use client";

import { useQuery } from "@tanstack/react-query";

import { getSources, SOURCES } from "@/features/jobs/api";
import type { SourceHealth as Source } from "@/features/jobs/types";
import { shortDateTime } from "@/lib/dates";

export function sourceLine(source: Source): string {
  if (!source.last_run_at) return "Not read yet";
  const jobs = source.last_run_jobs ?? 0;
  const errors = source.last_run_errors ?? 0;
  return (
    `Last run ${shortDateTime(new Date(source.last_run_at))} · ${jobs} ` +
    `${jobs === 1 ? "job" : "jobs"} · ${errors} ${errors === 1 ? "error" : "errors"}`
  );
}

/** Each source's last run (FR-032). Nothing is shown while loading or if it fails. */
export function SourceHealthList() {
  const sources = useQuery({ queryKey: SOURCES, queryFn: getSources });
  if (!sources.data) return null;
  return (
    <ul aria-label="Source runs" className="flex flex-col text-[13px] text-ink-2">
      {sources.data.items.map((source) => (
        <li
          key={source.id}
          className="flex flex-wrap justify-between gap-2 border-t border-rule py-1.5"
        >
          <span className="font-semibold">{source.name}</span>
          <span className="font-mono text-xs">{sourceLine(source)}</span>
        </li>
      ))}
    </ul>
  );
}
