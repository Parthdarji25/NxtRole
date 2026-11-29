"use client";

import { QUIET_EMPTY } from "@/content/emptyStates";
import { cn } from "@/lib/cn";
import { shortDateTime } from "@/lib/dates";

import { countsWords, nextWords, RUN_NAMES, RUN_STATES } from "./runs";
import { useRuns, type RunsState } from "./useRuns";

const TONES = { running: "text-blue", done: "text-green", failed: "text-red-ink" } as const;

export function AgentLogList({ state }: { state: RunsState }) {
  if (state.status === "loading") {
    return <p className="border-t border-rule pt-5 text-sm text-ink-3">Loading the log…</p>;
  }
  if (state.status === "error") {
    return <p className="border-t border-rule pt-5 text-sm text-red">{state.message}</p>;
  }
  const { runs } = state;
  if (runs.items.length === 0) {
    return <p className="border-t border-rule pt-5 text-sm text-ink-3">{QUIET_EMPTY.agentLog}</p>;
  }
  return (
    <div className="flex flex-col">
      <p className="pb-2 text-[13px] text-ink-3">{nextWords(runs)}</p>
      <ul>
        {runs.items.map((run) => (
          <li key={run.id} className="flex flex-col gap-1 border-t border-rule py-3">
            <span className="flex items-baseline justify-between gap-3">
              <span className="font-semibold">{RUN_NAMES[run.kind]}</span>
              <span className={cn("text-xs font-semibold", TONES[run.status])}>
                {RUN_STATES[run.status]}
              </span>
            </span>
            <span className="font-mono text-xs text-ink-3">
              {shortDateTime(new Date(run.started_at))}
            </span>
            {countsWords(run) && <span className="text-sm text-ink-2">{countsWords(run)}</span>}
            {run.problem && <span className="text-sm text-ink-2">{run.problem}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The agent log, read each time it opens. */
export function AgentLog() {
  return <AgentLogList state={useRuns(true)} />;
}
