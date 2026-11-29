"use client";

import Link from "next/link";

import { TrustBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FormProblem } from "@/components/ui/form-problem";
import { Kicker } from "@/components/ui/layout";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAction } from "@/lib/useAction";

import { JobCompany, JobPeople } from "./Company";
import { Description } from "./Description";
import { FitSummary } from "./Fit";
import { experienceWords, placeWords, postedWords, salaryWords, sourceWords } from "./format";
import type { JobDetail } from "./types";

/** The desktop side panel of the Jobs list (FR-039). */
export function JobPanel({
  job,
  onSave,
  onAlerts,
  now,
}: {
  job: JobDetail;
  onSave: (saved: boolean) => Promise<void>;
  onAlerts: (on: boolean) => Promise<void>;
  now: Date;
}) {
  const save = useAction(onSave);
  const level = job.trust?.level ?? "check";
  const link = job.apply_url ?? job.url;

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

      <Tabs defaultValue={job.fit.status === "scored" ? "fit" : "description"}>
        <TabsList aria-label="Job details">
          <TabsTrigger value="fit">Why it fits</TabsTrigger>
          <TabsTrigger value="people">People · {job.people.length}</TabsTrigger>
          <TabsTrigger value="company">Company</TabsTrigger>
          <TabsTrigger value="description">Description</TabsTrigger>
        </TabsList>
        <TabsContent value="fit">
          <FitSummary job={job} />
        </TabsContent>
        <TabsContent value="people">
          <JobPeople people={job.people} />
        </TabsContent>
        <TabsContent value="company">
          <JobCompany company={job.company_info} onAlerts={onAlerts} />
        </TabsContent>
        <TabsContent value="description">
          <Description text={job.description} />
        </TabsContent>
      </Tabs>
    </article>
  );
}
