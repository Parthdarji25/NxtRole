/** The shapes the API sends about interview preparation and company briefs. */

export type Interview = {
  application_id: string;
  company: string;
  role: string;
  round: string;
  number: number | null;
  when: string;
  starts_at: string | null;
};

export type Source = { label: string; url: string; on: string };

export type Brief = {
  what: { text: string; quote: string } | null;
  stack: { name: string; count: number }[];
  recent: { title: string; date: string | null; url: string; source: string }[];
  open_source: {
    name: string;
    description: string;
    language: string | null;
    pushed: string;
    url: string;
  }[];
  hiring: { open_jobs: number; titles: string[] };
  questions: string[];
  not_found: string[];
};

export type CompanyView = {
  company_id: string;
  company: string;
  brief: Brief | null;
  sources: Source[];
  made_at: string | null;
  stale: boolean;
  tool_calls: number;
  run_status: string | null;
  problem: string | null;
  history: string[];
};

export type Section = "company" | "process" | "behavioural" | "questions" | "salary" | "sources";

export type Prepare = {
  application_id: string;
  job_id: string;
  company: string;
  role: string;
  company_view: CompanyView;
  rounds: { number: number; name: string; when: string; status: string; outcome: string }[];
  asked: { question: string; on: string }[];
  predicted: { question: string; why: string; quote: string }[];
  behavioural: string[];
  salary: {
    count: number;
    low: number | null;
    median: number | null;
    high: number | null;
    words: string[];
  };
  done: Section[];
  mock_id: string | null;
};

export type Feedback = {
  rating: "weak" | "ok" | "strong";
  heard: string;
  improve: string;
  better: string;
};

export type Mock = {
  id: string;
  application_id: string;
  company: string;
  questions: string[];
  answers: { index: number; answer: string; feedback: Feedback | null }[];
  version: number;
};
