"use client";

import {
  keepPreviousData,
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { showToast } from "@/components/ui/toast";
import { setAlerts, useWatches } from "@/features/companies/api";
import { offerUndo } from "@/lib/undo";
import { reasonFor } from "@/lib/useAction";
import { useWide } from "@/lib/useWide";

import { AddJobDrawer, type NewJob } from "./AddJobDrawer";
import {
  addJob,
  changeJobState,
  getJob,
  getJobs,
  getSources,
  jobKey,
  JOBS,
  listQuery,
  readLink,
  refreshJobs,
  retrySource,
  SOURCES,
} from "./api";
import { JobPanel } from "./JobPanel";
import { JobsView, type JobsState } from "./JobsView";
import type { Filters } from "./types";

type View = { filters: Filters; company: string | null };

const START: View = {
  // Most genuine jobs are older than a month, so nothing is left out at first (D-057).
  // Best match first; jobs not scored yet follow, newest first.
  filters: {
    segment: "all",
    sort: "match",
    postedWithin: null,
    remoteOnly: false,
    minScore: null,
  },
  company: null,
};
const VIEW = ["jobs-view"];
const CHECK_AGAIN_MILLISECONDS = 3_000;
const RETRY_WAIT_MILLISECONDS = 60_000;

/** The chosen filters, remembered while signed in, so that "back" returns to the same list. */
function useView() {
  const queries = useQueryClient();
  const [view, setView] = useState<View>(() => queries.getQueryData<View>(VIEW) ?? START);
  useEffect(() => {
    queries.setQueryDefaults(VIEW, { gcTime: Infinity });
    queries.setQueryData(VIEW, view);
  }, [queries, view]);
  return [view, setView] as const;
}

/** Sources that did not answer last time, and "Retry now". */
function useSourceHealth(watchedKinds: Set<string>) {
  const [retried, setRetried] = useState<{ id: string; ranAt: string | null; at: number } | null>(
    null,
  );
  const sources = useQuery({
    queryKey: SOURCES,
    queryFn: getSources,
    // The retry runs after the API has answered, so the result is asked for until it shows.
    refetchInterval: (query) => {
      if (!retried || query.state.dataUpdatedAt - retried.at > RETRY_WAIT_MILLISECONDS) {
        return false;
      }
      const source = query.state.data?.items.find((item) => item.id === retried.id);
      return source?.last_run_at === retried.ranAt ? CHECK_AGAIN_MILLISECONDS : false;
    },
  });
  const items = sources.data?.items ?? [];
  const tried = items.find((item) => item.id === retried?.id);
  const waiting =
    retried !== null &&
    tried?.last_run_at === retried.ranAt &&
    sources.dataUpdatedAt - retried.at <= RETRY_WAIT_MILLISECONDS;

  async function retry(id: string) {
    try {
      await retrySource(id);
      const source = items.find((item) => item.id === id);
      setRetried({ id, ranAt: source?.last_run_at ?? null, at: sources.dataUpdatedAt });
      showToast("Trying again. This can take a minute.");
      await sources.refetch();
    } catch (error) {
      showToast(reasonFor(error));
    }
  }
  return {
    paused: items.filter((item) => item.status === "paused" && watchedKinds.has(item.kind)),
    waiting,
    retry,
  };
}

/** The Jobs screen, connected to the API. */
export function JobsContainer() {
  const router = useRouter();
  const queries = useQueryClient();
  const wide = useWide();
  const [{ filters, company }, setView] = useView();
  const [chosen, setChosen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);

  const { query: watches, reading } = useWatches();
  const watched = watches.data?.items ?? [];
  const sources = useSourceHealth(new Set(watched.map((watch) => watch.feed_kind ?? "")));
  // New jobs may be on their way.
  const expecting = reading || sources.waiting;

  const query = listQuery(filters, company);
  const list = useInfiniteQuery({
    queryKey: [...JOBS, "list", query],
    queryFn: ({ pageParam }) => getJobs(query, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
    // The old list stays while a changed filter loads.
    placeholderData: keepPreviousData,
    refetchInterval: expecting ? CHECK_AGAIN_MILLISECONDS : false,
  });
  // One last reading when the waiting ends.
  const expected = useRef(false);
  useEffect(() => {
    if (expected.current && !expecting) void queries.invalidateQueries({ queryKey: JOBS });
    expected.current = expecting;
  }, [expecting, queries]);

  const pages = list.data?.pages;
  const items = pages?.flatMap((page) => page.items) ?? [];
  const shown = [...items, ...(pages?.[0]?.outside_rules ?? [])];
  const selected = shown.find((job) => job.id === chosen)?.id ?? shown[0]?.id ?? null;

  const detail = useQuery({
    queryKey: jobKey(selected ?? ""),
    queryFn: () => getJob(selected!),
    enabled: wide && selected !== null,
  });

  let state: JobsState;
  if (pages && !(reading && items.length === 0 && filters.segment !== "saved")) {
    const first = pages[0]!;
    state = {
      status: "ready",
      list: { ...first, items, next_cursor: pages[pages.length - 1]!.next_cursor },
    };
  } else if (list.isError) {
    state = {
      status: "error",
      message: reasonFor(list.error),
      retry: () => void list.refetch(),
    };
  } else {
    state = { status: "loading" };
  }

  async function save(id: string, saved: boolean) {
    const done = await changeJobState(id, { saved });
    await refreshJobs(queries);
    offerUndo({
      eventId: done.event_id,
      saved: saved ? "Job saved" : "Removed from saved",
      undone: "Change undone",
      refresh: () => refreshJobs(queries),
    });
  }

  async function alerts(watch: string, on: boolean) {
    const done = await setAlerts(watch, on);
    await refreshJobs(queries);
    offerUndo({
      eventId: done.event_id,
      saved: on ? "Alerts on" : "Alerts off",
      undone: "Change undone",
      refresh: () => refreshJobs(queries),
    });
  }

  async function add(job: NewJob) {
    const added = await addJob(job);
    setAdding(false);
    void refreshJobs(queries);
    showToast("Job added");
    // Its page shows what the trust check found.
    router.push(`/jobs/${added.job_id}`);
  }

  // A phone has no side panel, so nothing is drawn (or left "loading") there.
  const panel = !wide ? null : detail.data ? (
    <JobPanel
      key={detail.data.id}
      job={detail.data}
      onSave={(saved) => save(detail.data.id, saved)}
      onAlerts={async (on) => {
        const watch = detail.data.company_info.watch_id;
        if (watch) await alerts(watch, on);
      }}
      now={new Date()}
    />
  ) : detail.isError ? (
    <ErrorState onRetry={() => void detail.refetch()}>{reasonFor(detail.error)}</ErrorState>
  ) : (
    <ListSkeleton rows={3} label="Loading the job" />
  );

  return (
    <>
      <JobsView
        state={state}
        filters={filters}
        onFilters={(next) => setView((view) => ({ ...view, filters: next }))}
        watches={watched}
        paused={sources.paused}
        onRetrySource={(id) => void sources.retry(id)}
        selected={selected}
        onSelect={setChosen}
        company={company}
        onChooseCompany={(id) => setView((view) => ({ ...view, company: id }))}
        onAdd={() => setAdding(true)}
        onMore={() => void list.fetchNextPage()}
        loadingMore={list.isFetchingNextPage}
        panel={panel}
        now={new Date()}
      />
      <AddJobDrawer open={adding} onOpenChange={setAdding} onRead={readLink} onSave={add} />
    </>
  );
}
