"use client";

import Link from "next/link";
import { useId, useState } from "react";

import { Banner } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { CardEmails } from "@/features/integrations/CardEmails";
import { cn } from "@/lib/cn";
import { mediumDate, TIME_ZONE } from "@/lib/dates";

import { lakh } from "./money";
import { OfferForm } from "./OfferForm";
import { RoundForm, type RoundValues } from "./RoundForm";
import {
  REASONS,
  type Card,
  type CardDetail,
  type CloseReason,
  type Offer,
  type Round,
  type RoundStatus,
} from "./types";

export type CardActions = {
  markApplied: (card: Card) => void;
  close: (card: Card, reason: CloseReason) => void;
  reapply: (card: Card) => void;
  addRound: (card: Card, values: RoundValues) => Promise<boolean>;
  moveRound: (card: Card, round: Round, values: RoundValues) => Promise<boolean>;
  roundStatus: (card: Card, round: Round, status: RoundStatus) => void;
  roundOutcome: (card: Card, round: Round, outcome: "cleared" | "rejected") => void;
  saveOffer: (card: Card, offer: Offer) => Promise<boolean>;
  saveNotes: (card: Card, notes: string) => Promise<boolean>;
  remove: (card: Card) => void;
  undo: (eventId: string) => void;
};

export type Panel = { name: "round"; editing: Round | null } | { name: "offer" } | null;

const SECTION = "kicker tracking-[0.08em]";
const PILLS: Record<RoundStatus, { label: string; className: string }> = {
  scheduled: { label: "Scheduled", className: "border-blue text-blue-ink" },
  rescheduled: { label: "Rescheduled", className: "border-amber text-amber" },
  done: { label: "Done", className: "border-green text-green" },
  cancelled: { label: "Cancelled", className: "border-rule-2 text-ink-3" },
};
const OUTCOMES = { "": "", waiting: "Waiting to hear", cleared: "Cleared", rejected: "Rejected" };

const day = (iso: string) =>
  new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: TIME_ZONE,
  }).format(new Date(iso));

function TextButton({ className, ...props }: React.ComponentProps<"button">) {
  return (
    <button
      type="button"
      className={cn("hit-target min-h-8 text-[13px] font-semibold text-ink", className)}
      {...props}
    />
  );
}

function Moves({
  card,
  actions,
  busy,
  open,
}: {
  card: Card;
  actions: CardActions;
  busy: boolean;
  open: (panel: Panel) => void;
}) {
  const closings = card.closings.filter((each) => each !== "accepted" && each !== "declined");
  const canReapply = card.stage === "closed" && card.closed_reason === "rejected";
  if (card.stage === "closed" && !canReapply) return null;
  return (
    <div className="flex flex-col gap-2.5">
      <span className={SECTION}>Move forward</span>
      <div className="flex flex-wrap gap-2.5">
        {card.stage === "saved" && (
          <Button variant="primary" disabled={busy} onClick={() => actions.markApplied(card)}>
            Mark as applied →
          </Button>
        )}
        {card.stage === "applied" && (
          <Button variant="primary" onClick={() => open({ name: "round", editing: null })}>
            Add first round →
          </Button>
        )}
        {card.stage === "interview" && (
          <Button variant="primary" onClick={() => open({ name: "offer" })}>
            Record an offer →
          </Button>
        )}
        {card.stage === "offer" && (
          <>
            <Button
              variant="primary"
              disabled={busy}
              onClick={() => actions.close(card, "accepted")}
            >
              Accept offer →
            </Button>
            <Button disabled={busy} onClick={() => actions.close(card, "declined")}>
              Decline
            </Button>
          </>
        )}
        {canReapply && (
          <Button variant="primary" disabled={busy} onClick={() => actions.reapply(card)}>
            Reapply (new linked application)
          </Button>
        )}
      </div>
      {closings.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-[13px] text-ink-2">
          <span id="close-as">Or close as</span>
          {closings.map((reason) => (
            <button
              key={reason}
              type="button"
              disabled={busy}
              aria-describedby="close-as"
              onClick={() => actions.close(card, reason)}
              className="hit-target min-h-9 rounded-full border border-rule-2 px-3 text-[13px] font-semibold text-ink disabled:opacity-50"
            >
              {REASONS[reason]}
            </button>
          ))}
        </div>
      )}
      <span className="text-xs text-ink-3">
        Stages only move in order. Interview needs a round; Offer needs the offer details. Every
        move can be undone.
      </span>
    </div>
  );
}

