"use client";

import { cn } from "@/lib/cn";

import { nextWords } from "./runs";
import { useRuns } from "./useRuns";

export const NOT_SET_UP = "Agents are not set up yet";

/** The side menu's line: when the next scheduled run is due, once one has run. */
export function useAgentStatus(): { words: string; running: boolean } {
  const state = useRuns(true);
  const ran = state.status === "ready" && state.runs.items.length > 0;
  return ran
    ? { words: nextWords(state.runs), running: true }
    : { words: NOT_SET_UP, running: false };
}

export function NavStatus() {
  const { words, running } = useAgentStatus();
  return (
    <p className="flex items-center gap-2.5 border-t border-rule px-3 py-2.5 text-xs text-ink-3 md:justify-center lg:justify-start">
      <span
        aria-hidden="true"
        className={cn("size-[7px] shrink-0 rounded-full", running ? "bg-green" : "bg-rule-2")}
      />
      <span className="md:sr-only lg:not-sr-only">{words}</span>
    </p>
  );
}
