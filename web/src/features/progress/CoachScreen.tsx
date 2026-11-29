"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { ProgressNav } from "@/components/layout/progress-nav";
import { Screen } from "@/components/layout/screen";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { ErrorState, ListSkeleton } from "@/components/states/states";
import { EMPTY_STATES } from "@/content/emptyStates";
import { api } from "@/lib/api";
import { mediumDate } from "@/lib/dates";
import { SLOW_TIMEOUT_MILLISECONDS } from "@/lib/http";
import { offerUndo } from "@/lib/undo";
import { useAction } from "@/lib/useAction";

import { CoachView } from "./CoachView";
import type { Coach } from "./types";

export const COACH = ["progress", "coach"];
const ENOUGH = 5;

const date = (iso: string) => mediumDate(new Date(`${iso}T12:00:00+05:30`));

export function coachKicker(coach: Coach): string {
  const parts = [`Weekly coach · ${date(coach.week_start)} to ${date(coach.week_end)}`];
  if (coach.since) {
    const many = coach.applications === 1 ? "application" : "applications";
    parts.push(`from your ${coach.applications} ${many} since ${date(coach.since)}`);
  }
  return parts.join(" · ");
}

export function CoachScreen() {
  const queries = useQueryClient();
  const coach = useQuery({ queryKey: COACH, queryFn: () => api<Coach>("/api/progress/coach") });
  const refresh = () =>
    Promise.all([
      queries.invalidateQueries({ queryKey: ["progress"] }),
      queries.invalidateQueries({ queryKey: ["today"] }),
      queries.invalidateQueries({ queryKey: ["rules"] }),
    ]);
  const change = useAction(
    async (path: string, method: "PUT" | "PATCH", body: unknown, saved: string) => {
      const done = await api<{ event_id: string | null }>(path, { method, body });
      await refresh();
      offerUndo({ eventId: done.event_id, saved, undone: "Change undone", refresh });
    },
  );

  // Once per visit, ask for the AI's wording. The numbers are already right without it.
  const asked = useRef(false);
  const enough = (coach.data?.applications ?? 0) >= ENOUGH;
  useEffect(() => {
    if (!enough || asked.current) return;
    asked.current = true;
    api<Coach>("/api/progress/coach/words", {
      method: "POST",
      timeout: SLOW_TIMEOUT_MILLISECONDS,
    }).then(
      (worded) => queries.setQueryData(COACH, worded),
      // The coach keeps its own words.
      () => undefined,
    );
  }, [enough, queries]);

  const data = coach.data;
  const rule = data?.rule;
  return (
    <Screen
      title={data && data.applications > 0 ? data.headline : "Weekly coach"}
      kicker={data ? coachKicker(data) : "Weekly coach"}
      lead={
        data && data.applications > 0
          ? data.summary
          : "One change for next week, from your own numbers."
      }
      back={{ label: "More", href: "/more" }}
    >
      <ProgressNav current="coach" />
      {data ? (
        data.applications === 0 ? (
          <EmptyScreenState content={EMPTY_STATES.coach} />
        ) : (
          <>
            {change.problem && (
              <p role="alert" className="text-sm text-red-ink">
                {change.problem}
              </p>
            )}
            <CoachView
              coach={data}
              busy={change.busy}
              actions={{
                plan: (planned) =>
                  void change.run(
                    `/api/progress/coach/plan?planned=${planned}`,
                    "PUT",
                    undefined,
                    planned ? "Added to next week" : "Taken off next week",
                  ),
                addRule: () =>
                  rule &&
                  void change.run(
                    `/api/rules/${rule.id}`,
                    "PATCH",
                    { status: "active", version: rule.version },
                    "Rule added",
                  ),
                dismissRule: () =>
                  rule &&
                  void change.run(
                    `/api/rules/${rule.id}`,
                    "PATCH",
                    { status: "dismissed", version: rule.version },
                    "Not asking again for 30 days",
                  ),
              }}
            />
          </>
        )
      ) : coach.isError ? (
        <ErrorState onRetry={() => void coach.refetch()} />
      ) : (
        <ListSkeleton rows={4} label="Loading your coach" />
      )}
    </Screen>
  );
}
