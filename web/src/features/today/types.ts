/** The shapes the API sends about the daily brief. */
import type { JobItem, SkipReason } from "@/features/jobs/types";

export type Match = JobItem & {
  /** The first checked reason of the score. */
  reason: string | null;
  reason_kind: "good" | "gap" | null;
  applied: boolean;
};

export type ItemKind = "interview" | "deadline" | "todo" | "done";

export type WeekItem = {
  kind: ItemKind;
  text: string;
  href: string;
  /** Set for a task, so that it can be ticked off. */
  task_id: string | null;
  version: number | null;
};

export type Day = { on: string; items: WeekItem[] };

export type Need = {
  kind:
    "follow_up" | "offer" | "suggestion" | "pack" | "referral" | "network" | "email" | "calendar";
  text: string;
  action: string;
  href: string;
};

export type NextInterview = {
  application_id: string;
  company: string;
  role: string;
  round: string;
  number: number;
  starts_at: string;
  when: string;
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
  needs: Need[];
  /** Monday to Sunday. */
  week: Day[];
  next_week: string;
  next_interview: NextInterview | null;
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
  tick: (taskId: string, done: boolean, version: number) => Promise<void>;
};
