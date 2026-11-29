"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Screen } from "@/components/layout/screen";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { Segmented } from "@/components/ui/segmented";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { showToast } from "@/components/ui/toast";
import { EMPTY_STATES } from "@/content/emptyStates";
import { getBoard, PIPELINE } from "@/features/pipeline/api";
import { RequireProfile } from "@/features/profile/RequireProfile";
import { cn } from "@/lib/cn";
import { mediumDate } from "@/lib/dates";
import { useAction } from "@/lib/useAction";

import * as calls from "./api";
import { blanksIn, copyText, messageText } from "./copy";
import {
  KIND_NAMES,
  STATUS_NAMES,
  TONES,
  type Detail,
  type Documents,
  type Kind,
  type Message,
  type Summary,
  type Tone,
} from "./types";
import { useDocumentActions } from "./useDocumentActions";

const NEW_KINDS: Kind[] = [
  "cover_letter",
  "referral",
  "recruiter_reply",
  "manager_note",
  "negotiation",
];

export function pendingWords(data: Documents): string {
  const count =
    data.documents.filter((each) => each.status === "draft").length + data.waiting.length;
  if (count === 0) return "Nothing waits for you.";
  return `${count} ${count === 1 ? "thing needs" : "things need"} your review`;
}

function ListItem({ item, chosen, pick }: { item: Summary; chosen: boolean; pick: () => void }) {
  const inner = (
    <>
      <span className="kicker text-[11px]">{KIND_NAMES[item.kind]}</span>
      <span className="font-semibold">{item.title}</span>
      <span className="text-[13px] text-ink-2">
        {[item.company, STATUS_NAMES[item.status]].filter(Boolean).join(" · ")}
        {item.blanks > 0 && ` · ${item.blanks} to fill`}
      </span>
    </>
  );
  const classes = cn(
    "flex w-full flex-col gap-0.5 rounded-lg px-3.5 py-3 text-left text-ink no-underline",
    chosen && "bg-card shadow-[inset_3px_0_0_var(--color-blue)]",
  );
  return (
    <li className="border-t border-rule">
      {item.kind === "pack" ? (
        <Link href={`/studio/packs/${item.id}`} className={classes}>
          {inner}
        </Link>
      ) : (
        <button type="button" aria-pressed={chosen} onClick={pick} className={classes}>
          {inner}
        </button>
      )}
    </li>
  );
}

