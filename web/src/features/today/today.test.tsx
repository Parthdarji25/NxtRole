/** Phase 8 screens: Today, Fresh jobs, alerts, the agent log and the last setup steps. */
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AlertsPanel, clockWords, type Alerts, type Device } from "@/features/alerts/AlertsPanel";
import { sourceLine } from "@/features/companies/SourceHealth";
import { Finished, missingWords, OnboardingStart } from "@/features/onboarding/LaterSteps";
import { AgentLogList } from "@/features/runs/AgentLog";
import { countsWords, nextWords, type Run } from "@/features/runs/runs";
import { keyBytes, pushSupport, turnOnAlerts } from "@/lib/push";
import { ok, problem, type Reply } from "@/test/fakeApi";
import { renderSignedIn, signOutAfterTest } from "@/test/signedIn";

import { alertRule, FreshScreen } from "./FreshScreen";
import { greeting, TodayScreen } from "./TodayScreen";
import { leadWords } from "./TodayView";
import type { Match, Today } from "./types";

const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace }) }));
afterEach(() => {
  signOutAfterTest();
  replace.mockReset();
});

const match = (part: Partial<Match> = {}): Match => ({
  id: "j1",
  title: "UI Engineer",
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
  first_seen_at: new Date().toISOString(),
  closed_at: null,
  sources: ["Greenhouse"],
  repost_count: 0,
  added_by_you: false,
  url: "https://careers.example.com/1",
  trust: { level: "high", reason: "No warning signs found" },
  saved: false,
  score: 91,
  unsure: false,
  score_pending: false,
  reason: "React is their stack",
  reason_kind: "good",
  applied: false,
  ...part,
});

const today = (part: Partial<Today> = {}): Today => ({
  day: "2026-11-30",
  made_at: "2026-11-30T00:05:00Z",
  stale: false,
  matches: [match()],
  dismissed: 0,
  stats: {
    new_jobs: 12,
    strong: 1,
    hidden_by_safety: 0,
    hidden_by_rules: 0,
    scores_waiting: 0,
  },
  needs_you: 0,
  needs: [],
  week: [
    "2026-11-30",
    "2026-12-01",
    "2026-12-02",
    "2026-12-03",
    "2026-12-04",
    "2026-12-05",
    "2026-12-06",
  ].map((on) => ({ on, items: [] })),
  next_week: "",
  next_interview: null,
  has_profile: true,
  watches: 2,
  fresh: [],
  ...part,
});

const TODAY = "GET /api/brief/today";
const AI = "GET /api/settings/ai-status";
const open = (routes: Record<string, Reply[]>) =>
  renderSignedIn(<TodayScreen kicker="Today" />, {
    [AI]: [ok({ status: "normal", waiting: 0 })],
    ...routes,
  });

