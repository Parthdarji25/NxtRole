"use client";

import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Kicker } from "@/components/ui/layout";
import { Switch } from "@/components/ui/switch";

export type Safety = {
  rules: { rule: string; label: string; action: "hide" | "warn" }[];
  version: number;
  hidden: { job_id: string; title: string; company: string; why: string }[];
};

/** Settings > Safety rules: switch on to hide a kind of post, off to show it with a
 * warning (FR-060). */
export function SafetyRules({
  safety,
  onChange,
  onShow,
  busy = false,
}: {
  safety: Safety;
  onChange: (rule: string, action: "hide" | "warn") => void;
  /** "Show anyway". */
  onShow: (jobId: string) => void;
  busy?: boolean;
}) {
  return (
    <div className="flex flex-col gap-6">
      <ul>
        {safety.rules.map((rule) => (
          <li
            key={rule.rule}
            className="flex items-center justify-between gap-4 border-t border-rule py-[18px]"
          >
            <span className="flex flex-1 flex-col">
              <span id={`rule-${rule.rule}`} className="font-semibold">
                {rule.label}
              </span>
              <span className="text-[13px] text-ink-3">
                {rule.action === "hide" ? "Hidden" : "Shown with a warning"}
              </span>
            </span>
            <Switch
              aria-label={`Hide: ${rule.label}`}
              checked={rule.action === "hide"}
              disabled={busy}
              onCheckedChange={(on) => onChange(rule.rule, on ? "hide" : "warn")}
            />
          </li>
        ))}
      </ul>
      <section aria-labelledby="hidden-title" className="flex flex-col border-t-2 border-ink pt-5">
        <h3 id="hidden-title" className="pb-2">
          <Kicker>Hidden by these rules · {safety.hidden.length}</Kicker>
        </h3>
        {safety.hidden.length === 0 ? (
          <p className="border-t border-rule py-4 text-sm text-ink-3">Nothing is hidden now.</p>
        ) : (
          <ul>
            {safety.hidden.map((job) => (
              <li
                key={job.job_id}
                className="flex flex-wrap items-start gap-x-4 gap-y-1 border-t border-rule py-3.5"
              >
                <span className="flex min-w-0 flex-[1_1_260px] flex-col gap-0.5">
                  <Link href={`/jobs/${job.job_id}`} className="font-semibold break-words">
                    {job.title} · {job.company}
                  </Link>
                  <span className="text-[13px] text-red-ink">{job.why}</span>
                </span>
                <Button
                  variant="text"
                  size="sm"
                  className="underline"
                  aria-label={`Show anyway: ${job.title}`}
                  onClick={() => onShow(job.job_id)}
                >
                  Show anyway
                </Button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
