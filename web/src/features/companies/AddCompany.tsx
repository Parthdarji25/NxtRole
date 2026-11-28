"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { Panel } from "@/components/ui/layout";
import { useAction } from "@/lib/useAction";

import type { Found, NewWatch } from "./types";

const LONGEST_NAME = 120;
const tidy = (name: string) => name.replace(/\s+/g, " ").trim();
/** The same rule the API applies: two characters or more, with a letter or a number. */
const isName = (name: string) => name.length >= 2 && /[\p{L}\p{N}]/u.test(name);

/**
 * Find a company's job feed, show what was found, let the name be corrected, and add it only
 * when agreed (FR-028).
 */
export function AddCompany({
  onFind,
  onAdd,
}: {
  onFind: (nameOrUrl: string) => Promise<Found>;
  /** Adds the company and gives back the name it is now listed under. */
  onAdd: (watch: NewWatch) => Promise<string>;
}) {
  const [typed, setTyped] = useState("");
  const [found, setFound] = useState<Found | null>(null);
  const [name, setName] = useState("");
  const [badName, setBadName] = useState(false);
  const [added, setAdded] = useState<string | null>(null);
  const [tooShort, setTooShort] = useState(false);
  const add = useAction(async (result: Found, chosenName: string) => {
    const saved = await onAdd({
      name: chosenName,
      feed_kind: result.feed?.kind ?? null,
      feed_token: result.feed?.token ?? null,
      careers_url: result.careers_url,
    });
    setAdded(saved);
    setFound(null);
    setTyped("");
  });
  const find = useAction(async () => {
    setFound(null);
    setAdded(null);
    const result = await onFind(typed.trim());
    setName(result.name);
    setBadName(false);
    add.clear();
    setFound(result);
  });
  // A job board NxtRole already lists keeps its name.
  const chosen = found?.name_fixed ? found.name : tidy(name);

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
        <form
          noValidate
          className="flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (!found.name_fixed && !isName(chosen)) {
              setBadName(true);
              return;
            }
            void add.run(found, chosen);
          }}
        >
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
          {found.name_fixed ? (
            <p className="text-sm text-ink-2">
              NxtRole already lists this company as {found.name}.
            </p>
          ) : (
            <Field
              label="Company name"
              hint="Write it the way the company does."
              error={badName ? "Enter the company’s name." : undefined}
              className="max-w-[420px]"
            >
              {(control) => (
                <Input
                  {...control}
                  value={name}
                  maxLength={LONGEST_NAME}
                  onChange={(event) => {
                    setName(event.target.value);
                    setBadName(false);
                  }}
                  className="bg-paper"
                />
              )}
            </Field>
          )}
          <FormProblem>{add.problem}</FormProblem>
          <span className="flex flex-wrap gap-2.5">
            <Button
              type="submit"
              variant="primary"
              loading={add.busy}
              // A long name wraps instead of widening the page.
              className="max-w-full py-2 whitespace-normal [overflow-wrap:anywhere]"
            >
              {`Add ${chosen || "company"}${found.feed ? "" : " without a job feed"}`}
            </Button>
            <Button onClick={() => setFound(null)}>Cancel</Button>
          </span>
        </form>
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
