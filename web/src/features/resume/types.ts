/** The shapes the API sends about the resume. */

export type Template = "classic" | "compact" | "modern";

export type ResumeBody = {
  template: Template;
  contact: { name: string; email: string; phone: string; links: string[] };
  headline: string;
  summary: string;
  skills: string[];
  experience: { title: string; company: string; dates: string; bullets: string[] }[];
  projects: string[];
  education: string[];
  certifications: string[];
};

export type JobChoice = { id: string; title: string; company: string };

export type Ats = {
  score: number;
  checks: { label: string; ok: boolean; points: number; fix: string }[];
  lines: number;
  one_page: boolean;
};

export type ResumePage = {
  has_profile: boolean;
  resumes: { id: string; title: string; job_id: string | null; updated_at: string }[];
  id: string | null;
  title: string;
  version: number;
  body: ResumeBody;
  blanks: string[];
  ats: Ats;
  keywords: { job: JobChoice; percent: number; present: string[]; missing: string[] } | null;
  jobs: JobChoice[];
};

export type Review = {
  suggestions: { before: string; after: string; why: string }[];
  left_out: number;
};

export type Parsed = {
  text: string;
  headings: string[];
  email_found: boolean;
  phone_found: boolean;
  warnings: string[];
};
