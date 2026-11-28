"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { Banner, EmptyState, ErrorState, ListSkeleton } from "@/components/states/states";
import { EmptyScreenState } from "@/components/states/EmptyScreenState";
import { TrustBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/field";
import { EMPTY_STATES, QUIET_EMPTY } from "@/content/emptyStates";
import type { Watch } from "@/features/companies/types";
import { shortDateTime } from "@/lib/dates";
import { cn } from "@/lib/cn";

import { ageWords, placeWords, salaryWords, sourceWords } from "./format";
import { ScoreMark } from "./Fit";
import type { Filters, JobItem, JobList, SourceHealth } from "./types";

export type JobsState =
  | { status: "loading" }
  | { status: "error"; message: string; retry: () => void }
  | { status: "ready"; list: JobList };

const SEGMENTS = [
  { value: "all", label: "All jobs" },
  { value: "saved", label: "Saved" },
  { value: "companies", label: "Companies" },
] as const;

const REASON_COLOUR = { high: "text-green", check: "text-amber", risky: "text-red-ink" } as const;

function RowText({ job, now }: { job: JobItem; now: Date }) {
  return (
    <>
      <span className="flex w-full items-start justify-between gap-2.5">
        <span className="heading text-[21px] leading-[1.15] break-words">{job.title}</span>
        <span className="flex shrink-0 flex-col items-end gap-1">
          <ScoreMark job={job} />
          {job.trust && <TrustBadge level={job.trust.level} />}
        </span>
      </span>
      <span className="text-[13px] text-ink-2">
        {job.company} · {placeWords(job)} · {salaryWords(job)}
      </span>
      <span className="flex w-full flex-wrap items-baseline justify-between gap-x-2.5">
        <span
          className={cn(
            "text-xs font-semibold",
            job.closed_at ? "text-ink-3" : REASON_COLOUR[job.trust?.level ?? "check"],
          )}
        >
          {job.closed_at ? "Closed" : job.trust?.reason}
        </span>
        <span className="text-xs text-ink-3">
          {sourceWords(job)} · {ageWords(job.posted_at ?? job.first_seen_at, now)}
        </span>
      </span>
    </>
  );
}

const ROW = "flex w-full flex-col items-start gap-1 border-b border-rule py-4 text-left text-ink";

function Row({
  job,
  now,
  selected,
  onSelect,
}: {
  job: JobItem;
  now: Date;
  selected: boolean;
  onSelect: (id: string) => void;
}) {
  return (
    <li>
      {/* Desktop shows the job beside the list; a phone opens its page. */}
      <button
        type="button"
        aria-current={selected || undefined}
        onClick={() => onSelect(job.id)}
        className={cn(
          ROW,
          "px-5 max-lg:hidden hover:bg-card",
          selected && "bg-card shadow-[inset_3px_0_0_var(--blue)]",
        )}
      >
        <RowText job={job} now={now} />
      </button>
      <Link href={`/jobs/${job.id}`} className={cn(ROW, "no-underline lg:hidden")}>
        <RowText job={job} now={now} />
      </Link>
    </li>
  );
}

function hiddenWords(list: JobList, filters: Filters): string {
  const { older, set_aside: aside, by_safety: safety, by_rules: rules } = list.hidden;
  const parts = [];
  if (older > 0 && filters.postedWithin) {
    const period = filters.postedWithin === 1 ? "24 hours" : `${filters.postedWithin} days`;
    parts.push(`${older} older than ${period}`);
  }
  if (rules > 0) parts.push(`${rules} hidden by your rules`);
  if (safety > 0) parts.push(`${safety} hidden by your safety rules`);
  if (aside > 0) parts.push(`${aside} set aside by you`);
  return parts.join(", ");
}

function Choice({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex items-center gap-2">
      {label}
      {children}
    </label>
  );
}

function FilterBar({
  filters,
  onFilters,
  hidden,
  review,
}: {
  filters: Filters;
  onFilters: (filters: Filters) => void;
  hidden: string;
  /** Where the hidden jobs can be looked at. */
  review: string;
}) {
  const set = (part: Partial<Filters>) => onFilters({ ...filters, ...part });
  return (
    <div className="flex flex-wrap items-center gap-x-[18px] gap-y-2 text-sm text-ink-2">
      <Choice label="Sort">
        <Select
          value={filters.sort}
          onChange={(event) => set({ sort: event.target.value as Filters["sort"] })}
        >
          <option value="match">Best match</option>
          <option value="newest">Newest</option>
          <option value="salary">Salary</option>
        </Select>
      </Choice>
      <Choice label="Match">
        <Select
          value={filters.minScore ?? ""}
          onChange={(event) =>
            set({
              minScore: event.target.value
                ? (Number(event.target.value) as Filters["minScore"])
                : null,
            })
          }
        >
          <option value="">Any</option>
          <option value="80">80% +</option>
          <option value="90">90% +</option>
        </Select>
      </Choice>
      {filters.segment === "all" && (
        <Choice label="Posted">
          <Select
            value={filters.postedWithin ?? ""}
            onChange={(event) =>
              set({
                postedWithin: event.target.value
                  ? (Number(event.target.value) as Filters["postedWithin"])
                  : null,
              })
            }
          >
            <option value="30">Last 30 days</option>
            <option value="7">Last 7 days</option>
            <option value="3">Last 3 days</option>
            <option value="1">Last 24 hours</option>
            <option value="">Any time</option>
          </Select>
        </Choice>
      )}
      <label className="flex min-h-11 cursor-pointer items-center gap-2">
        <input
          type="checkbox"
          checked={filters.remoteOnly}
          onChange={(event) => set({ remoteOnly: event.target.checked })}
          className="size-4 accent-[var(--blue)]"
        />
        Remote only
      </label>
      {hidden && (
        <span className="text-[13px] text-ink-3 md:ml-auto">
          {hidden} ·{" "}
          <Link href={review} className="underline">
            review
          </Link>
        </span>
      )}
    </div>
  );
}

function Companies({
  watches,
  chosen,
  onChoose,
}: {
  watches: Watch[];
  chosen: string | null;
  onChoose: (companyId: string) => void;
}) {
  if (watches.length === 0) return <EmptyScreenState content={EMPTY_STATES.jobs} />;
  return (
    <ul className="border-t border-rule">
      {watches.map((watch) => (
        <li key={watch.id} className="border-b border-rule">
          <button
            type="button"
            aria-pressed={chosen === watch.company_id}
            onClick={() => onChoose(watch.company_id)}
            className="flex w-full flex-wrap items-baseline justify-between gap-2 py-4 text-left"
          >
            <span className="heading text-[21px]">{watch.name}</span>
            <span className="font-mono text-xs text-ink-2">
              {watch.open_jobs === null ? "No job feed" : `${watch.open_jobs} open`}
              {watch.new_today > 0 && ` · ${watch.new_today} new today`}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** The Jobs screen (FR-036 to FR-038, FR-050). */
export function JobsView({
  state,
  filters,
  onFilters,
  watches,
  paused,
  onRetrySource,
  selected,
  onSelect,
  onChooseCompany,
  company,
  onAdd,
  onMore,
  loadingMore = false,
  panel,
  now,
}: {
  state: JobsState;
  filters: Filters;
  onFilters: (filters: Filters) => void;
  watches: Watch[];
  /** Sources that failed at their last run. */
  paused: SourceHealth[];
  onRetrySource: (id: string) => void;
  selected: string | null;
  onSelect: (id: string) => void;
  onChooseCompany: (companyId: string | null) => void;
  /** The company whose jobs are listed in the Companies segment. */
  company: string | null;
  onAdd: () => void;
  onMore: () => void;
  loadingMore?: boolean;
  /** The chosen job, shown beside the list on desktop. */
  panel: ReactNode;
  now: Date;
}) {
  const counts = state.status === "ready" ? state.list.counts : null;
  const byRules = state.status === "ready" && state.list.hidden.by_rules > 0;
  const bySafety = state.status === "ready" && state.list.hidden.by_safety > 0;
  const review = byRules && !bySafety ? "/settings/sources" : "/settings?section=safety";
  const listing = filters.segment !== "companies" || company !== null;

  function body() {
    if (state.status === "loading") return <ListSkeleton rows={4} label="Loading jobs" />;
    if (state.status === "error") {
      return <ErrorState onRetry={state.retry}>{state.message}</ErrorState>;
    }
    const { list } = state;
    if (list.items.length === 0 && list.outside_rules.length === 0) {
      const hidden = hiddenWords(list, filters);
      if (filters.segment === "saved") {
        return <EmptyState title="Nothing saved yet">Save a job and it stays here.</EmptyState>;
      }
      if (watches.length === 0 && !hidden) {
        return <EmptyScreenState content={EMPTY_STATES.jobs} />;
      }
      return (
        <EmptyState title={QUIET_EMPTY.filteredJobs}>
          {hidden ? `${hidden}.` : "No open jobs from your companies right now."}
        </EmptyState>
      );
    }
    return (
      <div className="flex items-stretch overflow-hidden lg:rounded-[var(--radius-panel)] lg:border lg:border-rule">
        <div className="w-full min-w-0 lg:max-h-[720px] lg:w-[420px] lg:shrink-0 lg:overflow-y-auto lg:border-r lg:border-rule">
          {list.items.length === 0 && (
            <p className="border-b border-rule py-4 text-sm text-ink-3 lg:px-5">
              {QUIET_EMPTY.filteredJobs}
            </p>
          )}
          <ul aria-label="Jobs">
            {list.items.map((job) => (
              <Row
                key={job.id}
                job={job}
                now={now}
                selected={job.id === selected}
                onSelect={onSelect}
              />
            ))}
          </ul>
          {list.next_cursor && (
            <div className="p-4">
              <Button loading={loadingMore} onClick={onMore} className="w-full">
                Show more
              </Button>
            </div>
          )}
          {list.outside_rules.length > 0 && (
            <section aria-labelledby="outside-title">
              <h2 id="outside-title" className="kicker border-b border-rule pt-5 pb-2 lg:px-5">
                Outside your rules
              </h2>
              <ul aria-label="Outside your rules">
                {list.outside_rules.map((job) => (
                  <Row
                    key={job.id}
                    job={job}
                    now={now}
                    selected={job.id === selected}
                    onSelect={onSelect}
                  />
                ))}
              </ul>
            </section>
          )}
        </div>
        <section className="min-w-0 flex-1 bg-card px-8 py-7 max-lg:hidden">{panel}</section>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <header className="flex flex-wrap items-end justify-between gap-4 md:border-b-2 md:border-ink md:pb-4">
        <h1 className="heading text-[40px] md:text-[52px] md:leading-none">Jobs</h1>
        {/* Phones put the button beside the title, as their mock does. */}
        <Button variant="ink" onClick={onAdd} className="md:order-2">
          + Add a job
        </Button>
        <div
          role="group"
          aria-label="Jobs view"
          className="order-last flex w-full gap-[22px] md:order-1 md:ml-auto md:w-auto md:mr-3"
        >
          {SEGMENTS.map((segment) => (
            <button
              key={segment.value}
              type="button"
              aria-pressed={filters.segment === segment.value}
              onClick={() => {
                onChooseCompany(null);
                onFilters({ ...filters, segment: segment.value });
              }}
              className={cn(
                "min-h-11 border-b-2 border-transparent font-semibold text-ink-3",
                filters.segment === segment.value && "border-blue text-ink",
              )}
            >
              {segment.label}{" "}
              {counts && (
                <span className="font-mono text-xs font-normal">{counts[segment.value]}</span>
              )}
            </button>
          ))}
        </div>
      </header>

      {listing && (
        <FilterBar
          filters={filters}
          onFilters={onFilters}
          hidden={state.status === "ready" ? hiddenWords(state.list, filters) : ""}
          review={review}
        />
      )}

      {paused.map((source) => (
        <Banner
          key={source.id}
          tag="Source paused"
          action={
            <Button size="sm" onClick={() => onRetrySource(source.id)}>
              Retry now
            </Button>
          }
        >
          {source.name}: {source.problem} Your other sources keep working.
          {source.next_retry_at &&
            ` Next try after ${shortDateTime(new Date(source.next_retry_at))}.`}
        </Banner>
      ))}

      {filters.segment === "companies" && company === null ? (
        <Companies watches={watches} chosen={company} onChoose={onChooseCompany} />
      ) : (
        <>
          {filters.segment === "companies" && (
            <Button variant="text" className="self-start" onClick={() => onChooseCompany(null)}>
              ‹ All companies
            </Button>
          )}
          {body()}
        </>
      )}
    </div>
  );
}
