"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { showToast } from "@/components/ui/toast";
import { ApiError } from "@/lib/http";
import { offerUndo } from "@/lib/undo";
import { reasonFor } from "@/lib/useAction";

import { refreshStudio, rewrite as rewriteCall } from "./api";
import type { Tone } from "./types";

/** One change to a draft at a time, with Undo, and a question before losing edits. */
export function useDocumentActions(id: string) {
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  /** The tone asked for while the shown version holds the owner's own edits. */
  const [confirming, setConfirming] = useState<{ tone: Tone; version: number } | null>(null);
  const refresh = () => refreshStudio(queries);

  async function run(task: () => Promise<{ event_id?: string | null }>, saved: string) {
    if (busy) return false;
    setBusy(true);
    setProblem(null);
    try {
      const done = await task();
      await refresh();
      offerUndo({ eventId: done.event_id ?? null, saved, undone: "Change undone", refresh });
      return true;
    } catch (error) {
      setProblem(reasonFor(error));
      if (error instanceof ApiError && error.code === "conflict") await refresh();
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function rewrite(version: number, tone: Tone, replace = false) {
    if (busy) return;
    setBusy(true);
    setProblem(null);
    try {
      const done = await rewriteCall(id, version, tone, replace);
      setConfirming(null);
      await refresh();
      offerUndo({
        eventId: done.event_id,
        saved: "Written again",
        undone: "Change undone",
        refresh,
      });
    } catch (error) {
      if (error instanceof ApiError && error.code === "edited_by_you") {
        setConfirming({ tone, version });
      } else {
        setProblem(reasonFor(error));
        showToast(reasonFor(error));
      }
    } finally {
      setBusy(false);
    }
  }

  return { run, rewrite, busy, problem, confirming, cancel: () => setConfirming(null) };
}