describe("Today", () => {
  it("greets by name once one is saved", () => {
    expect(greeting("Meera")).toBe("Good morning, Meera.");
    expect(greeting(null)).toBe("Good morning.");
  });

  it("lists the matches with their reason, score and trust", async () => {
    await open({ [TODAY]: [ok(today())] });

    const row = within(await screen.findByRole("article", { name: "UI Engineer" }));
    expect(row.getByText("React is their stack")).toBeVisible();
    expect(row.getByText("91%")).toBeVisible();
    expect(row.getByRole("link", { name: /Apply/ })).toHaveAttribute("target", "_blank");
    expect(screen.getByText("1 strong match is waiting today.")).toBeVisible();
    expect(screen.getByText("Nothing needs you right now.")).toBeVisible();
  });

  it("asks whether you applied after Apply, and records it", async () => {
    const server = await open({
      [TODAY]: [ok(today()), ok(today({ matches: [] }))],
      "POST /api/jobs/j1/applied": [ok({ event_id: "e1" })],
    });

    const link = await screen.findByRole("link", { name: /Apply/ });
    link.addEventListener("click", (event) => event.preventDefault());
    await userEvent.click(link);
    await userEvent.click(screen.getByRole("button", { name: "I applied" }));

    expect(await screen.findByText("Marked as applied")).toBeVisible();
    expect(server.calls.filter((c) => c.route.endsWith("/applied"))).toHaveLength(1);
  });

  it("sets a job aside with an optional reason", async () => {
    const server = await open({
      [TODAY]: [ok(today()), ok(today({ matches: [], dismissed: 1 }))],
      "POST /api/brief/today/dismiss": [ok({ event_id: "e1" })],
    });

    await userEvent.click(await screen.findByRole("button", { name: "Not today" }));
    await userEvent.click(screen.getByRole("button", { name: "Location" }));
    await userEvent.click(screen.getByRole("button", { name: "Set aside for today" }));

    expect(await screen.findByText("Set aside for today", { selector: "div" })).toBeVisible();
    expect(server.calls.find((c) => c.route === "POST /api/brief/today/dismiss")?.body).toEqual({
      job_id: "j1",
      reason: "location",
    });
    expect(await screen.findByText("That’s everything for today.")).toBeVisible();
  });

  it("shows five matches and the rest on request", async () => {
    const many = Array.from({ length: 7 }, (_, n) => match({ id: `j${n}`, title: `Role ${n}` }));
    await open({ [TODAY]: [ok(today({ matches: many }))] });

    await screen.findByRole("article", { name: "Role 0" });
    expect(screen.queryByRole("article", { name: "Role 6" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Show all 7" }));

    expect(screen.getByRole("article", { name: "Role 6" })).toBeVisible();
  });

  it("says why there is nothing", async () => {
    await open({
      [TODAY]: [
        ok(
          today({
            matches: [],
            stats: {
              new_jobs: 40,
              strong: 0,
              hidden_by_rules: 30,
              hidden_by_safety: 2,
              scores_waiting: 3,
            },
          }),
        ),
      ],
    });

    expect(await screen.findByText(/Your rules hide 30\./)).toHaveTextContent(
      "NxtRole saw 40 new jobs in the last day. Your rules hide 30. Safety rules hide 2. 3 wait",
    );
  });

  it("guides a new owner to set up", async () => {
    await open({
      [TODAY]: [ok(today({ day: null, matches: [], has_profile: false, watches: 0 }))],
    });

    expect(await screen.findByText("No brief yet")).toBeVisible();
    expect(screen.getByRole("link", { name: /Set up your search/ })).toBeVisible();
  });

  it("shows what is planned before there is any brief", async () => {
    await open({
      [TODAY]: [
        ok(
          today({
            day: null,
            matches: [],
            has_profile: false,
            watches: 0,
            needs: [
              {
                kind: "offer",
                text: "Test company needs your answer by Tue 1 Dec.",
                action: "Open the offer",
                href: "/pipeline/offers/a1",
              },
            ],
          }),
        ),
      ],
    });

    expect(await screen.findByText(/needs your answer/)).toBeVisible();
    expect(screen.getByRole("link", { name: /Open the offer/ })).toBeVisible();
    expect(screen.getByText("No brief yet")).toBeVisible();
  });

  it("marks an old brief and shows the AI banner", async () => {
    await renderSignedIn(<TodayScreen kicker="Today" />, {
      [TODAY]: [ok(today({ stale: true }))],
      [AI]: [ok({ status: "limits_used", waiting: 4 })],
    });

    expect(await screen.findByText(/today’s brief has not been made yet/)).toBeVisible();
    expect(await screen.findByText(/4 scores are waiting\./)).toBeVisible();
    expect(screen.getByRole("link", { name: "See AI models →" })).toBeVisible();
  });

  it("offers Retry when it cannot load", async () => {
    await open({ [TODAY]: [problem(500, "internal_error", "Something went wrong.")] });

    expect(await screen.findByRole("button", { name: /Try again/ })).toBeVisible();
  });

  it.each([
    [today({ day: null }), "Your short list appears here every morning."],
    [today({ matches: [match(), match({ id: "j2" })] }), "2 strong matches are waiting today."],
    [today({ matches: [], stats: { ...today().stats, strong: 0 } }), "No strong matches today."],
  ])("says what is waiting", (shown, words) => {
    expect(leadWords(shown)).toBe(words);
  });
});

const alerts: Alerts = {
  new_job: true,
  brief: true,
  quiet: true,
  quiet_start: "22:00",
  quiet_end: "07:00",
  max_per_day: 5,
  version: 1,
  devices: 0,
  set_up: true,
};

describe("fresh jobs", () => {
  it("lists new matches with the alert rules", async () => {
    await renderSignedIn(<FreshScreen />, {
      [TODAY]: [ok(today({ fresh: [match()] }))],
      "GET /api/settings/alerts": [ok(alerts)],
    });

    expect(await screen.findByText("1 new match in the last hour")).toBeVisible();
    expect(screen.getByRole("link", { name: /Open the job/ })).toHaveAttribute("href", "/jobs/j1");
    expect(await screen.findByText(/at most 5 a day, never between 10 PM and 7 AM/)).toBeVisible();
  });

  it("says when nothing is fresh", async () => {
    await renderSignedIn(<FreshScreen />, {
      [TODAY]: [ok(today())],
      "GET /api/settings/alerts": [ok(alerts)],
    });

    expect(await screen.findByText("No fresh jobs right now")).toBeVisible();
  });

  it("states the rules without quiet hours", () => {
    expect(alertRule({ ...alerts, quiet: false, max_per_day: 3 })).toBe(
      "You get alerts only for score 80+ and High trust, at most 3 a day.",
    );
    expect(clockWords("00:30")).toBe("12:30 AM");
  });
});

describe("alerts", () => {
  const device = (part: Partial<Device> = {}): Device => ({
    support: "ready",
    on: false,
    turnOn: vi.fn(async () => {}),
    turnOff: vi.fn(async () => {}),
    ...part,
  });

  it("saves one change at a time", async () => {
    const change = vi.fn(async () => {});
    render(<AlertsPanel alerts={alerts} onChange={change} device={device()} />);

    await userEvent.click(screen.getByRole("switch", { name: "Morning brief at 7:00 AM IST" }));
    await userEvent.selectOptions(screen.getByLabelText("Most job alerts a day"), "3");

    expect(change.mock.calls).toEqual([[{ brief: false }], [{ max_per_day: 3 }]]);
  });

  it("turns alerts on only when asked", async () => {
    const phone = device();
    render(<AlertsPanel alerts={alerts} onChange={vi.fn()} device={phone} />);

    expect(phone.turnOn).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Turn on alerts" }));

    expect(phone.turnOn).toHaveBeenCalledOnce();
  });

  it.each<[Partial<Device>, boolean, RegExp]>([
    [{ support: "needs-install" }, true, /add NxtRole to your home screen/],
    [{ support: "unsupported" }, true, /cannot receive alerts/],
    [{}, false, /not set up on the server/],
  ])("explains why alerts cannot be turned on %o", (part, setUp, words) => {
    render(
      <AlertsPanel
        alerts={{ ...alerts, set_up: setUp }}
        onChange={vi.fn()}
        device={device(part)}
      />,
    );

    expect(screen.getByText(words)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Turn on alerts" })).toBeNull();
  });

  it("says plainly when the browser blocks alerts", async () => {
    vi.stubGlobal("Notification", { requestPermission: vi.fn(async () => "denied") });

    await expect(turnOnAlerts("key")).rejects.toThrow("Alerts are blocked.");
    vi.unstubAllGlobals();
  });

  it("reads the server key and sees what this device can do", () => {
    expect(Array.from(keyBytes("AQIDBA"))).toEqual([1, 2, 3, 4]);
    expect(pushSupport()).toBe("unsupported");
  });
});

const run: Run = {
  id: "r1",
  kind: "radar",
  status: "done",
  started_at: "2026-11-30T06:30:00Z",
  finished_at: "2026-11-30T06:31:00Z",
  counts: { new_jobs: 1, scored: 2, scores_waiting: 3, strong: 1, boards_failed: 1 },
  problem: "AI limit reached.",
};
const runs = { items: [run], next: { kind: "radar", at: "2026-11-30T07:30:00Z" } };

describe("the agent log", () => {
  it("shows each run with its counts and problem", () => {
    render(<AgentLogList state={{ status: "ready", runs }} />);

    expect(screen.getByText("Fresh job check")).toBeVisible();
    expect(
      screen.getByText("1 new job · 2 scored · 3 waiting · 1 strong match · 1 job boards failed"),
    ).toBeVisible();
    expect(screen.getByText("AI limit reached.")).toBeVisible();
    expect(screen.getByText(/^Next run 30 Nov/)).toBeVisible();
  });

  it("says when nothing has run", () => {
    render(<AgentLogList state={{ status: "ready", runs: { ...runs, items: [] } }} />);

    expect(screen.getByText(/Nothing has run yet/)).toBeVisible();
    expect(nextWords({ ...runs, items: [] })).toBe("No scheduled run yet");
    expect(countsWords({ ...run, counts: {} })).toBe("");
  });

  it("shows a source's last run", () => {
    const source = {
      id: "s",
      kind: "lever",
      name: "Lever",
      status: "ok" as const,
      problem: null,
      next_retry_at: null,
      last_run_at: "2026-11-30T03:30:00Z",
      last_run_jobs: 163,
      last_run_errors: 0,
    };

    expect(sourceLine(source)).toMatch(/^Last run 30 Nov, 9:00 am · 163 jobs · 0 errors$/);
    expect(sourceLine({ ...source, last_run_at: null })).toBe("Not read yet");
  });
});

describe("the end of setup", () => {
  const preferences = { titles: ["Developer"], places: ["Pune"], onboarding_step: 3 };

  it("lists what is still needed", () => {
    expect(missingWords(false, { titles: [], places: [] }).map((m) => m.text)).toEqual([
      "Approve your profile facts",
      "Add at least one job title",
      "Add at least one place",
    ]);
    expect(missingWords(true, preferences)).toEqual([]);
  });

  it("finishes when everything needed is there", async () => {
    await renderSignedIn(<Finished />, {
      "GET /api/profile": [ok({ approved: { facts: [] } })],
      "GET /api/preferences": [ok(preferences)],
      "GET /api/company-watches": [ok({ items: [] })],
    });

    expect(await screen.findByText("Your agents are on it.")).toBeVisible();
    expect(screen.getByText("Developer")).toBeVisible();
  });

  it("opens setup where it stopped", async () => {
    await renderSignedIn(<OnboardingStart />, {
      "GET /api/preferences": [ok(preferences)],
    });

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/onboarding?step=3"));
  });
});
