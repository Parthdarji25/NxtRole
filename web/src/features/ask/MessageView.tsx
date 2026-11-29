"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { cn } from "@/lib/cn";

import type { Card, Message, Source, Step } from "./types";

const REASONS = ["rejected", "withdrawn", "ghosted", "declined", "accepted"];

/** Only addresses inside NxtRole, or ordinary web pages, become links. */
export function safeHref(href: string): string | null {
  if (href.startsWith("/") && !href.startsWith("//")) return href;
  return href.startsWith("https://") ? href : null;
}

/** The answer's words, with each "[S2]" shown as a small number that points to its source. */
export function AnswerText({ text, sources }: { text: string; sources: Source[] }) {
  const numbers = new Map(sources.map((source, index) => [source.ref, index + 1]));
  const pieces = text.split(/(\[S\d{1,3}\])/);
  return (
    <p className="max-w-[700px] leading-relaxed break-words whitespace-pre-wrap">
      {pieces.map((piece, index) => {
        const ref = piece.match(/^\[(S\d{1,3})\]$/)?.[1];
        if (!ref) return <span key={index}>{piece}</span>;
        const number = numbers.get(ref);
        // A reference to nothing we were given is not shown.
        return number === undefined ? null : (
          <sup key={index} className="px-0.5 font-mono text-[11px] text-blue">
            {number}
          </sup>
        );
      })}
    </p>
  );
}

export function Steps({ steps, running }: { steps: Step[]; running?: boolean }) {
  if (steps.length === 0 && !running) return null;
  return (
    <ul aria-label="What it looked at" className="flex flex-col gap-1.5">
      {steps.map((step, index) => (
        <li
          key={`${step.tool}:${index}`}
          className="flex items-center gap-2.5 rounded-[10px] border border-rule bg-card px-3 py-2 text-[13px]"
        >
          <span
            aria-hidden="true"
            className={cn("font-bold", step.ok ? "text-green" : "text-amber")}
          >
            {step.ok ? "✓" : "!"}
          </span>
          <span className="font-semibold">{step.label}</span>
          <span className="sr-only">{step.ok ? "Done" : "Not done"}</span>
        </li>
      ))}
      {running && (
        <li className="flex items-center gap-2.5 px-3 py-1 text-[13px] text-ink-3">
          <span aria-hidden="true" className="size-2 animate-pulse rounded-full bg-blue" />
          Looking things up…
        </li>
      )}
    </ul>
  );
}

