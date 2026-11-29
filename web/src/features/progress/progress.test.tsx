/** Phase 9 screens: Follow-ups, Offer check, Progress, the coach, interviews and the week. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FollowUpsScreen } from "@/features/followups/FollowUpsScreen";
import type { FollowUpRow, FollowUps } from "@/features/followups/types";
import { fileProblem } from "@/features/offers/LetterSection";
import { headline, leadWords, OfferCheckScreen } from "@/features/offers/OfferCheckScreen";
import type { OfferCheck } from "@/features/offers/types";
import { Week } from "@/features/today/Week";
import { ok, problem } from "@/test/fakeApi";
import { renderSignedIn, signOutAfterTest } from "@/test/signedIn";

import { CoachScreen } from "./CoachScreen";
import { duration, groupWords } from "./CoachView";
import { marketWords } from "./Learn";
import { logSchema } from "./LogDrawer";
import { share } from "./Overview";
import { ProgressScreen } from "./ProgressScreen";
import type { Coach, Logs } from "./types";

afterEach(signOutAfterTest);

/** The clipboard, which the test browser does not have. */
function clipboard(works = true) {
  const writeText = vi.fn(() => (works ? Promise.resolve() : Promise.reject(new Error("no"))));
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  return writeText;
}

const row = (part: Partial<FollowUpRow> = {}): FollowUpRow => ({
  application_id: "a1",
  version: 2,
  company: "Test company",
  role: "UI Engineer",
  applied_on: "2026-11-20",
  day: 9,
  step: "nudge_1",
  due: true,
  next_on: "2026-11-29",
  usual: "No history with this company yet",
  draft: { subject: "Following up", body: "Hi [Recipient],\n\nAny news?\n\n[Your name]" },
  ...part,
});

const followUps = (rows: FollowUpRow[] = [row()], canDraft = true): FollowUps => ({
  counts: { waiting: rows.length, due: 1, ghosted: 0, replies_this_week: 0 },
  rows,
  can_draft: canDraft,
});

const FOLLOW = "GET /api/follow-ups";

