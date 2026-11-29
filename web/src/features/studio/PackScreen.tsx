"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { Screen } from "@/components/layout/screen";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { Banner, ErrorState, ListSkeleton } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Input, Textarea } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { Segmented } from "@/components/ui/segmented";
import { showToast } from "@/components/ui/toast";
import { EMPTY_STATES } from "@/content/emptyStates";
import { markApplied } from "@/features/jobs/api";
import { cn } from "@/lib/cn";
import { ApiError } from "@/lib/http";

import * as calls from "./api";
import { blanksIn, copyText, packText } from "./copy";
import { TONES, type Detail, type Pack } from "./types";
import { useDocumentActions } from "./useDocumentActions";

const ID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const SECTION = "kicker tracking-[0.08em]";
type Part = "bullets" | "note" | "answers";
const STEPS: Record<string, string> = {
  job_posts: "Counted their job posts",
  careers_page: "Read their careers page",
  blog_page: "Read their blog",
  github_organisation: "Looked on GitHub",
  github_repositories: "Read their code projects",
  github_match: "Checked the GitHub account",
  hacker_news: "Searched Hacker News",
  summary: "Summarised the company",
  company_brief: "Used the company brief",
  check: "Checked every claim",
  approval: "Approved by you",
};

/** True while the agent is working or about to. A run that waits says why, in `problem`. */
export const working = (detail: Detail | undefined) =>
  detail?.status === "making" &&
  (detail.run?.status === "running" || (detail.run?.status === "queued" && !detail.run.problem));

export function checkWords(detail: Detail): string {
  const { checked = 0, invented = 0, removed = 0 } = detail.checks;
  if (detail.made_by === "you") return "This version holds your own changes.";
  const left = removed ? ` · ${removed} left out because your facts do not say it` : "";
  return `${checked} claims checked against your profile facts · ${invented} invented${left}`;
}

function HowItWasBuilt({ detail }: { detail: Detail }) {
  const steps = detail.run?.steps ?? [];
  const { rewrites = 0, tool_calls = detail.run?.tool_calls ?? 0 } = detail.checks;
  return (
    <section
      aria-label="How the agent built it"
      className="flex flex-col gap-3 rounded-[var(--radius-panel)] border border-rule bg-card p-5"
    >
      <h2 className={SECTION}>How the agent built it</h2>
      <ol className="flex flex-col gap-2">
        {steps.map((step, index) => (
          <li key={`${step.name}:${index}`} className="flex gap-2 text-sm">
            <span aria-hidden="true" className={step.ok ? "text-green" : "text-amber"}>
              {step.ok ? "✓" : "!"}
            </span>
            <span className="flex flex-col">
              <span className="font-semibold">{STEPS[step.name] ?? step.name}</span>
              <span className="text-[13px] text-ink-2">
                <span className="sr-only">{step.ok ? "Done. " : "Not done. "}</span>
                {step.summary}
              </span>
            </span>
          </li>
        ))}
        {steps.length === 0 && <li className="text-sm text-ink-3">Nothing recorded yet.</li>}
      </ol>
      <p className="font-mono text-xs text-ink-3">
        {tool_calls} / 6 tool calls · {rewrites} {rewrites === 1 ? "rewrite" : "rewrites"} · ₹0,
        free tier
      </p>
      <p className="text-[13px] text-ink-3">
        Your name, email and phone were removed before any AI call.
      </p>
    </section>
  );
}

function Waiting({ detail, retry, busy }: { detail: Detail; retry: () => void; busy: boolean }) {
  const run = detail.run;
  if (detail.status === "failed") {
    return (
      <ErrorState title="The pack did not finish">
        {run?.problem ?? "Something went wrong. Make it again from the job."}
      </ErrorState>
    );
  }
  if (run?.status === "queued" && run.problem) {
    return (
      <Banner
        tag="Waiting"
        action={
          <Button size="sm" loading={busy} onClick={retry}>
            Retry now
          </Button>
        }
      >
        {run.problem} It is also tried at the next scheduled run.
      </Banner>
    );
  }
  return (
    <p role="status" className="text-ink-2">
      The agent is working. This usually takes under a minute; you can leave this page.
    </p>
  );
}

