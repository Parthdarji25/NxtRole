"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type ChangeEvent } from "react";

import { Screen } from "@/components/layout/screen";
import { Banner, EmptyState, ErrorState, ListSkeleton } from "@/components/states/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { FormProblem } from "@/components/ui/form-problem";
import { showToast } from "@/components/ui/toast";
import { EMPTY_STATES } from "@/content/emptyStates";
import { copyText } from "@/features/studio/copy";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { mediumDate } from "@/lib/dates";
import { ApiError, SLOW_TIMEOUT_MILLISECONDS } from "@/lib/http";
import { offerUndo } from "@/lib/undo";
import { reasonFor, useAction } from "@/lib/useAction";

import type { Match, Network, Person } from "./types";

const NETWORK = ["network"];
export const MOST_BYTES = 2 * 1024 * 1024;

export function fileProblem(file: File): string | null {
  if (!file.name.toLowerCase().endsWith(".csv")) {
    return "Choose Connections.csv. If LinkedIn sent a .zip, unzip it first.";
  }
  return file.size > MOST_BYTES ? "That file is over 2 MB." : null;
}

export const people = (count: number) => `${count} ${count === 1 ? "person" : "people"}`;

export function headline(found: Network): string {
  const count = found.matches.length;
  if (count === 0) return "You don’t know anyone at your top matches yet.";
  return `You know someone at ${count} of your top matches.`;
}

/** Choosing the export, with a question before the earlier one is replaced. */
function Import({ first }: { first: boolean }) {
  const queries = useQueryClient();
  const [problem, setProblem] = useState<string | null>(null);
  const [replace, setReplace] = useState<{ file: File; message: string } | null>(null);
  const send = useAction(async (file: File, replacing: boolean) => {
    try {
      const done = await api<{ imported: number; skipped: number; duplicates: number }>(
        `/api/contacts/import${replacing ? "?replace=true" : ""}`,
        { method: "PUT", body: file, timeout: SLOW_TIMEOUT_MILLISECONDS },
      );
      setReplace(null);
      await queries.invalidateQueries({ queryKey: NETWORK });
      const left = done.skipped + done.duplicates;
      showToast(
        `${people(done.imported)} imported${left ? ` · ${left} rows skipped or repeated` : ""}`,
      );
    } catch (error) {
      if (error instanceof ApiError && error.code === "confirm_replace") {
        setReplace({ file, message: error.message });
        return;
      }
      setReplace(null);
      setProblem(reasonFor(error));
    }
  });
  function chose(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const found = fileProblem(file);
    setProblem(found);
    if (!found) void send.run(file, false);
  }
  return (
    <div className="flex flex-col gap-2">
      <label
        className={cn(
          "inline-flex min-h-11 w-fit cursor-pointer items-center rounded-lg px-4 text-sm font-semibold focus-within:outline-2 focus-within:outline-blue",
          first ? "bg-blue text-on-blue" : "border border-rule-2 bg-card text-ink",
        )}
      >
        {send.busy ? "Reading…" : first ? "Import Connections.csv" : "Import a new export"}
        <input
          type="file"
          accept=".csv,text/csv"
          className="sr-only"
          disabled={send.busy}
          onChange={chose}
        />
      </label>
      <FormProblem>{problem}</FormProblem>
      <Dialog open={replace !== null} onOpenChange={(open) => !open && setReplace(null)}>
        {replace && (
          <DialogContent title="Replace your contacts?" description={replace.message}>
            <div className="flex gap-3">
              <Button
                variant="ink"
                loading={send.busy}
                onClick={() => void send.run(replace.file, true)}
              >
                Replace
              </Button>
              <DialogClose asChild>
                <Button>Keep the old ones</Button>
              </DialogClose>
            </div>
          </DialogContent>
        )}
      </Dialog>
    </div>
  );
}

