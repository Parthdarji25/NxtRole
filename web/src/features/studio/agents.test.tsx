/** Phase 10 screens: Studio, the application pack, the resume, preparation and the agents. */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AgentSettings } from "@/features/agents/AgentSettings";
import { CompanyScreen } from "@/features/prepare/CompanyScreen";
import { researching } from "@/features/prepare/useResearch";
import { PrepareListScreen, PrepareScreen, salaryAnswer } from "@/features/prepare/PrepareScreen";
import type { CompanyView, Mock, Prepare } from "@/features/prepare/types";
import { lines } from "@/features/resume/Editor";
import { replaceLine, ResumeScreen } from "@/features/resume/ResumeScreen";
import type { ResumeBody, ResumePage } from "@/features/resume/types";
import { ok, problem } from "@/test/fakeApi";
import { renderSignedIn, signOutAfterTest } from "@/test/signedIn";

import { blanksIn, messageText, packText } from "./copy";
import { checkWords, PackScreen, working } from "./PackScreen";
import { pendingWords, StudioScreen } from "./StudioScreen";
import type { Detail, Documents, Message, Pack } from "./types";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

afterEach(signOutAfterTest);

const ID = "11111111-1111-4111-8111-111111111111";
const APP = "22222222-2222-4222-8222-222222222222";
const COMPANY = "33333333-3333-4333-8333-333333333333";

/** The clipboard, which the test browser does not have. */
function clipboard(works = true) {
  const writeText = vi.fn(() => (works ? Promise.resolve() : Promise.reject(new Error("no"))));
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  return writeText;
}

const PACK: Pack = {
  bullets: [{ text: "Built the test screens.", facts: ["F1"] }],
  note: "Hello, I would like to apply.",
  answers: [{ question: "What is your notice period?", answer: "[1]" }],
  blanks: [{ number: 1, label: "your notice period" }],
};

const pack = (part: Partial<Detail<Pack>> = {}): Detail<Pack> => ({
  id: ID,
  kind: "pack",
  title: "Test role",
  status: "draft",
  tone: "warm",
  version: 2,
  current: 1,
  body: PACK,
  checks: { checked: 3, removed: 0, invented: 0, rewrites: 0, tool_calls: 4 },
  made_by: "ai",
  versions: [{ number: 1, made_by: "ai", created_at: "2026-11-29T02:00:00Z" }],
  blanks: ["[1]"],
  job: {
    id: "j1",
    title: "Test role",
    company: "Test company",
    company_id: COMPANY,
    apply_url: "https://example.com/apply",
    closed: false,
  },
  application_id: null,
  keywords: null,
  run: null,
  ...part,
});

const message = (part: Partial<Detail<Message>> = {}): Detail<Message> => ({
  ...(pack() as unknown as Detail<Message>),
  kind: "cover_letter",
  title: "Cover note",
  body: { subject: "Application", body: "Hello [Recipient]." },
  blanks: ["[Recipient]"],
  ...part,
});

const documents = (part: Partial<Documents> = {}): Documents => ({
  documents: [
    {
      id: ID,
      kind: "cover_letter",
      title: "Cover note",
      status: "draft",
      company: "Test company",
      updated_at: "2026-11-29T02:00:00Z",
      blanks: 1,
    },
  ],
  waiting: [],
  ...part,
});

const PROFILE = { "GET /api/profile": [ok({ approved: true })] };
const DOCUMENT = `GET /api/documents/${ID}`;

