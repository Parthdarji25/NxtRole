"use client";

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { Screen } from "@/components/layout/screen";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { Segmented } from "@/components/ui/segmented";
import { EMPTY_STATES } from "@/content/emptyStates";
import { lakh, rupees } from "@/features/pipeline/money";
import { api } from "@/lib/api";
import { mediumDate } from "@/lib/dates";
import { ApiError, SLOW_TIMEOUT_MILLISECONDS } from "@/lib/http";
import { useAction } from "@/lib/useAction";

import { LetterSection, type LetterActions } from "./LetterSection";
import type { Assumptions, OfferCheck } from "./types";

const MOST_PROFESSIONAL_TAX = 2_500;
/** An application's id; any other address has no offer. */
const ID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const DEFAULTS: Assumptions = {
  basic_percent: 50,
  pf_capped: false,
  professional_tax: MOST_PROFESSIONAL_TAX,
};

export function headline(page: OfferCheck): string {
  const monthly = page.estimate.monthly;
  return monthly
    ? `About ${lakh(monthly.in_hand)} a month in hand.`
    : `${lakh(page.total)} in year one.`;
}

export function leadWords(page: OfferCheck): string {
  const ask = page.letter?.clauses.filter((clause) => clause.tag === "ask_hr").length ?? 0;
  const first = `From a ${lakh(page.total)} offer, of which ${lakh(page.certain)} is certain in year one.`;
  if (!ask) return first;
  return `${first} ${ask} ${ask === 1 ? "clause deserves" : "clauses deserve"} a question before you sign.`;
}

function replyBy(page: OfferCheck): string {
  const date = mediumDate(new Date(`${page.offer.reply_by}T12:00:00+05:30`));
  return page.days_left < 0 ? `Reply-by date ${date} has passed` : `Reply by ${date}`;
}

