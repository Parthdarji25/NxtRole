"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useCallback, useState } from "react";

import { Screen } from "@/components/layout/screen";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { FormProblem } from "@/components/ui/form-problem";
import { Segmented } from "@/components/ui/segmented";
import { EMPTY_STATES } from "@/content/emptyStates";
import { lakh } from "@/features/pipeline/money";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { mediumDate } from "@/lib/dates";
import { ApiError, SLOW_TIMEOUT_MILLISECONDS } from "@/lib/http";
import { useAction } from "@/lib/useAction";

import { BriefBody, SourceList } from "./CompanyBrief";
import { MockInterview } from "./MockInterview";
import type { Interview, Prepare, Section } from "./types";
import { researching, useResearch } from "./useResearch";

const ID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

export const SECTIONS: { value: Section; label: string }[] = [
  { value: "company", label: "The company" },
  { value: "process", label: "The process" },
  { value: "behavioural", label: "Behavioural" },
  { value: "questions", label: "Questions" },
  { value: "salary", label: "Salary" },
  { value: "sources", label: "Sources" },
];

export function salaryAnswer(salary: Prepare["salary"]): string | null {
  if (salary.median === null || salary.high === null) return null;
  return `“For this role I’m looking at around ${lakh(salary.median)} to ${lakh(salary.high)} a year, and I’m open to talking about the full package.”`;
}

