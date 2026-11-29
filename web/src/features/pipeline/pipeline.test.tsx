/** Phase 9 screens: the pipeline, its card panel and the sums behind the forms. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import { ok, problem } from "@/test/fakeApi";
import { renderSignedIn, signOutAfterTest } from "@/test/signedIn";

import { offerSchema, toOffer } from "./OfferForm";
import { dropMeaning, PipelineScreen } from "./PipelineScreen";
import { clockTime, inIndia } from "./time";
import type { Board, Card, CardDetail, Round } from "./types";

afterEach(signOutAfterTest);

const card = (part: Partial<Card> = {}): Card => ({
  id: "11111111-1111-4111-8111-111111111111",
  job_id: "j1",
  company: "Test company",
  role: "UI Engineer",
  stage: "applied",
  closed_reason: null,
  version: 3,
  next: "Follow up today · 9 days quiet",
  due: true,
  reapplied: false,
  applied_at: "2026-11-20T04:00:00Z",
  replied_at: null,
  notes: "",
  rounds: [],
  offer: null,
  closings: ["rejected", "ghosted", "withdrawn"],
  ...part,
});

const board = (cards: Card[] = [card()], offers = 0): Board => ({
  cards,
  counts: [],
  summary: "1 waiting to hear back · 0 interviewing · 0 offers · 1 needs you this week",
  offers,
});

const detail = (part: Partial<Card> = {}): CardDetail => ({
  card: card(part),
  linked: "",
  reply_times: "No history with this company yet",
  history: [
    {
      event_id: "e1",
      at: "2026-11-20T04:00:00Z",
      text: "Marked as applied",
      by: "You",
      can_undo: true,
    },
  ],
});

const round = (part: Partial<Round> = {}): Round => ({
  id: "r1",
  kind: "technical",
  date: "2026-10-28",
  time: "12:00",
  tz: "America/New_York",
  status: "scheduled",
  outcome: "",
  was: "",
  number: 1,
  name: "Technical",
  when: "Wed 28 Oct · 9:30 PM IST",
  for_them: "Wed 28 Oct · 12:00 PM EDT for the interviewer",
  starts_at: "2026-10-28T16:00:00Z",
  ...part,
});

const ID = card().id;
const LIST = "GET /api/applications";
const ONE = `GET /api/applications/${ID}`;

/** The board is drawn twice, for wide screens and for phones; either button will do. */
async function openCard() {
  const [first] = await screen.findAllByRole("button", { name: /Test company/ });
  await userEvent.click(first!);
  return within(await screen.findByRole("dialog"));
}

describe("round times", () => {
  it.each([
    ["3:00 PM", "15:00"],
    ["3 pm", "15:00"],
    ["12 AM", "00:00"],
    ["09:05", "09:05"],
  ])("reads %s", (written, kept) => {
    expect(clockTime(written)).toBe(kept);
  });

  it.each(["3", "25:00", "13 PM", "10:75", "noon", ""])("refuses %s", (written) => {
    expect(clockTime(written)).toBeNull();
  });

  it("shows another zone's time in India, over a clock change", () => {
    expect(inIndia("2026-10-28", "12:00 PM", "America/New_York")).toBe("Wed 28 Oct · 9:30 PM IST");
    expect(inIndia("2026-11-04", "12:00 PM", "America/New_York")).toBe("Wed 4 Nov · 10:30 PM IST");
    expect(inIndia("2026-10-28", "5 pm", "America/Los_Angeles")).toBe("Thu 29 Oct · 5:30 AM IST");
    expect(inIndia("", "5 pm", "Asia/Kolkata")).toBeNull();
  });
});

describe("a drop onto a stage", () => {
  it.each([
    [card({ stage: "saved" }), "applied", "apply"],
    [card(), "interview", "round"],
    [card({ stage: "interview" }), "offer", "offer"],
    [card(), "closed", "close"],
  ] as const)("is understood", (dragged, to, meaning) => {
    expect(dropMeaning(dragged, to)).toBe(meaning);
  });

  it.each([
    [card(), "offer"],
    [card({ stage: "interview" }), "applied"],
    [card({ stage: "closed", closings: [] }), "applied"],
  ] as const)("is refused backwards or two ahead", (dragged, to) => {
    expect(dropMeaning(dragged, to)).toHaveProperty("refused");
  });
});

describe("the offer form", () => {
  const filled = {
    fixed: "19.5",
    variable: "",
    bonus: "",
    joining_bonus: "1",
    joining_date: "",
    reply_by: "2026-12-04",
    work_mode: "" as const,
    location: "",
    notice_days: "",
    notice_buyout: "",
  };

  it("turns lakh into rupees", () => {
    expect(toOffer(offerSchema.parse(filled))).toMatchObject({
      fixed: 1_950_000,
      variable: 0,
      joining_bonus: 100_000,
      joining_date: null,
      notice_days: null,
    });
  });

  it.each([
    { fixed: "" },
    { fixed: "0" },
    { fixed: "19 L" },
    { fixed: "100000" },
    { reply_by: "" },
    { notice_days: "999" },
  ])("refuses %o", (wrong) => {
    expect(offerSchema.safeParse({ ...filled, ...wrong }).success).toBe(false);
  });
});