function Editor({ detail }: { detail: Detail<Message> }) {
  const actions = useDocumentActions(detail.id);
  const [message, setMessage] = useState<Message>(detail.body);
  const [from, setFrom] = useState(detail.current);
  if (from !== detail.current) {
    setFrom(detail.current);
    setMessage(detail.body);
  }
  const changed = message.subject !== detail.body.subject || message.body !== detail.body.body;
  const left = blanksIn(message.subject, message.body);
  const approved = detail.status === "approved";

  async function copyAndMark() {
    if (!(await copyText(messageText(message)))) {
      showToast("It could not be copied. Select the text and copy it by hand.");
      return;
    }
    await actions.run(
      () => calls.markSent(detail.id, detail.version),
      "Copied. Send it from your own email or app.",
    );
  }

  return (
    <div className="flex flex-col gap-3.5">
      <span className="kicker">
        {KIND_NAMES[detail.kind]}
        {detail.job && ` · to ${detail.job.company}`} · {STATUS_NAMES[detail.status]}
      </span>
      <h2 className="heading text-[26px] leading-tight">{detail.title}</h2>
      <Field label="Subject">
        {(control) => (
          <Input
            {...control}
            maxLength={600}
            value={message.subject}
            onChange={(event) => setMessage({ ...message, subject: event.target.value })}
          />
        )}
      </Field>
      <Field label="Message">
        {(control) => (
          <Textarea
            {...control}
            rows={10}
            maxLength={4_000}
            value={message.body}
            onChange={(event) => setMessage({ ...message, body: event.target.value })}
          />
        )}
      </Field>
      {detail.keywords && (
        <p className="text-[13px] text-ink-2">
          Keyword coverage for this job: {detail.keywords.percent}%
          {detail.keywords.missing.length > 0 &&
            ` · ${detail.keywords.missing.slice(0, 3).join(", ")} left out unless you add them yourself.`}
        </p>
      )}
      <FormProblem>{actions.problem}</FormProblem>
      <div className="flex flex-wrap items-center gap-2.5">
        {changed ? (
          <Button
            variant="ink"
            loading={actions.busy}
            onClick={() =>
              void actions.run(
                // Only what can be edited: the stored context is kept by the server.
                () =>
                  calls.saveDocument(detail.id, detail.version, {
                    subject: message.subject,
                    body: message.body,
                  }),
                "Changes saved",
              )
            }
          >
            Save changes
          </Button>
        ) : approved ? (
          <Button variant="primary" loading={actions.busy} onClick={() => void copyAndMark()}>
            Copy and mark sent
          </Button>
        ) : detail.status === "draft" ? (
          <Button
            variant="primary"
            disabled={actions.busy || left.length > 0}
            onClick={() =>
              void actions.run(() => calls.approve(detail.id, detail.version), "Approved")
            }
          >
            Approve
          </Button>
        ) : null}
        <Button
          onClick={() =>
            void copyText(messageText(message)).then((done) =>
              showToast(done ? "Copied" : "It could not be copied."),
            )
          }
        >
          Copy
        </Button>
        <span aria-live="polite" className="text-[13px] text-ink-3">
          {left.length > 0 ? `Fill ${left.join(", ")} before approving.` : ""}
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {/* A note another app saved was not written from the facts, so it is not rewritten. */}
        {detail.kind !== "note" && (
          <>
            <span className="text-[13px] text-ink-2">Rewrite in a tone:</span>
            <Segmented
              label="Tone"
              value={detail.tone}
              onChange={(tone) => void actions.rewrite(detail.version, tone)}
              options={TONES}
            />
          </>
        )}
        <button
          type="button"
          className="hit-target ml-auto text-[13px] text-ink-3 underline"
          onClick={() =>
            void actions.run(() => calls.deleteDocument(detail.id, detail.version), "Draft deleted")
          }
        >
          Delete
        </button>
      </div>
      <p className="text-[13px] text-ink-3">
        {detail.kind === "note"
          ? "Saved by an AI app you connected. Check it before you use it."
          : "Written by AI from your facts; your name and contacts were hidden from it."}{" "}
        NxtRole never sends anything.
      </p>
      <Dialog open={actions.confirming !== null} onOpenChange={(open) => !open && actions.cancel()}>
        {actions.confirming && (
          <DialogContent
            title="Replace your changes?"
            description="You changed this draft. Writing it again replaces what is shown; earlier versions are kept."
          >
            <div className="flex gap-3">
              <Button
                variant="ink"
                loading={actions.busy}
                onClick={() =>
                  void actions.rewrite(actions.confirming!.version, actions.confirming!.tone, true)
                }
              >
                Write it again
              </Button>
              <DialogClose asChild>
                <Button>Keep my changes</Button>
              </DialogClose>
            </div>
          </DialogContent>
        )}
      </Dialog>
    </div>
  );
}

