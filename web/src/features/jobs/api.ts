/** The calls about jobs and job sources, and the names their answers are kept under. */
import type { QueryClient } from "@tanstack/react-query";

import { WATCHES } from "@/features/companies/api";
import { SAFETY } from "@/features/safety/api";
import { api } from "@/lib/api";
import { SLOW_TIMEOUT_MILLISECONDS } from "@/lib/http";

import type { NewJob } from "./AddJobDrawer";
import type {
  Filters,
  JobDetail,
  JobFields,
  JobList,
  JobState,
  Label,
  SourceHealth,
} from "./types";

export const JOBS = ["jobs"];
export const SOURCES = ["sources"];

export const jobKey = (id: string) => [...JOBS, "detail", id];

/** A change to a job or a rule can alter the lists, the pages and the hidden jobs. */
export const refreshJobs = (queries: QueryClient) =>
  Promise.all([JOBS, WATCHES, SAFETY].map((queryKey) => queries.invalidateQueries({ queryKey })));

/** What the list asks for: the person's filters, as far as the chosen view uses them. */
export function listQuery(filters: Filters, company: string | null): string {
  const query = new URLSearchParams({
    segment: filters.segment === "saved" ? "saved" : "all",
    sort: filters.sort,
  });
  if (filters.remoteOnly) query.set("remote", "true");
  if (filters.minScore) query.set("min_score", String(filters.minScore));
  // "Posted" is offered for all jobs only.
  if (filters.segment === "all" && filters.postedWithin) {
    query.set("posted_within", String(filters.postedWithin));
  }
  if (filters.segment === "companies" && company) query.set("company_id", company);
  return query.toString();
}

export const getJobs = (query: string, cursor: string | null) =>
  api<JobList>(`/api/jobs?${query}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`);

export const getJob = (id: string) => api<JobDetail>(`/api/jobs/${id}`);

type StateSaved = { state: JobState; event_id: string | null };

export const changeJobState = (
  id: string,
  change: Partial<Pick<JobState, "saved" | "skipped" | "skip_reason" | "hidden">>,
) => api<StateSaved>(`/api/jobs/${id}/state`, { method: "PUT", body: change });

export const keepJob = (id: string) => api<StateSaved>(`/api/jobs/${id}/keep`, { method: "POST" });

export const hideSimilar = (id: string) =>
  api<{ hidden_count: number; event_ids: string[] }>(`/api/jobs/${id}/hide-similar`, {
    method: "POST",
  });

export const reportTrust = (id: string, rule: string, note: string) =>
  api<null>(`/api/jobs/${id}/trust-report`, {
    method: "POST",
    body: { rule, note: note || null },
  });

export const markApplied = (id: string) =>
  api<{ event_id: string | null }>(`/api/jobs/${id}/applied`, { method: "POST" });

export const labelJob = (id: string, label: Label | null) =>
  api<{ label: Label | null; event_id: string | null }>(`/api/jobs/${id}/label`, {
    method: "PUT",
    body: { label },
  });

export const readLink = (url: string) =>
  api<{ fields: JobFields; filled_from: string }>("/api/jobs/from-link", {
    method: "POST",
    body: { url },
    timeout: SLOW_TIMEOUT_MILLISECONDS,
  });

export const addJob = (job: NewJob) =>
  api<{ job_id: string }>("/api/jobs", { method: "POST", body: job });

export const getSources = () => api<{ items: SourceHealth[] }>("/api/sources");

export const retrySource = (id: string) =>
  api<null>(`/api/sources/${id}/retry`, { method: "POST" });
