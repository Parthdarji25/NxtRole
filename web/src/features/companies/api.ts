"use client";

/** The calls about watched companies. */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { SLOW_TIMEOUT_MILLISECONDS } from "@/lib/http";

import type { Found, NewWatch, Watch } from "./types";

export const WATCHES = ["watches"];

const CHECK_AGAIN_MILLISECONDS = 3_000;
/** After this long, a board that has still not been read is no longer waited for. */
export const GIVE_UP_MILLISECONDS = 90_000;

type Saved = { watch: Watch | null; event_id: string | null };

export const getWatches = () => api<{ items: Watch[] }>("/api/company-watches");

export const findCompany = (nameOrUrl: string) =>
  api<Found>("/api/company-watches/find", {
    method: "POST",
    body: { name_or_url: nameOrUrl },
    timeout: SLOW_TIMEOUT_MILLISECONDS,
  });

export const addWatch = (watch: NewWatch) =>
  api<Saved>("/api/company-watches", {
    method: "POST",
    body: watch,
    timeout: SLOW_TIMEOUT_MILLISECONDS,
  });

export const pauseWatch = (id: string, paused: boolean) =>
  api<Saved>(`/api/company-watches/${id}`, { method: "PATCH", body: { paused } });

export const setAlerts = (id: string, alerts_on: boolean) =>
  api<Saved>(`/api/company-watches/${id}`, { method: "PATCH", body: { alerts_on } });

export const removeWatch = (id: string) =>
  api<Saved>(`/api/company-watches/${id}`, { method: "DELETE" });

/** A company just added whose job board has not been read yet. */
const unread = (watches: Watch[] | undefined) =>
  Boolean(watches?.some((w) => w.feed_kind && !w.paused && w.last_checked_at === null));

/**
 * The watched companies. While a new one's jobs are being read (the API does that after
 * answering), it asks again every few seconds, and says so with `reading`.
 */
export function useWatches() {
  const [gaveUp, setGaveUp] = useState(false);
  const query = useQuery({
    queryKey: WATCHES,
    queryFn: getWatches,
    refetchInterval: (current) =>
      !gaveUp && unread(current.state.data?.items) ? CHECK_AGAIN_MILLISECONDS : false,
  });
  const waiting = unread(query.data?.items);
  useEffect(() => {
    if (!waiting) return;
    const timer = setTimeout(() => setGaveUp(true), GIVE_UP_MILLISECONDS);
    return () => clearTimeout(timer);
  }, [waiting]);
  return { query, reading: waiting && !gaveUp };
}
