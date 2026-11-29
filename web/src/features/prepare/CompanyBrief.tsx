"use client";

/** What public pages say about a company, each item with where it came from (FR-153). */
import { mediumDate } from "@/lib/dates";

import type { CompanyView } from "./types";

const SECTION = "kicker";

function Link({ url, children }: { url: string; children: React.ReactNode }) {
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex min-h-8 items-center font-semibold break-words"
    >
      {children} ↗
    </a>
  );
}

export function BriefBody({ view }: { view: CompanyView }) {
  const brief = view.brief!;
  const top = Math.max(1, ...brief.stack.map((item) => item.count));
  return (
    <div className="flex flex-col gap-7">
      <section aria-label="What they build" className="flex flex-col gap-1.5">
        <h2 className={SECTION}>What they build</h2>
        {brief.what ? (
          <>
            <p className="text-lg">{brief.what.text}</p>
            <blockquote className="rounded-md bg-paper-2 px-3 py-1.5 text-[13px] text-ink-2">
              “{brief.what.quote}” · from their page
            </blockquote>
          </>
        ) : (
          <p className="text-ink-3">Not found in any source.</p>
        )}
      </section>
      {brief.stack.length > 0 && (
        <section aria-label="Their stack" className="flex flex-col gap-2">
          <h2 className={SECTION}>Their stack, from their own job posts</h2>
          <ul className="flex flex-col gap-1.5">
            {brief.stack.map((item) => (
              <li
                key={item.name}
                className="grid grid-cols-[minmax(0,140px)_1fr_auto] items-center gap-3 text-sm"
              >
                <span>{item.name}</span>
                <span aria-hidden="true" className="h-2.5 rounded-sm bg-rule">
                  <span
                    className="block h-full rounded-sm bg-ink"
                    style={{ width: `${(item.count / top) * 100}%` }}
                  />
                </span>
                <span className="font-mono text-xs">
                  {item.count} {item.count === 1 ? "post" : "posts"}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section aria-label="What they have said lately" className="flex flex-col gap-1">
        <h2 className={SECTION}>What they have said lately</h2>
        {brief.recent.length === 0 && <p className="text-ink-3">Not found in any source.</p>}
        <ul>
          {brief.recent.map((item) => (
            <li key={`${item.url}:${item.title}`} className="border-t border-rule py-2">
              <Link url={item.url}>{item.title}</Link>
              <span className="block text-[13px] text-ink-3">
                {item.source}
                {item.date && ` · ${mediumDate(new Date(`${item.date}T12:00:00+05:30`))}`}
              </span>
            </li>
          ))}
        </ul>
      </section>
      {brief.open_source.length > 0 && (
        <section aria-label="Open source" className="flex flex-col gap-1">
          <h2 className={SECTION}>Open source, from their GitHub organisation</h2>
          <ul>
            {brief.open_source.map((repo) => (
              <li key={repo.url} className="border-t border-rule py-2">
                <Link url={repo.url}>{repo.name}</Link>
                <span className="block text-[13px] text-ink-2">
                  {[repo.language, repo.description].filter(Boolean).join(" · ")}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {brief.questions.length > 0 && (
        <section aria-label="Questions worth asking" className="flex flex-col gap-1.5">
          <h2 className={SECTION}>Questions worth asking them</h2>
          <ul className="flex list-disc flex-col gap-1.5 pl-5">
            {brief.questions.map((question) => (
              <li key={question}>{question}</li>
            ))}
          </ul>
        </section>
      )}
      {brief.not_found.length > 0 && (
        <section aria-label="Not found" className="flex flex-col gap-1">
          <h2 className={SECTION}>Not found in any source</h2>
          <p className="text-sm text-ink-2">
            {brief.not_found.join(", ")}. The agent leaves these blank instead of guessing.
          </p>
        </section>
      )}
    </div>
  );
}

export function SourceList({ view }: { view: CompanyView }) {
  return (
    <ul>
      {view.sources.map((source) => (
        <li key={source.url} className="border-t border-rule py-2 text-sm">
          <Link url={source.url}>{source.label}</Link>
          <span className="block text-[13px] text-ink-3">
            read {mediumDate(new Date(`${source.on}T12:00:00+05:30`))}
          </span>
        </li>
      ))}
      {view.sources.length === 0 && <li className="text-sm text-ink-3">No page could be read.</li>}
    </ul>
  );
}
