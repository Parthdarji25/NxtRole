/** Phase 12 screens: the Gmail script, job emails, Google Calendar and error reports. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { reportOrigin, scrubEvent, scrubText, startErrorReports } from "@/lib/errorReports";
import { buildContentSecurityPolicy } from "@/lib/csp";
import { ok } from "@/test/fakeApi";
import { renderSignedIn, signOutAfterTest } from "@/test/signedIn";

import { waits, type Email, type Gmail } from "./api";
import { CalendarSettings } from "./CalendarSettings";
import { CardEmails } from "./CardEmails";
import { GmailSetup, statusWords } from "./GmailSetup";
import { InboxStep } from "./InboxStep";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

afterEach(signOutAfterTest);

const email = (part: Partial<Email> = {}): Email => ({
  id: "e1",
  sender_domain: "example.com",
  subject: "Your application",
  received_at: "2026-11-29T02:00:00Z",
  classification: "rejection",
  action: "proposed",
  note: "This looks like a rejection. Close it?",
  application_id: "a1",
  proposal_id: "p1",
  proposal_status: "pending",
  handled: false,
  choices: [],
  ...part,
});

const gmail = (part: Partial<Gmail> = {}): Gmail => ({
  connected: false,
  set_up: false,
  created_at: null,
  last_seen_at: null,
  last_email_at: null,
  last_count: 0,
  emails: [],
  ...part,
});

const GMAIL = "GET /api/integrations/gmail";

describe("the Gmail script", () => {
  it("says where it stands", () => {
    expect(statusWords(gmail())).toContain("will not move on its own");
    expect(statusWords(gmail({ set_up: true }))).toContain("Waiting");
    expect(
      statusWords(
        gmail({
          set_up: true,
          last_seen_at: "2026-11-29T00:40:00Z",
          last_email_at: "2026-11-29T00:40:00Z",
          last_count: 2,
        }),
      ),
    ).toMatch(/Running · last run .* 2 job emails last time/);
  });

  it("counts only emails that still wait", () => {
    expect(waits(email())).toBe(true);
    expect(waits(email({ proposal_status: "applied" }))).toBe(false);
    expect(waits(email({ action: "needs_look", handled: true }))).toBe(false);
    expect(waits(email({ action: "auto_moved" }))).toBe(false);
  });

  it("shows the script with its key once", async () => {
    await renderSignedIn(<GmailSetup />, {
      [GMAIL]: [ok(gmail()), ok(gmail({ set_up: true }))],
      "POST /api/integrations/gmail/key": [
        ok({ script: 'secret: "once"', manifest: '{"oauthScopes": []}' }),
      ],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Show my script" }));

    expect(await screen.findByLabelText("nxtrole-gmail.gs", { selector: "pre" })).toHaveTextContent(
      'secret: "once"',
    );
    expect(screen.getByText(/can only read your mail/)).toBeVisible();
    expect(await screen.findByRole("button", { name: "Create new key" })).toBeVisible();
  });

  it("asks before replacing the key", async () => {
    const server = await renderSignedIn(<GmailSetup />, {
      [GMAIL]: [ok(gmail({ set_up: true }))],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Create new key" }));

    const dialog = screen.getByRole("dialog", { name: "Make a new key?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Keep the old one" }));
    expect(server.count("POST /api/integrations/gmail/key")).toBe(0);
  });

  it("approves a suggestion from an email on its card", async () => {
    const server = await renderSignedIn(<CardEmails applicationId="a1" />, {
      [`${GMAIL}?application_id=a1`]: [
        ok(gmail({ emails: [email()] })),
        ok(gmail({ emails: [email({ proposal_status: "applied" })] })),
      ],
      "POST /api/proposals/p1/approve": [ok({})],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));

    await vi.waitFor(() => expect(screen.queryByRole("button", { name: "Approve" })).toBeNull());
    expect(server.count("POST /api/proposals/p1/approve")).toBe(1);
  });

  it("asks which application an email is about", async () => {
    const choices = [{ id: "a2", company: "Test company", role: "Engineer" }];
    const server = await renderSignedIn(<GmailSetup />, {
      [GMAIL]: [
        ok(
          gmail({
            set_up: true,
            emails: [email({ action: "needs_look", proposal_id: null, choices })],
          }),
        ),
      ],
      "POST /api/integrations/gmail/emails/e1/choose": [{ status: 204 }],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Test company · Engineer" }));

    await vi.waitFor(() =>
      expect(server.calls.find((c) => c.route.endsWith("/choose"))?.body).toEqual({
        application_id: "a2",
      }),
    );
  });

  it("can be skipped during setup", async () => {
    await renderSignedIn(<InboxStep />, { [GMAIL]: [ok(gmail())] });

    await userEvent.click(await screen.findByRole("button", { name: /Skip for now.*Move/ }));

    expect(screen.getByText(/won’t move on its own/)).toBeVisible();
  });
});

describe("Google Calendar", () => {
  const CALENDAR = "GET /api/integrations/calendar";
  const calendar = (part: object = {}) => ({
    set_up: true,
    status: "disconnected",
    problem: "",
    synced_at: null,
    events: 0,
    ...part,
  });

  it("sends the browser to Google to connect", async () => {
    const go = vi.fn();
    await renderSignedIn(<CalendarSettings go={go} />, {
      [CALENDAR]: [ok(calendar())],
      "POST /api/integrations/calendar/connect": [ok({ url: "https://accounts.google.com/x" })],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Connect Google Calendar" }));

    await vi.waitFor(() => expect(go).toHaveBeenCalledWith("https://accounts.google.com/x"));
  });

  it("asks to reconnect when Google stopped accepting the sign-in", async () => {
    await renderSignedIn(<CalendarSettings result="failed" />, {
      [CALENDAR]: [ok(calendar({ status: "needs_reconnect", problem: "Connect again." }))],
    });

    expect(await screen.findByRole("button", { name: "Reconnect" })).toBeVisible();
    expect(screen.getByText("Connect again.")).toBeVisible();
    expect(await screen.findByText(/was not connected/)).toBeVisible();
  });

  it("says when the server has no Google details", async () => {
    await renderSignedIn(<CalendarSettings />, {
      [CALENDAR]: [ok(calendar({ set_up: false }))],
    });

    expect(await screen.findByText(/Not set up on this server/)).toBeVisible();
    expect(screen.queryByRole("button", { name: /Connect/ })).toBeNull();
  });
});

describe("error reports", () => {
  it("removes personal data and secrets", () => {
    expect(scrubText("meera@example.com +91 98765 43210 Bearer abc.def")).toBe(
      "[email] [phone] [secret]",
    );
  });

  it("drops who, what was typed and the trail", () => {
    const cleaned = scrubEvent({
      type: undefined,
      user: { email: "meera@example.com" },
      breadcrumbs: [{ message: "typed" }],
      request: { url: "https://x/jobs?q=meera@example.com", headers: { a: "b" } },
      exception: { values: [{ value: "no meera@example.com" }] },
    });

    expect(JSON.stringify(cleaned)).not.toContain("meera");
    expect(cleaned.request).toEqual({ url: "https://x/jobs" });
    expect(cleaned.breadcrumbs).toBeUndefined();
  });

  it("is off without an address, and only then widens the page policy", async () => {
    expect(await startErrorReports("")).toBe(false);
    expect(reportOrigin("not a url")).toBeNull();
    const origin = reportOrigin("https://key@o1.ingest.sentry.io/2");
    expect(origin).toBe("https://o1.ingest.sentry.io");
    const policy = buildContentSecurityPolicy({
      nonce: "n",
      isDevelopment: false,
      isHttps: true,
      reportOrigin: origin,
    });
    expect(policy).toContain("connect-src 'self' https://o1.ingest.sentry.io;");
  });
});
