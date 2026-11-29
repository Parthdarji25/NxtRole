"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";

import { clockTime, inIndia } from "./time";
import { ROUND_KINDS, ZONES, type Round } from "./types";

export type RoundValues = { kind: string; date: string; time: string; tz: string };

/** "15:00" as people read it, to start a reschedule from. */
function readable(time: string): string {
  const [hour = 0, minute = 0] = time.split(":").map(Number);
  const half = hour >= 12 ? "PM" : "AM";
  return `${hour % 12 || 12}:${String(minute).padStart(2, "0")} ${half}`;
}

/** Adds a round, or moves one (FR-101). A date and a time such as "3:00 PM" are needed. */
export function RoundForm({
  editing,
  busy,
  problem,
  onSave,
  onBack,
}: {
  /** The round being moved; none for a new one. */
  editing: Round | null;
  busy: boolean;
  problem: string | null;
  onSave: (values: RoundValues) => void;
  onBack: () => void;
}) {
  const [values, setValues] = useState<RoundValues>(() => ({
    kind: editing?.kind ?? "technical",
    date: editing?.date ?? "",
    time: editing ? readable(editing.time) : "",
    tz: editing?.tz ?? "Asia/Kolkata",
  }));
  const [tried, setTried] = useState(false);
  const set = (name: keyof RoundValues) => (event: { target: { value: string } }) =>
    setValues((now) => ({ ...now, [name]: event.target.value }));
  const timeWrong = clockTime(values.time) === null;
  const preview = inIndia(values.date, values.time, values.tz);

  function save(event: FormEvent) {
    event.preventDefault();
    setTried(true);
    if (!values.date || timeWrong) return;
    onSave(values);
  }

  return (
    <form onSubmit={save} noValidate className="flex animate-fade-in flex-col gap-3">
      <h3 className="heading text-[26px]">{editing ? "Reschedule round" : "Add a round"}</h3>
      {!editing && (
        <Field label="Round type">
          {(control) => (
            <Select {...control} className="w-full" value={values.kind} onChange={set("kind")}>
              {ROUND_KINDS.map((kind) => (
                <option key={kind.value} value={kind.value}>
                  {kind.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      <Field label="Date" error={tried && !values.date ? "Add the date." : undefined}>
        {(control) => <Input {...control} type="date" value={values.date} onChange={set("date")} />}
      </Field>
      <Field
        label="Time (as in the invite)"
        error={tried && timeWrong ? "Add a time like 3:00 PM." : undefined}
      >
        {(control) => (
          <Input
            {...control}
            inputMode="text"
            placeholder="e.g. 3:00 PM"
            value={values.time}
            onChange={set("time")}
          />
        )}
      </Field>
      <Field label="Time zone in the invite">
        {(control) => (
          <Select {...control} className="w-full" value={values.tz} onChange={set("tz")}>
            {ZONES.map((zone) => (
              <option key={zone.value} value={zone.value}>
                {zone.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <p
        aria-live="polite"
        className="rounded-[10px] bg-paper-2 px-3 py-2.5 text-[13px] text-ink-2"
      >
        {preview
          ? `You’ll see: ${preview}`
          : "Shown in your time (IST). If the invite uses another zone, pick it and NxtRole converts."}
      </p>
      <FormProblem>{problem}</FormProblem>
      <div className="flex gap-3">
        <Button type="submit" variant="primary" loading={busy}>
          {editing ? "Save new time" : "Add round"}
        </Button>
        <Button onClick={onBack}>Back</Button>
      </div>
    </form>
  );
}
