/**
 * Interview times as people write them, and what they are in India. The server does the same
 * sums; these show the answer while the form is being filled in.
 */
import { TIME_ZONE } from "@/lib/dates";

const TIME = /^\s*(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)?\s*$/i;

/** "3:00 PM", "3 pm" or "15:00" as "15:00"; null when it is unclear. */
export function clockTime(value: string): string | null {
  const found = TIME.exec(value);
  if (!found) return null;
  const written = Number(found[1]);
  const minute = Number(found[2] ?? 0);
  const half = (found[3] ?? "").toLowerCase().replaceAll(".", "");
  // A bare number with neither minutes nor AM or PM could mean either.
  if (!half && found[2] === undefined) return null;
  if (half && (written < 1 || written > 12)) return null;
  const hour = half ? (written % 12) + (half === "pm" ? 12 : 0) : written;
  if (hour > 23 || minute > 59) return null;
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

/** How far a zone is ahead of UTC at a moment, in milliseconds. */
function offset(moment: number, zone: string): number {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: zone,
    hourCycle: "h23",
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "numeric",
  }).formatToParts(new Date(moment));
  const part = (type: string) => Number(parts.find((entry) => entry.type === type)?.value);
  const there = Date.UTC(
    part("year"),
    part("month") - 1,
    part("day"),
    part("hour"),
    part("minute"),
  );
  return there - moment;
}

/** The moment meant by a date and time written in a zone. */
export function momentOf(date: string, time: string, zone: string): Date {
  const asUtc = Date.parse(`${date}T${time}:00Z`);
  const first = asUtc - offset(asUtc, zone);
  // Once more, in case the first guess fell the other side of a clock change.
  return new Date(asUtc - offset(first, zone));
}

/** "Wed 28 Oct · 9:30 PM IST" for a date and time written in a zone; null while unclear. */
export function inIndia(date: string, time: string, zone: string): string | null {
  const clock = clockTime(time);
  if (!clock || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return null;
  const moment = momentOf(date, clock, zone);
  const day = new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: TIME_ZONE,
  })
    .format(moment)
    .replace(",", "");
  const at = new Intl.DateTimeFormat("en-US", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: TIME_ZONE,
  }).format(moment);
  return `${day} · ${at} IST`;
}