describe("<FollowUpsScreen>", () => {
  it("copies the draft and only then marks it sent", async () => {
    const copy = clipboard();
    const server = await renderSignedIn(<FollowUpsScreen />, {
      [FOLLOW]: [ok(followUps()), ok(followUps([row({ step: "sent", due: false })]))],
      "POST /api/follow-ups/a1/sent": [ok({ event_id: "e1", application_id: "a1" })],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Copy and mark sent" }));

    expect(await screen.findByText(/Next check in 7 days/)).toBeVisible();
    expect(copy).toHaveBeenCalledWith(
      "Subject: Following up\n\nHi [Recipient],\n\nAny news?\n\n[Your name]",
    );
    expect(server.count("POST /api/follow-ups/a1/sent")).toBe(1);
  });

  it("does not mark it sent when nothing could be copied", async () => {
    clipboard(false);
    const server = await renderSignedIn(<FollowUpsScreen />, { [FOLLOW]: [ok(followUps())] });

    await userEvent.click(await screen.findByRole("button", { name: "Copy and mark sent" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("copy it by hand");
    expect(server.count("POST /api/follow-ups/a1/sent")).toBe(0);
  });

  it("shows that the draft is pending when the AI cannot write it", async () => {
    await renderSignedIn(<FollowUpsScreen />, {
      [FOLLOW]: [ok(followUps([row({ draft: null })]))],
      "POST /api/follow-ups/a1/draft": [
        problem(503, "ai_limits_reached", "The free AI limit is used up for now."),
      ],
    });

    expect(await screen.findByText("Drafts pending")).toBeVisible();
    expect(screen.getByText("The free AI limit is used up for now.")).toBeVisible();
  });

  it("explains a likely ghosted application and offers to close it", async () => {
    await renderSignedIn(<FollowUpsScreen />, {
      [FOLLOW]: [ok(followUps([row({ step: "ghosted", due: false, day: 25, draft: null })]))],
    });

    expect(await screen.findByText(/NxtRole has stopped reminding you/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Snooze 3 days" })).toBeNull();
    expect(screen.getByRole("button", { name: "Mark closed" })).toBeVisible();
  });

  it("says when there is nothing to follow up", async () => {
    await renderSignedIn(<FollowUpsScreen />, { [FOLLOW]: [ok(followUps([]))] });

    expect(await screen.findByText("Nothing to follow up")).toBeVisible();
  });
});

const offer = (part: Partial<OfferCheck> = {}): OfferCheck => ({
  application_id: "a1",
  version: 4,
  company: "Test company",
  role: "UI Engineer",
  stage: "offer",
  offer: {
    fixed: 1_900_000,
    variable: 200_000,
    bonus: 0,
    joining_bonus: 100_000,
    joining_date: null,
    reply_by: "2026-12-04",
    location: "Pune",
    work_mode: "hybrid",
    notice_days: null,
    notice_buyout: "",
  },
  days_left: 5,
  parts: [{ name: "Fixed pay", when: "Every month", rupees: 1_900_000, up_to: false }],
  total: 2_200_000,
  certain: 2_000_000,
  estimate: {
    financial_year: "2026-27",
    monthly: {
      gross: 158_333,
      income_tax: 14_300,
      provident_fund: 9_500,
      professional_tax: 208,
      in_hand: 134_325,
    },
    problem: null,
  },
  assumptions: { basic_percent: 50, pf_capped: false, professional_tax: 2_500 },
  letter: null,
  others: [],
  can_read_letter: true,
  ...part,
});

const OFFER_ID = "22222222-2222-4222-8222-222222222222";
const OFFER = `GET /api/offers/${OFFER_ID}?basic_percent=50&pf_capped=false&professional_tax=2500`;

describe("<OfferCheckScreen>", () => {
  it("shows the pay in hand line by line", async () => {
    await renderSignedIn(<OfferCheckScreen id={OFFER_ID} />, { [OFFER]: [ok(offer())] });

    expect(
      await screen.findByRole("heading", { name: "About ₹1.34 L a month in hand." }),
    ).toBeVisible();
    expect(screen.getByText("₹1,34,325")).toBeVisible();
    expect(screen.getByText("− ₹14,300")).toBeVisible();
    expect(screen.getByText(/An estimate, not tax advice/)).toBeVisible();
  });

  it("asks again with the PF cap", async () => {
    const server = await renderSignedIn(<OfferCheckScreen id={OFFER_ID} />, {
      [OFFER]: [ok(offer())],
      [`GET /api/offers/${OFFER_ID}?basic_percent=50&pf_capped=true&professional_tax=2500`]: [
        ok(offer()),
      ],
    });

    await userEvent.click(await screen.findByRole("button", { name: "₹15,000 cap" }));

    expect(
      server.count(
        `GET /api/offers/${OFFER_ID}?basic_percent=50&pf_capped=true&professional_tax=2500`,
      ),
    ).toBe(1);
  });

  it("copies the questions for HR", async () => {
    const copy = clipboard();
    await renderSignedIn(<OfferCheckScreen id={OFFER_ID} />, {
      [OFFER]: [
        ok(
          offer({
            letter: {
              status: "done",
              clauses: [{ name: "Notice period", quote: "90 days", plain: "Ask.", tag: "ask_hr" }],
              questions: ["Can it be 60 days?"],
              problem: null,
            },
          }),
        ),
      ],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Copy questions" }));

    expect(await screen.findByRole("button", { name: "✓ Copied" })).toBeVisible();
    expect(copy).toHaveBeenCalledWith("1. Can it be 60 days?");
    expect(screen.getByText("“90 days”")).toBeVisible();
    expect(screen.getByText(/1 clause deserves a question/)).toBeVisible();
  });

  it("says when no offer is recorded", async () => {
    await renderSignedIn(<OfferCheckScreen id={OFFER_ID} />, {
      [OFFER]: [problem(404, "not_found", "That item does not exist.")],
    });

    expect(await screen.findByText("No offer recorded")).toBeVisible();
  });

  it("warns when the year has no tax table", () => {
    const page = offer({
      estimate: { financial_year: "2027-28", monthly: null, problem: "No table." },
    });

    expect(headline(page)).toBe("₹22 L in year one.");
    expect(leadWords(page)).toContain("₹20 L is certain");
  });

  it("refuses the wrong file before sending it", () => {
    expect(fileProblem(new File(["x"], "a.txt", { type: "text/plain" }))).toMatch(/PDF or a Word/);
    const big = new File([new Uint8Array(6 * 1024 * 1024)], "a.pdf", {
      type: "application/pdf",
    });
    expect(fileProblem(big)).toMatch(/over 5 MB/);
    expect(fileProblem(new File(["x"], "a.pdf", { type: "application/pdf" }))).toBeNull();
  });
});

const coach = (part: Partial<Coach> = {}): Coach => ({
  week_start: "2026-11-23",
  week_end: "2026-11-29",
  applications: 4,
  since: "2026-11-02",
  headline: "4 sent so far: too few to see a pattern.",
  summary: "A group needs 5 applications before its reply rate means much.",
  advice: "Send 1 more application this week.",
  why: "More applications turn guesses into patterns.",
  planned: false,
  sections: [
    {
      title: "Speed: when you applied",
      note: "4 applications",
      rows: [{ label: "Within 24 hours", replied: 1, total: 4, percent: null }],
    },
  ],
  week: { applied: 2, replies: 1, interviews: 0, median_hours_to_apply: 1.67 },
  rule: null,
  ...part,
});

describe("the coach", () => {
  it("shows groups under five as too few", async () => {
    await renderSignedIn(<CoachScreen />, {
      "GET /api/progress/coach": [ok(coach())],
      "PUT /api/progress/coach/plan?planned=true": [
        ok({ event_id: "e1", task_id: "t1", planned: true }),
      ],
    });

    expect(await screen.findByText("1 of 4 · too few")).toBeVisible();
    expect(screen.getByText("1 h 40 m")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Add to next week" }));
    expect(await screen.findByText("Added to next week", { selector: "div" })).toBeVisible();
  });

  it("starts with what to do when nothing was sent", async () => {
    await renderSignedIn(<CoachScreen />, {
      "GET /api/progress/coach": [ok(coach({ applications: 0, since: null }))],
    });

    expect(await screen.findByText("No coach report yet")).toBeVisible();
  });

  it("writes times and groups plainly", () => {
    expect(duration(null)).toBe("none yet");
    expect(duration(0.5)).toBe("30 m");
    expect(duration(100)).toBe("4 days");
    expect(groupWords({ label: "x", replied: 5, total: 14, percent: 36 })).toBe("5 of 14 · 36%");
  });
});

const logs = (part: Partial<Logs> = {}): Logs => ({
  logs: [
    {
      id: "l1",
      version: 1,
      company: "Test company",
      role: "UI Engineer",
      held_on: "2026-11-20",
      round: "Technical",
      outcome: "waiting",
      feedback: "",
      questions: [
        {
          id: "q1",
          version: 1,
          text: "What is the event loop?",
          answer: "",
          better: "",
          improve: "",
          topic: "Event loop",
          improved: false,
          suggestion: {
            proposal_id: "p1",
            better: "It runs tasks in order.",
            improve: "Name microtasks.",
            topic: "Event loop",
          },
          resources: [],
        },
      ],
    },
  ],
  companies: 1,
  questions: 1,
  patterns: [{ topic: "Event loop", why: "Asked 1 time; still to improve." }],
  ...part,
});

describe("the interview log", () => {
  it("keeps a suggested answer only when asked", async () => {
    const server = await renderSignedIn(<ProgressScreen tab="log" />, {
      "GET /api/interview-logs": [ok(logs())],
      "POST /api/proposals/p1/approve": [ok({ proposal: {}, event_id: "e1" })],
    });

    await userEvent.click(await screen.findByRole("button", { name: /What is the event loop/ }));
    expect(screen.getByText("A better answer · AI suggestion")).toBeVisible();
    expect(server.count("POST /api/proposals/p1/approve")).toBe(0);
    await userEvent.click(screen.getByRole("button", { name: "Keep this answer" }));

    expect(await screen.findByText("Answer kept")).toBeVisible();
  });

  it("saves a new interview once and then drafts answers", async () => {
    const server = await renderSignedIn(<ProgressScreen tab="log" />, {
      "GET /api/interview-logs": [ok(logs({ logs: [], companies: 0, questions: 0 }))],
      "POST /api/interview-logs": [ok({ log_id: "l2", event_id: "e1", drafts: null })],
      "POST /api/interview-logs/l2/drafts": [ok({ drafts: 0, problem: "AI is not set up." })],
    });

    await userEvent.click(await screen.findByRole("button", { name: "+ Log an interview" }));
    const form = within(screen.getByRole("dialog"));
    await userEvent.click(form.getByRole("button", { name: "Save and draft answers" }));
    expect(form.getByText("Add the company.")).toBeVisible();
    expect(form.getByText("Add at least one question.")).toBeVisible();

    await userEvent.type(form.getByLabelText("Company"), "Test company");
    await userEvent.type(
      form.getByLabelText("Questions they asked (one per line)"),
      "One?{enter}{enter}Two?",
    );
    await userEvent.click(form.getByRole("button", { name: "Save and draft answers" }));

    await vi.waitFor(() => expect(server.count("POST /api/interview-logs/l2/drafts")).toBe(1));
    const [sent] = server.calls.filter((call) => call.route === "POST /api/interview-logs");
    expect(sent!.body).toMatchObject({ company: "Test company", questions: ["One?", "Two?"] });
    expect(sent!.headers["Idempotency-Key"]).toBeTruthy();
  });

  it("limits the number of questions", () => {
    const many = Array.from({ length: 21 }, (_, index) => `${index}?`).join("\n");

    const checked = logSchema.safeParse({
      company: "x",
      role: "",
      held_on: "2026-11-20",
      round: "",
      outcome: "waiting",
      questions: many,
      feedback: "",
    });

    expect(checked.success).toBe(false);
  });
});

describe("progress", () => {
  it("gives no rate for fewer than five applications", () => {
    expect(share(1, 4)).toBe("too few for a rate");
    expect(share(2, 5)).toBe("40% of applied");
  });

  it("starts with what to do", async () => {
    await renderSignedIn(<ProgressScreen tab="overview" />, {
      "GET /api/progress/overview?days=30": [
        ok({
          days: 30,
          funnel: { applied: 0, replied: 0, interviews: 0, offers: 0 },
          findings: [],
          cold: [],
          applications: 0,
        }),
      ],
    });

    expect(await screen.findByText("Not enough to show yet")).toBeVisible();
  });

  it("adds a skill to the plan", async () => {
    const server = await renderSignedIn(<ProgressScreen tab="learn" />, {
      "GET /api/progress/learn": [
        ok({
          matches: 4,
          skills: [
            { name: "GraphQL", jobs: 2, percent: 50, planned: false, task_id: null, resources: [] },
          ],
          topics: [],
          market: {
            titles: [],
            postings: 2,
            low: null,
            median: null,
            high: null,
            target: null,
          },
        }),
      ],
      "GET /api/progress/overview?days=30": [
        ok({
          days: 30,
          funnel: { applied: 0, replied: 0, interviews: 0, offers: 0 },
          findings: [],
          cold: [],
          applications: 0,
        }),
      ],
      "PUT /api/progress/learn": [ok({ event_id: "e1", task_id: "t1", planned: true })],
    });

    expect(await screen.findByText(/Too few postings state their pay/)).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Add to plan: GraphQL" }));

    expect(await screen.findByText("GraphQL added to your plan")).toBeVisible();
    const [sent] = server.calls.filter((call) => call.route === "PUT /api/progress/learn");
    expect(sent!.body).toEqual({ skill: "GraphQL", planned: true });
  });

  it("says where the owner's pay sits", () => {
    const market = { titles: [], postings: 9, low: 1, median: 1_400_000, high: 2 };

    expect(marketWords({ ...market, target: 1_600_000 })).toBe(
      "Your lowest pay, ₹16 L, is above the median.",
    );
    expect(marketWords({ ...market, target: null })).toBeNull();
  });
});

describe("<Week>", () => {
  const days = ["23", "24", "25", "26", "27", "28", "29"].map((day) => ({
    on: `2026-11-${day}`,
    items:
      day === "25"
        ? [
            {
              kind: "todo" as const,
              text: "Learn GraphQL",
              href: "/progress?tab=learn",
              task_id: "t1",
              version: 2,
            },
          ]
        : [],
  }));

  it("ticks a task off", async () => {
    const tick = vi.fn(() => Promise.resolve());
    await renderSignedIn(
      <Week days={days} nextWeek="" now={new Date("2026-11-25T05:00:00Z")} tick={tick} />,
      {},
    );

    // Drawn for wide screens and for phones.
    await userEvent.click(screen.getAllByRole("button", { name: "Done: Learn GraphQL" })[0]!);

    expect(tick).toHaveBeenCalledWith("t1", true, 2);
  });
});
