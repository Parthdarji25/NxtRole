"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { api } from "@/lib/api";
import { currentSubscription, pushSupport, turnOffAlerts, turnOnAlerts } from "@/lib/push";
import { offerUndo } from "@/lib/undo";
import { reasonFor } from "@/lib/useAction";

import { AlertsPanel, type Alerts, type AlertValues } from "./AlertsPanel";

export const ALERTS = ["alerts"];

type Saved = { alerts: Alerts; event_id: string | null };

/** The alert choices and this device, connected to the API. */
export function AlertsContainer() {
  const queries = useQueryClient();
  const alerts = useQuery({ queryKey: ALERTS, queryFn: () => api<Alerts>("/api/settings/alerts") });
  const key = useQuery({
    queryKey: ["push-key"],
    queryFn: () => api<{ public_key: string | null }>("/api/push/key"),
  });
  const [on, setOn] = useState(false);
  useEffect(() => {
    void currentSubscription()
      .then((found) => setOn(found !== null))
      .catch(() => setOn(false));
  }, []);
  const refresh = () => queries.invalidateQueries({ queryKey: ALERTS });

  if (!alerts.data) {
    return alerts.isError ? (
      <ErrorState onRetry={() => void alerts.refetch()}>{reasonFor(alerts.error)}</ErrorState>
    ) : (
      <ListSkeleton rows={3} label="Loading your alerts" />
    );
  }
  const current = alerts.data;

  async function change(values: Partial<AlertValues>) {
    const { devices, set_up, ...stored } = current;
    void devices;
    void set_up;
    const done = await api<Saved>("/api/settings/alerts", {
      method: "PUT",
      body: { ...stored, ...values },
    });
    queries.setQueryData(ALERTS, done.alerts);
    offerUndo({ eventId: done.event_id, saved: "Alerts saved", undone: "Change undone", refresh });
  }

  return (
    <AlertsPanel
      alerts={current}
      onChange={change}
      device={{
        support: pushSupport(),
        on,
        turnOn: async () => {
          if (!key.data?.public_key) throw new Error("not set up");
          await turnOnAlerts(key.data.public_key);
          setOn(true);
          await refresh();
        },
        turnOff: async () => {
          await turnOffAlerts();
          setOn(false);
          await refresh();
        },
      }}
    />
  );
}
