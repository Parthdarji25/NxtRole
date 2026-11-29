"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";

import { Screen } from "@/components/layout/screen";
import { ErrorState, ListSkeleton } from "@/components/states/states";
import { changeJobState, refreshJobs } from "@/features/jobs/api";
import { api } from "@/lib/api";
import { offerUndo } from "@/lib/undo";
import { reasonFor } from "@/lib/useAction";
import { useSession } from "@/lib/useSession";

import { TodayView } from "./TodayView";
import type { AiNow, Today, TodayActions } from "./types";

export const TODAY = ["today"];

/** "Good morning, <name>." once the owner has saved a name in Settings (D-050). */
export function greeting(name: string | null): string {
  return name ? `Good morning, ${name}.` : "Good morning.";
}

/** The changes Today and Fresh jobs make, each with its Undo. */
export function useTodayActions(): TodayActions {
  const queries = useQueryClient();
  const refresh = () =>
    Promise.all([queries.invalidateQueries({ queryKey: TODAY }), refreshJobs(queries)]);
  async function done(task: Promise<{ event_id: string | null }>, saved: string) {
    const result = await task;
    await refresh();
    offerUndo({ eventId: result.event_id, saved, undone: "Change undone", refresh });
  }
  return {
    dismiss: (jobId, reason) =>
      done(
        api("/api/brief/today/dismiss", { method: "POST", body: { job_id: jobId, reason } }),
        "Set aside for today",
      ),
    applied: (jobId) =>
      done(api(`/api/jobs/${jobId}/applied`, { method: "POST" }), "Marked as applied"),
    notForMe: (jobId, reason) =>
      done(changeJobState(jobId, { skipped: true, skip_reason: reason }), "Moved out of your list"),
    tick: (taskId, isDone, version) =>
      done(
        api(`/api/tasks/${taskId}`, { method: "PUT", body: { done: isDone, version } }),
        isDone ? "Ticked off" : "Back on your list",
      ),
  };
}

export const useToday = () =>
  useQuery({ queryKey: TODAY, queryFn: () => api<Today>("/api/brief/today") });

export function TodayScreen({ kicker }: { kicker: string }) {
  const session = useSession();
  const name = session.status === "signedIn" ? session.user.display_name : null;
  const today = useToday();
  const ai = useQuery({
    queryKey: ["ai-status"],
    queryFn: () => api<AiNow>("/api/settings/ai-status"),
  });
  const actions = useTodayActions();

  if (!today.data) {
    return (
      <Screen kicker={kicker} title={greeting(name)}>
        {today.isError ? (
          <ErrorState onRetry={() => void today.refetch()}>{reasonFor(today.error)}</ErrorState>
        ) : (
          <ListSkeleton rows={4} label="Loading your brief" />
        )}
      </Screen>
    );
  }
  return (
    <TodayView
      kicker={kicker}
      title={greeting(name)}
      today={today.data}
      ai={ai.data ?? null}
      actions={actions}
      now={new Date()}
    />
  );
}
