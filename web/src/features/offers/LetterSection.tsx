"use client";

import { useState, type ChangeEvent } from "react";

import { Banner } from "@/components/states/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Textarea } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";

import type { Letter } from "./types";

const MOST_BYTES = 5 * 1024 * 1024;
const KINDS = [
  "application/pdf",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
];

export type LetterActions = {
  upload: (file: File) => Promise<boolean>;
  paste: (text: string) => Promise<boolean>;
  readAgain: () => Promise<boolean>;
  remove: () => Promise<boolean>;
};

/** What stops a file being sent; the server checks it again. */
export function fileProblem(file: File): string | null {
  if (!KINDS.includes(file.type)) return "Choose a PDF or a Word (.docx) file.";
  if (file.size > MOST_BYTES) return "That file is over 5 MB.";
  return null;
}

function AddLetter({
  actions,
  busy,
  problem,
}: {
  actions: LetterActions;
  busy: boolean;
  problem: string | null;
}) {
  const [text, setText] = useState("");
  const [wrong, setWrong] = useState<string | null>(null);

  function chose(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    // The same file can be chosen again after a failure.
    event.target.value = "";
    if (!file) return;
    const found = fileProblem(file);
    setWrong(found);
    if (!found) void actions.upload(file);
  }

  return (
    <div className="flex flex-col gap-3 rounded-[var(--radius-panel)] border border-rule p-4">
      <p className="text-sm text-ink-2">
        Add the letter to see its clauses in plain words, with the exact words each one comes from.
        Your name, address and PAN are removed before the AI reads it, and the file is not kept.
      </p>
      <Field label="Offer letter (PDF or Word, up to 5 MB)">
        {(control) => (
          <input
            {...control}
            type="file"
            accept=".pdf,.docx"
            disabled={busy}
            onChange={chose}
            className="min-h-11 text-sm file:mr-3 file:min-h-11 file:rounded-lg file:border file:border-rule-2 file:bg-card file:px-4 file:font-semibold file:text-ink"
          />
        )}
      </Field>
      <Field label="Or paste its words">
        {(control) => (
          <Textarea
            {...control}
            rows={4}
            maxLength={100_000}
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        )}
      </Field>
      <FormProblem>{wrong ?? problem}</FormProblem>
      <Button
        variant="primary"
        className="self-start"
        loading={busy}
        disabled={text.trim().length < 50}
        onClick={() => void actions.paste(text)}
      >
        Read the letter
      </Button>
      {busy && (
        <p role="status" className="text-sm text-ink-3">
          Reading the letter…
        </p>
      )}
    </div>
  );
}

/** "Clauses in the offer letter" (FR-117). */
export function LetterSection({
  letter,
  canRead,
  actions,
  busy,
  problem,
}: {
  letter: Letter | null;
  canRead: boolean;
  actions: LetterActions;
  busy: boolean;
  problem: string | null;
}) {
  return (
    <section aria-labelledby="clauses-title" className="flex flex-col gap-3">
      <h2 id="clauses-title" className="heading text-[26px]">
        Clauses in the offer letter
      </h2>
      {!canRead ? (
        <p className="text-sm text-ink-2">Reading a letter needs AI to be set up.</p>
      ) : letter === null ? (
        <AddLetter actions={actions} busy={busy} problem={problem} />
      ) : (
        <>
          {letter.status === "waiting" && (
            <Banner
              tag="Waiting"
              action={
                <Button size="sm" loading={busy} onClick={() => void actions.readAgain()}>
                  Try again
                </Button>
              }
            >
              {letter.problem}
            </Banner>
          )}
          {letter.status === "done" && letter.clauses.length === 0 && (
            <p className="text-sm text-ink-2">
              No clause that needs a question was found. Read the whole letter yourself too.
            </p>
          )}
          {letter.clauses.map((clause) => (
            <article
              key={`${clause.name}:${clause.quote}`}
              className="flex flex-col gap-1.5 rounded-[10px] border border-rule px-4 py-3.5"
            >
              <div className="flex flex-wrap items-center gap-2.5">
                <h3 className="font-semibold">{clause.name}</h3>
                <Badge tone={clause.tag === "ask_hr" ? "amber" : "neutral"}>
                  {clause.tag === "ask_hr" ? "Ask HR" : "Good to know"}
                </Badge>
              </div>
              <blockquote className="rounded-md bg-paper-2 px-3 py-1.5 text-sm">
                “{clause.quote}”
              </blockquote>
              <p className="text-sm text-ink-2">{clause.plain}</p>
            </article>
          ))}
          <FormProblem>{problem}</FormProblem>
          <button
            type="button"
            disabled={busy}
            onClick={() => void actions.remove()}
            className="hit-target self-start text-[13px] text-ink-3 underline"
          >
            Remove the letter
          </button>
        </>
      )}
    </section>
  );
}
