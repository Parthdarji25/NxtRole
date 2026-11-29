"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { Banner, ErrorState, ListSkeleton } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { FormProblem } from "@/components/ui/form-problem";
import { showToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { shortDateTime } from "@/lib/dates";
import { useAction } from "@/lib/useAction";

import { CALENDAR, type Calendar } from "./api";

/** Google's sign-in is outside NxtRole, so the whole page goes there. */
export const goTo = (url: string) => window.location.assign(url);

/** Google Calendar: interview rounds appear there, with no guests (FR-192). */
export function CalendarSettings({
  result,
  go = goTo,
}: {
  /** Set when Google sends the browser back here. */
  result?: "connected" | "failed";
  go?: (url: string) => void;
}) {
  const queries = useQueryClient();
  const found = useQuery({
    queryKey: CALENDAR,
    queryFn: () => api<Calendar>("/api/integrations/calendar"),
  });
  useEffect(() => {
    if (result === "connected") showToast("Google Calendar connected");
    if (result === "failed") showToast("Google Calendar was not connected. Try again.");
  }, [result]);
  const refresh = () => queries.invalidateQueries({ queryKey: CALENDAR });
  const connect = useAction(async () => {
    const made = await api<{ url: string }>("/api/integrations/calendar/connect", {
      method: "POST",
    });
    go(made.url);
  });
  const off = useAction(async () => {
    await api("/api/integrations/calendar", { method: "DELETE" });
    await refresh();
    showToast("Disconnected. Events already in your calendar stay there.");
  });
  const sync = useAction(async () => {
    await api("/api/integrations/calendar/sync", { method: "POST" });
    showToast("Updating your calendar");
    await refresh();
  });
  if (!found.data) {
    return found.isError ? (
      <ErrorState onRetry={() => void found.refetch()} />
    ) : (
      <ListSkeleton rows={2} label="Loading Google Calendar" />
    );
  }
  const calendar = found.data;
  return (
    <section aria-label="Google Calendar" className="flex flex-col gap-3">
      <h3 className="kicker">Google Calendar</h3>
      {!calendar.set_up ? (
        <p className="text-sm text-ink-2">
          Not set up on this server yet: it needs your own Google sign-in details in api/.env. See
          the deployment guide.
        </p>
      ) : (
        <>
          <p className="text-sm text-ink-2">
            Interview rounds appear in your calendar. No guests are added and no email is sent.
          </p>
          {calendar.status === "needs_reconnect" && (
            <Banner tag="Reconnect">{calendar.problem}</Banner>
          )}
          {calendar.status === "connected" && (
            <p role="status" className="text-sm">
              Connected · {calendar.events} {calendar.events === 1 ? "event" : "events"}
              {calendar.synced_at && ` · updated ${shortDateTime(new Date(calendar.synced_at))}`}
              {calendar.problem && ` · ${calendar.problem}`}
            </p>
          )}
          <FormProblem>{connect.problem ?? off.problem ?? sync.problem}</FormProblem>
          <div className="flex flex-wrap gap-2.5">
            {calendar.status !== "connected" && (
              <Button variant="ink" loading={connect.busy} onClick={() => void connect.run()}>
                {calendar.status === "needs_reconnect" ? "Reconnect" : "Connect Google Calendar"}
              </Button>
            )}
            {calendar.status === "connected" && (
              <Button loading={sync.busy} onClick={() => void sync.run()}>
                Update now
              </Button>
            )}
            {calendar.status !== "disconnected" && (
              <Button loading={off.busy} onClick={() => void off.run()}>
                Disconnect
              </Button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
