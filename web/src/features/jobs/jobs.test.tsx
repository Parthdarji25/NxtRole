import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CompaniesContainer } from "@/features/companies/CompaniesContainer";
import type { Watch } from "@/features/companies/types";
import { SafetyContainer } from "@/features/safety/SafetyContainer";
import { ok, problem, type Reply } from "@/test/fakeApi";
import { renderSignedIn, signOutAfterTest } from "@/test/signedIn";

import { listQuery } from "./api";
import { JobDetailContainer } from "./JobDetailContainer";
import { JobsContainer } from "./JobsContainer";
import type { Filters, JobDetail, JobItem, JobList } from "./types";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

const ID = "11111111-1111-4111-8111-111111111111";

// Invented values, plainly made for tests.
const job = (part: Partial<JobItem> = {}): JobItem => ({
  id: ID,
  title: "Test role",
  company: "Test company",
  company_id: "c1",
  city: "Pune",
  location: "Pune",
  remote_type: "onsite",
  salary_text: null,
  salary_min_inr: null,
  salary_max_inr: null,
  experience_min: null,
  experience_max: null,
  posted_at: null,
  first_seen_at: "2026-11-20T10:00:00+05:30",
  closed_at: null,
  sources: ["Greenhouse"],
  repost_count: 0,
  added_by_you: false,
  url: "https://careers.example.com/1",
  trust: { level: "high", reason: "No warning signs found" },
  saved: false,
  score: null,
  unsure: false,
  score_pending: false,
  ...part,
});

const STATE = {
  saved: false,
  skipped: false,
  skip_reason: null,
  hidden: false,
  hidden_by: null,
  kept_despite_risky: false,
} as const;

const detail = (part: Partial<JobDetail> = {}): JobDetail => ({
  ...job(),
  description: "<b>Plain words</b>",
  apply_url: null,
  notice_requirement: null,
  days_open: 8,
  signals: [
    {
      rule: "asks_for_money",
      status: "pass",
      label: "Asks for no money",
      quote: null,
      fact: "No fee is asked for",
      by: "code",
    },
  ],
  checked_at: null,
  sightings: [{ source: "Greenhouse", url: null, seen_at: "2026-11-20T10:00:00+05:30" }],
  state: { ...STATE },
  company_info: {
    name: "Test company",
    watch_id: "w1",
    feed_kind: "greenhouse",
    open_jobs: 4,
    careers_url: null,
    watching_since: "2026-11-01T09:00:00+05:30",
    alerts_on: true,
    signal: null,
    roles: [],
  },
  people: [],
  similar: 0,
  fit: {
    status: "not_scored",
    score: null,
    score_a: null,
    score_b: null,
    unsure: false,
    reasons: [],
    missing_skills: [],
    scored_at: null,
    older_profile: false,
  },
  label: null,
  hidden_by_rules: [],
  applied_at: null,
  ...part,
});

const RISKY = detail({
  trust: { level: "risky", reason: "Asks for money" },
  signals: [
    {
      rule: "asks_for_money",
      status: "fail",
      label: "Asks for money",
      quote: "Pay a fee.",
      fact: null,
      by: "code",
    },
  ],
  similar: 1,
});

const watch = (part: Partial<Watch> = {}): Watch => ({
  id: "w1",
  company_id: "c1",
  name: "Test company",
  careers_url: null,
  feed_kind: "greenhouse",
  alerts_on: true,
  paused: false,
  last_checked_at: "2026-11-28T09:00:00+05:30",
  problem: null,
  open_jobs: 4,
  new_today: 0,
  ...part,
});

const list = (items: JobItem[], part: Partial<JobList> = {}): JobList => ({
  items,
  next_cursor: null,
  counts: { all: items.length, saved: 0, companies: 1 },
  outside_rules: [],
  hidden: { older: 0, set_aside: 0, by_safety: 0, by_rules: 0 },
  ...part,
});

const LIST = "GET /api/jobs?segment=all&sort=match";
const DETAIL = `GET /api/jobs/${ID}`;
const STATE_PUT = `PUT /api/jobs/${ID}/state`;
const WATCHES = "GET /api/company-watches";

const open = (screenToShow: React.ReactNode, routes: Record<string, Reply[]>) =>
  renderSignedIn(screenToShow, {
    [WATCHES]: [ok({ items: [watch()] })],
    "GET /api/sources": [ok({ items: [] })],
    ...routes,
  });

