"use client";

import { Panel } from "@/components/ui/layout";
import { useAgentStatus } from "@/features/runs/NavStatus";
import { cn } from "@/lib/cn";

import { useShell } from "./shell-context";

export function AgentStatusCard() {
  const { openAgentLog } = useShell();
  const { words, running } = useAgentStatus();
  return (
    <Panel className="flex max-w-md flex-col gap-2 p-4">
      <span className="flex items-center gap-2 font-semibold">
        <span
          aria-hidden="true"
          className={cn("size-2 rounded-full", running ? "bg-green" : "bg-rule-2")}
        />
        {words}
      </span>
      <span className="text-sm text-ink-2">
        Searching will run in the cloud, so your phone can stay asleep.
      </span>
      <button
        type="button"
        onClick={openAgentLog}
        aria-haspopup="dialog"
        className="inline-flex min-h-11 items-center self-start text-sm font-semibold text-blue"
      >
        See the agent log <span aria-hidden="true">&nbsp;→</span>
      </button>
    </Panel>
  );
}
