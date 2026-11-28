"use client";

import Link from "next/link";

import { TrustBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FormProblem } from "@/components/ui/form-problem";
import { Kicker } from "@/components/ui/layout";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAction } from "@/lib/useAction";

import { Description } from "./Description";
import { experienceWords, placeWords, postedWords, salaryWords, sourceWords } from "./format";
import type { JobDetail } from "./types";

/** The desktop side panel of the Jobs list (FR-039). */
export function JobPanel({
  job,
  onSave,
  now,
}: {
  job: JobDetail;
  onSave: (saved: boolean) => Promise<void>;
  now: Date;
}) {
  const save = useAction(onSave);
  const level = job.trust?.level ?? "check";
  const link = job.apply_url ?? job.url;
  const company = job.company_info;

  return (
    <article aria-label={job.title} className="flex flex-col gap-5">
      <div className="flex flex-col gap-2">
        <Kicker>
          {job.company} · {postedWords(job, now)}
        </Kicker>
        <h2 className="heading text-[36px] leading-[1.05] break-words">{job.title}</h2>
        <p className="text-ink-2">
          {placeWords(job)} · {salaryWords(job)} · {experienceWords(job)}
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        {link && level !== "risky" && (
          <Button asChild variant="primary">
            <a href={link} target="_blank" rel="noopener noreferrer">
              {job.added_by_you ? "Open the posting" : "Open the official page"}{" "}
              <span aria-hidden="true">↗</span>
            </a>
          </Button>
        )}
        <Button
          loading={save.busy}
          aria-pressed={job.state.saved}
          onClick={() => void save.run(!job.state.saved)}
        >
          {job.state.saved ? "✓ Saved" : "Save"}
        </Button>
        <Link href={`/jobs/${job.id}`} className="text-sm font-semibold">
          Trust check and more →
        </Link>
      </div>
      <FormProblem>{save.problem}</FormProblem>

      <div className="flex flex-wrap items-center gap-2.5">
        <TrustBadge level={level} />
        <span className="text-sm text-ink-2">{job.trust?.reason}</span>
      </div>
      <p className="text-[13px] text-ink-3">Source: {sourceWords(job)}</p>

      <Tabs defaultValue="description">
        <TabsList aria-label="Job details">
          <TabsTrigger value="fit">Why it fits</TabsTrigger>
          <TabsTrigger value="company">Company</TabsTrigger>
          <TabsTrigger value="description">Description</TabsTrigger>
        </TabsList>
        <TabsContent value="fit">
          <p className="text-ink-3">
            Not scored yet. Match scores with quoted reasons arrive in a later update.
          </p>
        </TabsContent>
        <TabsContent value="company" className="flex flex-col gap-2 text-sm">
          <p className="font-semibold">{company.name}</p>
          <p className="text-ink-2">
            {company.feed_kind && company.open_jobs !== null
              ? `${company.open_jobs} jobs in India or open to it at the last check.`
              : "No public job feed is read for this company."}
          </p>
          <p className="text-ink-2">
            {company.watch_id ? "You watch this company." : "You do not watch this company."}
          </p>
          <Link href="/settings/sources" className="font-semibold">
            Watched companies →
          </Link>
        </TabsContent>
        <TabsContent value="description">
          <Description text={job.description} />
        </TabsContent>
      </Tabs>
    </article>
  );
}