const bodyOf = (server: Awaited<ReturnType<typeof open>>, route: string) =>
  server.calls.find((call) => call.route === route)!.body;

const press = (name: string | RegExp) => userEvent.click(screen.getByRole("button", { name }));
/** The message library captures the pointer, which the test browser cannot do. */
const pressUndo = () => fireEvent.click(screen.getByRole("button", { name: "Undo" }));

afterEach(() => {
  signOutAfterTest();
  push.mockReset();
});

describe("what the list asks for", () => {
  const filters: Filters = {
    segment: "all",
    sort: "salary",
    postedWithin: 7,
    remoteOnly: true,
    minScore: null,
  };

  it("sends the filters of the chosen view only", () => {
    expect(listQuery(filters, "c1")).toBe("segment=all&sort=salary&remote=true&posted_within=7");
    expect(listQuery({ ...filters, segment: "saved" }, null)).toBe(
      "segment=saved&sort=salary&remote=true",
    );
    expect(listQuery({ ...filters, segment: "companies" }, "c1")).toBe(
      "segment=all&sort=salary&remote=true&company_id=c1",
    );
  });
});

describe("the Jobs screen with the API", () => {
  it("lists every age at first, and shows the first job beside the list", async () => {
    const server = await open(<JobsContainer />, {
      [LIST]: [ok(list([job()]))],
      [DETAIL]: [ok(detail())],
    });

    expect(await screen.findByRole("article", { name: "Test role" })).toBeVisible();
    // No "posted within" is sent (D-057).
    expect(server.count(LIST)).toBeGreaterThan(0);
    expect(screen.getByLabelText("Posted")).toHaveValue("");
  });

  it("says what to do when no company is watched", async () => {
    await open(<JobsContainer />, {
      [LIST]: [ok(list([]))],
      [WATCHES]: [ok({ items: [] })],
    });

    expect(await screen.findByRole("link", { name: /Watch companies/ })).toHaveAttribute(
      "href",
      "/settings/sources",
    );
  });

  it("offers Retry when the list cannot be read", async () => {
    await open(<JobsContainer />, {
      [LIST]: [problem(500, "server_error", "It broke."), ok(list([]))],
    });

    expect(await screen.findByRole("alert")).toHaveTextContent("It broke.");
    await press(/Retry|Try again/);

    expect(await screen.findByText("Nothing matches these filters.")).toBeVisible();
  });

  it("opens the new job's page after adding it by hand", async () => {
    const server = await open(<JobsContainer />, {
      [LIST]: [ok(list([]))],
      "POST /api/jobs": [{ status: 201, body: { job_id: ID } }],
    });
    await screen.findByText("Nothing matches these filters.");

    await press("+ Add a job");
    await press("No link? Fill it in by hand");
    await userEvent.type(screen.getByLabelText("Job title"), "Test role");
    await userEvent.type(screen.getByLabelText("Company"), "Test company");
    await press("Save job");

    await vi.waitFor(() => expect(push).toHaveBeenCalledWith(`/jobs/${ID}`));
    expect(bodyOf(server, "POST /api/jobs")).toMatchObject({
      title: "Test role",
      link: null,
      add_anyway: false,
    });
  });

  it("keeps a link that may not be read, and offers the job NxtRole already has", async () => {
    const server = await open(<JobsContainer />, {
      [LIST]: [ok(list([]))],
      "POST /api/jobs/from-link": [problem(422, "login_site", "That site needs a login.")],
      "POST /api/jobs": [
        {
          status: 409,
          body: { detail: { code: "duplicate_found", message: "Twice.", job_id: ID } },
        },
      ],
    });
    await screen.findByText("Nothing matches these filters.");

    await press("+ Add a job");
    await userEvent.type(screen.getByLabelText("Paste the job link"), "https://example.com/1");
    await press("Get details");
    await userEvent.click(
      await screen.findByRole("button", { name: "Fill in the details by hand" }),
    );
    await userEvent.type(screen.getByLabelText("Job title"), "Test role");
    await userEvent.type(screen.getByLabelText("Company"), "Test company");
    await press("Save job");

    expect(await screen.findByRole("link", { name: "Open it" })).toHaveAttribute(
      "href",
      `/jobs/${ID}`,
    );
    expect(bodyOf(server, "POST /api/jobs")).toMatchObject({ link: "https://example.com/1" });
    expect(push).not.toHaveBeenCalled();
  });
});

