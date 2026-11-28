/** The calls about the safety rules. */
import { api } from "@/lib/api";

import type { Safety } from "./SafetyRules";

export const SAFETY = ["safety"];

export const getSafety = () => api<Safety>("/api/settings/safety");

/** All four choices are saved together, with the version they were read at. */
export function saveSafety(safety: Safety, rule: string, action: "hide" | "warn") {
  const choices = Object.fromEntries(safety.rules.map((each) => [each.rule, each.action]));
  return api<{ safety: Safety; event_id: string | null }>("/api/settings/safety", {
    method: "PUT",
    body: { ...choices, [rule]: action, version: safety.version },
  });
}