describe("the words around drafts", () => {
  it("finds each blank once", () => {
    expect(blanksIn("Hi [Recipient], [1]", "[1] and [Your name]")).toEqual([
      "[Recipient]",
      "[1]",
      "[Your name]",
    ]);
  });

  it("copies a message with its subject, and a pack as one text", () => {
    expect(messageText({ subject: "S", body: "B" })).toBe("Subject: S\n\nB");
    expect(packText(PACK)).toBe(
      "• Built the test screens.\n\nHello, I would like to apply.\n\nWhat is your notice period?\n[1]",
    );
  });

  it("counts what waits for review", () => {
    expect(pendingWords(documents({ documents: [] }))).toBe("Nothing waits for you.");
    expect(pendingWords(documents())).toBe("1 thing needs your review");
  });

  it("says what the checks found, and when the words are the owner's", () => {
    expect(checkWords(pack({ checks: { checked: 5, invented: 0, removed: 1 } }))).toBe(
      "5 claims checked against your profile facts · 0 invented · 1 left out because your facts do not say it",
    );
    expect(checkWords(pack({ made_by: "you" }))).toBe("This version holds your own changes.");
  });

  it("stops watching a run that waits and says why", () => {
    const run = { id: "r", tool_calls: 0, steps: [] };
    const making = (status: "queued" | "running", why: string | null) =>
      pack({ status: "making", run: { ...run, status, problem: why } });
    expect(working(making("queued", null))).toBe(true);
    expect(working(making("running", null))).toBe(true);
    expect(working(making("queued", "The free AI limit is used up."))).toBe(false);
    expect(working(pack())).toBe(false);
  });
});

