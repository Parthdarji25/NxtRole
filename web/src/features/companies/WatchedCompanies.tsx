"use client";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { shortDateTime } from "@/lib/dates";
import { cn } from "@/lib/cn";

import { FEED_NAMES, type Watch } from "./types";

export type WatchList =
  | { status: "loading" }
  | { status: "error"; message: string; retry: () => void }
  | { status: "ready"; items: Watch[] };

/** The watched companies table (FR-029). On a phone each company is a small block. */
export function WatchedCompanies({
  watches,
  onPause,
  onAlerts,
  onRemove,
}: {
  watches: WatchList;
  onPause: (watch: Watch, paused: boolean) => void;
  onAlerts: (watch: Watch, on: boolean) => void;
  onRemove: (watch: Watch) => void;
}) {
  return (
    <section aria-labelledby="watched-title" className="flex flex-col gap-2.5">
      <h2 id="watched-title" className="heading text-[26px]">
        Watched companies
      </h2>
      {watches.status === "loading" && <ListSkeleton rows={2} label="Loading your companies" />}
      {watches.status === "error" && (
        <ErrorState onRetry={watches.retry}>{watches.message}</ErrorState>
      )}
      {watches.status === "ready" && watches.items.length === 0 && (
        <p className="border-y border-rule py-5 text-ink-2">
          No watched companies yet. Add one and NxtRole reads its public job feed.
        </p>
      )}
      {watches.status === "ready" && watches.items.length > 0 && (
        <>
          <ul className="border-b border-rule">
            {watches.items.map((watch) => (
              <li
                key={watch.id}
                className="grid grid-cols-2 gap-x-3 gap-y-1 border-t border-rule py-3 text-sm md:grid-cols-[1.4fr_1fr_1.2fr_.7fr_auto] md:items-center"
              >
                <span className="font-semibold break-words">{watch.name}</span>
                <span className="text-right md:text-left">
                  {watch.feed_kind ? FEED_NAMES[watch.feed_kind] : "No public feed"}
                </span>
                <span className="text-ink-2">
                  {watch.paused
                    ? "Paused"
                    : !watch.feed_kind
                      ? "Not checked"
                      : watch.last_checked_at
                        ? `Checked ${shortDateTime(new Date(watch.last_checked_at))}`
                        : "Not checked yet"}
                </span>
                <span
                  className={cn(
                    "text-right font-semibold md:text-left",
                    watch.new_today > 0 ? "text-blue" : "text-ink-3",
                  )}
                >
                  {watch.new_today > 0 ? `${watch.new_today} new` : "None new"}
                </span>
                <span className="col-span-2 flex gap-1 md:col-span-1 md:justify-end">
                  <Button
                    variant="text"
                    size="sm"
                    aria-pressed={watch.alerts_on}
                    aria-label={`Alerts for new jobs: ${watch.name}`}
                    onClick={() => onAlerts(watch, !watch.alerts_on)}
                  >
                    <span aria-hidden="true">{watch.alerts_on ? "🔔 On" : "🔕 Off"}</span>
                  </Button>
                  {watch.feed_kind && (
                    <Button
                      variant="text"
                      size="sm"
                      aria-label={`${watch.paused ? "Resume" : "Pause"}: ${watch.name}`}
                      onClick={() => onPause(watch, !watch.paused)}
                    >
                      {watch.paused ? "Resume" : "Pause"}
                    </Button>
                  )}
                  <Button
                    variant="text"
                    size="sm"
                    aria-label={`Remove: ${watch.name}`}
                    onClick={() => onRemove(watch)}
                  >
                    Remove
                  </Button>
                </span>
                {watch.problem && !watch.paused && (
                  <span className="col-span-2 text-[13px] text-red-ink md:col-span-5">
                    Last check failed: {watch.problem}
                  </span>
                )}
              </li>
            ))}
          </ul>
          <p className="text-[13px] text-ink-3">
            Jobs are read when you add a company and in each scheduled run. The bell switches alerts
            for a company’s new jobs on or off.
          </p>
        </>
      )}
    </section>
  );
}
