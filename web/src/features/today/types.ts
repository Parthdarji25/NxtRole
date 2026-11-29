/** The shapes the API sends about the daily brief. */
import type { JobItem, SkipReason } from "@/features/jobs/types";

export type Match = JobItem & {
  /** The first checked reason of the score. */
  reason: string | null;
  reason_kind: "good" | "gap" | null;
  applied: boolean;
};

export type Today = {
  day: string | null;
  made_at: string | null;
  stale: boolean;
  matches: Match[];
  dismissed: number;
  stats: {
    new_jobs: number;
    strong: number;
    hidden_by_safety: number;
    hidden_by_rules: number;
    scores_waiting: number;
  };
  needs_you: number;
  has_profile: boolean;
  watches: number;
  fresh: Match[];
};

export type AiNow = {
  status: "normal" | "using_backup" | "limits_used" | "not_set_up" | "privacy_not_confirmed";
  waiting: number;
};

export type TodayActions = {
  dismiss: (jobId: string, reason: SkipReason | null) => Promise<void>;
  applied: (jobId: string) => Promise<void>;
  notForMe: (jobId: string, reason: SkipReason) => Promise<void>;
};