describe("a job's page with the API", () => {
  it("never asks the API about an address that cannot be a job", async () => {
    const server = await open(<JobDetailContainer id="x1" />, {});

    expect(screen.getByText("This job is not here")).toBeVisible();
    expect(server.calls.filter((call) => call.route.includes("/api/jobs"))).toEqual([]);
  });

  it("says a job that is gone is not here", async () => {
    await open(<JobDetailContainer id={ID} />, {
      [DETAIL]: [problem(404, "not_found")],
    });

    expect(await screen.findByText("This job is not here")).toBeVisible();
  });

  it("shows the posting's words as text, never as HTML, and when it was first seen", async () => {
    await open(<JobDetailContainer id={ID} />, { [DETAIL]: [ok(detail())] });

    expect(await screen.findByText("<b>Plain words</b>")).toBeVisible();
    expect(screen.getByText(/First seen 20 Nov 2026\./)).toBeVisible();
  });

  it("saves the reason for Not for me, and Undo takes it back", async () => {
    const server = await open(<JobDetailContainer id={ID} />, {
      [DETAIL]: [
        ok(detail()),
        ok(detail({ state: { ...STATE, skipped: true, skip_reason: "location" } })),
        ok(detail()),
      ],
      [STATE_PUT]: [ok({ state: STATE, event_id: "e1" })],
      "POST /api/events/e1/undo": [ok({})],
    });
    await screen.findByRole("heading", { name: "Test role" });

    await press("Location");
    await screen.findByText("Moved out of your list");
    pressUndo();

    expect(await screen.findByText("Change undone")).toBeVisible();
    expect(bodyOf(server, STATE_PUT)).toEqual({ skipped: true, skip_reason: "location" });
    expect(server.count("POST /api/events/e1/undo")).toBe(1);
  });

  it("hides similar posts together, and one Undo brings all back", async () => {
    const server = await open(<JobDetailContainer id={ID} />, {
      [DETAIL]: [
        ok(RISKY),
        ok({ ...RISKY, state: { ...STATE, hidden: true, hidden_by: "trust" } }),
        ok(RISKY),
      ],
      [`POST /api/jobs/${ID}/hide-similar`]: [ok({ hidden_count: 2, event_ids: ["e1", "e2"] })],
      "POST /api/events/e1/undo": [ok({})],
      "POST /api/events/e2/undo": [ok({})],
    });
    await screen.findByRole("heading", { name: "Test role" });
    // A risky post is never called the official page.
    expect(screen.queryByRole("link", { name: /official/ })).toBeNull();

    await press("Hide it and similar posts");
    expect(
      await screen.findByText("Hidden, with 1 other post that uses the same contact"),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Show it again" })).toBeVisible();
    pressUndo();

    expect(await screen.findByText("Change undone")).toBeVisible();
    expect(server.count("POST /api/events/e1/undo")).toBe(1);
    expect(server.count("POST /api/events/e2/undo")).toBe(1);
  });

  it("sends which check was wrong", async () => {
    const server = await open(<JobDetailContainer id={ID} />, {
      [DETAIL]: [ok(RISKY)],
      [`POST /api/jobs/${ID}/trust-report`]: [{ status: 204 }],
    });
    await screen.findByRole("heading", { name: "Test role" });

    await press("Wrong call? Tell us");
    await press("Save report");

    expect(await screen.findByText(/Saved\. The rule will get a test/)).toBeVisible();
    expect(bodyOf(server, `POST /api/jobs/${ID}/trust-report`)).toEqual({
      rule: "asks_for_money",
      note: null,
    });
  });
});

describe("watched companies with the API", () => {
  const found = {
    name: "Another company",
    name_fixed: false,
    careers_url: null,
    steps: ["It has a public job feed"],
    feed: {
      kind: "lever",
      token: "another",
      open_jobs: 3,
      shown_jobs: 2,
      sample_titles: ["Test role"],
    },
  };

  const saved = (name: string) => ({
    status: 201,
    body: { watch: { ...watch(), name }, event_id: "e1" },
  });
  const findIt = async () => {
    await screen.findByText("Test company");
    await userEvent.type(screen.getByLabelText("Company name or careers page"), "Another");
    await press("Find their job feed");
    await screen.findByText("It has a public job feed");
  };

  it("adds a company only after it is shown and agreed to", async () => {
    const server = await open(<CompaniesContainer />, {
      "POST /api/company-watches/find": [ok(found)],
      "POST /api/company-watches": [saved("Another company")],
    });
    await findIt();
    expect(server.count("POST /api/company-watches")).toBe(0);
    await press("Add Another company");

    expect(await screen.findByText("Another company added")).toBeVisible();
    expect(bodyOf(server, "POST /api/company-watches")).toEqual({
      name: "Another company",
      feed_kind: "lever",
      feed_token: "another",
      careers_url: null,
    });
  });

  it("saves the name as it was corrected", async () => {
    const server = await open(<CompaniesContainer />, {
      "POST /api/company-watches/find": [ok(found)],
      "POST /api/company-watches": [saved("AnotherCo Labs")],
    });
    await findIt();
    const name = screen.getByLabelText("Company name");

    await userEvent.clear(name);
    await userEvent.type(name, "  AnotherCo   Labs {Enter}");

    expect(await screen.findByText("AnotherCo Labs added")).toBeVisible();
    expect(bodyOf(server, "POST /api/company-watches")).toMatchObject({ name: "AnotherCo Labs" });
  });

  it("asks for a name before adding", async () => {
    const server = await open(<CompaniesContainer />, {
      "POST /api/company-watches/find": [ok(found)],
    });
    await findIt();

    await userEvent.clear(screen.getByLabelText("Company name"));
    await userEvent.type(screen.getByLabelText("Company name"), "--");
    await press("Add --");

    expect(screen.getByText("Enter the company’s name.")).toBeVisible();
    expect(server.count("POST /api/company-watches")).toBe(0);
  });

  it("does not offer to rename a job board already listed", async () => {
    const server = await open(<CompaniesContainer />, {
      "POST /api/company-watches/find": [ok({ ...found, name_fixed: true })],
      "POST /api/company-watches": [saved("Another company")],
    });
    await findIt();

    expect(
      screen.getByText("NxtRole already lists this company as Another company."),
    ).toBeVisible();
    expect(screen.queryByLabelText("Company name")).toBeNull();
    await press("Add Another company");

    await screen.findByText("Another company added");
    expect(bodyOf(server, "POST /api/company-watches")).toMatchObject({ name: "Another company" });
  });

  it("removes a company with an Undo", async () => {
    const server = await open(<CompaniesContainer />, {
      "DELETE /api/company-watches/w1": [ok({ watch: null, event_id: "e1" })],
      "POST /api/events/e1/undo": [ok({})],
    });
    await screen.findByText("Test company");

    await press("Remove: Test company");
    await screen.findByText("Test company removed");
    pressUndo();

    await vi.waitFor(() => expect(server.count("POST /api/events/e1/undo")).toBe(1));
  });
});

describe("safety rules with the API", () => {
  const safety = {
    version: 3,
    rules: [
      { rule: "asks_for_money", label: "Asks for any fee or deposit", action: "hide" },
      { rule: "free_email", label: "Recruiter uses a free email address", action: "warn" },
    ],
    hidden: [{ job_id: ID, title: "Test role", company: "Test company", why: "Asks for money" }],
  };

  it("saves every choice with the version", async () => {
    const server = await open(<SafetyContainer />, {
      "GET /api/settings/safety": [ok(safety)],
      "PUT /api/settings/safety": [ok({ safety: { ...safety, version: 4 }, event_id: "e1" })],
    });
    const rule = await screen.findByRole("switch", { name: /Recruiter uses/ });

    await userEvent.click(rule);

    expect(await screen.findByText("Safety rules saved")).toBeVisible();
    expect(bodyOf(server, "PUT /api/settings/safety")).toEqual({
      asks_for_money: "hide",
      free_email: "hide",
      version: 3,
    });
  });

  it("shows a hidden job again", async () => {
    const server = await open(<SafetyContainer />, {
      "GET /api/settings/safety": [ok(safety)],
      [`POST /api/jobs/${ID}/keep`]: [ok({ state: STATE, event_id: "e2" })],
    });
    const hidden = await screen.findByRole("button", { name: "Show anyway: Test role" });

    await userEvent.click(hidden);

    expect(await screen.findByText("The job is back in your list")).toBeVisible();
    expect(server.count(`POST /api/jobs/${ID}/keep`)).toBe(1);
    expect(within(document.body).getAllByRole("switch")).toHaveLength(2);
  });
});
