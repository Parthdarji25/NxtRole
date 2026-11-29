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
  /** The match score, 0 to 100; null when not scored. */
  score: number | null;
  /** The two scorings disagree, or the post says too little. */
  unsure: boolean;
  /** Chosen for scoring and still waiting for the AI. */
  score_pending: boolean;
};

export type JobList = {
  items: JobItem[];
  /** Hidden by a rule, yet scored very high. */
  outside_rules: JobItem[];
  next_cursor: string | null;
  counts: { all: number; saved: number; companies: number };
  hidden: { older: number; set_aside: number; by_safety: number; by_rules: number };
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

/** The newest public hiring signal of a company. */
export type SignalNews = { kind: string; title: string; url: string | null; on: string };

export type CompanyInfo = {
  name: string;
  watch_id: string | null;
  feed_kind: string | null;
  open_jobs: number | null;
  careers_url: string | null;
  /** Set while the company is watched. */
  watching_since: string | null;
  alerts_on: boolean;
  signal: SignalNews | null;
  /** Other open roles there that fit. */
  roles: { id: string; title: string; score: number }[];
};

export type Known = {
  id: string;
  name: string;
  title: string | null;
  connected_on: string | null;
  asked_at: string | null;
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
  company_info: CompanyInfo;
  /** The owner's own connections at this company. */
  people: Known[];
  /** Other jobs that share a personal contact with this one. */
  similar: number;
  fit: Fit;
  /** The owner's "Good fit" or "Not a fit". */
  label: Label | null;
  /** Why the list does not show it. */
  hidden_by_rules: { rule_id: string; text: string }[];
  /** When the owner said they applied. */
  applied_at: string | null;
};

export type Label = "good" | "not_for_me";

export type Fit = {
  status: "scored" | "pending" | "not_scored" | "no_profile" | "risky";
  score: number | null;
  score_a: number | null;
  score_b: number | null;
  unsure: boolean;
  reasons: { kind: "good" | "gap"; point: string; quote: string }[];
  missing_skills: string[];
  scored_at: string | null;
  older_profile: boolean;
};

export type Filters = {
  segment: "all" | "saved" | "companies";
  sort: "match" | "newest" | "salary";
  /** Days, or null for any time. */
  postedWithin: 1 | 3 | 7 | 30 | null;
  remoteOnly: boolean;
  /** Only jobs scored at least this much, or null for any. */
  minScore: 80 | 90 | null;
};

export type SourceHealth = {
  id: string;
  kind: string;
  name: string;
  status: "ok" | "paused" | "error";
  problem: string | null;
  last_run_at: string | null;
  next_retry_at: string | null;
  /** Jobs read and boards that failed at the last run. */
  last_run_jobs: number | null;
  last_run_errors: number | null;
};

export type JobFields = {
  title: string;
  company: string;
  location: string;
  pay: string;
  experience: string;
  description: string;
};
