"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { Screen } from "@/components/layout/screen";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { ErrorState, ListSkeleton, PendingTag } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { EMPTY_STATES } from "@/content/emptyStates";
import { refreshPipeline } from "@/features/pipeline/api";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { mediumDate } from "@/lib/dates";
import { SLOW_TIMEOUT_MILLISECONDS } from "@/lib/http";
import { offerUndo } from "@/lib/undo";
import { reasonFor, useAction } from "@/lib/useAction";

import type { Draft, FollowUpRow, FollowUps, Step } from "./types";

export const FOLLOW_UPS = ["follow-ups"];

/** The day a card is likely ghosted: the end of the bar. */
const GHOSTED = 21;

const TAGS: Record<Step, { label: string; className: string }> = {
  nudge_1: { label: "Nudge 1 due", className: "bg-red-soft text-red-ink" },
  nudge_2: { label: "Nudge 2 due", className: "bg-red-soft text-red-ink" },
  ghosted: { label: "Likely ghosted", className: "bg-paper-2 text-ink-2" },
  waiting: { label: "Waiting", className: "border border-rule-2 text-ink-3" },
  sent: { label: "Nudge sent", className: "bg-green-soft text-green" },
  snoozed: { label: "Snoozed", className: "bg-amber-soft text-amber" },
};

const date = (iso: string) => mediumDate(new Date(`${iso}T12:00:00+05:30`));

function kicker(row: FollowUpRow): string {
  if (row.step === "nudge_1") return `First nudge · day ${row.day}`;
  if (row.step === "nudge_2") return `Second nudge · day ${row.day}`;
  if (row.step === "ghosted") return `Likely ghosted · day ${row.day}`;
  return `${TAGS[row.step].label} · day ${row.day}`;
}

function note(row: FollowUpRow): string {
  if (row.step === "ghosted") {
    return "21 days with no reply. NxtRole has stopped reminding you. Keep it open if you like, or mark it closed so your weekly coach counts it.";
  }
  if (row.step === "sent") {
    return row.next_on ? `Followed up. Next check ${date(row.next_on)}.` : "Followed up.";
  }
  if (row.step === "snoozed") {
    return row.next_on ? `Snoozed until ${date(row.next_on)}.` : "Snoozed.";
  }
  return "Nothing to do yet. The first nudge is drafted on day 7.";
}

function Tile({ value, label, urgent }: { value: number; label: string; urgent?: boolean }) {
  return (
    <div
      className={cn(
        "flex flex-col rounded-[10px] border bg-card px-4 py-3.5",
        urgent ? "border-red" : "border-rule",
      )}
    >
      <span className={cn("heading text-[30px] leading-tight", urgent && "text-red-ink")}>
        {value}
      </span>
      <span className="text-[13px] text-ink-2">{label}</span>
    </div>
  );
}

function Row({ row, chosen, pick }: { row: FollowUpRow; chosen: boolean; pick: () => void }) {
  const tag = TAGS[row.step];
  return (
    <li className="border-t border-rule">
      <button
        type="button"
        aria-pressed={chosen}
        onClick={pick}
        className={cn(
          "flex w-full flex-col gap-1.5 rounded-lg p-3.5 text-left",
          chosen && "bg-card shadow-[inset_3px_0_0_var(--color-blue)]",
        )}
      >
        <span className="flex flex-wrap items-baseline justify-between gap-3">
          <span className="flex flex-col">
            <span className="text-[17px] font-semibold">{row.company}</span>
            <span className="text-sm text-ink-2">
              {row.role} · applied {date(row.applied_on)}
            </span>
          </span>
          <span className={cn("rounded-full px-2.5 py-0.5 text-xs font-semibold", tag.className)}>
            {tag.label}
          </span>
        </span>
        <span aria-hidden="true" className="relative my-1 block h-1.5 rounded-sm bg-rule">
          <span
            className={cn(
              "absolute inset-y-0 left-0 rounded-sm",
              row.due ? "bg-red" : row.step === "ghosted" ? "bg-ink-3" : "bg-ink",
            )}
            style={{ width: `${Math.min(100, (row.day / GHOSTED) * 100)}%` }}
          />
          <span className="absolute -top-[3px] left-1/3 h-3 w-0.5 bg-rule-2" />
          <span className="absolute -top-[3px] left-2/3 h-3 w-0.5 bg-rule-2" />
        </span>
        <span className="flex justify-between gap-3 text-[13px] text-ink-3">
          <span>Day {row.day}</span>
          <span>{row.usual}</span>
        </span>
      </button>
    </li>
  );
}

