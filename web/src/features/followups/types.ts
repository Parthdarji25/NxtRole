/** The shapes the API sends about follow-ups. */

export type Step = "waiting" | "nudge_1" | "nudge_2" | "sent" | "snoozed" | "ghosted";

export type Draft = { subject: string; body: string };

export type FollowUpRow = {
  application_id: string;
  version: number;
  company: string;
  role: string;
  applied_on: string;
  day: number;
  step: Step;
  due: boolean;
  next_on: string | null;
  usual: string;
  draft: Draft | null;
};

export type FollowUps = {
  counts: { waiting: number; due: number; ghosted: number; replies_this_week: number };
  rows: FollowUpRow[];
  can_draft: boolean;
};
