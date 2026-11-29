"use client";

import { useState, type FormEvent } from "react";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";

import { LAKH } from "./money";
import type { Offer, WorkMode } from "./types";

/** A hundred crore rupees, in lakh: more is a typing mistake. */
const MOST_LAKH = 10_000;

const lakhs = z
  .string()
  .trim()
  .refine((value) => value === "" || /^\d+(\.\d{1,2})?$/.test(value), "Use a number such as 19.5.")
  .refine((value) => Number(value || 0) <= MOST_LAKH, "That is too large. Write it in lakh.");

export const offerSchema = z.object({
  fixed: lakhs.refine((value) => Number(value) > 0, "Add the fixed pay."),
  variable: lakhs,
  bonus: lakhs,
  joining_bonus: lakhs,
  joining_date: z.string(),
  reply_by: z.string().min(1, "Add the reply-by date."),
  work_mode: z.enum(["", "office", "hybrid", "remote"]),
  location: z.string().trim().max(200, "Keep it under 200 characters."),
  notice_days: z
    .string()
    .trim()
    .refine(
      (value) => value === "" || (/^\d+$/.test(value) && Number(value) <= 365),
      "Use days, 0 to 365.",
    ),
  notice_buyout: z.string().trim().max(200, "Keep it under 200 characters."),
});

type Values = z.input<typeof offerSchema>;

const inLakh = (rupees: number | undefined) => (rupees ? String(rupees / LAKH) : "");
const toRupees = (value: string) => Math.round(Number(value || 0) * LAKH);

export function toOffer(values: z.output<typeof offerSchema>): Offer {
  return {
    fixed: toRupees(values.fixed),
    variable: toRupees(values.variable),
    bonus: toRupees(values.bonus),
    joining_bonus: toRupees(values.joining_bonus),
    joining_date: values.joining_date || null,
    reply_by: values.reply_by,
    location: values.location,
    work_mode: values.work_mode,
    notice_days: values.notice_days === "" ? null : Number(values.notice_days),
    notice_buyout: values.notice_buyout,
  };
}

type TextField = {
  name: keyof Values;
  label: string;
  hint?: string;
  type?: string;
  mode?: "decimal" | "numeric";
};

const TEXT: TextField[] = [
  {
    name: "fixed",
    label: "Fixed (₹ lakh a year)",
    hint: "For example 20 or 19.5",
    mode: "decimal",
  },
  { name: "variable", label: "Variable (₹ lakh a year)", mode: "decimal" },
  { name: "bonus", label: "Other bonus (₹ lakh a year)", mode: "decimal" },
  { name: "joining_bonus", label: "Joining bonus (₹ lakh, once)", mode: "decimal" },
  { name: "joining_date", label: "Joining date", type: "date" },
  { name: "reply_by", label: "Reply by", type: "date" },
  { name: "location", label: "Location" },
  { name: "notice_days", label: "Notice period there (days)", mode: "numeric" },
  { name: "notice_buyout", label: "Notice buyout", hint: "For example: yes, up to 30 days" },
];

/** "Record the offer" (FR-105, FR-114): fixed pay and the reply-by date are needed. */
export function OfferForm({
  offer,
  busy,
  problem,
  onSave,
  onBack,
}: {
  /** The offer being corrected; none for a new one. */
  offer: Offer | null;
  busy: boolean;
  problem: string | null;
  onSave: (offer: Offer) => void;
  onBack: () => void;
}) {
  const [values, setValues] = useState<Values>(() => ({
    fixed: inLakh(offer?.fixed),
    variable: inLakh(offer?.variable),
    bonus: inLakh(offer?.bonus),
    joining_bonus: inLakh(offer?.joining_bonus),
    joining_date: offer?.joining_date ?? "",
    reply_by: offer?.reply_by ?? "",
    work_mode: offer?.work_mode ?? "",
    location: offer?.location ?? "",
    notice_days: offer?.notice_days?.toString() ?? "",
    notice_buyout: offer?.notice_buyout ?? "",
  }));
  const [errors, setErrors] = useState<Partial<Record<keyof Values, string>>>({});
  const set = (name: keyof Values) => (event: { target: { value: string } }) =>
    setValues((now) => ({ ...now, [name]: event.target.value }));

  function save(event: FormEvent) {
    event.preventDefault();
    const checked = offerSchema.safeParse(values);
    if (!checked.success) {
      const found: Partial<Record<keyof Values, string>> = {};
      for (const issue of checked.error.issues) {
        found[issue.path[0] as keyof Values] ??= issue.message;
      }
      setErrors(found);
      return;
    }
    setErrors({});
    onSave(toOffer(checked.data));
  }

  return (
    <form onSubmit={save} noValidate className="flex animate-fade-in flex-col gap-3">
      <h3 className="heading text-[26px]">{offer ? "Change the offer" : "Record the offer"}</h3>
      {TEXT.map((field) => (
        <Field key={field.name} label={field.label} hint={field.hint} error={errors[field.name]}>
          {(control) => (
            <Input
              {...control}
              type={field.type ?? "text"}
              inputMode={field.mode}
              value={values[field.name]}
              onChange={set(field.name)}
            />
          )}
        </Field>
      ))}
      <Field label="Work mode">
        {(control) => (
          <Select
            {...control}
            className="w-full"
            value={values.work_mode}
            onChange={(event) =>
              setValues((now) => ({ ...now, work_mode: event.target.value as WorkMode }))
            }
          >
            <option value="">Not said</option>
            <option value="office">Office</option>
            <option value="hybrid">Hybrid</option>
            <option value="remote">Remote</option>
          </Select>
        )}
      </Field>
      <FormProblem>{problem}</FormProblem>
      <div className="flex gap-3">
        <Button type="submit" variant="primary" loading={busy}>
          Save offer
        </Button>
        <Button onClick={onBack}>Back</Button>
      </div>
    </form>
  );
}
