"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useId } from "react";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Switch } from "@/components/ui/switch";
import { showToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { offerUndo } from "@/lib/undo";
import { reasonFor, useAction } from "@/lib/useAction";

const SWITCHES = [
  [
    "discovery",
    "Job discovery",
    "Reads your watched companies’ job boards and tells you about strong new jobs.",
  ],
  [
    "radar",
    "Company radar",
    "Once a day, looks for hiring signals of watched companies in public pages.",
  ],
  [
    "inbox",
    "Inbox",
    "Takes in job emails from your Gmail script. Off: they are left unread by NxtRole.",
  ],
  ["research", "Interview research", "Researches a company when an interview with it is coming."],
  [
    "follow_ups",
    "Follow-up reminders",
    "Drafts reminders on day 7 and day 14. You send them: NxtRole never sends.",
  ],
  [
    "overnight_packs",
    "Overnight application packs",
    "The morning run drafts packs for the 3 best High-trust matches. Nothing is approved or sent without you.",
  ],
] as const;

type Name = (typeof SWITCHES)[number][0];

export type Agents = Record<Name, boolean> & { version: number };

const KEY = ["agent-settings"];

function AgentRow({
  name,
  about,
  checked,
  disabled,
  onChange,
}: {
  name: string;
  about: string;
  checked: boolean;
  disabled: boolean;
  onChange: (on: boolean) => void;
}) {
  const id = useId();
  return (
    <div className="flex items-start justify-between gap-4 border-t border-rule py-4">
      <span className="flex flex-col gap-0.5">
        <label htmlFor={id} className="font-semibold">
          {name}
        </label>
        <span className="text-sm text-ink-2">{about}</span>
      </span>
      <Switch id={id} checked={checked} disabled={disabled} onCheckedChange={onChange} />
    </div>
  );
}

/** What the agents do while you are away, each of which can be switched off (FR-196). */
export function AgentSettings() {
  const queries = useQueryClient();
  const agents = useQuery({ queryKey: KEY, queryFn: () => api<Agents>("/api/settings/agents") });
  const refresh = () => queries.invalidateQueries({ queryKey: KEY });
  const change = useAction(async (current: Agents, name: Name, on: boolean) => {
    try {
      const done = await api<{ agents: Agents; event_id: string | null }>("/api/settings/agents", {
        method: "PUT",
        body: { ...current, [name]: on },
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
      {SWITCHES.map(([key, name, about]) => (
        <AgentRow
          key={key}
          name={name}
          about={about}
          checked={current[key]}
          disabled={change.busy}
          onChange={(on) => void change.run(current, key, on)}
        />
      ))}
    </div>
  );
}