/** The message for the nudge that is due: written once, copied by the owner, never sent. */
function DraftBox({
  row,
  canDraft,
  copyAndMark,
  busy,
}: {
  row: FollowUpRow;
  canDraft: boolean;
  copyAndMark: (draft: Draft) => void;
  busy: boolean;
}) {
  const written = useQuery({
    queryKey: [...FOLLOW_UPS, "draft", row.application_id, row.step],
    queryFn: () =>
      api<Draft>(`/api/follow-ups/${row.application_id}/draft`, {
        method: "POST",
        timeout: SLOW_TIMEOUT_MILLISECONDS,
      }),
    enabled: !row.draft && canDraft,
    retry: false,
    staleTime: Infinity,
  });
  const draft = row.draft ?? written.data;

  if (draft) {
    return (
      <>
        <span className="text-[13px] text-ink-2">
          To: the recruiter, or the careers address in the job post
        </span>
        <div className="rounded-[10px] border border-rule bg-paper px-4 py-3.5">
          <p className="pb-2 font-semibold">{draft.subject}</p>
          <p className="whitespace-pre-line">{draft.body}</p>
        </div>
        <Button variant="primary" size="lg" loading={busy} onClick={() => copyAndMark(draft)}>
          Copy and mark sent
        </Button>
      </>
    );
  }
  if (!canDraft) {
    return (
      <p className="text-[15px] text-ink-2">
        Drafts need AI to be set up.{" "}
        <Link href="/settings?section=ai" className="font-semibold">
          See AI models →
        </Link>
      </p>
    );
  }
  if (written.isError) {
    return (
      <div className="flex flex-col items-start gap-2">
        <PendingTag />
        <p className="text-[15px] text-ink-2">{reasonFor(written.error)}</p>
        <Button onClick={() => void written.refetch()}>Try again</Button>
      </div>
    );
  }
  return (
    <p role="status" className="text-[15px] text-ink-3">
      Writing the draft…
    </p>
  );
}

