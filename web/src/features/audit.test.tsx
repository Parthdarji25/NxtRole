/**
 * Requirements the Phase 13 audit found without a screen: people and company on a job, the
 * alerts bell, unseen Gmail moves, agent switches, menu counts and the trace link.
 */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ShellProvider } from "@/components/layout/shell-context";
import { ok } from "@/test/fakeApi";
import { renderSignedIn, signOutAfterTest } from "@/test/signedIn";

import { AgentSettings } from "./agents/AgentSettings";
import { AiSettings, type Ai, type Evals } from "./ai/AiSettings";
import { WatchedCompanies } from "./companies/WatchedCompanies";
import type { Watch } from "./companies/types";
import { toNavCounts } from "./counts/useCounts";
import { JobCompany, JobPeople } from "./jobs/Company";
import type { CompanyInfo } from "./jobs/types";
import { MoreScreen } from "./more/MoreScreen";
import { GmailMoves, movedWords } from "./pipeline/GmailMoves";
import type { GmailMove } from "./pipeline/types";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/more",
}));

afterEach(signOutAfterTest);

const company: CompanyInfo = {
  name: "Test company",
  watch_id: "w1",
  feed_kind: "greenhouse",
  open_jobs: 4,
  careers_url: null,
  watching_since: "2026-11-01T09:00:00+05:30",
  alerts_on: true,
  signal: {
    kind: "blog",
    title: "How billing got faster",
    url: "https://example.com/blog",
    on: "2026-11-25",
  },
  roles: [{ id: "j2", title: "Backend Developer", score: 91 }],
};

describe("people and company on a job", () => {
  it("says when nobody is known there", () => {
    render(<JobPeople people={[]} />);

    expect(screen.getByText(/No one you know here yet/)).toBeVisible();
  });

  it("lists who is known and whether they were asked", () => {
    render(
      <JobPeople
        people={[
          {
            id: "c1",
            name: "Test Alpha",
            title: null,
            connected_on: "2024-03-12",
            asked_at: null,
          },
        ]}
      />,
    );

    expect(screen.getByText("Test Alpha")).toBeVisible();
    expect(screen.getByText(/Role not given · connected/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Ask in Network →" })).toHaveAttribute(
      "href",
      "/network",
    );
  });

  it("shows the signal, other roles and switches alerts", async () => {
    const alerts = vi.fn(() => Promise.resolve());
    render(<JobCompany company={company} onAlerts={alerts} />);

    expect(screen.getByText(/Watching since/)).toBeVisible();
    expect(screen.getByRole("link", { name: /How billing got faster/ })).toHaveAttribute(
      "rel",
      "noopener noreferrer",
    );
    expect(screen.getByRole("link", { name: /Backend Developer/ })).toHaveAttribute(
      "href",
      "/jobs/j2",
    );
    await userEvent.click(screen.getByRole("switch", { name: "Alerts for new jobs here" }));
    expect(alerts).toHaveBeenCalledWith(false);
  });

  it("offers no switch for a company that is not watched", () => {
    render(
      <JobCompany
        company={{ ...company, watch_id: null, watching_since: null, signal: null, roles: [] }}
        onAlerts={vi.fn()}
      />,
    );

    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.getByText("Nothing new seen in public sources.")).toBeVisible();
  });
});

describe("the alerts bell", () => {
  it("says whether alerts are on and switches them", async () => {
    const watch: Watch = {
      id: "w1",
      company_id: "c1",
      name: "Test company",
      careers_url: null,
      feed_kind: "greenhouse",
      alerts_on: true,
      paused: false,
      last_checked_at: null,
      problem: null,
      open_jobs: 4,
      new_today: 0,
    };
    const alerts = vi.fn();
    render(
      <WatchedCompanies
        watches={{ status: "ready", items: [watch] }}
        onPause={vi.fn()}
        onAlerts={alerts}
        onRemove={vi.fn()}
      />,
    );

    const bell = screen.getByRole("button", { name: "Alerts for new jobs: Test company" });
    expect(bell).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(bell);
    expect(alerts).toHaveBeenCalledWith(watch, false);
  });
});

