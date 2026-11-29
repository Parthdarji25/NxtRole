"use client";

import { useQueryClient } from "@tanstack/react-query";

import { showToast } from "@/components/ui/toast";
import { refreshJobs } from "@/features/jobs/api";
import { offerUndo } from "@/lib/undo";
import { reasonFor } from "@/lib/useAction";

import { addWatch, findCompany, pauseWatch, removeWatch, setAlerts, useWatches } from "./api";
import type { NewWatch, Watch } from "./types";
import type { WatchList } from "./WatchedCompanies";

/** The watched companies and what can be done with them, each change with its Undo. */
export function useCompanies() {
  const queries = useQueryClient();
  const { query } = useWatches();
  const refresh = () => refreshJobs(queries);

  const list: WatchList = query.data
    ? { status: "ready", items: query.data.items }
    : query.isError
      ? { status: "error", message: reasonFor(query.error), retry: () => void query.refetch() }
      : { status: "loading" };

  /** Makes a change, shows what is stored now and offers to take it back. */
  async function change(task: () => Promise<{ event_id: string | null }>, saved: () => string) {
    const done = await task();
    await refresh();
    offerUndo({ eventId: done.event_id, saved: saved(), undone: "Change undone", refresh });
  }
  const quietly = (task: Promise<void>) =>
    void task.catch((error: unknown) => showToast(reasonFor(error)));

  return {
    list,
    find: findCompany,
    /** A failure is shown by the form that asked, so it is passed on. */
    add: async (watch: NewWatch) => {
      let name = watch.name;
      await change(
        async () => {
          const done = await addWatch(watch);
          // A company NxtRole already knows keeps the name it has.
          name = done.watch?.name ?? name;
          return done;
        },
        () => `${name} added`,
      );
      return name;
    },
    pause: (watch: Watch, paused: boolean) =>
      quietly(
        change(
          () => pauseWatch(watch.id, paused),
          () => (paused ? `${watch.name} paused` : `${watch.name} is checked again`),
        ),
      ),
    alerts: (watch: Watch, on: boolean) =>
      quietly(
        change(
          () => setAlerts(watch.id, on),
          () => `Alerts ${on ? "on" : "off"} for ${watch.name}`,
        ),
      ),
    remove: (watch: Watch) =>
      quietly(
        change(
          () => removeWatch(watch.id),
          () => `${watch.name} removed`,
        ),
      ),
  };
}