export function FollowUpsView({
  data,
  chosen,
  pick,
  copyAndMark,
  act,
  busy,
  problem,
}: {
  data: FollowUps;
  chosen: FollowUpRow;
  pick: (id: string) => void;
  copyAndMark: (row: FollowUpRow, draft: Draft) => void;
  act: (row: FollowUpRow, action: "replied" | "snooze" | "close") => void;
  busy: boolean;
  problem: string | null;
}) {
  const { counts } = data;
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Tile value={counts.waiting} label="waiting for a reply" />
        <Tile value={counts.due} label="nudges due today" urgent={counts.due > 0} />
        <Tile value={counts.ghosted} label="likely ghosted" />
        <Tile value={counts.replies_this_week} label="replies this week" />
      </div>
      <div className="flex flex-wrap items-start gap-8">
        <section aria-label="Waiting applications" className="min-w-0 flex-[999_1_480px]">
          <div className="flex flex-wrap justify-between gap-2 pb-2.5 text-[13px] text-ink-3">
            <span>Day 7: first nudge · Day 14: second nudge · Day 21: likely ghosted</span>
            <span>Reply times come from your own history</span>
          </div>
          <ul>
            {data.rows.map((row) => (
              <Row
                key={row.application_id}
                row={row}
                chosen={row.application_id === chosen.application_id}
                pick={() => pick(row.application_id)}
              />
            ))}
          </ul>
        </section>
        <aside
          aria-label="Draft"
          id="follow-up-draft"
          className="flex min-w-0 flex-[1_1_320px] flex-col gap-3.5 rounded-[var(--radius-panel)] border border-rule-2 bg-card p-5 shadow-overlay"
        >
          <span className="kicker">{kicker(chosen)}</span>
          <h2 className="heading text-[26px] leading-tight">
            {chosen.company} · {chosen.role}
          </h2>
          {chosen.due ? (
            <DraftBox
              key={`${chosen.application_id}:${chosen.step}`}
              row={chosen}
              canDraft={data.can_draft}
              busy={busy}
              copyAndMark={(draft) => copyAndMark(chosen, draft)}
            />
          ) : (
            <p className="text-[15px] text-ink-2">{note(chosen)}</p>
          )}
          {problem && (
            <p role="alert" className="text-sm text-red-ink">
              {problem}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={busy} onClick={() => act(chosen, "replied")}>
              They replied
            </Button>
            {(chosen.due || chosen.step === "snoozed") && (
              <Button size="sm" disabled={busy} onClick={() => act(chosen, "snooze")}>
                Snooze 3 days
              </Button>
            )}
            <Button size="sm" disabled={busy} onClick={() => act(chosen, "close")}>
              Mark closed
            </Button>
          </div>
          <span className="text-[13px] text-ink-3">
            NxtRole never sends email. Drafts use only what is in your pipeline and profile.
          </span>
        </aside>
      </div>
    </>
  );
}

const DONE = {
  replied: "Marked: they replied",
  snooze: "Snoozed for 3 days",
  close: "Closed with no reply",
};

/** Follow-ups (FR-108 to FR-113). */
export function FollowUpsScreen() {
  const queries = useQueryClient();
  const [picked, setPicked] = useState<string | null>(null);
  const list = useQuery({
    queryKey: FOLLOW_UPS,
    queryFn: () => api<FollowUps>("/api/follow-ups"),
  });
  const refresh = () => refreshPipeline(queries);

  const change = useAction(async (row: FollowUpRow, action: string, saved: string) => {
    const done = await api<{ event_id: string | null }>(
      `/api/follow-ups/${row.application_id}/${action}`,
      { method: "POST", body: { version: row.version } },
    );
    await refresh();
    offerUndo({ eventId: done.event_id, saved, undone: "Change undone", refresh });
  });
  const copy = useAction(async (row: FollowUpRow, draft: Draft) => {
    try {
      await navigator.clipboard.writeText(`Subject: ${draft.subject}\n\n${draft.body}`);
    } catch {
      // Not marked as sent: nothing was copied.
      throw new Error("copy");
    }
    await change.run(row, "sent", "Copied. Paste it into your email. Next check in 7 days.");
  });

  const rows = list.data?.rows ?? [];
  const chosen = rows.find((row) => row.application_id === picked) ?? rows[0];

  return (
    <Screen
      title="Follow-ups"
      lead="NxtRole never sends email. Drafts use only what is in your pipeline and profile."
      back={{ label: "Pipeline", href: "/pipeline" }}
    >
      {list.data ? (
        chosen ? (
          <FollowUpsView
            data={list.data}
            chosen={chosen}
            pick={(id) => {
              setPicked(id);
              change.clear();
              copy.clear();
              // On a phone the draft is below the list.
              if (window.matchMedia?.("(max-width: 767px)").matches) {
                document.getElementById("follow-up-draft")?.scrollIntoView();
              }
            }}
            copyAndMark={(row, draft) => void copy.run(row, draft)}
            act={(row, action) => void change.run(row, action, DONE[action])}
            busy={change.busy || copy.busy}
            problem={
              copy.problem
                ? "The draft could not be copied. Select the text and copy it by hand."
                : change.problem
            }
          />
        ) : (
          <EmptyScreenState content={EMPTY_STATES.followUps} />
        )
      ) : list.isError ? (
        <ErrorState onRetry={() => void list.refetch()} />
      ) : (
        <ListSkeleton rows={4} label="Loading your follow-ups" />
      )}
    </Screen>
  );
}