describe("moves made by Gmail", () => {
  const move = (company: string, stage: GmailMove["stage"]): GmailMove => ({
    email_id: company,
    application_id: company,
    company,
    stage,
  });

  it("names them in one line", () => {
    expect(movedWords([move("A", "interview")])).toBe("Moved A to Interview.");
    expect(movedWords([move("A", "interview"), move("B", "closed")])).toBe(
      "Moved A to Interview and B to Closed.",
    );
    expect(movedWords(["A", "B", "C", "D", "E"].map((name) => move(name, "closed")))).toBe(
      "Moved A to Closed, B to Closed, C to Closed and 2 more.",
    );
  });

  it("goes away when acknowledged, and is not drawn without moves", async () => {
    const seen = vi.fn();
    const { rerender } = render(
      <GmailMoves moves={[move("A", "closed")]} busy={false} onSeen={seen} />,
    );

    await userEvent.click(screen.getByRole("button", { name: "Got it" }));
    expect(seen).toHaveBeenCalled();
    rerender(<GmailMoves moves={[]} busy={false} onSeen={seen} />);
    expect(screen.queryByRole("status")).toBeNull();
  });
});

describe("agent switches", () => {
  it("saves one switch and keeps the others", async () => {
    const all = {
      discovery: true,
      radar: true,
      inbox: true,
      research: true,
      follow_ups: true,
      overnight_packs: true,
      version: 0,
    };
    const server = await renderSignedIn(<AgentSettings />, {
      "GET /api/settings/agents": [ok(all)],
      "PUT /api/settings/agents": [
        ok({ agents: { ...all, inbox: false, version: 1 }, event_id: "e1" }),
      ],
    });

    await userEvent.click(await screen.findByRole("switch", { name: "Inbox" }));

    await vi.waitFor(() =>
      expect(server.calls.find((call) => call.route === "PUT /api/settings/agents")?.body).toEqual({
        ...all,
        inbox: false,
      }),
    );
    expect(screen.getAllByRole("switch")).toHaveLength(6);
  });
});

describe("menu counts", () => {
  const counts = { today: 2, jobs: 12, follow_ups: 2, prepare: 1, studio: 3, network: 0 };

  it("marks what is due as urgent", () => {
    expect(toNavCounts(counts).followUps).toEqual({ count: 2, urgent: true });
    expect(toNavCounts(counts).jobs).toEqual({ count: 12 });
  });

  it("shows them on the phone's More screen, hiding zero", async () => {
    await renderSignedIn(
      <ShellProvider>
        <MoreScreen />
      </ShellProvider>,
      {
        "GET /api/counts": [ok(counts)],
        "GET /api/runs": [ok({ items: [], next_run: null, schedule_on: false })],
      },
    );

    expect(await screen.findByRole("link", { name: /Follow-ups.*2/ })).toBeVisible();
    expect(screen.getByRole("link", { name: /Studio.*3/ })).toBeVisible();
    expect(screen.getByRole("link", { name: /^Network/ }).textContent).not.toMatch(/\d/);
  });
});

describe("AI traces", () => {
  const ai: Ai = {
    status: "normal",
    provider: "groq",
    models: [],
    requests_per_day: 1000,
    tokens_per_day: 1000,
    usage: [],
  };
  const evals: Evals = {
    labels: 0,
    examples: 0,
    needed: 20,
    passing_percent: 85,
    last: null,
    scored: 0,
    waiting: 0,
  };

  it("links to them only when tracing is on", () => {
    const now = new Date("2026-11-29T09:00:00Z");
    const { rerender } = render(<AiSettings ai={ai} evals={evals} now={now} />);

    expect(screen.queryByRole("link", { name: /call traces/ })).toBeNull();
    expect(screen.getByText(/Drafts pending/)).toBeVisible();
    rerender(
      <AiSettings
        ai={{ ...ai, traces_url: "https://cloud.langfuse.com" }}
        evals={evals}
        now={now}
      />,
    );
    expect(screen.getByRole("link", { name: /call traces/ })).toHaveAttribute(
      "href",
      "https://cloud.langfuse.com",
    );
  });
});
