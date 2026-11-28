"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { Panel } from "@/components/ui/layout";
import { useAction } from "@/lib/useAction";

import type { Found, NewWatch } from "./types";

/** Find a company's job feed, show what was found, and add it only when agreed (FR-028). */
export function AddCompany({
  onFind,
  onAdd,
}: {
  onFind: (nameOrUrl: string) => Promise<Found>;
  onAdd: (watch: NewWatch) => Promise<void>;
}) {
  const [typed, setTyped] = useState("");
  const [found, setFound] = useState<Found | null>(null);
  const [added, setAdded] = useState<string | null>(null);
  const [tooShort, setTooShort] = useState(false);
  const find = useAction(async () => {
    setFound(null);
    setAdded(null);
    setFound(await onFind(typed.trim()));
  });
  const add = useAction(async (result: Found) => {
    await onAdd({
      name: result.name,
      feed_kind: result.feed?.kind ?? null,
      feed_token: result.feed?.token ?? null,
      careers_url: result.careers_url,
    });
    setAdded(result.name);
    setFound(null);
    setTyped("");
  });

  return (
    <Panel className="flex flex-col gap-3">
      <h2 className="heading text-[22px]">Add a company</h2>
      <form
        noValidate
        className="flex flex-wrap items-end gap-2.5"
        onSubmit={(event) => {
          event.preventDefault();
          if (typed.trim().length < 2) {
            setTooShort(true);
            return;
          }
          void find.run();
        }}
      >
        <Field
          label="Company name or careers page"
          error={tooShort ? "Enter a company name or its careers page." : undefined}
          className="flex-[1_1_260px]"
        >
          {(control) => (
            <Input
              {...control}
              value={typed}
              maxLength={500}
              onChange={(event) => {
                setTyped(event.target.value);
                setTooShort(false);
              }}
              className="bg-paper"
            />
          )}
        </Field>
        <Button type="submit" variant="ink" size="lg" loading={find.busy}>
          Find their job feed
        </Button>
      </form>
      <FormProblem>{find.problem}</FormProblem>

      {found && (
        <div className="flex flex-col gap-3">
          <ol className="flex flex-col gap-1.5 text-sm">
            {found.steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          {found.feed && found.feed.sample_titles.length > 0 && (
            <p className="text-sm text-ink-2">
              For example: {found.feed.sample_titles.join(" · ")}. Check that this is the company
              you mean.
            </p>
          )}
          <FormProblem>{add.problem}</FormProblem>
          <span className="flex flex-wrap gap-2.5">
            <Button variant="primary" loading={add.busy} onClick={() => void add.run(found)}>
              {found.feed ? `Add ${found.name}` : `Add ${found.name} without a job feed`}
            </Button>
            <Button onClick={() => setFound(null)}>Cancel</Button>
          </span>
        </div>
      )}
      {added && (
        <p role="status" className="font-semibold text-green">
          ✓ {added} added.
        </p>
      )}
      <p className="text-[13px] text-ink-3">
        NxtRole opens public https pages only, never logs in, and asks before adding anything.
      </p>
    </Panel>
  );
}