/** The list of upcoming interviews (D-017). */
export function PrepareListScreen() {
  const list = useQuery({
    queryKey: ["prepare"],
    queryFn: () => api<{ interviews: Interview[] }>("/api/prepare"),
  });
  return (
    <Screen title="Prepare" lead="Your upcoming interviews.">
      {list.data ? (
        list.data.interviews.length === 0 ? (
          <EmptyScreenState content={EMPTY_STATES.prepareList} />
        ) : (
          <ul>
            {list.data.interviews.map((each) => (
              <li key={each.application_id} className="border-t border-rule">
                <Link
                  href={`/prepare/${each.application_id}`}
                  className="flex min-h-16 flex-wrap items-center justify-between gap-3 py-3 text-ink no-underline"
                >
                  <span className="flex flex-col">
                    <span className="heading text-2xl">{each.company}</span>
                    <span className="text-sm text-ink-2">
                      {[each.role, each.round && `Round ${each.number} · ${each.round}`]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </span>
                  <span className="font-mono text-sm">{each.when}</span>
                </Link>
              </li>
            ))}
          </ul>
        )
      ) : list.isError ? (
        <ErrorState onRetry={() => void list.refetch()} />
      ) : (
        <ListSkeleton rows={2} label="Loading your interviews" />
      )}
    </Screen>
  );
}

function QuestionList({
  items,
  practise,
}: {
  items: { question: string; meta: string }[];
  practise: (question: string) => void;
}) {
  return (
    <ul>
      {items.map((each) => (
        <li key={each.question} className="flex flex-col gap-1 border-t border-rule py-3">
          <span className="font-semibold">{each.question}</span>
          {each.meta && <span className="text-[13px] text-ink-3">{each.meta}</span>}
          <button
            type="button"
            aria-label={`Practise: ${each.question}`}
            onClick={() => practise(each.question)}
            className="hit-target self-start text-sm font-semibold text-blue"
          >
            Practise this answer →
          </button>
        </li>
      ))}
    </ul>
  );
}

function Body({
  data,
  section,
  practise,
  predict,
  research,
  busy,
}: {
  data: Prepare;
  section: Section;
  practise: (question: string) => void;
  predict: () => void;
  research: () => void;
  busy: boolean;
}) {
  const [asked, setAsked] = useState<"asked" | "predicted">("predicted");
  const view = data.company_view;
  if (section === "company") {
    return view.brief ? (
      <BriefBody view={view} />
    ) : (
      <div className="flex flex-col items-start gap-3">
        <p className="text-ink-2">
          {researching(view)
            ? "Reading their public pages. This takes under a minute."
            : "No brief yet. The agent reads their public pages only."}
        </p>
        {view.problem && <p className="text-sm text-amber">{view.problem}</p>}
        <Button variant="primary" loading={busy || researching(view)} onClick={research}>
          Research the company
        </Button>
      </div>
    );
  }
  if (section === "process") {
    return (
      <div className="flex flex-col gap-4">
        <ul>
          {data.rounds.map((round) => (
            <li key={round.number} className="flex flex-col border-t border-rule py-3">
              <span className="font-semibold">
                Round {round.number} · {round.name}
              </span>
              <span className="text-sm text-ink-2">
                {round.when} · {round.status}
                {round.outcome && ` · ${round.outcome}`}
              </span>
            </li>
          ))}
          {data.rounds.length === 0 && (
            <li className="text-ink-2">No round is booked yet. Add it on the card in Pipeline.</li>
          )}
        </ul>
        <p className="text-sm text-ink-3">
          Public reports of their process: not found in any source NxtRole may read.
        </p>
      </div>
    );
  }
  if (section === "behavioural") {
    return (
      <QuestionList
        items={data.behavioural.map((question) => ({ question, meta: "Often asked" }))}
        practise={practise}
      />
    );
  }
  if (section === "questions") {
    const shown =
      asked === "asked"
        ? data.asked.map((each) => ({
            question: each.question,
            meta: `You were asked this on ${mediumDate(new Date(`${each.on}T12:00:00+05:30`))}`,
          }))
        : data.predicted.map((each) => ({
            question: each.question,
            meta: `${each.why} · from the post: “${each.quote}”`,
          }));
    return (
      <div className="flex flex-col gap-3">
        <Segmented
          label="Which questions"
          className="self-start"
          value={asked}
          onChange={setAsked}
          options={[
            { value: "predicted", label: "Predicted for you" },
            { value: "asked", label: "Asked by them" },
          ]}
        />
        <QuestionList items={shown} practise={practise} />
        {shown.length === 0 && (
          <p className="text-sm text-ink-2">
            {asked === "asked"
              ? "None logged from this company. Log an interview in Progress to see them here."
              : "None predicted yet."}
          </p>
        )}
        {asked === "predicted" && (
          <Button className="self-start" loading={busy} onClick={predict}>
            {data.predicted.length ? "Predict again" : "Predict questions"}
          </Button>
        )}
      </div>
    );
  }
  if (section === "salary") {
    const salary = data.salary;
    const answer = salaryAnswer(salary);
    return (
      <div className="flex flex-col gap-3">
        <h2 className="kicker">
          Pay in {salary.count} {salary.count === 1 ? "posting" : "postings"} for similar roles
        </h2>
        {salary.low !== null && salary.high !== null ? (
          <>
            <p className="heading text-[36px] leading-tight">
              {lakh(salary.low)} to {lakh(salary.high)}{" "}
              <span className="text-lg text-ink-2">median {lakh(salary.median!)}</span>
            </p>
            <div className="rounded-[10px] bg-paper-2 p-3.5">
              <h3 className="kicker">When they ask “expected CTC?”</h3>
              <p>{answer}</p>
            </div>
          </>
        ) : (
          <p className="text-ink-2">
            Too few postings state their pay to show a range. Three are needed.
          </p>
        )}
        <p className="text-[13px] text-ink-3">
          Counted from job posts NxtRole has seen, not from what people were paid.
        </p>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-3">
      <SourceList view={view} />
      <p className="text-[13px] text-ink-3">
        Summaries with links only. Pages change; check the dates.
      </p>
    </div>
  );
}

/** Preparing for one interview, a section at a time (FR-149 to FR-152). */
export function PrepareScreen({ id }: { id: string }) {
  const queries = useQueryClient();
  const [section, setSection] = useState<Section>("company");
  const [mock, setMock] = useState<string | null>(null);
  const key = ["prepare", id];
  const found = useQuery({
    queryKey: key,
    queryFn: () => api<Prepare>(`/api/prepare/${id}`),
    enabled: ID.test(id),
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  });
  const data = found.data;
  const { refetch } = found;
  const again = useCallback(() => void refetch(), [refetch]);
  const research = useResearch(data?.company_view, again);
  const refresh = () => queries.invalidateQueries({ queryKey: key });
  const predict = useAction(async () => {
    await api(`/api/prepare/${id}/predict`, {
      method: "POST",
      timeout: SLOW_TIMEOUT_MILLISECONDS,
    });
    await refresh();
  });
  const read = useAction(async (done: Section[]) => {
    await api(`/api/prepare/${id}/plan`, { method: "PUT", body: { done } });
    await refresh();
  });
  const start = useAction(async (question: string) => {
    const made = await api<{ mock_id: string }>("/api/mock-interviews", {
      method: "POST",
      body: { application_id: id, question },
      headers: { "Idempotency-Key": crypto.randomUUID() },
    });
    setMock(made.mock_id);
  });
  const back = { label: "Prepare", href: "/prepare" };
  const missing = !ID.test(id) || (found.error instanceof ApiError && found.error.status === 404);

  if (!data || missing) {
    return (
      <Screen kicker="Interview prep" title="Prepare" back={back}>
        {missing ? (
          <EmptyScreenState content={EMPTY_STATES.prepare} />
        ) : found.isError ? (
          <ErrorState onRetry={() => void found.refetch()} />
        ) : (
          <ListSkeleton rows={4} label="Loading your preparation" />
        )}
      </Screen>
    );
  }
  const place = SECTIONS.findIndex((each) => each.value === section);
  const following = SECTIONS[place + 1];
  const coming = data.rounds.find((r) => r.status === "scheduled" || r.status === "rescheduled");
  function nextSection() {
    void read.run([...new Set([...data!.done, section])]);
    if (following) setSection(following.value);
  }
  return (
    <Screen
      kicker={coming ? `${coming.when} · round ${coming.number}` : "Interview prep"}
      title={data.company}
      lead={data.role}
      back={back}
      actions={
        <div className="flex flex-wrap gap-2.5">
          <Button variant="primary" loading={start.busy} onClick={() => void start.run("")}>
            Start mock interview
          </Button>
          {data.mock_id && <Button onClick={() => setMock(data.mock_id)}>Open the last one</Button>}
        </div>
      }
    >
      <FormProblem>
        {start.problem ?? predict.problem ?? research.problem ?? read.problem}
      </FormProblem>
      <div className="flex flex-wrap items-start gap-8">
        <nav aria-label="Contents" className="min-w-0 flex-[1_1_220px] md:max-w-[260px]">
          <h2 className="kicker pb-1.5">
            Prep plan · {data.done.length}/{SECTIONS.length}
          </h2>
          <ol className="flex flex-wrap gap-1 md:flex-col">
            {SECTIONS.map((each, index) => (
              <li key={each.value}>
                <button
                  type="button"
                  aria-current={each.value === section ? "true" : undefined}
                  onClick={() => setSection(each.value)}
                  className={cn(
                    "flex min-h-11 w-full items-center gap-2.5 rounded-lg px-3 text-left text-sm font-semibold",
                    each.value === section
                      ? "bg-card shadow-[inset_3px_0_0_var(--color-blue)]"
                      : "",
                  )}
                >
                  <span className="font-mono text-xs text-ink-3">0{index + 1}</span>
                  {each.label}
                  {data.done.includes(each.value) && (
                    <span className="text-green">
                      <span aria-hidden="true">✓</span>
                      <span className="sr-only">read</span>
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ol>
        </nav>
        <section
          aria-label={SECTIONS[place]!.label}
          className="flex min-w-0 flex-[999_1_480px] flex-col gap-5"
        >
          <h2 className="heading text-[28px]">{SECTIONS[place]!.label}</h2>
          <Body
            data={data}
            section={section}
            practise={(question) => void start.run(question)}
            predict={() => void predict.run()}
            research={() => void research.run()}
            busy={predict.busy || research.busy}
          />
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rule pt-4">
            <span className="text-[13px] text-ink-3">
              Section {place + 1} of {SECTIONS.length}
            </span>
            <Button loading={read.busy} onClick={nextSection}>
              {following ? `Next: ${following.label} →` : "Mark as read"}
            </Button>
          </div>
        </section>
      </div>
      <MockInterview key={mock ?? "none"} id={mock} close={() => setMock(null)} />
    </Screen>
  );
}
