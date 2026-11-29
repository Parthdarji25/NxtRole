"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ProgressNav } from "@/components/layout/progress-nav";
import { Screen } from "@/components/layout/screen";
import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { refreshPipeline } from "@/features/pipeline/api";
import { api } from "@/lib/api";
import { SLOW_TIMEOUT_MILLISECONDS } from "@/lib/http";
import { offerUndo } from "@/lib/undo";
import { useAction } from "@/lib/useAction";

import { InterviewLogView, type LogActions } from "./InterviewLogView";
import { LearnView } from "./Learn";
import { LogForm, type NewLog } from "./LogDrawer";
import { OverviewView } from "./Overview";
import type { InterviewLog, Learn, Logs, Overview } from "./types";

export type Tab = "overview" | "log" | "learn";

export const LOGS = ["progress", "logs"];
const LEARN = ["progress", "learn"];

type Done = { event_id: string | null };
type Drafted = { drafts: number; problem: string | null };

function useRefresh() {
  const queries = useQueryClient();
  return () => refreshPipeline(queries);
}

function Loaded<Data>({
  query,
  label,
  children,
}: {
  query: { data: Data | undefined; isError: boolean; refetch: () => unknown };
  label: string;
  children: (data: Data) => React.ReactNode;
}) {
  if (query.data) return children(query.data);
  if (query.isError) return <ErrorState onRetry={() => void query.refetch()} />;
  return <ListSkeleton rows={4} label={label} />;
}

function OverviewTab({ days }: { days: number }) {
  const overview = useQuery({
    queryKey: ["progress", "overview", days],
    queryFn: () => api<Overview>(`/api/progress/overview?days=${days}`),
  });
  return (
    <Loaded query={overview} label="Counting your applications">
      {(data) => <OverviewView overview={data} />}
    </Loaded>
  );
}

function LearnTab({ days }: { days: number }) {
  const learn = useQuery({ queryKey: LEARN, queryFn: () => api<Learn>("/api/progress/learn") });
  const overview = useQuery({
    queryKey: ["progress", "overview", days],
    queryFn: () => api<Overview>(`/api/progress/overview?days=${days}`),
  });
  const refresh = useRefresh();
  const change = useAction(async (task: () => Promise<Done>, saved: string) => {
    const done = await task();
    await refresh();
    offerUndo({ eventId: done.event_id, saved, undone: "Change undone", refresh });
  });
  return (
    <Loaded query={learn} label="Looking at your matches">
      {(data) => (
        <>
          {change.problem && (
            <p role="alert" className="text-sm text-red-ink">
              {change.problem}
            </p>
          )}
          <LearnView
            learn={data}
            cold={overview.data?.cold ?? []}
            busy={change.busy}
            plan={(skill, planned) =>
              void change.run(
                () => api<Done>("/api/progress/learn", { method: "PUT", body: { skill, planned } }),
                planned ? `${skill} added to your plan` : `${skill} taken off your plan`,
              )
            }
            close={(card) =>
              void change.run(
                () =>
                  api<Done>(`/api/follow-ups/${card.application_id}/close`, {
                    method: "POST",
                    body: { version: card.version },
                  }),
                `${card.company} closed`,
              )
            }
          />
        </>
      )}
    </Loaded>
  );
}

