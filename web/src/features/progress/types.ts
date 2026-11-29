/** The shapes the API sends about progress, the coach, interviews and learning. */

export type Group = { label: string; replied: number; total: number; percent: number | null };

export type Funnel = { applied: number; replied: number; interviews: number; offers: number };

export type Finding = { headline: string; detail: string; bars: Group[] };

export type Cold = {
  application_id: string;
  version: number;
  company: string;
  note: string;
  action: "follow_up" | "close";
};

export type Overview = {
  days: number;
  funnel: Funnel;
  findings: Finding[];
  cold: Cold[];
  applications: number;
};

export type Coach = {
  week_start: string;
  week_end: string;
  applications: number;
  since: string | null;
  headline: string;
  summary: string;
  advice: string;
  why: string;
  planned: boolean;
  sections: { title: string; note: string; rows: Group[] }[];
  week: {
    applied: number;
    replies: number;
    interviews: number;
    median_hours_to_apply: number | null;
  };
  rule: { id: string; version: number; text: string; reason: string | null } | null;
};

export type Resource = { label: string; url: string; source: string };

export type Question = {
  id: string;
  version: number;
  text: string;
  answer: string;
  better: string;
  improve: string;
  topic: string;
  improved: boolean;
  suggestion: { proposal_id: string; better: string; improve: string; topic: string } | null;
  resources: Resource[];
};

export type Outcome = "waiting" | "upcoming" | "cleared" | "rejected";

export const OUTCOMES: Record<Outcome, string> = {
  waiting: "Waiting to hear",
  upcoming: "Next round booked",
  cleared: "Cleared",
  rejected: "Rejected",
};

export type InterviewLog = {
  id: string;
  version: number;
  company: string;
  role: string;
  held_on: string;
  round: string;
  outcome: Outcome;
  feedback: string;
  questions: Question[];
};

export type Weak = { topic: string; why: string };

export type Logs = {
  logs: InterviewLog[];
  companies: number;
  questions: number;
  patterns: Weak[];
};

export type Learn = {
  matches: number;
  skills: {
    name: string;
    jobs: number;
    percent: number;
    planned: boolean;
    task_id: string | null;
    resources: Resource[];
  }[];
  topics: Weak[];
  market: {
    titles: string[];
    postings: number;
    low: number | null;
    median: number | null;
    high: number | null;
    target: number | null;
  };
};
