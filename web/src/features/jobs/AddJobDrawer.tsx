"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { ApiError } from "@/lib/http";
import { reasonFor, useAction } from "@/lib/useAction";

import type { JobFields } from "./types";

export type NewJob = JobFields & { link: string | null; add_anyway: boolean };

const short = z.string().trim().max(200, "Use 200 characters or fewer.");
const schema = z.object({
  title: z.string().trim().min(2, "Add the job title.").max(200, "Use 200 characters or fewer."),
  company: z.string().trim().min(2, "Add the company.").max(120, "Use 120 characters or fewer."),
  location: short,
  pay: short,
  experience: short,
  description: z.string().max(20_000, "That description is too long."),
});

const NO_FIELDS: JobFields = {
  title: "",
  company: "",
  location: "",
  pay: "",
  experience: "",
  description: "",
};

const FIELDS = [
  { name: "title", label: "Job title", placeholder: "For example: Frontend Developer" },
  { name: "company", label: "Company", placeholder: "Who is hiring" },
  { name: "location", label: "Location (optional)", placeholder: "For example: Pune, hybrid" },
  { name: "pay", label: "Salary (optional)", placeholder: "For example: ₹15–20 L" },
  { name: "experience", label: "Experience (optional)", placeholder: "For example: 2–4 yrs" },
] as const;

function Details({
  start,
  link,
  filledFrom,
  onSave,
  onBack,
}: {
  start: JobFields;
  link: string | null;
  filledFrom: string | null;
  onSave: (job: NewJob) => Promise<void>;
  onBack: () => void;
}) {
  // The job NxtRole already has, when saving would repeat it.
  const [existing, setExisting] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<JobFields>({ resolver: zodResolver(schema), defaultValues: start });
  const action = useAction(async (job: NewJob) => {
    try {
      await onSave(job);
    } catch (error) {
      if (error instanceof ApiError && error.code === "duplicate_found") {
        setExisting(error.problem.job_id ?? null);
        return;
      }
      throw error;
    }
  });
  const save = (anyway: boolean) =>
    handleSubmit((fields) => action.run({ ...fields, link, add_anyway: anyway }))();

  return (
    <form
      noValidate
      aria-label="Job details"
      className="flex flex-col gap-3.5"
      onSubmit={(event) => {
        event.preventDefault();
        void save(false);
      }}
    >
      {filledFrom && (
        <p role="status" className="rounded-[10px] bg-green-soft px-3.5 py-3 text-sm text-green">
          Filled in from {filledFrom}. Check it and fix anything that’s off.
        </p>
      )}
      {FIELDS.map((field) => (
        <Field key={field.name} label={field.label} error={errors[field.name]?.message}>
          {(control) => (
            <Input {...control} {...register(field.name)} placeholder={field.placeholder} />
          )}
        </Field>
      ))}
      <Field
        label="Job description (optional)"
        hint="Paste the text of the post, so the trust check has something to read."
        error={errors.description?.message}
      >
        {(control) => <Textarea {...control} {...register("description")} rows={6} />}
      </Field>
      <FormProblem>{action.problem}</FormProblem>
      {existing ? (
        <div role="alert" className="flex flex-col gap-2.5 rounded-[10px] bg-amber-soft p-3.5">
          <span className="text-sm">NxtRole already has this job.</span>
          <span className="flex flex-wrap gap-2">
            <Button asChild size="sm">
              <Link href={`/jobs/${existing}`}>Open it</Link>
            </Button>
            <Button size="sm" loading={action.busy} onClick={() => void save(true)}>
              Add it anyway
            </Button>
          </span>
        </div>
      ) : null}
      <div className="flex flex-wrap items-center gap-3 pt-1">
        <Button type="submit" variant="primary" loading={action.busy}>
          Save job
        </Button>
        <Button variant="text" onClick={onBack}>
          <span aria-hidden="true">←</span> Back
        </Button>
      </div>
    </form>
  );
}

type Step =
  | { name: "link" }
  | { name: "form"; fields: JobFields; link: string | null; filledFrom: string | null };

/** The two steps of "Add a job": paste a link, then check the details (FR-045 to FR-047). */
export function AddJobSteps({
  onRead,
  onSave,
}: {
  onRead: (url: string) => Promise<{ fields: JobFields; filled_from: string }>;
  onSave: (job: NewJob) => Promise<void>;
}) {
  const [step, setStep] = useState<Step>({ name: "link" });
  const [url, setUrl] = useState("");
  const [badLink, setBadLink] = useState(false);
  const [unread, setUnread] = useState<string | null>(null);
  const read = useAction(async () => {
    setUnread(null);
    try {
      const found = await onRead(url.trim());
      setStep({
        name: "form",
        fields: found.fields,
        link: url.trim(),
        filledFrom: found.filled_from,
      });
    } catch (error) {
      if (error instanceof ApiError && error.code === "invalid_url") setBadLink(true);
      else setUnread(reasonFor(error));
    }
  });

  if (step.name === "form") {
    return (
      <>
        <p className="kicker">Step 2 of 2 · check the details</p>
        <Details
          start={step.fields}
          link={step.link}
          filledFrom={step.filledFrom}
          onSave={onSave}
          onBack={() => setStep({ name: "link" })}
        />
      </>
    );
  }

  const byHand = (keepLink: boolean) =>
    setStep({
      name: "form",
      fields: NO_FIELDS,
      // Only a link that could be opened is kept with the job.
      link: keepLink && url.trim().startsWith("https://") ? url.trim() : null,
      filledFrom: null,
    });

  return (
    <>
      <p className="kicker">Step 1 of 2 · where is it posted?</p>
      <form
        noValidate
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (!url.trim().startsWith("https://")) {
            setBadLink(true);
            return;
          }
          void read.run();
        }}
      >
        <Field
          label="Paste the job link"
          error={
            badLink ? "That doesn’t look like a link. It should start with https://" : undefined
          }
          hint="A public careers page or job board link, such as a company’s Greenhouse, Lever or Ashby page. NxtRole reads it and fills in the details for you to check."
        >
          {(control) => (
            <Input
              {...control}
              type="url"
              value={url}
              placeholder="https://"
              onChange={(event) => {
                setUrl(event.target.value);
                setBadLink(false);
                setUnread(null);
              }}
            />
          )}
        </Field>
        {unread && (
          <div role="alert" className="flex flex-col gap-2 rounded-[10px] bg-red-soft p-3.5">
            <span className="text-sm text-red-ink">{unread}</span>
            <Button size="sm" className="self-start" onClick={() => byHand(true)}>
              Fill in the details by hand
            </Button>
          </div>
        )}
        <FormProblem>{read.problem}</FormProblem>
        <Button type="submit" variant="primary" loading={read.busy}>
          Get details
        </Button>
        <Button
          variant="text"
          className="self-start px-0 font-semibold text-blue"
          onClick={() => byHand(false)}
        >
          No link? Fill it in by hand
        </Button>
      </form>
    </>
  );
}

export function AddJobDrawer({
  open,
  onOpenChange,
  ...steps
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRead: (url: string) => Promise<{ fields: JobFields; filled_from: string }>;
  onSave: (job: NewJob) => Promise<void>;
}) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent title="Add a job">
        <AddJobSteps {...steps} />
      </SheetContent>
    </Sheet>
  );
}
