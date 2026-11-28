"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { useAction } from "@/lib/useAction";

export type Rule = {
  id: string;
  kind: string;
  text: string;
  origin: string;
  status: "active" | "suggested";
  /** False: NxtRole cannot check this kind of rule yet. */
  checked: boolean;
  /** False: it comes from the search settings and is changed there. */
  editable: boolean;
  hid_count: number;
  value: Record<string, unknown>;
  /** For a suggestion: the reason of the skips that led to it. */
  reason: string | null;
  jobs: { job_id: string; title: string; company: string }[];
  version: number;
};

export type RuleList =
  | { status: "loading" }
  | { status: "error"; message: string; retry: () => void }
  | { status: "ready"; items: Rule[] };

export type NewRule = {
  kind: "exclude_title_word" | "exclude_city" | "exclude_companies" | "exclude_immediate_joiners";
  value: Record<string, unknown>;
};

export type RuleActions = {
  confirm: (rule: Rule) => Promise<void>;
  dismiss: (rule: Rule) => Promise<void>;
  change: (rule: Rule, value: Record<string, unknown>) => Promise<void>;
  remove: (rule: Rule) => Promise<void>;
  add: (rule: NewRule) => Promise<void>;
};

const SEARCH_SETTINGS = "/settings?section=search";
/** Rules whose one word can be edited in place, and the field it is kept in. */
const EDITABLE: Record<string, { field: string; label: string }> = {
  exclude_title_word: { field: "word", label: "Word in the job title" },
  exclude_city: { field: "city", label: "City" },
};
const REASONS: Record<string, string> = {
  location: "Location",
  pay: "Pay too low",
  company_type: "Company type",
  role_level: "Role level",
  notice_period: "Notice period",
};

const jobsWords = (count: number) => `${count} ${count === 1 ? "job" : "jobs"}`;

function effect(rule: Rule): string {
  if (rule.status === "suggested") {
    const skipped = rule.jobs.map((job) => `${job.title} at ${job.company}`).join("; ");
    const reason = REASONS[rule.reason ?? ""] ?? "the same reason";
    return (
      `You skipped ${jobsWords(rule.jobs.length)} with the reason “${reason}”: ${skipped}. ` +
      `It would hide ${jobsWords(rule.hid_count)} you can see now.`
    );
  }
  if (!rule.checked) return "Not checked yet: NxtRole does not know what kind a company is.";
  return rule.hid_count === 0
    ? "Hid nothing this month"
    : `Hid ${jobsWords(rule.hid_count)} this month`;
}

function tag(rule: Rule): string {
  if (rule.status === "suggested") return "Suggested · needs your OK";
  return rule.origin === "you" ? "You set" : "Learned";
}

function EditForm({
  rule,
  onSave,
  onCancel,
}: {
  rule: Rule;
  onSave: (value: Record<string, unknown>) => Promise<void>;
  onCancel: () => void;
}) {
  const { field, label } = EDITABLE[rule.kind]!;
  const [word, setWord] = useState(String(rule.value[field] ?? ""));
  const save = useAction(async () => {
    await onSave({ [field]: word.trim() });
    onCancel();
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (word.trim().length >= 2) void save.run();
  };
  return (
    <form noValidate onSubmit={submit} className="flex w-full flex-wrap items-end gap-2.5">
      <Field
        label={label}
        error={word.trim().length < 2 ? "Type at least two letters." : undefined}
        className="flex-[1_1_240px]"
      >
        {(control) => (
          <Input
            {...control}
            value={word}
            maxLength={40}
            autoFocus
            onChange={(event) => setWord(event.target.value)}
          />
        )}
      </Field>
      <Button type="submit" variant="ink" loading={save.busy}>
        Save
      </Button>
      <Button onClick={onCancel}>Cancel</Button>
      <FormProblem>{save.problem}</FormProblem>
    </form>
  );
}

function RuleRow({ rule, actions }: { rule: Rule; actions: RuleActions }) {
  const [editing, setEditing] = useState(false);
  const confirm = useAction(() => actions.confirm(rule));
  const dismiss = useAction(() => actions.dismiss(rule));
  const remove = useAction(() => actions.remove(rule));
  const problem = confirm.problem ?? dismiss.problem ?? remove.problem;

  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-rule py-3.5 last:border-b">
      {editing ? (
        <EditForm
          rule={rule}
          onSave={(value) => actions.change(rule, value)}
          onCancel={() => setEditing(false)}
        />
      ) : (
        <>
          <span className="flex min-w-0 flex-[1_1_280px] flex-col">
            <span className="font-semibold break-words">
              {rule.status === "suggested" ? `${rule.text}?` : rule.text}
            </span>
            <span className="text-[13px] break-words text-ink-3">{effect(rule)}</span>
          </span>
          <Badge tone={rule.status === "suggested" ? "blue" : "neutral"}>{tag(rule)}</Badge>
          {rule.status === "suggested" ? (
            <span className="flex gap-2">
              <Button
                variant="ink"
                size="sm"
                loading={confirm.busy}
                aria-label={`Confirm: ${rule.text}`}
                onClick={() => void confirm.run()}
              >
                Confirm
              </Button>
              <Button
                size="sm"
                loading={dismiss.busy}
                aria-label={`Dismiss: ${rule.text}`}
                onClick={() => void dismiss.run()}
              >
                Dismiss
              </Button>
            </span>
          ) : rule.editable ? (
            <span className="flex gap-2">
              {EDITABLE[rule.kind] && (
                <Button
                  variant="text"
                  size="sm"
                  aria-label={`Edit: ${rule.text}`}
                  onClick={() => setEditing(true)}
                >
                  Edit
                </Button>
              )}
              <Button
                variant="text"
                size="sm"
                className="text-red-ink hover:text-red-ink"
                loading={remove.busy}
                aria-label={`Delete: ${rule.text}`}
                onClick={() => void remove.run()}
              >
                Delete
              </Button>
            </span>
          ) : (
            <Button asChild variant="text" size="sm">
              <Link href={SEARCH_SETTINGS} aria-label={`Change: ${rule.text}`}>
                Change
              </Link>
            </Button>
          )}
        </>
      )}
      <FormProblem>{problem}</FormProblem>
    </li>
  );
}

