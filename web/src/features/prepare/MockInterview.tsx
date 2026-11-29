"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Textarea } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { api } from "@/lib/api";
import { SLOW_TIMEOUT_MILLISECONDS } from "@/lib/http";
import { useAction } from "@/lib/useAction";

import type { Feedback, Mock } from "./types";

const RATINGS: Record<Feedback["rating"], { label: string; tone: Tone }> = {
  weak: { label: "Needs work", tone: "amber" },
  ok: { label: "Good start", tone: "blue" },
  strong: { label: "Strong", tone: "green" },
};

const mockKey = (id: string) => ["mock", id];

function FeedbackBox({ feedback }: { feedback: Feedback }) {
  return (
    <section aria-label="Feedback" className="flex flex-col gap-3 rounded-[10px] bg-card p-4">
      <Badge tone={RATINGS[feedback.rating].tone} className="self-start">
        {RATINGS[feedback.rating].label}
      </Badge>
      <div className="flex flex-col gap-1">
        <h3 className="kicker">How it came across</h3>
        <p className="text-sm">{feedback.heard}</p>
      </div>
      <div className="flex flex-col gap-1">
        <h3 className="kicker">Do better</h3>
        <p className="text-sm">{feedback.improve}</p>
      </div>
      <div className="flex flex-col gap-1">
        <h3 className="kicker">A stronger answer</h3>
        <p className="text-sm whitespace-pre-line">{feedback.better}</p>
      </div>
    </section>
  );
}

function Question({
  mock,
  index,
  next,
  close,
}: {
  mock: Mock;
  index: number;
  next: () => void;
  close: () => void;
}) {
  const queries = useQueryClient();
  const saved = mock.answers.find((each) => each.index === index);
  const [answer, setAnswer] = useState(saved?.answer ?? "");
  const send = useAction(async () => {
    try {
      const done = await api<Mock>(`/api/mock-interviews/${mock.id}/answer`, {
        method: "POST",
        body: { index, answer, version: mock.version },
        timeout: SLOW_TIMEOUT_MILLISECONDS,
      });
      queries.setQueryData(mockKey(mock.id), done);
    } catch (error) {
      // The answer is saved even when the feedback could not be made.
      await queries.invalidateQueries({ queryKey: mockKey(mock.id) });
      throw error;
    }
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    if (answer.trim()) void send.run();
  }
  const last = index === mock.questions.length - 1;
  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <p className="heading text-2xl leading-snug">{mock.questions[index]}</p>
      <Field label="Your answer" hint="Type it as you would say it in the room.">
        {(control) => (
          <Textarea
            {...control}
            rows={7}
            maxLength={3_000}
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
          />
        )}
      </Field>
      <FormProblem>{send.problem}</FormProblem>
      {saved?.feedback && saved.answer === answer && <FeedbackBox feedback={saved.feedback} />}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" variant="primary" loading={send.busy} disabled={!answer.trim()}>
          Get feedback
        </Button>
        {last ? (
          <Button onClick={close}>Finish</Button>
        ) : (
          <Button onClick={next}>Next question →</Button>
        )}
      </div>
    </form>
  );
}

/** A typed mock interview: ten questions with feedback on each (FR-155). No audio. */
export function MockInterview({ id, close }: { id: string | null; close: () => void }) {
  const [index, setIndex] = useState(0);
  const mock = useQuery({
    queryKey: mockKey(id ?? ""),
    queryFn: () => api<Mock>(`/api/mock-interviews/${id}`),
    enabled: id !== null,
  });
  return (
    <Sheet open={id !== null} onOpenChange={(open) => !open && close()}>
      {id !== null && (
        <SheetContent
          title="Mock interview"
          kicker={
            mock.data
              ? `Question ${index + 1} of ${mock.data.questions.length} · ${mock.data.company}`
              : "Mock interview"
          }
          className="w-[min(620px,100vw)]"
        >
          {mock.data ? (
            <Question
              key={index}
              mock={mock.data}
              index={index}
              next={() => setIndex(index + 1)}
              close={close}
            />
          ) : mock.isError ? (
            <ErrorState onRetry={() => void mock.refetch()} />
          ) : (
            <ListSkeleton rows={2} label="Loading the questions" />
          )}
        </SheetContent>
      )}
    </Sheet>
  );
}