function Sources({ sources }: { sources: Source[] }) {
  if (sources.length === 0) return null;
  return (
    <div className="flex flex-col gap-2">
      <span className="kicker">Sources</span>
      <ol className="flex flex-col gap-1.5">
        {sources.map((source, index) => {
          const href = safeHref(source.href);
          const label = (
            <>
              <span className="font-mono text-[11px] text-blue">{index + 1}</span>
              {source.title}
            </>
          );
          return (
            <li key={source.ref} className="flex flex-col gap-0.5">
              {href ? (
                <Link
                  href={href}
                  className="inline-flex min-h-8 items-center gap-1.5 text-[13px] font-semibold"
                >
                  {label}
                </Link>
              ) : (
                <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold">
                  {label}
                </span>
              )}
              <span className="text-[13px] break-words text-ink-2">“{source.quote}”</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export type Decision = {
  decision: "approve" | "reject";
  value?: string;
  date?: string;
  time?: string;
};

const EDITABLE: Card["change"][] = ["close", "add_round", "add_note", "add_task"];

export function ProposalCard({
  card,
  decide,
  busy,
  problem,
  undo,
}: {
  card: Card;
  decide: (decision: Decision) => void;
  busy: boolean;
  problem: string | null;
  undo: (eventId: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(card.value);
  const [date, setDate] = useState(card.date);
  const [time, setTime] = useState(card.time);
  const waiting = card.status === "pending";

  function approve(event?: FormEvent) {
    event?.preventDefault();
    if (!editing) return decide({ decision: "approve" });
    decide(
      card.change === "add_round"
        ? { decision: "approve", date, time }
        : { decision: "approve", value },
    );
  }

  return (
    <div
      role="group"
      aria-label={card.title}
      className={cn(
        "flex flex-col gap-2.5 rounded-[var(--radius-panel)] border p-4",
        waiting ? "border-blue bg-blue-soft" : "border-rule bg-card",
      )}
    >
      <span className="kicker">
        {waiting ? "Suggested change · waiting for you" : "Suggested change"}
      </span>
      <span className="text-[17px] leading-tight font-semibold">{card.title}</span>
      <ul className="flex flex-col gap-0.5 text-sm">
        {card.lines.map((line) => (
          <li key={line} className="break-words">
            {line}
          </li>
        ))}
      </ul>
      {waiting && (
        <form onSubmit={approve} className="flex flex-col gap-3">
          {editing && card.change === "add_round" && (
            <div className="flex flex-wrap gap-3">
              <Field label="Date">
                {(control) => (
                  <Input
                    {...control}
                    type="date"
                    value={date}
                    onChange={(event) => setDate(event.target.value)}
                  />
                )}
              </Field>
              <Field label="Time">
                {(control) => (
                  <Input {...control} value={time} onChange={(e) => setTime(e.target.value)} />
                )}
              </Field>
            </div>
          )}
          {editing && card.change === "close" && (
            <Field label="Reason">
              {(control) => (
                <Select {...control} value={value} onChange={(e) => setValue(e.target.value)}>
                  {REASONS.map((reason) => (
                    <option key={reason} value={reason}>
                      {reason}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          {editing && (card.change === "add_note" || card.change === "add_task") && (
            <Field label={card.change === "add_note" ? "Note" : "To-do"}>
              {(control) => (
                <Textarea
                  {...control}
                  rows={3}
                  maxLength={2_000}
                  value={value}
                  onChange={(event) => setValue(event.target.value)}
                />
              )}
            </Field>
          )}
          <FormProblem>{problem}</FormProblem>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" variant="primary" loading={busy}>
              Approve
            </Button>
            {!editing && EDITABLE.includes(card.change) && (
              <Button disabled={busy} onClick={() => setEditing(true)}>
                Edit
              </Button>
            )}
            <Button disabled={busy} onClick={() => decide({ decision: "reject" })}>
              Reject
            </Button>
          </div>
          <span className="text-xs text-ink-2">
            The chat waits until you decide. Approving saves the change with a history row, and you
            can undo it.
          </span>
        </form>
      )}
      {card.status === "approved" && (
        <div className="flex flex-wrap items-center gap-3">
          <span role="status" className="font-semibold text-green">
            ✓ Approved and saved
          </span>
          {card.event_id && (
            <Button size="sm" disabled={busy} onClick={() => undo(card.event_id!)}>
              Undo
            </Button>
          )}
        </div>
      )}
      {card.status === "rejected" && (
        <span role="status" className="text-sm text-ink-2">
          Rejected. Nothing changed.
        </span>
      )}
      {card.status === "stale" && (
        <span role="status" className="text-sm text-ink-2">
          This suggestion can no longer be used. Ask again.
        </span>
      )}
    </div>
  );
}

export function MessageView({
  message,
  decide,
  busy,
  problem,
  undo,
}: {
  message: Message;
  decide: (messageId: string, decision: Decision) => void;
  busy: boolean;
  problem: string | null;
  undo: (eventId: string) => void;
}) {
  if (message.role === "user") {
    return (
      <div className="max-w-[78%] self-end rounded-[14px] rounded-br-[4px] bg-ink px-3.5 py-2.5 break-words whitespace-pre-wrap text-paper">
        <span className="sr-only">You asked: </span>
        {message.text}
      </div>
    );
  }
  return (
    <div className="flex min-w-0 flex-col gap-2.5">
      <Steps steps={message.steps} />
      {message.text && <AnswerText text={message.text} sources={message.sources} />}
      {message.status === "stopped" && <p className="kicker">Stopped</p>}
      {message.status === "writing" && <p className="kicker">Still being written…</p>}
      {message.problem && (
        <p role={message.status === "failed" ? "alert" : "status"} className="text-sm text-amber">
          {message.problem}
        </p>
      )}
      <Sources sources={message.sources} />
      {message.card && (
        <ProposalCard
          // A new card state starts a fresh form.
          key={`${message.card.status}:${message.card.lines.join("|")}`}
          card={message.card}
          decide={(decision) => decide(message.id, decision)}
          busy={busy}
          problem={problem}
          undo={undo}
        />
      )}
    </div>
  );
}