function NewDraftForm({ done }: { done: (id: string) => void }) {
  const board = useQuery({ queryKey: PIPELINE, queryFn: getBoard });
  const cards = board.data?.cards.filter((card) => card.stage !== "closed") ?? [];
  const [kind, setKind] = useState<Kind>("cover_letter");
  const [application, setApplication] = useState("");
  const [tone, setTone] = useState<Tone>("warm");
  const [context, setContext] = useState("");
  const [key] = useState(() => crypto.randomUUID());
  const make = useAction(async () => {
    const made = await calls.newDraft(
      { kind, application_id: application || cards[0]!.id, tone, context },
      key,
    );
    done(made.document_id);
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    void make.run();
  }
  if (board.data && cards.length === 0) {
    return (
      <p className="text-ink-2">
        Drafts are written for a job in your pipeline. Save a job or mark one as applied first.
      </p>
    );
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-3.5">
      <Field label="What to write">
        {(control) => (
          <Select
            {...control}
            className="w-full"
            value={kind}
            onChange={(event) => setKind(event.target.value as Kind)}
          >
            {NEW_KINDS.map((each) => (
              <option key={each} value={each}>
                {KIND_NAMES[each]}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="For which application">
        {(control) => (
          <Select
            {...control}
            className="w-full"
            value={application}
            onChange={(event) => setApplication(event.target.value)}
          >
            {cards.map((card) => (
              <option key={card.id} value={card.id}>
                {card.company} · {card.role}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field
        label="Anything it should answer or mention (optional)"
        hint="For example, paste the recruiter’s message."
      >
        {(control) => (
          <Textarea
            {...control}
            rows={4}
            maxLength={3_000}
            value={context}
            onChange={(event) => setContext(event.target.value)}
          />
        )}
      </Field>
      <Segmented label="Tone" value={tone} onChange={setTone} options={TONES} />
      <FormProblem>{make.problem}</FormProblem>
      <Button type="submit" variant="primary" size="lg" loading={make.busy} disabled={!board.data}>
        Write the draft
      </Button>
    </form>
  );
}

function Studio() {
  const list = useQuery({
    queryKey: calls.STUDIO,
    queryFn: calls.getDocuments,
    refetchInterval: (query) =>
      query.state.data?.documents.some((d) => d.status === "making") ? 3_000 : false,
  });
  const [picked, setPicked] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const messages = list.data?.documents.filter((d) => d.kind !== "pack") ?? [];
  const chosen = messages.find((d) => d.id === picked) ?? messages[0];
  const detail = useQuery({
    queryKey: calls.documentKey(chosen?.id ?? ""),
    queryFn: () => calls.getDocument<Message>(chosen!.id),
    enabled: chosen !== undefined,
  });

  if (!list.data) {
    return list.isError ? (
      <ErrorState onRetry={() => void list.refetch()} />
    ) : (
      <ListSkeleton rows={4} label="Loading your drafts" />
    );
  }
  const data = list.data;
  const empty = data.documents.length === 0 && data.waiting.length === 0;
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[15px] font-semibold">{pendingWords(data)}</p>
        <div className="flex flex-wrap gap-3">
          <Button variant="ink" onClick={() => setAdding(true)}>
            + New draft
          </Button>
          <Button asChild>
            <Link href="/resume">Resume builder →</Link>
          </Button>
        </div>
      </div>
      {empty ? (
        <EmptyScreenState content={EMPTY_STATES.studio} />
      ) : (
        <div className="flex flex-wrap items-start gap-8">
          <div className="flex min-w-0 flex-[1_1_300px] flex-col gap-5">
            <ul aria-label="Drafts">
              {data.documents.map((item) => (
                <ListItem
                  key={item.id}
                  item={item}
                  chosen={item.id === chosen?.id}
                  pick={() => setPicked(item.id)}
                />
              ))}
            </ul>
            {data.waiting.length > 0 && (
              <section aria-label="Waiting on other screens" className="flex flex-col">
                <h2 className="kicker pb-1.5">Also waiting</h2>
                <ul>
                  {data.waiting.map((each) => (
                    <li key={each.title} className="border-t border-rule">
                      <Link
                        href={each.href}
                        className="inline-flex min-h-11 items-center text-sm font-semibold"
                      >
                        {each.title} →
                      </Link>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
          {chosen && (
            <section
              aria-label="Draft"
              className="min-w-0 flex-[999_1_480px] rounded-[var(--radius-panel)] border border-rule-2 bg-card p-5 md:p-6"
            >
              {detail.data ? (
                <Editor key={detail.data.id} detail={detail.data} />
              ) : detail.isError ? (
                <ErrorState onRetry={() => void detail.refetch()} />
              ) : (
                <ListSkeleton rows={3} label="Loading the draft" />
              )}
              {detail.data && (
                <p className="pt-2 text-[13px] text-ink-3">
                  Version {detail.data.current} · made{" "}
                  {mediumDate(new Date(detail.data.versions[0]!.created_at))}
                </p>
              )}
            </section>
          )}
        </div>
      )}
      <Sheet open={adding} onOpenChange={setAdding}>
        {adding && (
          <SheetContent title="New draft" kicker="Studio">
            <NewDraftForm
              done={(id) => {
                setAdding(false);
                setPicked(id);
                void list.refetch();
              }}
            />
          </SheetContent>
        )}
      </Sheet>
    </>
  );
}

/** Studio: everything written for the owner, waiting for review (FR-128 to FR-130). */
export function StudioScreen() {
  return (
    <Screen
      title="Studio"
      lead="Everything NxtRole wrote for you. Nothing leaves until you approve it."
      back={{ label: "More", href: "/more" }}
    >
      <RequireProfile>
        <Studio />
      </RequireProfile>
    </Screen>
  );
}