function PackBody({
  detail,
  actions,
}: {
  detail: Detail<Pack>;
  actions: ReturnType<typeof useDocumentActions>;
}) {
  const stored = detail.body;
  const [pack, setPack] = useState(stored);
  const [from, setFrom] = useState(detail.current);
  // A new version was made, by a rewrite or an undo: show it.
  if (from !== detail.current) {
    setFrom(detail.current);
    setPack(stored);
  }
  const changed = JSON.stringify(pack) !== JSON.stringify(stored);
  const left = blanksIn(
    pack.note,
    ...pack.bullets.map((b) => b.text),
    ...pack.answers.map((a) => a.answer),
  );
  const approved = detail.status === "approved" || detail.status === "sent";
  // On a phone the pack is shown one part at a time.
  const [part, setPart] = useState<Part>("bullets");
  const shownOnPhone = (name: Part) => cn(part !== name && "max-lg:hidden");
  const open = pack.answers.filter((each) => blanksIn(each.answer).length > 0).length;
  const labelOf = (answer: string) =>
    pack.blanks.find((blank) => answer.includes(`[${blank.number}]`))?.label;

  const save = () =>
    actions.run(
      () =>
        calls.saveDocument(detail.id, detail.version, {
          bullets: pack.bullets,
          note: pack.note,
          answers: pack.answers,
        }),
      "Changes saved",
    );

  async function copy() {
    showToast(
      (await copyText(packText(pack)))
        ? "Copied. Paste it into the application page."
        : "It could not be copied. Select the text and copy it by hand.",
    );
  }

  async function applied() {
    await actions.run(() => markApplied(detail.job!.id), "Marked as applied");
  }

  return (
    <div className="flex flex-col gap-7">
      <Segmented
        label="Pack parts"
        className="lg:hidden"
        value={part}
        onChange={setPart}
        options={[
          { value: "bullets", label: "Bullets" },
          { value: "note", label: "Note" },
          { value: "answers", label: open ? `Answers · ${open}` : "Answers" },
        ]}
      />
      <section
        aria-label="Resume bullets"
        className={cn("flex flex-col gap-2.5", shownOnPhone("bullets"))}
      >
        <h2 className={SECTION}>Resume bullets for this job</h2>
        {pack.bullets.map((bullet, index) => (
          <div key={index} className="flex flex-col gap-1 rounded-[10px] border border-rule p-3">
            <Textarea
              aria-label={`Bullet ${index + 1}`}
              rows={2}
              className="min-h-0"
              value={bullet.text}
              onChange={(event) =>
                setPack({
                  ...pack,
                  bullets: pack.bullets.map((each, i) =>
                    i === index ? { ...each, text: event.target.value } : each,
                  ),
                })
              }
            />
            {bullet.facts.length > 0 && (
              <span className="kicker text-[11px]">From your facts {bullet.facts.join(", ")}</span>
            )}
          </div>
        ))}
        {pack.bullets.length === 0 && (
          <p className="text-sm text-ink-2">No line passed the checks. Add your own in Resume.</p>
        )}
      </section>
      <section aria-label="Short note" className={cn("flex flex-col gap-2", shownOnPhone("note"))}>
        <h2 className={SECTION}>
          Short note · {pack.note.split(/\s+/).filter(Boolean).length} words
        </h2>
        <Textarea
          aria-label="Short note"
          rows={5}
          value={pack.note}
          onChange={(event) => setPack({ ...pack, note: event.target.value })}
        />
      </section>
      <section
        aria-label="Screening answers"
        className={cn("flex flex-col gap-3", shownOnPhone("answers"))}
      >
        <h2 className={SECTION}>Screening answers</h2>
        {pack.answers.map((each, index) => {
          const needs = blanksIn(each.answer).length > 0;
          const id = `answer-${index}`;
          return (
            <div
              key={each.question}
              className={cn(
                "flex flex-col gap-1.5 rounded-[10px] border p-3.5",
                needs ? "border-dashed border-red" : "border-rule",
              )}
            >
              <label htmlFor={id} className="text-sm font-semibold">
                {each.question}
              </label>
              <Input
                id={id}
                value={each.answer}
                onChange={(event) =>
                  setPack({
                    ...pack,
                    answers: pack.answers.map((a, i) =>
                      i === index ? { ...a, answer: event.target.value } : a,
                    ),
                  })
                }
              />
              {needs && (
                <span className="text-[13px] text-red-ink">
                  Needs your answer: {labelOf(each.answer) ?? "this"} is not in your profile, so it
                  was left blank instead of guessed.
                </span>
              )}
            </div>
          );
        })}
      </section>
      {detail.checks.removed_lines && detail.checks.removed_lines.length > 0 && (
        <details className="text-sm">
          <summary className="min-h-11 cursor-pointer py-2 font-semibold">
            Lines left out by the checks
          </summary>
          <ul className="flex flex-col gap-2">
            {detail.checks.removed_lines.map((line) => (
              <li key={line.text} className="text-ink-2">
                <s>{line.text}</s> · {line.why}
              </li>
            ))}
          </ul>
        </details>
      )}
      <FormProblem>{actions.problem}</FormProblem>
      {approved ? (
        <section className="flex flex-col gap-3 rounded-[var(--radius-panel)] bg-green-soft p-5">
          <p role="status" className="font-semibold text-green">
            ✓ Approved. Saved to Studio as version {detail.current}.
          </p>
          <div className="flex flex-wrap gap-3">
            {detail.job?.apply_url && (
              <Button asChild variant="primary">
                <a href={detail.job.apply_url} target="_blank" rel="noopener noreferrer">
                  Open the application page ↗
                </a>
              </Button>
            )}
            <Button onClick={() => void copy()}>Copy all answers</Button>
            {detail.job && (
              <Button disabled={actions.busy} onClick={() => void applied()}>
                I applied
              </Button>
            )}
          </div>
          <p className="text-[13px]">
            You submit it yourself. When you do, tap “I applied” and the card moves to Pipeline.
          </p>
        </section>
      ) : null}
      <div className="flex flex-wrap items-center gap-3">
        {changed && (
          <Button variant="ink" loading={actions.busy} onClick={() => void save()}>
            Save changes
          </Button>
        )}
        {!approved && (
          <Button
            variant="primary"
            size="lg"
            disabled={actions.busy || changed || left.length > 0}
            onClick={() =>
              void actions.run(() => calls.approve(detail.id, detail.version), "Pack approved")
            }
          >
            Approve pack
          </Button>
        )}
        <span aria-live="polite" className="text-[13px] text-ink-2">
          {left.length > 0
            ? `Fill ${left.join(", ")} to approve. Export stays locked while any blank is empty.`
            : changed
              ? "Save your changes first."
              : approved
                ? ""
                : "Approving saves the pack. It does not apply for you."}
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-[13px] text-ink-2">Write it again, in a tone:</span>
        <Segmented
          label="Tone"
          value={detail.tone}
          onChange={(tone) => void actions.rewrite(detail.version, tone)}
          options={TONES}
        />
        <button
          type="button"
          className="hit-target ml-auto text-[13px] text-ink-3 underline"
          disabled={actions.busy}
          onClick={() =>
            void actions.run(() => calls.deleteDocument(detail.id, detail.version), "Pack deleted")
          }
        >
          Delete this pack
        </button>
      </div>
    </div>
  );
}

