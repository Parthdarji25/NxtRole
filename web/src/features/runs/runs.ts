/** The scheduled runs, as the agent log shows them. */
import { shortDateTime } from "@/lib/dates";

export type Run = {
  id: string;
  kind: "morning" | "radar";
  status: "running" | "done" | "failed";
  started_at: string;
  finished_at: string | null;
  counts: Record<string, number>;
  problem: string | null;
};

export type Runs = { items: Run[]; next: { kind: string; at: string } };

export const RUN_NAMES = { morning: "Morning run", radar: "Fresh job check" } as const;
export const RUN_STATES = { running: "Running", done: "Done", failed: "Failed" } as const;

const some = (count: number | undefined, one: string, many: string) =>
  count === undefined ? null : `${count} ${count === 1 ? one : many}`;

export function countsWords(run: Run): string {
  const { counts } = run;
  return [
    some(counts.new_jobs, "new job", "new jobs"),
    some(counts.scored, "scored", "scored"),
    counts.scores_waiting ? `${counts.scores_waiting} waiting` : null,
    some(counts.strong, "strong match", "strong matches"),
    counts.boards_failed ? `${counts.boards_failed} job boards failed` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** "Next run 29 Nov, 2:00 pm", or that nothing has run yet. */
export function nextWords(runs: Runs): string {
  return runs.items.length === 0
    ? "No scheduled run yet"
    : `Next run ${shortDateTime(new Date(runs.next.at))}`;
}
