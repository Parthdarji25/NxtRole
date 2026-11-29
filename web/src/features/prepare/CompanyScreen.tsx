"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useCallback } from "react";

import { Screen } from "@/components/layout/screen";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { Banner, EmptyState, ErrorState, ListSkeleton } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { FormProblem } from "@/components/ui/form-problem";
import { EMPTY_STATES } from "@/content/emptyStates";
import { api } from "@/lib/api";
import { mediumDate } from "@/lib/dates";
import { ApiError } from "@/lib/http";

import { BriefBody, SourceList } from "./CompanyBrief";
import type { CompanyView } from "./types";
import { companyKey, researching, useResearch } from "./useResearch";

const ID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

/** The company brief (FR-153, FR-154). */
export function CompanyScreen({ id }: { id: string }) {
  const found = useQuery({
    queryKey: companyKey(id),
    queryFn: () => api<CompanyView>(`/api/companies/${id}/brief`),
    enabled: ID.test(id),
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  });
  const view = found.data;
  const { refetch } = found;
  const again = useCallback(() => void refetch(), [refetch]);
  const start = useResearch(view, again);
  const back = { label: "Prepare", href: "/prepare" };
  const missing = !ID.test(id) || (found.error instanceof ApiError && found.error.status === 404);

  if (!view || missing) {
    return (
      <Screen kicker="Company brief" title="Company brief" back={back}>
        {missing ? (
          <EmptyScreenState content={EMPTY_STATES.company} />
        ) : found.isError ? (
          <ErrorState onRetry={() => void found.refetch()} />
        ) : (
          <ListSkeleton rows={3} label="Loading the brief" />
        )}
      </Screen>
    );
  }
  return (
    <Screen
      kicker={
        view.made_at
          ? `Company brief · made ${mediumDate(new Date(view.made_at))}`
          : "Company brief"
      }
      title={view.company}
      back={back}
      actions={
        view.brief ? (
          <Button loading={start.busy || researching(view)} onClick={() => void start.run()}>
            Refresh brief
          </Button>
        ) : undefined
      }
    >
      {view.problem && <Banner tag="Research">{view.problem}</Banner>}
      <FormProblem>{start.problem}</FormProblem>
      {!view.brief ? (
        researching(view) ? (
          <p role="status" className="text-ink-2">
            Reading their public pages. This takes under a minute.
          </p>
        ) : (
          <EmptyState
            title="No brief yet"
            action={
              <Button variant="primary" loading={start.busy} onClick={() => void start.run()}>
                Research the company
              </Button>
            }
          >
            The agent reads their careers page, job posts, blog, GitHub and Hacker News. Nothing
            about you is sent.
          </EmptyState>
        )
      ) : (
        <div className="flex flex-wrap items-start gap-10">
          <div className="min-w-0 flex-[999_1_520px]">
            <BriefBody view={view} />
          </div>
          <aside className="flex min-w-0 flex-[1_1_300px] flex-col gap-6">
            <section aria-label="Hiring now" className="flex flex-col gap-1">
              <h2 className="kicker">Hiring now</h2>
              <p className="heading text-2xl">
                {view.brief.hiring.open_jobs} open{" "}
                {view.brief.hiring.open_jobs === 1 ? "role" : "roles"}
              </p>
              <p className="text-sm text-ink-2">{view.brief.hiring.titles.join(" · ")}</p>
              <Link href="/jobs" className="inline-flex min-h-11 items-center font-semibold">
                See them in Jobs →
              </Link>
            </section>
            <section aria-label="Your history here" className="flex flex-col gap-1">
              <h2 className="kicker">Your history here</h2>
              {view.history.length === 0 ? (
                <p className="text-sm text-ink-2">No applications there yet.</p>
              ) : (
                view.history.map((line) => (
                  <p key={line} className="text-sm">
                    {line}
                  </p>
                ))
              )}
            </section>
            <section aria-label="Sources" className="flex flex-col">
              <h2 className="kicker pb-1">Sources</h2>
              <SourceList view={view} />
            </section>
            <p className="border-t border-rule pt-3 text-[13px] text-ink-3">
              How this was made: {view.tool_calls} of 6 tool calls · public pages only · nothing
              about you was sent.
              {view.stale && " It is more than a week old: refresh it."}
            </p>
          </aside>
        </div>
      )}
    </Screen>
  );
}