/** The application pack (FR-131 to FR-136). */
export function PackScreen({ id }: { id: string }) {
  const actions = useDocumentActions(id);
  const found = useQuery({
    queryKey: calls.documentKey(id),
    queryFn: () => calls.getDocument<Pack>(id),
    enabled: ID.test(id),
    // While the agent works, look again every few seconds.
    refetchInterval: (query) => (working(query.state.data) ? 2_500 : false),
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  });
  const detail = found.data;
  const back = { label: "Studio", href: "/studio" };
  const missing = !ID.test(id) || (found.error instanceof ApiError && found.error.status === 404);

  if (!detail || missing) {
    return (
      <Screen kicker="Application pack" title="Application pack" back={back}>
        {missing ? (
          <EmptyScreenState content={EMPTY_STATES.pack} />
        ) : found.isError ? (
          <ErrorState onRetry={() => void found.refetch()} />
        ) : (
          <ListSkeleton rows={4} label="Loading the pack" />
        )}
      </Screen>
    );
  }
  const ready = detail.status !== "making" && detail.status !== "failed";
  return (
    <Screen
      kicker={`Application pack · ${ready ? (detail.status === "draft" ? "waiting for you" : "approved") : "being made"}`}
      title={detail.job ? `Your pack for ${detail.job.company}` : detail.title}
      lead={ready ? checkWords(detail) : undefined}
      back={back}
    >
      {detail.job && (
        <Link
          href={`/jobs/${detail.job.id}`}
          className="-mt-4 inline-flex min-h-8 items-center self-start text-sm font-semibold"
        >
          {detail.job.title} · {detail.job.company}
        </Link>
      )}
      {detail.job?.closed && (
        <Banner tag="Job closed">
          This job has closed since the pack was started. Check the company’s page before you spend
          time on it.
        </Banner>
      )}
      {/* Reversed wrapping puts "how it was built" first on a phone; "end" is the top. */}
      <div className="flex flex-wrap-reverse items-end gap-8">
        <div className="min-w-0 flex-[999_1_520px]">
          {ready ? (
            <PackBody detail={detail} actions={actions} />
          ) : (
            <Waiting
              detail={detail}
              busy={actions.busy}
              retry={() =>
                void actions.run(async () => {
                  await calls.retryPack(id);
                  return {};
                }, "Trying again")
              }
            />
          )}
        </div>
        <aside className="min-w-0 flex-[1_1_300px]">
          <HowItWasBuilt detail={detail} />
        </aside>
      </div>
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
    </Screen>
  );
}