describe("<StudioScreen>", () => {
  it("says there is nothing to review", async () => {
    await renderSignedIn(<StudioScreen />, {
      ...PROFILE,
      "GET /api/documents": [ok(documents({ documents: [] }))],
    });

    expect(await screen.findByText("Nothing to review")).toBeVisible();
  });

  it("keeps Approve locked while a blank is empty", async () => {
    await renderSignedIn(<StudioScreen />, {
      ...PROFILE,
      "GET /api/documents": [ok(documents())],
      [DOCUMENT]: [ok(message())],
    });

    expect(await screen.findByRole("button", { name: "Approve" })).toBeDisabled();
    expect(screen.getByText("Fill [Recipient] before approving.")).toBeVisible();
  });

  it("marks it sent only after it was copied", async () => {
    const copy = clipboard();
    const server = await renderSignedIn(<StudioScreen />, {
      ...PROFILE,
      "GET /api/documents": [ok(documents())],
      [DOCUMENT]: [ok(message({ status: "approved" }))],
      [`POST /api/documents/${ID}/sent`]: [ok({ event_id: "e1" })],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Copy and mark sent" }));

    expect(await screen.findByText(/Send it from your own email/)).toBeVisible();
    expect(copy).toHaveBeenCalledWith("Subject: Application\n\nHello [Recipient].");
    expect(server.count(`POST /api/documents/${ID}/sent`)).toBe(1);
  });

  it("saves only the words that can be edited", async () => {
    const server = await renderSignedIn(<StudioScreen />, {
      ...PROFILE,
      "GET /api/documents": [ok(documents())],
      [DOCUMENT]: [
        ok(message({ body: { subject: "Application", body: "Hello.", context: "Their note" } })),
      ],
      [`PUT /api/documents/${ID}`]: [ok({ event_id: "e1" })],
    });

    await userEvent.type(await screen.findByLabelText("Subject"), " today");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(server.count(`PUT /api/documents/${ID}`)).toBe(1));
    expect(server.calls.find((call) => call.route.startsWith("PUT"))?.body).toEqual({
      version: 2,
      body: { subject: "Application today", body: "Hello." },
    });
  });

  it("asks before writing over the owner's own changes", async () => {
    const server = await renderSignedIn(<StudioScreen />, {
      ...PROFILE,
      "GET /api/documents": [ok(documents())],
      [DOCUMENT]: [ok(message({ made_by: "you" }))],
      [`POST /api/documents/${ID}/rewrite`]: [
        problem(409, "edited_by_you", "You changed this draft."),
        ok({ event_id: "e2" }),
      ],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Formal" }));
    const dialog = await screen.findByRole("dialog", { name: "Replace your changes?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Write it again" }));

    expect(await screen.findByText("Written again")).toBeVisible();
    const sent = server.calls.filter((call) => call.route.endsWith("/rewrite"));
    expect(sent.map((call) => call.body)).toEqual([
      { version: 2, tone: "formal", replace_edits: false },
      { version: 2, tone: "formal", replace_edits: true },
    ]);
  });
});

describe("<PackScreen>", () => {
  it("never asks about an address that cannot be a pack", async () => {
    const server = await renderSignedIn(<PackScreen id="x1" />, {});

    expect(screen.getByText("This pack is not here")).toBeVisible();
    expect(server.calls.filter((call) => call.route.includes("/api/documents"))).toEqual([]);
  });

  it("leaves a blank for the owner, and unlocks approval once it is filled and saved", async () => {
    const filled = { ...PACK, answers: [{ ...PACK.answers[0]!, answer: "30 days" }] };
    const server = await renderSignedIn(<PackScreen id={ID} />, {
      [DOCUMENT]: [ok(pack()), ok(pack({ body: filled, current: 2, version: 3, blanks: [] }))],
      [`PUT /api/documents/${ID}`]: [ok({ event_id: "e1" })],
      [`POST /api/documents/${ID}/approve`]: [ok({ event_id: "e2" })],
    });

    expect(await screen.findByText(/your notice period is not in your profile/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Approve pack" })).toBeDisabled();

    const answer = screen.getByLabelText("What is your notice period?");
    await userEvent.clear(answer);
    await userEvent.type(answer, "30 days");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(screen.getByRole("button", { name: "Approve pack" })).toBeEnabled());
    await userEvent.click(screen.getByRole("button", { name: "Approve pack" }));
    await waitFor(() => expect(server.count(`POST /api/documents/${ID}/approve`)).toBe(1));
    const saved = server.calls.find((call) => call.route === `PUT /api/documents/${ID}`);
    expect(saved?.body).toMatchObject({ version: 2, body: { answers: filled.answers } });
  });

  it("offers the company's own page once approved, and never submits anything", async () => {
    await renderSignedIn(<PackScreen id={ID} />, {
      [DOCUMENT]: [ok(pack({ status: "approved" }))],
    });

    const link = await screen.findByRole("link", { name: /Open the application page/ });
    expect(link).toHaveAttribute("href", "https://example.com/apply");
    expect(screen.getByText(/You submit it yourself/)).toBeVisible();
  });

  it("says why a run is waiting and lets it be tried again", async () => {
    const waiting = pack({
      status: "making",
      run: {
        id: "r1",
        status: "queued",
        problem: "The free AI limit is used up for now.",
        tool_calls: 2,
        steps: [{ name: "job_posts", ok: true, summary: "3 posts" }],
      },
    });
    const server = await renderSignedIn(<PackScreen id={ID} />, {
      [DOCUMENT]: [ok(waiting)],
      [`POST /api/documents/${ID}/retry`]: [ok({ document_id: ID, run_id: "r1" })],
    });

    expect(await screen.findByText(/The free AI limit is used up/)).toBeVisible();
    expect(screen.getByText("Counted their job posts")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Retry now" }));

    await waitFor(() => expect(server.count(`POST /api/documents/${ID}/retry`)).toBe(1));
  });

  it("says when a run did not finish", async () => {
    await renderSignedIn(<PackScreen id={ID} />, {
      [DOCUMENT]: [
        ok(
          pack({
            status: "failed",
            run: {
              id: "r1",
              status: "failed",
              problem: "The agent took too long.",
              tool_calls: 6,
              steps: [],
            },
          }),
        ),
      ],
    });

    expect(await screen.findByText("The agent took too long.")).toBeVisible();
  });
});

const BODY: ResumeBody = {
  template: "classic",
  contact: { name: "Test Person", email: "you@example.com", phone: "", links: [] },
  headline: "UI Engineer",
  summary: "I build screens.",
  skills: ["React"],
  experience: [
    { title: "Engineer", company: "Test company", dates: "2024", bullets: ["Built screens."] },
  ],
  projects: [],
  education: [],
  certifications: [],
};

const resume = (part: Partial<ResumePage> = {}): ResumePage => ({
  has_profile: true,
  resumes: [],
  id: null,
  title: "Master resume",
  version: 0,
  body: BODY,
  blanks: [],
  ats: { score: 80, checks: [], lines: 20, one_page: true },
  keywords: null,
  jobs: [],
  ...part,
});

describe("the resume", () => {
  it("reads one item from each line", () => {
    expect(lines(" one \n\n two\n")).toEqual(["one", "two"]);
  });

  it("swaps only the line that was accepted", () => {
    const changed = replaceLine(BODY, "Built screens.", "Built accessible screens.");
    expect(changed.experience[0]!.bullets).toEqual(["Built accessible screens."]);
    expect(changed.summary).toBe(BODY.summary);
  });

  it("keeps exports locked while a blank is empty", async () => {
    await renderSignedIn(<ResumeScreen />, {
      ...PROFILE,
      "GET /api/resume": [ok(resume({ blanks: ["[1]"] }))],
    });

    expect(await screen.findByText(/Fill in \[1\] before you send it/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Download PDF" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Download .tex" })).toBeDisabled();
  });

  it("saves a first version under a name", async () => {
    const server = await renderSignedIn(<ResumeScreen />, {
      ...PROFILE,
      "GET /api/resume": [ok(resume())],
      "POST /api/resume": [ok({ document_id: ID, event_id: "e1" })],
      [`GET /api/resume?id=${ID}`]: [
        ok(
          resume({
            id: ID,
            version: 1,
            resumes: [
              { id: ID, title: "Master resume", job_id: null, updated_at: "2026-11-29T02:00:00Z" },
            ],
          }),
        ),
      ],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Save this resume" }));
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(server.count(`GET /api/resume?id=${ID}`)).toBe(1));
    const saved = server.calls.find((call) => call.route === "POST /api/resume");
    expect(saved?.body).toEqual({ title: "Master resume", body: BODY, job_id: null });
  });
});

const view = (part: Partial<CompanyView> = {}): CompanyView => ({
  company_id: COMPANY,
  company: "Test company",
  brief: null,
  sources: [],
  made_at: null,
  stale: false,
  tool_calls: 0,
  run_status: null,
  problem: null,
  history: [],
  ...part,
});

const prepare = (part: Partial<Prepare> = {}): Prepare => ({
  application_id: APP,
  job_id: "j1",
  company: "Test company",
  role: "Test role",
  company_view: view(),
  rounds: [],
  asked: [],
  predicted: [],
  behavioural: ["Tell me about yourself."],
  salary: { count: 1, low: null, median: null, high: null, words: ["test"] },
  done: [],
  mock_id: null,
  ...part,
});

const BRIEF = `GET /api/companies/${COMPANY}/brief`;

describe("preparing", () => {
  it("only suggests a pay answer when there is a range", () => {
    expect(salaryAnswer(prepare().salary)).toBeNull();
    expect(
      salaryAnswer({ count: 3, low: 1_000_000, median: 1_500_000, high: 2_000_000, words: [] }),
    ).toContain("a year");
  });

  it("does not spin for research that waits and says why", () => {
    expect(researching(view({ run_status: "queued" }))).toBe(true);
    expect(researching(view({ run_status: "queued", problem: "Used up." }))).toBe(false);
    expect(researching(view({ run_status: "failed" }))).toBe(false);
  });

  it("says there are no interviews", async () => {
    await renderSignedIn(<PrepareListScreen />, {
      "GET /api/prepare": [ok({ interviews: [] })],
    });

    expect(await screen.findByText("No interviews booked")).toBeVisible();
  });

  it("asks for research, and says so when too few posts state pay", async () => {
    const server = await renderSignedIn(<PrepareScreen id={APP} />, {
      [`GET /api/prepare/${APP}`]: [
        ok(prepare()),
        ok(prepare({ company_view: view({ run_status: "running" }) })),
      ],
      [`POST /api/companies/${COMPANY}/research`]: [ok({ run_id: "r1" })],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Research the company" }));
    expect(await screen.findByText(/Reading their public pages/)).toBeVisible();
    expect(server.count(`POST /api/companies/${COMPANY}/research`)).toBe(1);

    await userEvent.click(screen.getByRole("button", { name: /Salary/ }));
    expect(screen.getByText(/Too few postings state their pay/)).toBeVisible();
  });

  it("runs a typed mock interview and shows the feedback", async () => {
    const mock: Mock = {
      id: ID,
      application_id: APP,
      company: "Test company",
      questions: ["Tell me about yourself.", "Why this role?"],
      answers: [],
      version: 1,
    };
    const server = await renderSignedIn(<PrepareScreen id={APP} />, {
      [`GET /api/prepare/${APP}`]: [ok(prepare())],
      "POST /api/mock-interviews": [ok({ mock_id: ID })],
      [`GET /api/mock-interviews/${ID}`]: [ok(mock)],
      [`POST /api/mock-interviews/${ID}/answer`]: [
        ok({
          ...mock,
          version: 2,
          answers: [
            {
              index: 0,
              answer: "I build screens.",
              feedback: { rating: "ok", heard: "Clear.", improve: "Add a result.", better: "…" },
            },
          ],
        }),
      ],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Start mock interview" }));
    await userEvent.type(await screen.findByLabelText("Your answer"), "I build screens.");
    await userEvent.click(screen.getByRole("button", { name: "Get feedback" }));

    expect(await screen.findByText("Add a result.")).toBeVisible();
    const sent = server.calls.find((call) => call.route.endsWith("/answer"));
    expect(sent?.body).toEqual({ index: 0, answer: "I build screens.", version: 1 });
  });

  it("shows only what was found about a company, with links", async () => {
    await renderSignedIn(<CompanyScreen id={COMPANY} />, {
      [BRIEF]: [
        ok(
          view({
            made_at: "2026-11-29T02:00:00Z",
            brief: {
              what: null,
              stack: [{ name: "React", count: 2 }],
              recent: [],
              open_source: [],
              hiring: { open_jobs: 1, titles: ["Test role"] },
              questions: [],
              not_found: ["Public blog posts"],
            },
            sources: [{ label: "Careers page", url: "https://example.com", on: "2026-11-29" }],
          }),
        ),
      ],
    });

    expect(await screen.findByRole("heading", { name: "Test company" })).toBeVisible();
    expect(screen.getAllByText("Not found in any source.")).toHaveLength(2);
    expect(screen.getByRole("link", { name: /Careers page/ })).toHaveAttribute(
      "rel",
      "noopener noreferrer",
    );
  });
});

describe("<AgentSettings>", () => {
  it("switches overnight packs off, with Undo", async () => {
    const server = await renderSignedIn(<AgentSettings />, {
      "GET /api/settings/agents": [
        ok({ overnight_packs: true, version: 1 }),
        ok({ overnight_packs: true, version: 3 }),
      ],
      "PUT /api/settings/agents": [
        ok({ agents: { overnight_packs: false, version: 2 }, event_id: "e1" }),
      ],
      "POST /api/events/e1/undo": [ok({})],
    });

    const toggle = await screen.findByRole("switch", { name: "Overnight application packs" });
    expect(toggle).toBeChecked();
    await userEvent.click(toggle);
    await waitFor(() => expect(toggle).not.toBeChecked());
    // The message library needs a pointer feature the test browser lacks.
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));

    await waitFor(() => expect(toggle).toBeChecked());
    expect(server.calls.find((call) => call.route.startsWith("PUT"))?.body).toEqual({
      overnight_packs: false,
      version: 1,
    });
  });
});
