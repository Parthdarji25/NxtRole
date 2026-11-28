"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";

import { useWatches } from "@/features/companies/api";
import { refreshJobs } from "@/features/jobs/api";
import { RULES } from "@/features/preferences/api";
import { api } from "@/lib/api";
import { offerUndo } from "@/lib/undo";
import { reasonFor } from "@/lib/useAction";

import { RulesList, type Rule, type RuleActions, type RuleList } from "./RulesList";

type Saved = { rule: Rule | null; event_id: string | null };

/** "Your rules", connected to the API. */
export function RulesContainer() {
  const queries = useQueryClient();
  const rules = useQuery({
    queryKey: RULES,
    queryFn: () => api<{ items: Rule[] }>("/api/rules"),
  });
  const { query: watches } = useWatches();
  // A rule changes which jobs are listed.
  const refresh = () =>
    Promise.all([queries.invalidateQueries({ queryKey: RULES }), refreshJobs(queries)]);

  async function done(task: Promise<Saved>, saved: string) {
    const result = await task;
    await refresh();
    offerUndo({ eventId: result.event_id, saved, undone: "Change undone", refresh });
  }
  const patch = (rule: Rule, body: object) =>
    api<Saved>(`/api/rules/${rule.id}`, {
      method: "PATCH",
      body: { ...body, version: rule.version },
    });

  const actions: RuleActions = {
    confirm: (rule) => done(patch(rule, { status: "active" }), "Rule confirmed"),
    dismiss: (rule) =>
      done(patch(rule, { status: "dismissed" }), "Dismissed. Not suggested again for 30 days"),
    change: (rule, value) => done(patch(rule, { value }), "Rule changed"),
    remove: (rule) =>
      done(api<Saved>(`/api/rules/${rule.id}`, { method: "DELETE" }), "Rule deleted"),
    add: (rule) => done(api<Saved>("/api/rules", { method: "POST", body: rule }), "Rule added"),
  };

  const shown: RuleList = rules.data
    ? { status: "ready", items: rules.data.items }
    : rules.isError
      ? { status: "error", message: reasonFor(rules.error), retry: () => void rules.refetch() }
      : { status: "loading" };
  const companies = (watches.data?.items ?? []).map((watch) => ({
    id: watch.company_id,
    name: watch.name,
  }));
  return <RulesList rules={shown} actions={actions} companies={companies} />;
}
