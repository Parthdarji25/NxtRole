/** The shapes the API sends about jobs (docs/API_DOCUMENTATION.md). */
import type { TrustLevel } from "@/components/ui/badge";

export type JobItem = {
  id: string;
  title: string;
  company: string;
  company_id: string;
  city: string | null;
  location: string | null;
  remote_type: "onsite" | "hybrid" | "remote" | "unknown";
  salary_text: string | null;
  salary_min_inr: number | null;
  salary_max_inr: number | null;
  experience_min: number | null;
  experience_max: number | null;
  posted_at: string | null;
  first_seen_at: string;
  closed_at: string | null;
  sources: string[];
  repost_count: number;
  added_by_you: boolean;
  url: string | null;
  trust: { level: TrustLevel; reason: string } | null;
  saved: boolean;
};

export type JobList = {
  items: JobItem[];
  next_cursor: string | null;
  counts: { all: number; saved: number; companies: number };
  hidden: { older: number; set_aside: number; by_safety: number };
};

export type Signal = {
  rule: string;
  status: "pass" | "warn" | "fail";
  label: string;
  quote: string | null;
  fact: string | null;
  by: "code" | "ai";
};

export type SkipReason =
  "location" | "pay" | "company_type" | "role_level" | "notice_period" | "other";

export type JobState = {
  saved: boolean;
  skipped: boolean;
  skip_reason: SkipReason | null;
  hidden: boolean;
  hidden_by: "you" | "trust" | null;
  kept_despite_risky: boolean;
};

export type JobDetail = JobItem & {
  description: string;
  apply_url: string | null;
  notice_requirement: string | null;
  days_open: number;
  signals: Signal[];
  checked_at: string | null;
  sightings: { source: string; url: string | null; seen_at: string }[];
  state: JobState;
  company_info: {
    name: string;
    watch_id: string | null;
    feed_kind: string | null;
    open_jobs: number | null;
    careers_url: string | null;
  };
  /** Other jobs that share a personal contact with this one. */
  similar: number;
};

export type Filters = {
  segment: "all" | "saved" | "companies";
  sort: "newest" | "salary";
  /** Days, or null for any time. */
  postedWithin: 1 | 3 | 7 | 30 | null;
  remoteOnly: boolean;
};

export type SourceHealth = {
  id: string;
  kind: string;
  name: string;
  status: "ok" | "paused" | "error";
  problem: string | null;
  last_run_at: string | null;
  next_retry_at: string | null;
};

export type JobFields = {
  title: string;
  company: string;
  location: string;
  pay: string;
  experience: string;
  description: string;
};