const CHOICES: ReadonlyArray<{ kind: NewRule["kind"]; words: string }> = [
  { kind: "exclude_title_word", words: "Hide job titles with a word" },
  { kind: "exclude_city", words: "Hide jobs in a city" },
  { kind: "exclude_companies", words: "Hide a company" },
  { kind: "exclude_immediate_joiners", words: "Skip “immediate joiners only”" },
];

function AddRule({
  companies,
  onAdd,
}: {
  companies: { id: string; name: string }[];
  onAdd: (rule: NewRule) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<NewRule["kind"]>("exclude_title_word");
  const [word, setWord] = useState("");
  const [company, setCompany] = useState("");
  const [missing, setMissing] = useState<string | null>(null);
  const add = useAction(async (rule: NewRule) => {
    await onAdd(rule);
    setWord("");
    setOpen(false);
  });

  if (!open) {
    return (
      <Button className="mt-3 self-start" onClick={() => setOpen(true)}>
        + Add a rule
      </Button>
    );
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    setMissing(null);
    if (kind === "exclude_immediate_joiners") {
      void add.run({ kind, value: {} });
      return;
    }
    if (kind === "exclude_companies") {
      const chosen = companies.find((item) => item.id === company);
      if (!chosen) {
        setMissing("Choose a company.");
        return;
      }
      void add.run({ kind, value: { companies: [chosen] } });
      return;
    }
    if (word.trim().length < 2) {
      setMissing("Type at least two letters.");
      return;
    }
    const field = EDITABLE[kind]!.field;
    void add.run({ kind, value: { [field]: word.trim() } });
  }

  return (
    <form noValidate onSubmit={submit} className="mt-3 flex flex-wrap items-end gap-2.5">
      <Field label="What should the rule do?">
        {(control) => (
          <Select
            {...control}
            value={kind}
            autoFocus
            onChange={(event) => {
              setKind(event.target.value as NewRule["kind"]);
              setMissing(null);
            }}
            className="h-12"
          >
            {CHOICES.map((choice) => (
              <option key={choice.kind} value={choice.kind}>
                {choice.words}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {EDITABLE[kind] && (
        <Field
          label={EDITABLE[kind].label}
          error={missing ?? undefined}
          className="flex-[1_1_220px]"
        >
          {(control) => (
            <Input
              {...control}
              value={word}
              maxLength={40}
              onChange={(event) => setWord(event.target.value)}
            />
          )}
        </Field>
      )}
      {kind === "exclude_companies" && (
        <Field label="Company" error={missing ?? undefined}>
          {(control) => (
            <Select
              {...control}
              value={company}
              onChange={(event) => setCompany(event.target.value)}
              className="h-12"
            >
              <option value="">Choose a watched company</option>
              {companies.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      <Button type="submit" variant="ink" size="lg" loading={add.busy}>
        Add rule
      </Button>
      <Button size="lg" onClick={() => setOpen(false)}>
        Cancel
      </Button>
      <FormProblem>{add.problem}</FormProblem>
    </form>
  );
}

/** "Your rules" on Sources and memory (FR-071 to FR-075). */
export function RulesList({
  rules,
  actions,
  companies,
}: {
  rules: RuleList;
  actions: RuleActions;
  /** The watched companies, offered when hiding one. */
  companies: { id: string; name: string }[];
}) {
  return (
    <section aria-labelledby="rules-title" className="flex flex-col">
      <h2 id="rules-title" className="heading pb-2.5 text-[26px]">
        Your rules
      </h2>
      {rules.status === "loading" && <ListSkeleton rows={2} label="Loading your rules" />}
      {rules.status === "error" && <ErrorState onRetry={rules.retry}>{rules.message}</ErrorState>}
      {rules.status === "ready" && (
        <>
          {rules.items.length === 0 ? (
            <div className="flex flex-col items-start gap-3 border-y border-rule py-5">
              <p className="text-ink-2">
                No rules yet. A minimum salary, a work style or a place you set in Search becomes a
                rule.
              </p>
              <Button asChild>
                <Link href={SEARCH_SETTINGS}>Set them in Search</Link>
              </Button>
            </div>
          ) : (
            <ul>
              {rules.items.map((rule) => (
                <RuleRow key={rule.id} rule={rule} actions={actions} />
              ))}
            </ul>
          )}
          <AddRule companies={companies} onAdd={actions.add} />
        </>
      )}
    </section>
  );
}
