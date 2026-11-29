/** The calls about the pipeline, and the names their answers are kept under. */
import type { QueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";

import type { Board, CardDetail, Changed, CloseReason, Comparison, Offer, Stage } from "./types";

export const PIPELINE = ["pipeline"];
export const cardKey = (id: string) => [...PIPELINE, "card", id];
export const COMPARE = [...PIPELINE, "compare"];

/** A change to a card also changes Today, Follow-ups, Progress and the job's own page. */
export const refreshPipeline = (queries: QueryClient) =>
  Promise.all(
    [PIPELINE, ["today"], ["follow-ups"], ["progress"], ["offer"], ["jobs"]].map((queryKey) =>
      queries.invalidateQueries({ queryKey }),
    ),
  );

export const undoEvent = (eventId: string) =>
  api<{ event_id: string }>(`/api/events/${eventId}/undo`, { method: "POST" });

export const getBoard = () => api<Board>("/api/applications");
export const getCard = (id: string) => api<CardDetail>(`/api/applications/${id}`);
export const getComparison = () => api<Comparison>("/api/offers/compare");

/** Sending the same key twice acts once, so a double tap or a retry is safe. */
const once = (key: string) => ({ "Idempotency-Key": key });

export const moveCard = (
  id: string,
  move: { to_stage: Stage; close_reason?: CloseReason; version: number },
  key: string,
) =>
  api<Changed>(`/api/applications/${id}/move`, { method: "POST", body: move, headers: once(key) });

export const reapply = (id: string, key: string) =>
  api<Changed>(`/api/applications/${id}/reapply`, { method: "POST", headers: once(key) });

export type NewRound = { kind: string; date: string; time: string; tz: string; version: number };

export const addRound = (id: string, round: NewRound, key: string) =>
  api<Changed>(`/api/applications/${id}/rounds`, {
    method: "POST",
    body: round,
    headers: once(key),
  });

export const changeRound = (
  id: string,
  round: string,
  change: Partial<NewRound> & { status?: string; outcome?: string; version: number },
) => api<Changed>(`/api/applications/${id}/rounds/${round}`, { method: "PATCH", body: change });

export const saveOffer = (id: string, offer: Offer, version: number, key: string) =>
  api<Changed>(`/api/applications/${id}/offer`, {
    method: "PUT",
    body: { offer, version },
    headers: once(key),
  });

export const saveNotes = (id: string, notes: string, version: number) =>
  api<Changed>(`/api/applications/${id}/notes`, { method: "PUT", body: { notes, version } });

export const deleteCard = (id: string, version: number) =>
  api<Changed>(`/api/applications/${id}?version=${version}`, { method: "DELETE" });

export const seenEmail = (id: string) =>
  api<void>(`/api/integrations/gmail/emails/${id}/done`, { method: "POST" });
