/**
 * Error reports to Sentry, only when NEXT_PUBLIC_SENTRY_DSN is set. Nothing a person typed
 * or saw is sent: no breadcrumbs, no user, no page address beyond its path.
 */
import type { ErrorEvent } from "@sentry/browser";

const EMAIL = /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g;
const PHONE = /(?<![\w.])(?:\+\d{1,3}[\s-]?)?(?:\d[\s-]?){9,11}\d(?![\w.])/g;
const SECRET = /\b(?:Bearer\s+[\w.~+/-]+=*|nxr_live_[\w-]+|eyJ[\w-]+\.[\w-]+\.[\w-]+)/g;
const LONGEST = 300;

export const DSN = process.env.NEXT_PUBLIC_SENTRY_DSN ?? "";

export function scrubText(text: string): string {
  return text
    .replace(SECRET, "[secret]")
    .replace(EMAIL, "[email]")
    .replace(PHONE, "[phone]")
    .slice(0, LONGEST);
}

export function scrubEvent(event: ErrorEvent): ErrorEvent {
  delete event.user;
  delete event.extra;
  delete event.contexts;
  delete event.breadcrumbs;
  if (event.request) {
    const path = (event.request.url ?? "").split("?")[0] ?? "";
    event.request = { url: scrubText(path) };
  }
  if (event.message) event.message = scrubText(event.message);
  for (const exception of event.exception?.values ?? []) {
    if (exception.value) exception.value = scrubText(exception.value);
  }
  return event;
}

/** The address reports are sent to, for the page's security policy. */
export function reportOrigin(dsn: string = DSN): string | null {
  try {
    const url = new URL(dsn);
    return url.protocol === "https:" ? url.origin : null;
  } catch {
    return null;
  }
}

export async function startErrorReports(dsn: string = DSN): Promise<boolean> {
  if (!reportOrigin(dsn)) return false;
  // Loaded only when used, so that it costs nothing otherwise.
  const sentry = await import("@sentry/browser");
  sentry.init({
    dsn,
    release: "nxtrole-web@0.1.0",
    sendDefaultPii: false,
    maxBreadcrumbs: 0,
    tracesSampleRate: 0,
    beforeSend: scrubEvent,
  });
  return true;
}
