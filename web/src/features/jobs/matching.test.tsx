/** Phase 7 screens: scores, "Why it fits", labels, search, rules and the AI settings. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AiSettings, type Ai, type Evals } from "@/features/ai/AiSettings";
import { RulesContainer } from "@/features/rules/RulesContainer";
import type { Rule } from "@/features/rules/RulesList";
import { SearchResults } from "@/features/search/SearchResults";
import { ok, problem, type Reply } from "@/test/fakeApi";
import { renderSignedIn, signOutAfterTest } from "@/test/signedIn";
import { render } from "@testing-library/react";

import { listQuery } from "./api";
import { FitSection, FitSummary, LabelButtons, RuleNotice, ScoreMark } from "./Fit";
import type { Fit, JobDetail } from "./types";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
afterEach(signOutAfterTest);

const fit = (part: Partial<Fit> = {}): Fit => ({
  status: "scored",
  score: 83,
  score_a: 82,
  score_b: 84,
  unsure: false,
  reasons: [
    { kind: "good", point: "Your React work is their stack", quote: "React every day" },
    { kind: "gap", point: "They want testing", quote: "write automated tests" },
  ],
  missing_skills: ["Jest"],
  scored_at: "2026-11-29T05:00:00Z",
  older_profile: false,
  ...part,
});

describe("why it fits", () => {
  it("shows the score, both passes, quotes and what is missing", () => {
    render(<FitSection fit={fit()} />);

    expect(screen.getByText("scored twice: 82 and 84 · steady")).toBeVisible();
    expect(screen.getByText("“React every day”")).toBeVisible();
    expect(screen.getByText("Speaks against it:")).toBeInTheDocument();
    expect(screen.getByText(/Jest\./)).toBeVisible();
    expect(screen.getByText(/checked word for word/)).toBeVisible();
  });

  it.each<[Partial<Fit>, string]>([
    [{ status: "pending" }, "AI score pending. It finishes on the next scoring run."],
    [{ status: "not_scored" }, "Not scored yet."],
    [{ status: "no_profile" }, "Approve your profile first"],
    [{ status: "risky" }, "Risky jobs are not scored."],
    [{ unsure: true }, "unsure"],
    [{ reasons: [] }, "No reason passed the quote check"],
    [{ older_profile: true }, "earlier version of your profile"],
  ])("explains the state %o", (part, words) => {
    render(<FitSection fit={fit(part)} />);

    expect(screen.getByText(new RegExp(words))).toBeVisible();
  });

  it("has a short form beside the list", () => {
    render(<FitSummary job={{ fit: fit({ unsure: true }) } as JobDetail} />);

    expect(screen.getByText("83")).toBeVisible();
    expect(screen.getByText("% match · unsure")).toBeVisible();
  });

  it.each([
    [{ score: 91, unsure: false, score_pending: false }, "91%"],
    [{ score: 60, unsure: true, score_pending: false }, "60% · unsure"],
    [{ score: null, unsure: false, score_pending: true }, "score pending"],
  ])("marks a job in the list %o", (job, words) => {
    const { container } = render(<ScoreMark job={job} />);

    expect(container.textContent).toBe(words);
  });

  it("shows nothing for a job without a score", () => {
    const { container } = render(
      <ScoreMark job={{ score: null, unsure: false, score_pending: false }} />,
    );

    expect(container).toBeEmptyDOMElement();
  });

  it("saves the owner's answer, and pressing it again removes it", async () => {
    const choose = vi.fn(async () => {});
    render(<LabelButtons chosen="good" onChoose={choose} />);

    await userEvent.click(screen.getByRole("button", { name: "Not a fit" }));
    await userEvent.click(screen.getByRole("button", { name: "Good fit" }));

    expect(choose.mock.calls).toEqual([["not_for_me"], [null]]);
  });

  it("says which rules hide a job", () => {
    render(<RuleNotice rules={[{ rule_id: "1", text: "Hide jobs in Delhi" }]} />);

    expect(screen.getByRole("link", { name: "Change your rules" })).toHaveAttribute(
      "href",
      "/settings/sources",
    );
  });

  it("sends the match filter", () => {
    expect(
      listQuery(
        { segment: "all", sort: "match", postedWithin: null, remoteOnly: false, minScore: 80 },
        null,
      ),
    ).toBe("segment=all&sort=match&min_score=80");
  });
});

const found = {
  id: "j1",
  title: "UI Engineer",
  company: "Test company",
  city: "Pune",
  remote_type: "onsite",
  salary_text: null,
  trust: { level: "high", reason: "No warning signs found" },
  score: 88,
};
const SEARCH = "GET /api/search?q=react";

describe("search", () => {
  const open = (query: string, routes: Record<string, Reply[]>) =>
    renderSignedIn(<SearchResults query={query} onChosen={() => {}} />, routes);

  it("lists what was found, with where each result leads", async () => {
    await open(" react ", {
      [SEARCH]: [
        ok({
          jobs: [found],
          companies: [{ id: "c1", name: "React company", open_jobs: 2 }],
          notes: [
            {
              kind: "card",
              source_id: "a1",
              company: "Notes company",
              role: "UI",
              snippet: "react",
              href: "/pipeline?card=a1",
            },
          ],
          by_meaning: false,
        }),
      ],
    });

    expect(await screen.findByText("3 results for “react”")).toBeVisible();
    expect(screen.getByRole("link", { name: /React company/ })).toHaveAttribute(
      "href",
      "/companies/c1",
    );
    expect(screen.getByRole("link", { name: /Notes company/ })).toHaveAttribute(
      "href",
      "/pipeline?card=a1",
    );
    expect(screen.getByRole("link", { name: /UI Engineer/ })).toHaveAttribute("href", "/jobs/j1");
    expect(screen.getByText("Test company · Pune · 88% match")).toBeVisible();
    expect(screen.getByText("Searching words only for now.")).toBeVisible();
  });

  it("says when nothing is found", async () => {
    await open("react", {
      [SEARCH]: [ok({ jobs: [], companies: [], notes: [], by_meaning: true })],
    });

    expect(await screen.findByText(/Nothing found\./)).toBeVisible();
  });

  it("shows a problem in plain words", async () => {
    await open("react", { [SEARCH]: [problem(429, "rate_limited", "Too many attempts.")] });

    expect(await screen.findByText("Too many attempts.")).toBeVisible();
  });

  it("asks for two letters", async () => {
    const server = await open("r", {});

    expect(screen.getByText("Type at least two letters.")).toBeVisible();
    expect(server.calls.filter((call) => call.route.includes("search"))).toEqual([]);
  });
});

const rule = (part: Partial<Rule> = {}): Rule => ({
  id: "r1",
  kind: "exclude_title_word",
  text: "Hide job titles with the word “senior”",
  origin: "learned",
  status: "suggested",
  checked: true,
  editable: true,
  hid_count: 2,
  value: { word: "senior" },
  reason: "role_level",
  jobs: [{ job_id: "j1", title: "Senior Engineer", company: "Test company" }],
  version: 1,
  ...part,
});
const WATCHES = { "GET /api/company-watches": [ok({ items: [] })] };

describe("rules", () => {
  const open = (routes: Record<string, Reply[]>) =>
    renderSignedIn(<RulesContainer />, { ...WATCHES, ...routes });

  it("shows a suggestion with its reason and confirms it", async () => {
    const server = await open({
      "GET /api/rules": [ok({ items: [rule()] }), ok({ items: [rule({ status: "active" })] })],
      "PATCH /api/rules/r1": [ok({ rule: null, event_id: "e1" })],
    });

    expect(await screen.findByText("Suggested · needs your OK")).toBeVisible();
    expect(screen.getByText(/Senior Engineer at Test company/)).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: /^Confirm:/ }));

    expect(await screen.findByText("Rule confirmed")).toBeVisible();
    const sent = server.calls.find((call) => call.route === "PATCH /api/rules/r1");
    expect(sent?.body).toEqual({ status: "active", version: 1 });
  });

  it("dismisses a suggestion", async () => {
    const server = await open({
      "GET /api/rules": [ok({ items: [rule()] }), ok({ items: [] })],
      "PATCH /api/rules/r1": [ok({ rule: null, event_id: "e1" })],
    });

    await userEvent.click(await screen.findByRole("button", { name: /^Dismiss:/ }));

    expect(await screen.findByText(/Not suggested again for 30 days/)).toBeVisible();
    expect(server.calls.find((call) => call.route === "PATCH /api/rules/r1")?.body).toEqual({
      status: "dismissed",
      version: 1,
    });
  });

  it("edits and deletes a rule the owner added", async () => {
    const mine = rule({ origin: "you", status: "active", reason: null, jobs: [] });
    const server = await open({
      "GET /api/rules": [ok({ items: [mine] })],
      "PATCH /api/rules/r1": [ok({ rule: mine, event_id: "e1" })],
      "DELETE /api/rules/r1": [ok({ rule: null, event_id: "e2" })],
    });

    await userEvent.click(await screen.findByRole("button", { name: /^Edit:/ }));
    const word = screen.getByLabelText("Word in the job title");
    await userEvent.clear(word);
    await userEvent.type(word, "lead{Enter}");
    expect(await screen.findByText("Rule changed")).toBeVisible();
    await userEvent.click(await screen.findByRole("button", { name: /^Delete:/ }));

    expect(await screen.findByText("Rule deleted")).toBeVisible();
    expect(server.calls.find((call) => call.route === "PATCH /api/rules/r1")?.body).toEqual({
      value: { word: "lead" },
      version: 1,
    });
  });

  it("says when a rule cannot be checked, and sends its change to Search", async () => {
    await open({
      "GET /api/rules": [
        ok({
          items: [
            rule({
              kind: "exclude_company_type",
              origin: "you",
              status: "active",
              checked: false,
              editable: false,
              reason: null,
              jobs: [],
            }),
          ],
        }),
      ],
    });

    expect(await screen.findByText(/Not checked yet/)).toBeVisible();
    expect(screen.getByRole("link", { name: /^Change:/ })).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Delete:/ })).toBeNull();
  });

  it("adds a rule, after asking for its word", async () => {
    const server = await open({
      "GET /api/rules": [ok({ items: [] })],
      "POST /api/rules": [{ status: 201, body: { rule: null, event_id: "e1" } }],
    });

    await userEvent.click(await screen.findByRole("button", { name: "+ Add a rule" }));
    await userEvent.selectOptions(screen.getByLabelText("What should the rule do?"), [
      "exclude_city",
    ]);
    await userEvent.click(screen.getByRole("button", { name: "Add rule" }));
    expect(screen.getByText("Type at least two letters.")).toBeVisible();
    await userEvent.type(screen.getByLabelText("City"), "Delhi{Enter}");

    expect(await screen.findByText("Rule added")).toBeVisible();
    expect(server.calls.find((call) => call.route === "POST /api/rules")?.body).toEqual({
      kind: "exclude_city",
      value: { city: "Delhi" },
    });
  });
});

describe("AI settings", () => {
  const ai: Ai = {
    status: "normal",
    provider: "groq",
    models: [{ role: "main", name: "model-a" }],
    requests_per_day: 1000,
    tokens_per_day: 200000,
    usage: [
      { day: "2026-11-29", model: "model-a", requests: 6, tokens_in: 9000, tokens_out: 1000 },
    ],
  };
  const evals: Evals = {
    labels: 8,
    examples: 4,
    needed: 16,
    passing_percent: 85,
    last: { ran_at: "2026-11-29T06:00:00Z", compared: 4, agreed: 3, passed: null },
    scored: 12,
    waiting: 1,
  };
  const now = new Date("2026-11-29T10:00:00Z");

  it("shows today's use and how the test went", () => {
    render(<AiSettings ai={ai} evals={evals} now={now} />);

    expect(screen.getByText("6 calls today · 10,000 tokens")).toBeVisible();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "5");
    const tests = within(screen.getByRole("region", { name: "AI tests" }));
    expect(tests.getByText("3 of 4 (75%)")).toBeVisible();
    expect(tests.getByText("16 more answers needed")).toBeVisible();
  });

  it("says when nothing has been tested and AI is not set up", () => {
    render(
      <AiSettings
        ai={{ ...ai, status: "not_set_up", usage: [] }}
        evals={{ ...evals, last: null }}
        now={now}
      />,
    );

    expect(screen.getByText("Not set up")).toBeVisible();
    expect(screen.getByText("Not tested yet")).toBeVisible();
  });
});
