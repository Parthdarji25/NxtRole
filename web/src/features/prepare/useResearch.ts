"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { api } from "@/lib/api";
import { useAction } from "@/lib/useAction";

import type { CompanyView } from "./types";

export const companyKey = (id: string) => ["company", id];

/** True while the agent is working or about to. A run that waits says why, in `problem`. */
export const researching = (view: CompanyView | undefined) =>
  view?.run_status === "running" || (view?.run_status === "queued" && !view.problem);

/** Starts research, and looks again while it runs. */
export function useResearch(view: CompanyView | undefined, again: () => void) {
  const queries = useQueryClient();
  const start = useAction(async () => {
    await api(`/api/companies/${view!.company_id}/research`, { method: "POST" });
    await Promise.all([
      queries.invalidateQueries({ queryKey: companyKey(view!.company_id) }),
      queries.invalidateQueries({ queryKey: ["prepare"] }),
    ]);
  });
  const waiting = researching(view);
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(again, 3_000);
    return () => clearInterval(timer);
  }, [waiting, again]);
  return start;
}
