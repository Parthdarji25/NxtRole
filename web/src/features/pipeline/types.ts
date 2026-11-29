/** The shapes the API sends about the pipeline. */

export type Stage = "saved" | "applied" | "interview" | "offer" | "closed";
export type CloseReason = "rejected" | "withdrawn" | "ghosted" | "declined" | "accepted";
export type RoundStatus = "scheduled" | "rescheduled" | "done" | "cancelled";
export type Outcome = "" | "waiting" | "cleared" | "rejected";
export type WorkMode = "" | "office" | "hybrid" | "remote";

export type Round = {
  id: string;
  kind: string;
  date: string;
  /** "HH:MM", in the invite's zone. */
  time: string;
  tz: string;
  status: RoundStatus;
  outcome: Outcome;
  was: string;
  number: number;
  name: string;
  /** In India time. */
  when: string;
  /** The invite's own time, when its zone differs. */
  for_them: string;
  starts_at: string;
};

export type Offer = {
  /** Rupees a year. */
  fixed: number;
  variable: number;
  bonus: number;
  joining_bonus: number;
  joining_date: string | null;
  reply_by: string;
  location: string;
  work_mode: WorkMode;
  notice_days: number | null;
  notice_buyout: string;
};

export type Card = {
  id: string;
  job_id: string;
  company: string;
  role: string;
  stage: Stage;
  closed_reason: CloseReason | null;
  version: number;
  next: string;
  due: boolean;
  reapplied: boolean;
  applied_at: string | null;
  replied_at: string | null;
  notes: string;
  rounds: Round[];
  offer: Offer | null;
  closings: CloseReason[];
  /** The newest change came from an email, and can still be undone. */
  moved_by_gmail?: boolean;
  /** Emails about this card that wait for the owner. */
  gmail_waiting?: number;
};

export type Board = {
  cards: Card[];
  counts: { stage: Stage; count: number }[];
  summary: string;
  offers: number;
  /** Cards Gmail moved that have not been acknowledged. */
  gmail_moves?: GmailMove[];
};

export type GmailMove = {
  email_id: string;
  application_id: string;
  company: string;
  stage: Stage;
};

export type HistoryLine = {
  event_id: string | null;
  at: string;
  text: string;
  by: string;
  can_undo: boolean;
};

export type CardDetail = {
  card: Card;
  linked: string;
  reply_times: string;
  history: HistoryLine[];
};

export type Changed = { event_id: string | null; application_id: string };

export type Comparison = {
  offers: { application_id: string; company: string; role: string }[];
  rows: { label: string; values: string[]; best: number | null }[];
  note: string;
};

export const STAGES: { value: Stage; label: string }[] = [
  { value: "saved", label: "Saved" },
  { value: "applied", label: "Applied" },
  { value: "interview", label: "Interview" },
  { value: "offer", label: "Offer" },
  { value: "closed", label: "Closed" },
];

export const stageLabel = (stage: Stage) => STAGES.find((each) => each.value === stage)!.label;

export const REASONS: Record<CloseReason, string> = {
  rejected: "Rejected",
  withdrawn: "Withdrawn",
  ghosted: "Ghosted",
  declined: "Declined",
  accepted: "Accepted",
};

export const ROUND_KINDS = [
  { value: "recruiter_screen", label: "Recruiter screen" },
  { value: "hr_screen", label: "HR screen" },
  { value: "online_assessment", label: "Online assessment" },
  { value: "technical", label: "Technical" },
  { value: "machine_coding", label: "Machine coding" },
  { value: "system_design", label: "Frontend system design" },
  { value: "manager", label: "Manager" },
  { value: "manager_hr", label: "Manager + HR" },
];

export const ZONES = [
  { value: "Asia/Kolkata", label: "India (IST)" },
  { value: "America/New_York", label: "New York (Eastern)" },
  { value: "America/Los_Angeles", label: "San Francisco (Pacific)" },
  { value: "Europe/London", label: "London" },
  { value: "Europe/Berlin", label: "Berlin" },
  { value: "Asia/Singapore", label: "Singapore" },
];
