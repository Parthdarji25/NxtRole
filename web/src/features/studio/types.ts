/** The shapes the API sends about Studio drafts and application packs. */

export type Status = "making" | "draft" | "approved" | "sent" | "failed";
export type Tone = "warm" | "formal" | "brief";
export type Kind =
  | "pack"
  | "resume"
  | "cover_letter"
  | "referral"
  | "recruiter_reply"
  | "manager_note"
  | "negotiation"
  // Saved by another AI app through MCP.
  | "note";

export const KIND_NAMES: Record<Kind, string> = {
  pack: "Application pack",
  resume: "Resume",
  cover_letter: "Cover letter",
  referral: "Referral ask",
  recruiter_reply: "Reply to a recruiter",
  manager_note: "Note to your manager",
  negotiation: "Negotiation email",
  note: "Note from an AI app",
};

export const STATUS_NAMES: Record<Status, string> = {
  making: "Being made",
  draft: "Needs review",
  approved: "Approved",
  sent: "Marked sent",
  failed: "Did not finish",
};

export const TONES: { value: Tone; label: string }[] = [
  { value: "warm", label: "Warm" },
  { value: "formal", label: "Formal" },
  { value: "brief", label: "Brief" },
];

export type Summary = {
  id: string;
  kind: Kind;
  title: string;
  status: Status;
  company: string | null;
  updated_at: string;
  blanks: number;
};

export type Waiting = { kind: "follow_up" | "interview_answer"; title: string; href: string };

export type Documents = { documents: Summary[]; waiting: Waiting[] };

export type Message = { subject: string; body: string; context?: string };

export type Pack = {
  bullets: { text: string; facts: string[] }[];
  note: string;
  answers: { question: string; answer: string }[];
  blanks: { number: number; label: string }[];
  research?: { what: string; stack: { name: string; count: number }[] };
};

export type Checks = {
  checked?: number;
  removed?: number;
  removed_lines?: { text: string; why: string }[];
  invented?: number;
  rewrites?: number;
  seconds?: number;
  tool_calls?: number;
};

export type Run = {
  id: string;
  status: "queued" | "running" | "waiting_approval" | "done" | "failed" | "cancelled";
  problem: string | null;
  tool_calls: number;
  steps: { name: string; ok: boolean; summary: string }[];
};

export type Detail<Body = Pack | Message> = {
  id: string;
  kind: Kind;
  title: string;
  status: Status;
  tone: Tone;
  version: number;
  current: number;
  body: Body;
  checks: Checks;
  made_by: "ai" | "you";
  versions: { number: number; made_by: "ai" | "you"; created_at: string }[];
  blanks: string[];
  job: {
    id: string;
    title: string;
    company: string;
    company_id: string;
    apply_url: string | null;
    closed: boolean;
  } | null;
  application_id: string | null;
  keywords: { percent: number; present: string[]; missing: string[] } | null;
  run: Run | null;
};