function Parts({ page }: { page: OfferCheck }) {
  return (
    <section aria-labelledby="parts-title" className="flex flex-col gap-2.5">
      <h2 id="parts-title" className="heading text-[26px]">
        What the {lakh(page.total)} is made of
      </h2>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-[15px]">
          <thead>
            <tr className="text-left text-[13px] text-ink-3">
              <th scope="col" className="py-2 font-semibold">
                Part
              </th>
              <th scope="col" className="py-2 font-semibold">
                When you get it
              </th>
              <th scope="col" className="py-2 text-right font-semibold">
                Amount
              </th>
            </tr>
          </thead>
          <tbody>
            {page.parts.map((part) => (
              <tr key={part.name} className="border-t border-rule">
                <th scope="row" className="py-3 text-left font-semibold">
                  {part.name}
                </th>
                <td className="py-3 pr-3 text-ink-2">{part.when}</td>
                <td className="py-3 text-right font-mono text-sm whitespace-nowrap">
                  {part.up_to ? "up to " : ""}
                  {rupees(part.rupees)}
                </td>
              </tr>
            ))}
            <tr className="border-t-2 border-ink">
              <th scope="row" className="py-3 text-left font-bold">
                Year one
              </th>
              <td />
              <td className="py-3 text-right font-mono text-sm font-bold">{rupees(page.total)}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}

function InHand({
  page,
  assumed,
  assume,
}: {
  page: OfferCheck;
  assumed: Assumptions;
  assume: (next: Assumptions) => void;
}) {
  const monthly = page.estimate.monthly;
  const [basic, setBasic] = useState(String(assumed.basic_percent));
  const [tax, setTax] = useState(String(assumed.professional_tax));
  const basicWrong = !/^\d+$/.test(basic) || Number(basic) < 10 || Number(basic) > 100;
  const taxWrong = !/^\d+$/.test(tax) || Number(tax) > MOST_PROFESSIONAL_TAX;

  const lines: [string, string][] = monthly
    ? [
        ["Fixed pay ÷ 12", rupees(monthly.gross)],
        ["Income tax and cess", `− ${rupees(monthly.income_tax)}`],
        [
          page.assumptions.pf_capped
            ? "Your PF (12% of ₹15,000 at most)"
            : "Your PF (12% of basic)",
          `− ${rupees(monthly.provident_fund)}`,
        ],
        ["Professional tax (average)", `− ${rupees(monthly.professional_tax)}`],
      ]
    : [];

  return (
    <section
      aria-labelledby="in-hand-title"
      className="flex flex-col gap-3 rounded-[var(--radius-panel)] border border-rule bg-card p-5"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id="in-hand-title" className="heading text-[22px]">
          Monthly in hand, estimated
        </h2>
        <span className="kicker">New tax regime · FY {page.estimate.financial_year} table</span>
      </div>
      {monthly ? (
        <dl>
          {lines.map(([label, value]) => (
            <div key={label} className="flex justify-between gap-4 border-t border-rule py-2">
              <dt>{label}</dt>
              <dd className="font-mono text-sm">{value}</dd>
            </div>
          ))}
          <div className="flex justify-between gap-4 border-t-2 border-ink py-2 text-lg font-bold">
            <dt>In hand</dt>
            <dd className="font-mono">{rupees(monthly.in_hand)}</dd>
          </div>
        </dl>
      ) : (
        <p className="text-sm text-ink-2">{page.estimate.problem}</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[13px] text-ink-2">PF is taken on</span>
        <Segmented
          label="PF basis"
          value={assumed.pf_capped ? "cap" : "full"}
          onChange={(value) => assume({ ...assumed, pf_capped: value === "cap" })}
          options={[
            { value: "full", label: "full basic" },
            { value: "cap", label: "₹15,000 cap" },
          ]}
        />
      </div>
      <div className="flex flex-wrap items-start gap-3">
        <Field
          label="Basic pay, % of fixed"
          className="w-44"
          error={basicWrong ? "Use 10 to 100." : undefined}
        >
          {(control) => (
            <Input
              {...control}
              inputMode="numeric"
              value={basic}
              onChange={(event) => setBasic(event.target.value)}
              onBlur={() => !basicWrong && assume({ ...assumed, basic_percent: Number(basic) })}
            />
          )}
        </Field>
        <Field
          label="Professional tax a year, ₹"
          className="w-52"
          error={taxWrong ? "Use 0 to 2,500." : undefined}
        >
          {(control) => (
            <Input
              {...control}
              inputMode="numeric"
              value={tax}
              onChange={(event) => setTax(event.target.value)}
              onBlur={() => !taxWrong && assume({ ...assumed, professional_tax: Number(tax) })}
            />
          )}
        </Field>
      </div>
      <p className="text-[13px] text-ink-3">
        Takes the fixed pay as paid to you: if it includes the employer’s PF or gratuity, the amount
        is lower. ₹2,500 is the most professional tax any state may charge; some charge none. Tax
        slabs live in a table updated each year. An estimate, not tax advice.
      </p>
    </section>
  );
}

function Questions({ questions }: { questions: string[] }) {
  const [copied, setCopied] = useState<"" | "done" | "failed">("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(
        questions.map((question, index) => `${index + 1}. ${question}`).join("\n"),
      );
      setCopied("done");
    } catch {
      setCopied("failed");
    }
  }
  return (
    <section
      aria-labelledby="questions-title"
      className="flex flex-col gap-3 rounded-[var(--radius-panel)] border border-rule-2 bg-card p-5 shadow-overlay"
    >
      <h2 id="questions-title" className="kicker">
        Questions for HR · drafted
      </h2>
      <ol className="flex list-decimal flex-col gap-2 pl-5 text-sm">
        {questions.map((question) => (
          <li key={question}>{question}</li>
        ))}
      </ol>
      <Button variant="primary" size="lg" onClick={() => void copy()}>
        {copied === "done" ? "✓ Copied" : "Copy questions"}
      </Button>
      {copied === "failed" && (
        <p role="alert" className="text-sm text-red-ink">
          They could not be copied. Select the text and copy it by hand.
        </p>
      )}
      <span className="text-[13px] text-ink-3">You send it from your own email.</span>
    </section>
  );
}

export function OfferCheckView({
  page,
  assumed,
  assume,
  actions,
  busy,
  problem,
}: {
  page: OfferCheck;
  assumed: Assumptions;
  assume: (next: Assumptions) => void;
  actions: LetterActions;
  busy: boolean;
  problem: string | null;
}) {
  return (
    <div className="flex flex-wrap items-start gap-10">
      <div className="flex min-w-0 flex-[999_1_520px] flex-col gap-8">
        <Parts page={page} />
        <InHand page={page} assumed={assumed} assume={assume} />
        <LetterSection
          letter={page.letter}
          canRead={page.can_read_letter}
          actions={actions}
          busy={busy}
          problem={problem}
        />
      </div>
      <aside className="flex min-w-0 flex-[1_1_300px] flex-col gap-5">
        {page.letter && page.letter.questions.length > 0 && (
          <Questions questions={page.letter.questions} />
        )}
        {page.others.map((other) => (
          <Link
            key={other.application_id}
            href={`/pipeline/offers/${other.application_id}`}
            className="inline-flex min-h-11 items-center font-semibold"
          >
            See the {other.company} offer →
          </Link>
        ))}
        <section className="flex flex-col gap-1.5 border-t border-rule pt-3.5">
          <h2 className="kicker">Privacy</h2>
          <p className="text-[13px] text-ink-2">
            Your name, address and PAN are removed from the offer letter before the AI reads it. Pay
            maths runs in code, not in the AI.
          </p>
        </section>
      </aside>
    </div>
  );
}

/** Offer check (FR-115 to FR-118). */
export function OfferCheckScreen({ id }: { id: string }) {
  const queries = useQueryClient();
  const [assumed, setAssumed] = useState(DEFAULTS);
  const key = ["offer", id];
  const page = useQuery({
    queryKey: [...key, assumed],
    queryFn: () =>
      api<OfferCheck>(
        `/api/offers/${id}?basic_percent=${assumed.basic_percent}&pf_capped=${assumed.pf_capped}&professional_tax=${assumed.professional_tax}`,
      ),
    enabled: ID.test(id),
    placeholderData: keepPreviousData,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  });
  const letter = useAction(
    async (path: string, method: "POST" | "PUT" | "DELETE", body?: unknown) => {
      await api(`/api/offers/${id}/letter${path}`, {
        method,
        body,
        timeout: SLOW_TIMEOUT_MILLISECONDS,
      });
      await queries.invalidateQueries({ queryKey: key });
    },
  );
  const actions: LetterActions = {
    upload: (file) => letter.run("", "PUT", file),
    paste: (text) => letter.run("/text", "POST", { text }),
    readAgain: () => letter.run("/read", "POST"),
    remove: () => letter.run("", "DELETE"),
  };
  const back = { label: "Pipeline", href: "/pipeline" };
  const missing = !ID.test(id) || (page.error instanceof ApiError && page.error.status === 404);

  if (!page.data) {
    return (
      <Screen title="Offer check" kicker="Offer check" back={back}>
        {missing ? (
          <EmptyScreenState content={EMPTY_STATES.offer} />
        ) : page.isError ? (
          <ErrorState onRetry={() => void page.refetch()} />
        ) : (
          <ListSkeleton rows={3} label="Loading the offer" />
        )}
      </Screen>
    );
  }
  const data = page.data;
  return (
    <>
      <Link
        href="/pipeline"
        className="-mb-4 inline-flex min-h-8 items-center self-start text-sm font-semibold max-md:hidden"
      >
        ‹ Pipeline · Offers
      </Link>
      <Screen
        title={headline(data)}
        kicker={`Offer check · ${data.company} · ${data.role} · ${replyBy(data)}`}
        lead={leadWords(data)}
        back={back}
      >
        <OfferCheckView
          page={data}
          assumed={assumed}
          assume={setAssumed}
          actions={actions}
          busy={letter.busy}
          problem={letter.problem}
        />
      </Screen>
    </>
  );
}
