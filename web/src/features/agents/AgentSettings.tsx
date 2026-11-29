"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useId } from "react";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Switch } from "@/components/ui/switch";
import { showToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { offerUndo } from "@/lib/undo";
import { reasonFor, useAction } from "@/lib/useAction";

export type Agents = { overnight_packs: boolean; version: number };

const KEY = ["agent-settings"];

/** What the agents do in the scheduled runs, and what can be switched off (FR-137). */
const ALWAYS: [string, string][] = [
  ["Job discovery", "Reads your watched companies’ job boards and checks each job for scams."],
  ["Morning brief", "Scores new jobs and builds Today before you wake."],
  ["Follow-ups", "Drafts reminders on day 7 and day 14. You send them."],
  ["Company research", "Reads public pages when you ask, and before a pack is written."],
];

export function AgentSettings() {
  const queries = useQueryClient();
  const id = useId();
  const agents = useQuery({ queryKey: KEY, queryFn: () => api<Agents>("/api/settings/agents") });
  const refresh = () => queries.invalidateQueries({ queryKey: KEY });
  const change = useAction(async (current: Agents, on: boolean) => {
    try {
      const done = await api<{ agents: Agents; event_id: string | null }>("/api/settings/agents", {
        method: "PUT",
        body: { overnight_packs: on, version: current.version },
      });
      queries.setQueryData(KEY, done.agents);
      offerUndo({ eventId: done.event_id, saved: "Saved", undone: "Change undone", refresh });
    } catch (error) {
      await refresh();
      showToast(reasonFor(error));
    }
  });
  if (!agents.data) {
    return agents.isError ? (
      <ErrorState onRetry={() => void agents.refetch()} />
    ) : (
      <ListSkeleton rows={3} label="Loading the agents" />
    );
  }
  const current = agents.data;
  return (
    <div className="flex flex-col">
      <div className="flex items-start justify-between gap-4 border-t border-rule py-4">
        <span className="flex flex-col gap-0.5">
          <label htmlFor={id} className="font-semibold">
            Overnight application packs
          </label>
          <span className="text-sm text-ink-2">
            The morning run drafts packs for the 3 best High-trust matches. Nothing is approved or
            sent without you.
          </span>
        </span>
        <Switch
          id={id}
          checked={current.overnight_packs}
          disabled={change.busy}
          onCheckedChange={(on) => void change.run(current, on)}
        />
      </div>
      {ALWAYS.map(([name, about]) => (
        <div key={name} className="flex flex-col gap-0.5 border-t border-rule py-4">
          <span className="font-semibold">{name}</span>
          <span className="text-sm text-ink-2">{about}</span>
        </div>
      ))}
    </div>
  );
}
