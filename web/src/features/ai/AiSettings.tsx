import { Badge, type Tone } from "@/components/ui/badge";
import { Kicker, ProgressBar } from "@/components/ui/layout";
import { mediumDate } from "@/lib/dates";

export type AiStatus =
  "normal" | "using_backup" | "limits_used" | "not_set_up" | "privacy_not_confirmed";

export type Ai = {
  status: AiStatus;
  provider: string;
  models: { role: string; name: string }[];
  requests_per_day: number;
  tokens_per_day: number;
  usage: {
    day: string;
    model: string;
    requests: number;
    tokens_in: number;
    tokens_out: number;
  }[];
  /** Where call traces can be read; null while tracing is off. */
  traces_url?: string | null;
};

export type Evals = {
  labels: number;
  examples: number;
  needed: number;
  passing_percent: number;
  last: { ran_at: string; compared: number; agreed: number; passed: boolean | null } | null;
  scored: number;
  waiting: number;
};

const STATUS: Record<AiStatus, { words: string; tone: Tone }> = {
  normal: { words: "In use", tone: "green" },
  using_backup: { words: "Using a backup model", tone: "amber" },
  limits_used: { words: "Today’s free limit is used up", tone: "red" },
  not_set_up: { words: "Not set up", tone: "neutral" },
  privacy_not_confirmed: { words: "Waiting for Zero Data Retention", tone: "amber" },
};

const ROLES: Record<string, string> = {
  main: "Main",
  small: "Light work",
  judge: "Second opinion",
};

const DAYS = 7;

function lastDays(usage: Ai["usage"], now: Date) {
  return Array.from({ length: DAYS }, (_, index) => {
    const date = new Date(now.getTime() - (DAYS - 1 - index) * 86_400_000);
    // The API counts days in UTC.
    const day = date.toISOString().slice(0, 10);
    const rows = usage.filter((row) => row.day === day);
    return {
      day,
      label: new Intl.DateTimeFormat("en-GB", {
        weekday: "short",
        timeZone: "UTC",
      }).format(date),
      requests: rows.reduce((sum, row) => sum + row.requests, 0),
      tokens: rows.reduce((sum, row) => sum + row.tokens_in + row.tokens_out, 0),
    };
  });
}

function agreement(evals: Evals): string {
  const last = evals.last;
  if (!last || last.compared === 0) return "Not tested yet";
  const percent = Math.round((100 * last.agreed) / last.compared);
  const verdict = last.passed === null ? "" : last.passed ? " · passed" : " · below target";
  return `${last.agreed} of ${last.compared} (${percent}%)${verdict}`;
}

/** Settings > AI models: the provider, today's use and how the AI test went (FR-197, 198). */
export function AiSettings({ ai, evals, now }: { ai: Ai; evals: Evals; now: Date }) {
  const days = lastDays(ai.usage, now);
  const today = days[days.length - 1]!;
  const most = Math.max(1, ...days.map((day) => day.requests));
  const status = STATUS[ai.status];
  const used = Math.min(100, Math.round((100 * today.tokens) / ai.tokens_per_day));

  return (
    <div className="flex flex-col gap-8">
      <section aria-labelledby="provider-title" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <h2 id="provider-title" className="heading text-[22px] capitalize">
            {ai.provider}
          </h2>
          <Badge tone={status.tone}>{status.words}</Badge>
        </div>
        <ul className="flex flex-col text-sm">
          {ai.models.map((model) => (
            <li key={model.role} className="flex justify-between gap-3 border-t border-rule py-2">
              <span className="text-ink-2">{ROLES[model.role] ?? model.role}</span>
              <span className="font-mono text-[13px] break-all">{model.name}</span>
            </li>
          ))}
        </ul>
        <p className="text-[13px] text-ink-3">
          Free allowance as set: {ai.requests_per_day.toLocaleString("en-IN")} requests and{" "}
          {ai.tokens_per_day.toLocaleString("en-IN")} tokens a day for each model.
        </p>
        <ProgressBar
          value={used}
          max={100}
          label={`${used}% of one model’s daily tokens used today`}
        />
        <p className="font-mono text-xs text-ink-3">
          {today.requests} calls today · {today.tokens.toLocaleString("en-IN")} tokens
        </p>
      </section>

      <section aria-labelledby="calls-title" className="flex flex-col gap-3">
        <Kicker>
          <span id="calls-title">AI calls per day · last {DAYS} days</span>
        </Kicker>
        <ol className="flex items-end gap-3">
          {days.map((day) => (
            <li key={day.day} className="flex flex-1 flex-col items-center gap-1">
              <span className="font-mono text-[11px] text-ink-3">{day.requests}</span>
              <span
                aria-hidden="true"
                className="w-full rounded-t bg-rule-2 last:bg-blue"
                style={{ height: `${4 + Math.round((56 * day.requests) / most)}px` }}
              />
              <span className="font-mono text-[11px] text-ink-3">{day.label}</span>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="limits-title" className="flex flex-col gap-2 text-sm">
        <Kicker>
          <span id="limits-title">If the AI limit runs out</span>
        </Kicker>
        <p>
          Job search, clean-up, your rules, trust checks and the morning brief keep working. New
          scores and drafts wait as “Drafts pending” and are retried at every hourly run.
        </p>
        {ai.traces_url && (
          <a
            href={ai.traces_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-11 items-center self-start font-semibold"
          >
            Open the call traces <span aria-hidden="true">↗</span>
          </a>
        )}
      </section>

      <section aria-labelledby="tests-title" className="flex flex-col">
        <Kicker>
          <span id="tests-title">AI tests</span>
        </Kicker>
        <dl className="flex flex-col text-sm">
          {[
            ["Match scores agree with you", agreement(evals)],
            [
              "Your answers",
              `${evals.labels} saved, ${evals.examples} used as examples and not counted`,
            ],
            [
              "To pass or fail",
              evals.needed > 0
                ? `${evals.needed} more answers needed`
                : `At least ${evals.passing_percent}% agreement`,
            ],
            ["Jobs scored", `${evals.scored} scored, ${evals.waiting} waiting`],
            ...(evals.last ? [["Last run", mediumDate(new Date(evals.last.ran_at))]] : []),
          ].map(([term, value]) => (
            <div
              key={term}
              className="flex flex-wrap justify-between gap-3 border-t border-rule py-2"
            >
              <dt>{term}</dt>
              <dd className="font-mono text-[13px] text-ink-2">{value}</dd>
            </div>
          ))}
        </dl>
        <p className="pt-2 text-xs text-ink-3">
          Label jobs “Good fit” or “Not a fit” on their pages. Your name, email and phone are
          removed before any AI call.
        </p>
      </section>
    </div>
  );
}
