/** The Gmail script and Google Calendar: what the API sends, and the calls. */
import type { QueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";

export type Email = {
  id: string;
  sender_domain: string;
  subject: string;
  received_at: string;
  classification: string;
  action: "auto_moved" | "proposed" | "job_added" | "needs_look" | "ignored";
  note: string;
  application_id: string | null;
  proposal_id: string | null;
  proposal_status: string | null;
  handled: boolean;
  choices: { id: string; company: string; role: string }[];
};

export type Gmail = {
  connected: boolean;
  set_up: boolean;
  created_at: string | null;
  last_seen_at: string | null;
  last_email_at: string | null;
  last_count: number;
  emails: Email[];
};

export type Calendar = {
  set_up: boolean;
  status: "disconnected" | "connected" | "needs_reconnect";
  problem: string;
  synced_at: string | null;
  events: number;
};

export const GMAIL = ["gmail"];
export const CALENDAR = ["calendar"];

export const getGmail = (applicationId?: string) =>
  api<Gmail>(`/api/integrations/gmail${applicationId ? `?application_id=${applicationId}` : ""}`);

/** An email can move a card or add a job, so those screens are read again too. */
export const refreshAfterEmail = (queries: QueryClient) =>
  Promise.all(
    [GMAIL, ["pipeline"], ["today"], ["jobs"]].map((queryKey) =>
      queries.invalidateQueries({ queryKey }),
    ),
  );

/** True while the email still waits for the owner. */
export const waits = (email: Email) =>
  !email.handled &&
  (email.action === "needs_look" ||
    (email.action === "proposed" && email.proposal_status === "pending"));
