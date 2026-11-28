"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { showToast } from "@/components/ui/toast";
import { keepJob, refreshJobs } from "@/features/jobs/api";
import { ApiError } from "@/lib/api";
import { offerUndo } from "@/lib/undo";
import { reasonFor, useAction } from "@/lib/useAction";

import { getSafety, SAFETY, saveSafety } from "./api";
import { SafetyRules, type Safety } from "./SafetyRules";

/** Settings > Safety rules, connected to the API. */
export function SafetyContainer() {
  const queries = useQueryClient();
  const safety = useQuery({ queryKey: SAFETY, queryFn: getSafety });
  const refresh = () => refreshJobs(queries);

  const change = useAction(async (current: Safety, rule: string, action: "hide" | "warn") => {
    try {
      const done = await saveSafety(current, rule, action);
      queries.setQueryData(SAFETY, done.safety);
      void refresh();
      offerUndo({
        eventId: done.event_id,
        saved: "Safety rules saved",
        undone: "Change undone",
        refresh,
      });
    } catch (error) {
      // Changed elsewhere: show what is stored, so that saving again can work.
      if (error instanceof ApiError && error.code === "conflict") await refresh();
      showToast(reasonFor(error));
    }
  });
  const show = useAction(async (jobId: string) => {
    try {
      const done = await keepJob(jobId);
      await refresh();
      offerUndo({
        eventId: done.event_id,
        saved: "The job is back in your list",
        undone: "Change undone",
        refresh,
      });
    } catch (error) {
      showToast(reasonFor(error));
    }
  });

  if (!safety.data) {
    return safety.isError ? (
      <ErrorState onRetry={() => void safety.refetch()}>{reasonFor(safety.error)}</ErrorState>
    ) : (
      <ListSkeleton rows={4} label="Loading your safety rules" />
    );
  }
  const current = safety.data;
  return (
    <SafetyRules
      safety={current}
      busy={change.busy}
      onChange={(rule, action) => void change.run(current, rule, action)}
      onShow={(jobId) => void show.run(jobId)}
    />
  );
}