function LogTab() {
  const logs = useQuery({ queryKey: LOGS, queryFn: () => api<Logs>("/api/interview-logs") });
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<InterviewLog | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [formKey, setFormKey] = useState(() => crypto.randomUUID());
  const refresh = useRefresh();

  async function draftFor(logId: string) {
    const made = await api<Drafted>(`/api/interview-logs/${logId}/drafts`, {
      method: "POST",
      timeout: SLOW_TIMEOUT_MILLISECONDS,
    });
    setNotice(made.problem);
    await refresh();
  }

  const change = useAction(async (task: () => Promise<Done>, saved: string) => {
    const done = await task();
    await refresh();
    offerUndo({ eventId: done.event_id, saved, undone: "Change undone", refresh });
  });
  const draft = useAction(draftFor);
  const save = useAction(async (log: NewLog) => {
    const made = await api<{ log_id: string }>("/api/interview-logs", {
      method: "POST",
      body: log,
      headers: { "Idempotency-Key": formKey },
    });
    setAdding(false);
    setFormKey(crypto.randomUUID());
    await refresh();
    // The log is saved either way; a failure here only leaves the answers for later.
    await draft.run(made.log_id);
  });

  const decide = (proposal: string, decision: "approve" | "reject", saved: string) =>
    void change.run(async () => {
      const done = await api<{ event_id?: string | null }>(
        `/api/proposals/${proposal}/${decision}`,
        {
          method: "POST",
        },
      );
      return { event_id: done.event_id ?? null };
    }, saved);

  const actions: LogActions = {
    add: () => setAdding(true),
    draft: (log) => void draft.run(log.id),
    saveAnswer: (question, answer) =>
      void change.run(
        () =>
          api<Done>(`/api/interview-questions/${question.id}`, {
            method: "PATCH",
            body: { answer, version: question.version },
          }),
        "Your answer is saved",
      ),
    improved: (question, improved) =>
      void change.run(
        () =>
          api<Done>(`/api/interview-questions/${question.id}`, {
            method: "PATCH",
            body: { improved, version: question.version },
          }),
        improved ? "Marked as improved" : "Back on the list to improve",
      ),
    keep: (proposal) => decide(proposal, "approve", "Answer kept"),
    dismiss: (proposal) => decide(proposal, "reject", ""),
    remove: setRemoving,
  };

  return (
    <>
      <Loaded query={logs} label="Loading your interviews">
        {(data) => (
          <>
            {(change.problem ?? draft.problem) && (
              <p role="alert" className="text-sm text-red-ink">
                {change.problem ?? draft.problem}
              </p>
            )}
            <InterviewLogView
              data={data}
              actions={actions}
              busy={change.busy || draft.busy}
              notice={draft.busy ? "Drafting answers…" : notice}
            />
          </>
        )}
      </Loaded>
      <Sheet open={adding} onOpenChange={setAdding}>
        {adding && (
          <SheetContent title="Log an interview" kicker="After an interview">
            <LogForm busy={save.busy} problem={save.problem} onSave={(log) => void save.run(log)} />
          </SheetContent>
        )}
      </Sheet>
      <Dialog open={removing !== null} onOpenChange={(open) => !open && setRemoving(null)}>
        {removing && (
          <DialogContent
            title="Delete this interview?"
            description={`The log of your ${removing.company} interview and its questions leave this screen. You can undo this.`}
          >
            <div className="flex gap-3">
              <Button
                variant="ink"
                onClick={() => {
                  const log = removing;
                  setRemoving(null);
                  void change.run(
                    () =>
                      api<Done>(`/api/interview-logs/${log.id}?version=${log.version}`, {
                        method: "DELETE",
                      }),
                    "Interview deleted",
                  );
                }}
              >
                Delete
              </Button>
              <DialogClose asChild>
                <Button>Keep it</Button>
              </DialogClose>
            </div>
          </DialogContent>
        )}
      </Dialog>
    </>
  );
}

/** Progress: the overview, the interview log and what to learn (FR-121, FR-124, FR-125). */
export function ProgressScreen({ tab }: { tab: Tab }) {
  const [days, setDays] = useState(30);
  return (
    <Screen
      title="Progress"
      lead="What is working and what to learn."
      back={{ label: "More", href: "/more" }}
      actions={
        tab === "overview" ? (
          <Segmented
            label="Period"
            value={String(days)}
            onChange={(value) => setDays(Number(value))}
            options={[
              { value: "30", label: "30 days" },
              { value: "90", label: "90 days" },
            ]}
          />
        ) : undefined
      }
    >
      <ProgressNav current={tab} />
      {tab === "overview" && <OverviewTab days={days} />}
      {tab === "log" && <LogTab />}
      {tab === "learn" && <LearnTab days={days} />}
    </Screen>
  );
}
