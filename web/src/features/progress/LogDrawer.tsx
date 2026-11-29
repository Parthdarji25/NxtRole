"use client";

import { useState, type FormEvent } from "react";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";

import { OUTCOMES, type Outcome } from "./types";

const MOST_QUESTIONS = 20;
const short = z.string().trim().max(200, "Keep it under 200 characters.");

export const logSchema = z.object({
  company: short.min(1, "Add the company."),
  role: short,
  held_on: z.string().min(1, "Add the date."),
  round: short,
  outcome: z.enum(["waiting", "upcoming", "cleared", "rejected"]),
  questions: z
    .string()
    .transform((text) =>
      text
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean),
    )
    .pipe(
      z
        .array(z.string().max(500, "Keep each question under 500 characters."))
        .min(1, "Add at least one question.")
        .max(MOST_QUESTIONS, `Log at most ${MOST_QUESTIONS} questions at a time.`),
    ),
  feedback: z.string().trim().max(4_000, "Keep it under 4,000 characters."),
});

export type NewLog = z.output<typeof logSchema>;
type Values = z.input<typeof logSchema>;

/** Today's date in India, as a date box wants it. */
export const todayInIndia = (now = new Date()) =>
  new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(now);

/** "Log an interview" (FR-124). */
export function LogForm({
  busy,
  problem,
  onSave,
}: {
  busy: boolean;
  problem: string | null;
  onSave: (log: NewLog) => void;
}) {
  const [values, setValues] = useState<Values>({
    company: "",
    role: "",
    held_on: todayInIndia(),
    round: "",
    outcome: "waiting",
    questions: "",
    feedback: "",
  });
  const [errors, setErrors] = useState<Partial<Record<keyof Values, string>>>({});
  const set = (name: keyof Values) => (event: { target: { value: string } }) =>
    setValues((now) => ({ ...now, [name]: event.target.value }));

  function save(event: FormEvent) {
    event.preventDefault();
    const checked = logSchema.safeParse(values);
    if (!checked.success) {
      const found: Partial<Record<keyof Values, string>> = {};
      for (const issue of checked.error.issues) {
        found[issue.path[0] as keyof Values] ??= issue.message;
      }
      setErrors(found);
      return;
    }
    setErrors({});
    onSave(checked.data);
  }

  return (
    <form onSubmit={save} noValidate className="flex flex-col gap-3.5">
      <p className="text-sm text-ink-2">
        Write it down while it’s fresh. NxtRole drafts a better answer for each question.
      </p>
      <Field label="Company" error={errors.company}>
        {(control) => <Input {...control} value={values.company} onChange={set("company")} />}
      </Field>
      <Field label="Role" error={errors.role}>
        {(control) => <Input {...control} value={values.role} onChange={set("role")} />}
      </Field>
      <Field label="Date" error={errors.held_on}>
        {(control) => (
          <Input
            {...control}
            type="date"
            max={todayInIndia()}
            value={values.held_on}
            onChange={set("held_on")}
          />
        )}
      </Field>
      <Field label="Round" hint="For example: Technical round 1" error={errors.round}>
        {(control) => <Input {...control} value={values.round} onChange={set("round")} />}
      </Field>
      <Field label="How did it go?">
        {(control) => (
          <Select
            {...control}
            className="w-full"
            value={values.outcome}
            onChange={(event) =>
              setValues((now) => ({ ...now, outcome: event.target.value as Outcome }))
            }
          >
            {Object.entries(OUTCOMES).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Questions they asked (one per line)" error={errors.questions}>
        {(control) => (
          <Textarea {...control} rows={6} value={values.questions} onChange={set("questions")} />
        )}
      </Field>
      <Field label="What they said about you (optional)" error={errors.feedback}>
        {(control) => (
          <Textarea
            {...control}
            rows={3}
            placeholder="Any feedback from the interviewer or recruiter"
            value={values.feedback}
            onChange={set("feedback")}
          />
        )}
      </Field>
      <FormProblem>{problem}</FormProblem>
      <Button type="submit" variant="primary" size="lg" loading={busy}>
        Save and draft answers
      </Button>
    </form>
  );
}