describe("<PipelineScreen>", () => {
  it("shows the board with its summary", async () => {
    await renderSignedIn(<PipelineScreen />, { [LIST]: [ok(board())] });

    const column = within(await screen.findByRole("region", { name: "Applied column" }));
    expect(column.getByText("Follow up today · 9 days quiet")).toBeVisible();
    expect(screen.getByText(/1 needs you this week/)).toBeVisible();
    expect(screen.queryByRole("button", { name: /Compare offers/ })).toBeNull();
  });

  it("says how cards get here when there are none", async () => {
    await renderSignedIn(<PipelineScreen />, { [LIST]: [ok(board([]))] });

    expect(await screen.findByText("Your pipeline is empty")).toBeVisible();
    expect(screen.getByRole("link", { name: /Browse jobs/ })).toBeVisible();
  });

  it("offers Retry when it cannot load", async () => {
    await renderSignedIn(<PipelineScreen />, {
      [LIST]: [problem(500, "internal_error", "Something went wrong.")],
    });

    expect(await screen.findByRole("button", { name: "Try again" })).toBeVisible();
  });

  it("moves a card with the keyboard and offers Undo", async () => {
    const server = await renderSignedIn(<PipelineScreen />, {
      [LIST]: [ok(board()), ok(board([card({ stage: "closed" })]))],
      [ONE]: [ok(detail())],
      [`POST /api/applications/${ID}/move`]: [ok({ event_id: "e2", application_id: ID })],
    });
    const panel = await openCard();

    (await panel.findByRole("button", { name: "Withdrawn" })).focus();
    await userEvent.keyboard("{Enter}");

    expect(await screen.findByText("Test company moved to Withdrawn")).toBeVisible();
    expect(screen.getByRole("button", { name: "Undo" })).toBeVisible();
    const moves = server.calls.filter((call) => call.route.endsWith("/move"));
    expect(moves).toHaveLength(1);
    expect(moves[0]!.body).toEqual({ to_stage: "closed", close_reason: "withdrawn", version: 3 });
    expect(moves[0]!.headers["Idempotency-Key"]).toBeTruthy();
  });

  it("puts the card back and asks to reload when it changed elsewhere", async () => {
    await renderSignedIn(<PipelineScreen />, {
      [LIST]: [ok(board())],
      [ONE]: [ok(detail())],
      [`POST /api/applications/${ID}/move`]: [problem(409, "conflict", "Changed elsewhere.")],
    });
    const panel = await openCard();

    await userEvent.click(await panel.findByRole("button", { name: "Withdrawn" }));

    expect(await panel.findByText("This changed in another tab. Reload?")).toBeVisible();
    expect(panel.getByRole("button", { name: "Reload" })).toBeVisible();
    // The optimistic move was rolled back: still in Applied.
    const column = within(screen.getByRole("region", { name: "Applied column", hidden: true }));
    expect(column.getByText("Test company")).toBeInTheDocument();
  });

  it("asks for a date and a time before adding a round", async () => {
    const server = await renderSignedIn(<PipelineScreen />, {
      [LIST]: [ok(board())],
      [ONE]: [ok(detail())],
      [`POST /api/applications/${ID}/rounds`]: [ok({ event_id: "e2", application_id: ID })],
    });
    const panel = await openCard();
    await userEvent.click(await panel.findByRole("button", { name: "Add first round →" }));

    await userEvent.click(panel.getByRole("button", { name: "Add round" }));
    expect(panel.getByText("Add the date.")).toBeVisible();
    expect(panel.getByText("Add a time like 3:00 PM.")).toBeVisible();

    await userEvent.type(panel.getByLabelText("Date"), "2026-12-02");
    await userEvent.type(panel.getByLabelText("Time (as in the invite)"), "3:00 PM");
    expect(panel.getByText("You’ll see: Wed 2 Dec · 3:00 PM IST")).toBeVisible();
    await userEvent.click(panel.getByRole("button", { name: "Add round" }));

    expect(await screen.findByText("Test company moved to Interview")).toBeVisible();
    const [sent] = server.calls.filter((call) => call.route.endsWith("/rounds"));
    expect(sent!.body).toEqual({
      kind: "technical",
      date: "2026-12-02",
      time: "15:00",
      tz: "Asia/Kolkata",
      version: 3,
    });
  });

  it("shows rounds, history and notes, and saves notes when leaving them", async () => {
    const server = await renderSignedIn(<PipelineScreen />, {
      [LIST]: [ok(board([card({ stage: "interview", rounds: [round()] })]))],
      [ONE]: [ok(detail({ stage: "interview", rounds: [round()], closings: ["rejected"] }))],
      [`PUT /api/applications/${ID}/notes`]: [ok({ event_id: "e3", application_id: ID })],
    });
    const panel = await openCard();

    expect(await panel.findByText("Wed 28 Oct · 9:30 PM IST")).toBeVisible();
    expect(panel.getByText(/12:00 PM EDT for the interviewer/)).toBeVisible();
    expect(panel.getByRole("button", { name: "Undo: Marked as applied" })).toBeVisible();
    await userEvent.type(panel.getByLabelText("Notes"), "Ask about on-call");
    await userEvent.tab();

    expect(await screen.findByText("Notes saved")).toBeVisible();
    const [sent] = server.calls.filter((call) => call.route.endsWith("/notes"));
    expect(sent!.body).toEqual({ notes: "Ask about on-call", version: 3 });
  });

  it("asks before deleting a card", async () => {
    const server = await renderSignedIn(<PipelineScreen />, {
      [LIST]: [ok(board()), ok(board([]))],
      [ONE]: [ok(detail())],
      [`DELETE /api/applications/${ID}?version=3`]: [ok({ event_id: "e4", application_id: ID })],
    });
    const panel = await openCard();

    await userEvent.click(await panel.findByRole("button", { name: "Delete this card" }));
    expect(server.calls.some((call) => call.route.startsWith("DELETE"))).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Delete card" }));

    expect(await screen.findByText("Test company deleted")).toBeVisible();
  });
});
