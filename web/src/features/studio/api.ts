/** The calls about Studio drafts, and the names their answers are kept under. */
import type { QueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { SLOW_TIMEOUT_MILLISECONDS } from "@/lib/http";

import type { Detail, Documents, Kind, Message, Pack, Tone } from "./types";

export const STUDIO = ["studio"];
export const documentKey = (id: string) => [...STUDIO, "document", id];

export const refreshStudio = (queries: QueryClient) =>
  Promise.all(
    [STUDIO, ["today"], ["pipeline"]].map((queryKey) => queries.invalidateQueries({ queryKey })),
  );

export const getDocuments = () => api<Documents>("/api/documents");
export const getDocument = <Body = Pack | Message>(id: string) =>
  api<Detail<Body>>(`/api/documents/${id}`);

type Started = { document_id: string; run_id: string | null };
type Saved = { event_id: string | null };

export const startPack = (jobId: string, tone: Tone = "warm") =>
  api<Started>("/api/documents/pack", { method: "POST", body: { job_id: jobId, tone } });

export const retryPack = (id: string) =>
  api<Started>(`/api/documents/${id}/retry`, { method: "POST" });

export const newDraft = (
  draft: { kind: Kind; application_id: string; tone: Tone; context: string },
  key: string,
) =>
  api<Started>("/api/documents", {
    method: "POST",
    body: draft,
    headers: { "Idempotency-Key": key },
    timeout: SLOW_TIMEOUT_MILLISECONDS,
  });

export const saveDocument = (id: string, version: number, body: object) =>
  api<Saved>(`/api/documents/${id}`, { method: "PUT", body: { version, body } });

export const rewrite = (id: string, version: number, tone: Tone, replace: boolean) =>
  api<Saved>(`/api/documents/${id}/rewrite`, {
    method: "POST",
    body: { version, tone, replace_edits: replace },
    timeout: SLOW_TIMEOUT_MILLISECONDS,
  });

export const approve = (id: string, version: number) =>
  api<Saved>(`/api/documents/${id}/approve`, { method: "POST", body: { version } });

export const markSent = (id: string, version: number) =>
  api<Saved>(`/api/documents/${id}/sent`, { method: "POST", body: { version } });

export const deleteDocument = (id: string, version: number) =>
  api<Saved>(`/api/documents/${id}?version=${version}`, { method: "DELETE" });