function DeleteAll() {
  const queries = useQueryClient();
  const [open, setOpen] = useState(false);
  const remove = useAction(async () => {
    await api("/api/contacts?confirm=true", { method: "DELETE" });
    setOpen(false);
    await queries.invalidateQueries({ queryKey: NETWORK });
    showToast("All contacts deleted");
  });
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <button
        type="button"
        className="hit-target text-[13px] font-semibold text-red-ink underline"
        onClick={() => setOpen(true)}
      >
        Delete all contacts
      </button>
      {open && (
        <DialogContent
          title="Delete all contacts?"
          description="They are removed for good, with who you asked. You can import the file again."
        >
          <FormProblem>{remove.problem}</FormProblem>
          <div className="flex gap-3">
            <Button variant="ink" loading={remove.busy} onClick={() => void remove.run()}>
              Delete all
            </Button>
            <DialogClose asChild>
              <Button>Keep them</Button>
            </DialogClose>
          </div>
        </DialogContent>
      )}
    </Dialog>
  );
}

function MessagePanel({ match, person }: { match: Match; person: Person }) {
  const queries = useQueryClient();
  const refresh = () => queries.invalidateQueries({ queryKey: NETWORK });
  const ready = person.draft !== "" && person.draft_job_id === match.job_id;
  const write = useAction(async () => {
    await api(`/api/contacts/${person.id}/draft`, {
      method: "POST",
      body: { job_id: match.job_id },
      timeout: SLOW_TIMEOUT_MILLISECONDS,
    });
    await refresh();
  });
  const mark = useAction(async () => {
    if (!(await copyText(person.draft))) {
      showToast("It could not be copied. Select the text and copy it by hand.");
      return;
    }
    const done = await api<{ event_id: string | null }>(`/api/contacts/${person.id}/asked`, {
      method: "POST",
      body: { version: person.version },
    });
    await refresh();
    offerUndo({
      eventId: done.event_id,
      saved: "Copied. Send it yourself; marked as asked.",
      undone: "Change undone",
      refresh,
    });
  });
  const first = person.name.split(" ")[0];
  return (
    <section
      aria-label={`Message for ${person.name}`}
      className="flex flex-col gap-3 rounded-[var(--radius-panel)] border border-rule-2 bg-card p-5"
    >
      <span className="kicker">Referral ask · {match.company}</span>
      <h2 className="heading text-2xl">Message for {first}</h2>
      {ready ? (
        <p className="text-sm break-words whitespace-pre-wrap">{person.draft}</p>
      ) : (
        <p className="text-sm text-ink-2">
          A short message about {match.title}, written from your facts.
        </p>
      )}
      <FormProblem>{write.problem ?? mark.problem}</FormProblem>
      <div className="flex flex-wrap gap-2.5">
        {ready ? (
          <Button variant="primary" loading={mark.busy} onClick={() => void mark.run()}>
            {person.asked_at ? "Copy again" : "Copy message and mark asked"}
          </Button>
        ) : null}
        <Button
          variant={ready ? "outline" : "primary"}
          loading={write.busy}
          onClick={() => void write.run()}
        >
          {ready ? "Write it again" : "Write the message"}
        </Button>
        {person.profile_url.startsWith("https://") && (
          <Button asChild>
            <a href={person.profile_url} target="_blank" rel="noopener noreferrer">
              Open {first}’s LinkedIn profile ↗
            </a>
          </Button>
        )}
      </div>
      <p className="text-[13px] text-ink-3">
        The AI writes it with a {"{name}"} placeholder and NxtRole adds the name itself, so your
        contact’s details never reach the AI. You send the message.
      </p>
    </section>
  );
}