function offerRows(offer: Offer): [string, string][] {
  const date = (value: string) => mediumDate(new Date(`${value}T12:00:00+05:30`));
  const rows: [string, string][] = [["Fixed", lakh(offer.fixed)]];
  if (offer.variable) rows.push(["Variable", lakh(offer.variable)]);
  if (offer.bonus) rows.push(["Other bonus", lakh(offer.bonus)]);
  if (offer.joining_bonus) rows.push(["Joining bonus", lakh(offer.joining_bonus)]);
  rows.push(["Joining date", offer.joining_date ? date(offer.joining_date) : "Not set"]);
  rows.push(["Reply by", date(offer.reply_by)]);
  const mode = offer.work_mode ? offer.work_mode[0]!.toUpperCase() + offer.work_mode.slice(1) : "";
  rows.push(["Work mode", [mode, offer.location].filter(Boolean).join(", ") || "Not set"]);
  rows.push(["Notice buyout", offer.notice_buyout || "Not set"]);
  return rows;
}

function OfferBox({
  card,
  offer,
  compare,
  onEdit,
}: {
  card: Card;
  offer: Offer;
  compare: (() => void) | null;
  onEdit: () => void;
}) {
  const total = offer.fixed + offer.variable + offer.bonus + offer.joining_bonus;
  return (
    <section
      aria-label="Offer"
      className="flex flex-col gap-2 rounded-[var(--radius-panel)] border border-rule bg-card p-4"
    >
      <div className="flex items-baseline justify-between gap-3">
        <span className="kicker text-green">Offer · year one</span>
        <span className="heading text-[30px]">{lakh(total)}</span>
      </div>
      <dl>
        {offerRows(offer).map(([label, value]) => (
          <div
            key={label}
            className="flex justify-between gap-3 border-t border-dotted border-rule-2 pt-1.5 pb-0.5 text-sm"
          >
            <dt className="text-ink-2">{label}</dt>
            <dd className="text-right">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-wrap gap-x-5">
        <Link
          href={`/pipeline/offers/${card.id}`}
          className="inline-flex min-h-11 items-center text-sm font-semibold"
        >
          Offer check →
        </Link>
        {compare && (
          <TextButton className="min-h-11 text-sm text-blue" onClick={compare}>
            Compare offers →
          </TextButton>
        )}
        {card.stage === "offer" && (
          <TextButton className="min-h-11 text-sm text-ink-2" onClick={onEdit}>
            Change the offer
          </TextButton>
        )}
      </div>
    </section>
  );
}

function Rounds({
  card,
  actions,
  busy,
  open,
}: {
  card: Card;
  actions: CardActions;
  busy: boolean;
  open: (panel: Panel) => void;
}) {
  const canAdd = card.stage === "interview" || card.stage === "applied";
  return (
    <section aria-label="Interview rounds" className="flex flex-col">
      <div className="flex items-center justify-between pb-1.5">
        <h3 className={SECTION}>Interview rounds</h3>
        {canAdd && (
          <Button size="sm" onClick={() => open({ name: "round", editing: null })}>
            + Add round
          </Button>
        )}
      </div>
      <ol>
        {card.rounds.map((round) => {
          const live = round.status === "scheduled" || round.status === "rescheduled";
          return (
            <li key={round.id} className="flex flex-col gap-1 border-t border-rule py-3">
              <div className="flex items-baseline justify-between gap-2.5">
                <span>
                  <span className="kicker text-[11px]">Round {round.number} · </span>
                  <span
                    className={cn(
                      "font-semibold",
                      round.status === "cancelled" && "text-ink-3 line-through",
                    )}
                  >
                    {round.name}
                  </span>
                </span>
                <span
                  className={cn(
                    "shrink-0 rounded-full border px-2.5 py-0.5 text-xs font-semibold",
                    PILLS[round.status].className,
                  )}
                >
                  {PILLS[round.status].label}
                </span>
              </div>
              <span className="text-sm">{round.when}</span>
              {round.for_them && <span className="text-[13px] text-ink-2">{round.for_them}</span>}
              {round.was && (
                <span className="text-[13px] text-ink-3">
                  Was <s>{round.was}</s>
                </span>
              )}
              {round.outcome && (
                <span className="text-[13px] text-ink-2">Outcome: {OUTCOMES[round.outcome]}</span>
              )}
              {live && (
                <div className="flex flex-wrap gap-x-4">
                  <TextButton
                    className="text-blue"
                    aria-label={`Reschedule round ${round.number}`}
                    onClick={() => open({ name: "round", editing: round })}
                  >
                    Reschedule
                  </TextButton>
                  <TextButton
                    disabled={busy}
                    aria-label={`Mark round ${round.number} done`}
                    onClick={() => actions.roundStatus(card, round, "done")}
                  >
                    Mark done
                  </TextButton>
                  <TextButton
                    className="text-ink-2"
                    disabled={busy}
                    aria-label={`Cancel round ${round.number}`}
                    onClick={() => actions.roundStatus(card, round, "cancelled")}
                  >
                    Cancel round
                  </TextButton>
                </div>
              )}
              {round.status === "done" && round.outcome === "waiting" && (
                <div className="flex flex-wrap items-center gap-x-4 text-[13px] text-ink-2">
                  <span>How did it go?</span>
                  <TextButton
                    disabled={busy}
                    aria-label={`Round ${round.number} cleared`}
                    onClick={() => actions.roundOutcome(card, round, "cleared")}
                  >
                    Cleared
                  </TextButton>
                  <TextButton
                    disabled={busy}
                    aria-label={`Round ${round.number} rejected`}
                    onClick={() => actions.roundOutcome(card, round, "rejected")}
                  >
                    Rejected
                  </TextButton>
                </div>
              )}
            </li>
          );
        })}
      </ol>
      {card.rounds.length === 0 && (
        <p className="border-t border-rule py-3 text-sm text-ink-3">
          No rounds yet. Add one when an invite arrives.
        </p>
      )}
    </section>
  );
}

function Notes({ card, save }: { card: Card; save: CardActions["saveNotes"] }) {
  const id = useId();
  const [text, setText] = useState(card.notes);
  const [stored, setStored] = useState(card.notes);
  const [state, setState] = useState<"" | "saving" | "saved">("");
  // The stored notes changed, for example by an undo: show them.
  if (card.notes !== stored) {
    setStored(card.notes);
    setText(card.notes);
  }
  async function leave() {
    if (text === card.notes) return;
    setState("saving");
    setState((await save(card, text)) ? "saved" : "");
  }
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className={SECTION}>
        Notes
      </label>
      <Textarea
        id={id}
        rows={3}
        maxLength={10_000}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onBlur={() => void leave()}
        placeholder="People you met, what to ask next time, anything worth remembering"
      />
      <span aria-live="polite" className="text-xs text-ink-3">
        {state === "saving"
          ? "Saving…"
          : state === "saved"
            ? "Saved. Notes are searchable from the search bar."
            : "Notes are searchable from the search bar."}
      </span>
    </div>
  );
}

function History({
  detail,
  busy,
  undo,
}: {
  detail: CardDetail;
  busy: boolean;
  undo: CardActions["undo"];
}) {
  return (
    <section aria-label="History" className="flex flex-col">
      <h3 className={cn(SECTION, "pb-1.5")}>History · newest first</h3>
      <ol>
        {detail.history.map((line) => (
          <li
            key={line.event_id ?? line.at}
            className="flex gap-3 border-t border-rule py-2.5 text-sm"
          >
            <span className="w-13 shrink-0 font-mono text-xs text-ink-3">{day(line.at)}</span>
            <span className="flex flex-1 flex-col gap-0.5">
              <span>{line.text}</span>
              <span className="flex items-center gap-3">
                <span className={cn("kicker text-[11px]", line.by !== "You" && "text-blue")}>
                  By {line.by}
                </span>
                {line.can_undo && line.event_id && (
                  <TextButton
                    className="font-normal text-ink-2 underline"
                    disabled={busy}
                    aria-label={`Undo: ${line.text}`}
                    onClick={() => undo(line.event_id!)}
                  >
                    Undo this
                  </TextButton>
                )}
              </span>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Delete({ card, remove }: { card: Card; remove: CardActions["remove"] }) {
  const [open, setOpen] = useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <TextButton className="self-start text-ink-3 underline" onClick={() => setOpen(true)}>
        Delete this card
      </TextButton>
      {open && (
        <DialogContent
          title="Delete this card?"
          description={`${card.company} leaves your pipeline with its rounds, notes and offer. Its history is kept and you can undo this.`}
        >
          <div className="flex gap-3">
            <Button
              variant="ink"
              onClick={() => {
                setOpen(false);
                remove(card);
              }}
            >
              Delete card
            </Button>
            <DialogClose asChild>
              <Button>Keep it</Button>
            </DialogClose>
          </div>
        </DialogContent>
      )}
    </Dialog>
  );
}

/** What is on one card: its moves, offer, rounds, notes and history (FR-097 to FR-106). */
export function CardPanel({
  detail,
  panel,
  open,
  actions,
  busy,
  problem,
  conflict,
  reload,
  compare,
}: {
  detail: CardDetail;
  panel: Panel;
  open: (panel: Panel) => void;
  actions: CardActions;
  busy: boolean;
  problem: string | null;
  /** The card was changed somewhere else since it was read. */
  conflict: boolean;
  reload: () => void;
  compare: (() => void) | null;
}) {
  const { card } = detail;
  return (
    <div className="flex flex-col gap-[18px]">
      <div className="flex flex-col gap-1">
        <span className="text-ink-2">{card.role}</span>
        {detail.linked && <span className="text-[13px] text-blue">{detail.linked}</span>}
        <Link href={`/jobs/${card.job_id}`} className="self-start text-[13px] font-semibold">
          Open the job →
        </Link>
      </div>
      {conflict && (
        <Banner
          tag="Changed elsewhere"
          action={
            <Button size="sm" onClick={reload}>
              Reload
            </Button>
          }
        >
          This changed in another tab. Reload?
        </Banner>
      )}
      {panel?.name === "round" ? (
        <RoundForm
          key={panel.editing?.id ?? "new"}
          editing={panel.editing}
          busy={busy}
          problem={problem}
          onBack={() => open(null)}
          onSave={(values) => {
            const task = panel.editing
              ? actions.moveRound(card, panel.editing, values)
              : actions.addRound(card, values);
            void task.then((done) => done && open(null));
          }}
        />
      ) : panel?.name === "offer" ? (
        <OfferForm
          offer={card.offer}
          busy={busy}
          problem={problem}
          onBack={() => open(null)}
          onSave={(offer) => void actions.saveOffer(card, offer).then((done) => done && open(null))}
        />
      ) : (
        <>
          {!conflict && <FormProblem>{problem}</FormProblem>}
          <Moves card={card} actions={actions} busy={busy} open={open} />
          {(card.moved_by_gmail || Boolean(card.gmail_waiting)) && (
            <CardEmails applicationId={card.id} />
          )}
          {card.offer && (
            <OfferBox
              card={card}
              offer={card.offer}
              compare={compare}
              onEdit={() => open({ name: "offer" })}
            />
          )}
          <Rounds card={card} actions={actions} busy={busy} open={open} />
          <Notes key={card.id} card={card} save={actions.saveNotes} />
          <p className="text-[13px] text-ink-3">{detail.reply_times}</p>
          <History detail={detail} busy={busy} undo={actions.undo} />
          <Delete card={card} remove={actions.remove} />
        </>
      )}
    </div>
  );
}
