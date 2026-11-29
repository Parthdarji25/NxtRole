"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/field";
import { Segmented } from "@/components/ui/segmented";

import type { ResumeBody, Template } from "./types";

const TEMPLATES: { value: Template; label: string }[] = [
  { value: "classic", label: "Classic" },
  { value: "compact", label: "Compact" },
  { value: "modern", label: "Modern" },
];

/** One line each, so that a list can be edited as text. */
export const lines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

function LinesField({
  label,
  value,
  onChange,
  hint = "One per line",
}: {
  label: string;
  value: string[];
  onChange: (value: string[]) => void;
  hint?: string;
}) {
  const [text, setText] = useState(value.join("\n"));
  return (
    <Field label={label} hint={hint}>
      {(control) => (
        <Textarea
          {...control}
          rows={Math.max(3, value.length + 1)}
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            onChange(lines(event.target.value));
          }}
        />
      )}
    </Field>
  );
}

/** Editing the resume's own words. Only what is true belongs here. */
export function ResumeEditor({
  body,
  onChange,
}: {
  body: ResumeBody;
  onChange: (body: ResumeBody) => void;
}) {
  const [skill, setSkill] = useState("");
  const job = (index: number, change: Partial<ResumeBody["experience"][number]>) =>
    onChange({
      ...body,
      experience: body.experience.map((each, i) => (i === index ? { ...each, ...change } : each)),
    });
  function addSkill() {
    const name = skill.trim();
    if (name && !body.skills.some((s) => s.toLowerCase() === name.toLowerCase())) {
      onChange({ ...body, skills: [...body.skills, name] });
    }
    setSkill("");
  }
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1.5">
        <span className="text-[13px] font-semibold">
          Template · all single-column and readable by hiring software
        </span>
        <Segmented
          label="Template"
          className="self-start"
          value={body.template}
          onChange={(template) => onChange({ ...body, template })}
          options={TEMPLATES}
        />
      </div>
      <Field label="Headline">
        {(control) => (
          <Input
            {...control}
            maxLength={200}
            value={body.headline}
            onChange={(event) => onChange({ ...body, headline: event.target.value })}
          />
        )}
      </Field>
      <Field label="Summary">
        {(control) => (
          <Textarea
            {...control}
            rows={3}
            maxLength={900}
            value={body.summary}
            onChange={(event) => onChange({ ...body, summary: event.target.value })}
          />
        )}
      </Field>
      {body.experience.map((each, index) => (
        <fieldset key={index} className="flex flex-col gap-3 border-t border-rule pt-3">
          <legend className="kicker">Role {index + 1}</legend>
          <Field label="Title">
            {(control) => (
              <Input
                {...control}
                value={each.title}
                onChange={(event) => job(index, { title: event.target.value })}
              />
            )}
          </Field>
          <Field label="Company">
            {(control) => (
              <Input
                {...control}
                value={each.company}
                onChange={(event) => job(index, { company: event.target.value })}
              />
            )}
          </Field>
          <Field label="Dates" hint="For example: Jan 2024 - Present">
            {(control) => (
              <Input
                {...control}
                value={each.dates}
                onChange={(event) => job(index, { dates: event.target.value })}
              />
            )}
          </Field>
          <LinesField
            label={`What you did as ${each.title || "this role"}`}
            value={each.bullets}
            onChange={(bullets) => job(index, { bullets })}
          />
          <button
            type="button"
            className="hit-target self-start text-[13px] text-ink-3 underline"
            onClick={() =>
              onChange({ ...body, experience: body.experience.filter((_, i) => i !== index) })
            }
          >
            Remove role {index + 1}
          </button>
        </fieldset>
      ))}
      <Button
        className="self-start"
        onClick={() =>
          onChange({
            ...body,
            experience: [...body.experience, { title: "", company: "", dates: "", bullets: [] }],
          })
        }
      >
        + Add a role
      </Button>
      <section aria-label="Skills" className="flex flex-col gap-2">
        <span className="text-[13px] font-semibold">Skills</span>
        <ul className="flex flex-wrap gap-2">
          {body.skills.map((name) => (
            <li key={name}>
              <button
                type="button"
                aria-label={`Remove ${name}`}
                className="hit-target inline-flex min-h-9 items-center gap-1.5 rounded-full border border-rule-2 px-3 text-[13px]"
                onClick={() => onChange({ ...body, skills: body.skills.filter((s) => s !== name) })}
              >
                {name} <span aria-hidden="true">×</span>
              </button>
            </li>
          ))}
        </ul>
        <div className="flex gap-2">
          <Input
            aria-label="Add a skill you really have"
            placeholder="Add a skill you really have"
            maxLength={200}
            value={skill}
            onChange={(event) => setSkill(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                addSkill();
              }
            }}
          />
          <Button onClick={addSkill}>Add</Button>
        </div>
      </section>
      <LinesField
        label="Projects"
        value={body.projects}
        onChange={(projects) => onChange({ ...body, projects })}
      />
      <LinesField
        label="Education"
        value={body.education}
        onChange={(education) => onChange({ ...body, education })}
      />
      <LinesField
        label="Certifications"
        value={body.certifications}
        onChange={(certifications) => onChange({ ...body, certifications })}
      />
    </div>
  );
}