function Body({ found }: { found: Network }) {
  const [picked, setPicked] = useState<{ job: string; person: string } | null>(null);
  const match =
    found.matches.find((each) => each.job_id === picked?.job) ?? found.matches[0] ?? null;
  const person =
    match?.people.find((each) => each.id === picked?.person) ?? match?.people[0] ?? null;
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <span className="kicker">From your LinkedIn export · {people(found.total)}</span>
        <h2 className="heading text-[30px] leading-tight">{headline(found)}</h2>
        <p className="text-ink-2">A referral gets your resume read by a person.</p>
      </div>
      {found.stale && (
        <Banner tag="Old export">
          Your export is {found.days_old} days old. People may have moved: import a new one.
        </Banner>
      )}
      <div className="flex flex-col gap-2 rounded-[var(--radius-panel)] border border-rule p-4">
        {found.imported_at && (
          <p className="text-sm font-semibold">
            Imported {mediumDate(new Date(found.imported_at))} · {found.days_old}{" "}
            {found.days_old === 1 ? "day" : "days"} old
          </p>
        )}
        <p className="text-[13px] text-ink-2">
          Kept: name, company, title, date connected, profile link. Dropped: email addresses.
          Contacts are never sent to the AI.
        </p>
        <div className="flex flex-wrap items-center gap-4">
          <Import first={false} />
          <DeleteAll />
        </div>
      </div>
      {match && person && (
        <div className="flex flex-wrap items-start gap-8">
          <div className="flex min-w-0 flex-[1_1_380px] flex-col gap-5">
            {found.matches.map((each) => (
              <section key={each.job_id} aria-label={each.company} className="flex flex-col">
                <div className="flex flex-wrap items-baseline justify-between gap-2 pb-1">
                  <h3 className="heading text-xl">{each.company}</h3>
                  <Link href={`/jobs/${each.job_id}`} className="text-[13px] font-semibold">
                    {each.title}
                    {each.score !== null && ` · match ${each.score}`}
                  </Link>
                </div>
                <ul>
                  {each.people.map((who) => {
                    const chosen = each.job_id === match.job_id && who.id === person.id;
                    return (
                      <li key={who.id} className="border-t border-rule">
                        <button
                          type="button"
                          aria-pressed={chosen}
                          onClick={() => setPicked({ job: each.job_id, person: who.id })}
                          className={cn(
                            "flex min-h-11 w-full items-center justify-between gap-3 rounded-lg px-3 py-2.5 text-left",
                            chosen && "bg-card shadow-[inset_3px_0_0_var(--color-blue)]",
                          )}
                        >
                          <span className="flex min-w-0 flex-col">
                            <span className="font-semibold break-words">{who.name}</span>
                            <span className="text-[13px] break-words text-ink-2">
                              {who.title || "Title not stated"}
                              {who.connected_on &&
                                ` · connected ${mediumDate(new Date(`${who.connected_on}T12:00:00+05:30`))}`}
                            </span>
                          </span>
                          {who.asked_at && <Badge tone="green">Asked</Badge>}
                        </button>
                      </li>
                    );
                  })}
                </ul>
                {each.more > 0 && (
                  <p className="text-[13px] text-ink-3">
                    {each.more} more {each.more === 1 ? "person" : "people"} there.
                  </p>
                )}
              </section>
            ))}
          </div>
          <div className="min-w-0 flex-[1_1_380px]">
            <MessagePanel key={`${match.job_id}:${person.id}`} match={match} person={person} />
          </div>
        </div>
      )}
      {found.no_one_at.length > 0 && (
        <p className="text-sm text-ink-3">
          No one yet at {found.no_one_at.join(", ")}. Your export lists only first-degree
          connections.
        </p>
      )}
    </div>
  );
}

function Loaded() {
  const network = useQuery({ queryKey: NETWORK, queryFn: () => api<Network>("/api/contacts") });
  if (!network.data) {
    return network.isError ? (
      <ErrorState onRetry={() => void network.refetch()}>{reasonFor(network.error)}</ErrorState>
    ) : (
      <ListSkeleton rows={4} label="Loading your network" />
    );
  }
  if (network.data.total === 0) {
    return (
      <div className="flex flex-col items-start gap-4">
        <EmptyState title={EMPTY_STATES.network.title} action={<Import first />}>
          {EMPTY_STATES.network.body}
        </EmptyState>
        <h3 className="kicker">How to get the file</h3>
        <ol className="flex max-w-[560px] list-decimal flex-col gap-1 pl-5 text-sm text-ink-2">
          <li>On LinkedIn, open Settings, Data privacy, “Get a copy of your data”.</li>
          <li>Choose Connections and download the file LinkedIn emails you.</li>
          <li>Unzip it and choose Connections.csv here.</li>
        </ol>
      </div>
    );
  }
  return <Body found={network.data} />;
}

/** Network: who could refer you (FR-171 to FR-177). */
export function NetworkScreen() {
  return (
    <Screen
      title="Network"
      lead="Find who could refer you."
      back={{ label: "More", href: "/more" }}
    >
      <Loaded />
    </Screen>
  );
}
