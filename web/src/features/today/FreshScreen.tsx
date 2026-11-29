"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { Screen } from "@/components/layout/screen";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { ErrorState, ListSkeleton } from "@/components/states/states";
import { TrustBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FormProblem } from "@/components/ui/form-problem";
import { Panel } from "@/components/ui/layout";
import { EMPTY_STATES } from "@/content/emptyStates";
import { ALERTS } from "@/features/alerts/AlertsContainer";
import { clockWords, type Alerts } from "@/features/alerts/AlertsPanel";
import { ageWords, placeWords, salaryWords } from "@/features/jobs/format";
import { NotForMe } from "@/features/jobs/NotForMe";
import { startPack } from "@/features/studio/api";
import { api } from "@/lib/api";
import { reasonFor, useAction } from "@/lib/useAction";

import { useToday, useTodayActions } from "./TodayScreen";
import type { Match, TodayActions } from "./types";

export function alertRule(alerts: Alerts): string {
  const quiet = alerts.quiet
    ? `, never between ${clockWords(alerts.quiet_start)} and ${clockWords(alerts.quiet_end)}`
    : "";
  return `You get alerts only for score 80+ and High trust, at most ${alerts.max_per_day} a day${quiet}.`;
}

function FreshCard({ match, actions, now }: { match: Match; actions: TodayActions; now: Date }) {
  const router = useRouter();
  const pack = useAction(async () => {
    const made = await startPack(match.id);
    router.push(`/studio/packs/${made.document_id}`);
  });
  return (
    <Panel className="flex flex-col gap-3">
      <div className="flex items-start justify-between gap-3">
        <span className="flex min-w-0 flex-col gap-1">
          <span className="font-mono text-xs text-ink-3">
            Posted {ageWords(match.posted_at ?? match.first_seen_at, now)}
          </span>
          <h2 className="heading text-[22px] leading-[1.15] break-words">{match.title}</h2>
          <span className="text-sm text-ink-2">
            {match.company} · {placeWords(match)} · {salaryWords(match)}
          </span>
        </span>
        <span className="heading text-[30px] leading-none">{match.score}</span>
      </div>
      <div className="flex flex-wrap items-center gap-2.5 text-[13px]">
        {match.trust && <TrustBadge level={match.trust.level} />}
        {match.reason && <span className="font-semibold text-ink-2">{match.reason}</span>}
      </div>
      <Button asChild variant="primary">
        <Link href={`/jobs/${match.id}`}>
          Open the job <span aria-hidden="true">→</span>
        </Link>
      </Button>
      <Button loading={pack.busy} onClick={() => void pack.run()}>
        Make pack
      </Button>
      <FormProblem>{pack.problem}</FormProblem>
      <NotForMe
        chosen={null}
        onChoose={async (reason) => {
          if (reason) await actions.notForMe(match.id, reason);
        }}
      />
    </Panel>
  );
}

/** Fresh jobs, opened from an alert (FR-084). */
export function FreshScreen() {
  const today = useToday();
  const alerts = useQuery({ queryKey: ALERTS, queryFn: () => api<Alerts>("/api/settings/alerts") });
  const actions = useTodayActions();
  const fresh = today.data?.fresh ?? [];
  const title = today.data
    ? `${fresh.length} new ${fresh.length === 1 ? "match" : "matches"} in the last hour`
    : "Fresh jobs";

  return (
    <Screen
      kicker="Fresh jobs"
      title={title}
      lead={fresh.length > 0 ? "Early applications get more replies." : undefined}
      back={{ label: "Today", href: "/today" }}
    >
      {!today.data ? (
        today.isError ? (
          <ErrorState onRetry={() => void today.refetch()}>{reasonFor(today.error)}</ErrorState>
        ) : (
          <ListSkeleton rows={2} label="Loading fresh jobs" />
        )
      ) : fresh.length === 0 ? (
        <EmptyScreenState content={EMPTY_STATES.fresh} />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {fresh.map((match) => (
            <FreshCard key={match.id} match={match} actions={actions} now={new Date()} />
          ))}
        </div>
      )}
      {alerts.data && (
        <p className="text-[13px] text-ink-3">
          {alertRule(alerts.data)}{" "}
          <Link href="/settings/sources" className="underline">
            Change alerts
          </Link>
        </p>
      )}
    </Screen>
  );
}
