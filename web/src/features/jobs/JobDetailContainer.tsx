"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { Screen } from "@/components/layout/screen";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { ErrorState, ListSkeleton } from "@/components/states/states";
import { EMPTY_STATES } from "@/content/emptyStates";
import { setAlerts } from "@/features/companies/api";
import { startPack } from "@/features/studio/api";
import { ApiError } from "@/lib/api";
import { offerUndo } from "@/lib/undo";
import { reasonFor } from "@/lib/useAction";

import {
  changeJobState,
  getJob,
  hideSimilar,
  jobKey,
  keepJob,
  labelJob,
  markApplied,
  refreshJobs,
  reportTrust,
} from "./api";
import { JobDetailView, type JobActions } from "./JobDetailView";

const ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

function hiddenWords(count: number): string {
  if (count === 1) return "Hidden from your list";
  const others = count - 1;
  const posts = others === 1 ? "post that uses" : "posts that use";
  return `Hidden, with ${others} other ${posts} the same contact`;
}

/** The header the page keeps while there is no job to show. */
function Shell({ children }: { children: React.ReactNode }) {
  return (
    <Screen kicker="Job detail and trust check" title="Job" back={{ label: "Jobs", href: "/jobs" }}>
      {children}
    </Screen>
  );
}

/** One job's page, connected to the API. */
export function JobDetailContainer({ id }: { id: string }) {
  const router = useRouter();
  const queries = useQueryClient();
  const valid = ID.test(id);
  const job = useQuery({ queryKey: jobKey(id), queryFn: () => getJob(id), enabled: valid });
  const refresh = () => refreshJobs(queries);

  const missing = !valid || (job.error instanceof ApiError && job.error.status === 404);
  if (missing) {
    return (
      <Shell>
        <EmptyScreenState content={EMPTY_STATES.job} />
      </Shell>
    );
  }
  if (!job.data) {
    return (
      <Shell>
        {job.isError ? (
          <ErrorState onRetry={() => void job.refetch()}>{reasonFor(job.error)}</ErrorState>
        ) : (
          <ListSkeleton rows={4} label="Loading the job" />
        )}
      </Shell>
    );
  }

  /** Shows what is stored now, then offers to take the change back. */
  async function changed(eventId: string | string[] | null, saved: string) {
    await refresh();
    offerUndo({ eventId, saved, undone: "Change undone", refresh });
  }

  const actions: JobActions = {
    save: async (saved) => {
      const done = await changeJobState(id, { saved });
      await changed(done.event_id, saved ? "Job saved" : "Removed from saved");
    },
    skip: async (reason) => {
      const done = await changeJobState(
        id,
        reason ? { skipped: true, skip_reason: reason } : { skipped: false },
      );
      await changed(done.event_id, reason ? "Moved out of your list" : "Back in your list");
    },
    keep: async () => {
      const done = await keepJob(id);
      await changed(done.event_id, "Kept. Your safety rules no longer hide it");
    },
    hideSimilar: async () => {
      const done = await hideSimilar(id);
      await changed(done.event_ids, hiddenWords(done.hidden_count));
    },
    show: async () => {
      const done = await changeJobState(id, { hidden: false });
      await changed(done.event_id, "Back in your list");
    },
    report: async (rule, note) => {
      await reportTrust(id, rule, note);
    },
    applied: async () => {
      const done = await markApplied(id);
      await changed(done.event_id, "Marked as applied");
    },
    pack: async () => {
      const made = await startPack(id);
      router.push(`/studio/packs/${made.document_id}`);
    },
    alerts: async (on) => {
      const watch = job.data?.company_info.watch_id;
      if (!watch) return;
      const done = await setAlerts(watch, on);
      await changed(done.event_id, on ? "Alerts on" : "Alerts off");
    },
    label: async (label) => {
      const done = await labelJob(id, label);
      await changed(done.event_id, label ? "Your answer is saved" : "Your answer is removed");
    },
  };

  return <JobDetailView key={job.data.id} job={job.data} actions={actions} now={new Date()} />;
}
