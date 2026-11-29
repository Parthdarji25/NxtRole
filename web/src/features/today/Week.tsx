"use client";

import Link from "next/link";
import { useState } from "react";

import { cn } from "@/lib/cn";
import { TIME_ZONE } from "@/lib/dates";

import type { Day, ItemKind, TodayActions, WeekItem } from "./types";

const DOTS: Record<ItemKind, string> = {
  interview: "bg-blue",
  deadline: "bg-red",
  todo: "bg-ink-2",
  done: "bg-green",
};
const NAMES: Record<ItemKind, string> = {
  interview: "Interview",
  deadline: "Deadline",
  todo: "To do",
  done: "Done",
};

const part = (iso: string, options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-GB", { ...options, timeZone: TIME_ZONE }).format(
    new Date(`${iso}T12:00:00+05:30`),
  );

/** A moment's date in India, as the API writes days. */
export const isoDay = (moment: Date) =>
  new Intl.DateTimeFormat("en-CA", { timeZone: TIME_ZONE }).format(moment);

function Item({ item, tick }: { item: WeekItem; tick: TodayActions["tick"] }) {
  const done = item.kind === "done";
  return (
    <li className="flex items-start gap-1.5 text-[13px] leading-snug">
      <span
        aria-hidden="true"
        className={cn("mt-1.5 size-2 shrink-0 rounded-sm", DOTS[item.kind])}
      />
      <span className="flex min-w-0 flex-col items-start">
        <Link
          href={item.href}
          className={cn("text-ink no-underline", done && "text-ink-3 line-through")}
        >
          <span className="sr-only">{NAMES[item.kind]}: </span>
          {item.text}
        </Link>
        {item.task_id && item.version !== null && (
          <button
            type="button"
            className="hit-target min-h-7 text-xs font-semibold text-blue"
            aria-label={`${done ? "Not done" : "Done"}: ${item.text}`}
            onClick={() => void tick(item.task_id!, !done, item.version!)}
          >
            {done ? "Not done" : "Done"}
          </button>
        )}
      </span>
    </li>
  );
}

function Legend() {
  return (
    <ul
      aria-label="What the colours mean"
      className="flex flex-wrap gap-3.5 text-[13px] text-ink-2"
    >
      {(["interview", "deadline", "todo", "done"] as const).map((kind) => (
        <li key={kind} className="flex items-center gap-1.5">
          <span aria-hidden="true" className={cn("size-2 rounded-sm", DOTS[kind])} />
          {NAMES[kind]}
        </li>
      ))}
    </ul>
  );
}

/** "This week": interviews, deadlines and to-dos, Monday to Sunday (FR-083, FR-120). */
export function Week({
  days,
  nextWeek,
  now,
  tick,
}: {
  days: Day[];
  nextWeek: string;
  now: Date;
  tick: TodayActions["tick"];
}) {
  const today = isoDay(now);
  const [picked, setPicked] = useState<string | null>(null);
  const chosen =
    days.find((day) => day.on === picked) ?? days.find((day) => day.on === today) ?? days[0];
  const empty = days.every((day) => day.items.length === 0);

  return (
    <section aria-labelledby="week-title" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id="week-title" className="heading text-[26px] md:text-[30px]">
          This week
        </h2>
        <Legend />
      </div>

      <ol className="grid grid-cols-7 gap-2 max-md:hidden">
        {days.map((day) => (
          <li
            key={day.on}
            className={cn(
              "flex min-h-24 flex-col gap-2 rounded-lg border p-2",
              day.on === today ? "border-blue" : "border-rule",
            )}
          >
            <span className="flex justify-between gap-1 text-xs text-ink-3">
              <span>
                {part(day.on, { weekday: "short" })} {part(day.on, { day: "numeric" })}
              </span>
              {day.on === today && <span className="kicker text-[11px] text-blue">Today</span>}
            </span>
            <ul className="flex flex-col gap-1.5">
              {day.items.map((item) => (
                <Item key={`${item.kind}:${item.text}`} item={item} tick={tick} />
              ))}
            </ul>
          </li>
        ))}
      </ol>

      <div className="flex flex-col gap-3 md:hidden">
        <div role="group" aria-label="Days" className="grid grid-cols-7 gap-1">
          {days.map((day) => (
            <button
              key={day.on}
              type="button"
              aria-pressed={day.on === chosen?.on}
              aria-label={`${part(day.on, { weekday: "long", day: "numeric" })}, ${day.items.length} planned`}
              onClick={() => setPicked(day.on)}
              className={cn(
                "flex min-h-14 flex-col items-center justify-center gap-0.5 rounded-lg border",
                day.on === chosen?.on ? "border-ink bg-card" : "border-rule",
              )}
            >
              <span className="text-[11px] text-ink-3">{part(day.on, { weekday: "short" })}</span>
              <span className={cn("font-mono text-sm", day.on === today && "text-blue")}>
                {part(day.on, { day: "numeric" })}
              </span>
              <span
                aria-hidden="true"
                className={cn("size-1.5 rounded-full", day.items[0] && DOTS[day.items[0].kind])}
              />
            </button>
          ))}
        </div>
        {chosen && chosen.items.length > 0 ? (
          <ul className="flex flex-col gap-2">
            {chosen.items.map((item) => (
              <Item key={`${item.kind}:${item.text}`} item={item} tick={tick} />
            ))}
          </ul>
        ) : (
          <p className="text-[13px] text-ink-3">Nothing planned on this day.</p>
        )}
      </div>

      {(empty || nextWeek) && (
        <p className="text-[13px] text-ink-2">
          {empty && "Interview rounds, offer reply-by dates and your to-dos appear here. "}
          {nextWeek}
        </p>
      )}
    </section>
  );
}
