/** Phase 11 screens: Ask NxtRole, Network and Connections. */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ConnectionsSettings, setupFor } from "@/features/connections/ConnectionsSettings";
import type { Connections } from "@/features/connections/ConnectionsSettings";
import { fileProblem, headline, NetworkScreen } from "@/features/network/NetworkScreen";
import type { Network } from "@/features/network/types";
import { ok, problem } from "@/test/fakeApi";
import { renderSignedIn, signOutAfterTest } from "@/test/signedIn";

import { AskScreen, SUGGESTIONS } from "./AskScreen";
import { AnswerText, safeHref } from "./MessageView";
import { parseEvents } from "./stream";
import type { ChatDetail, Chats, Message } from "./types";

afterEach(signOutAfterTest);

/** The clipboard, which the test browser does not have. */
function clipboard() {
  const writeText = vi.fn(() => Promise.resolve());
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  return writeText;
}

const message = (part: Partial<Message> = {}): Message => ({
  id: "m1",
  role: "assistant",
  text: "You applied once [S1].",
  status: "done",
  steps: [{ tool: "pipeline", label: "Pipeline", ok: true }],
  sources: [{ ref: "S1", title: "Test company", href: "/pipeline", quote: "Applied" }],
  card: null,
  problem: "",
  created_at: "2026-11-29T02:00:00Z",
  ...part,
});

const CHAT = { id: "c1", title: "Where have I applied?", last_used_at: "2026-11-29T02:00:00Z" };
const chats = (part: Partial<Chats> = {}): Chats => ({
  chats: [CHAT],
  can_answer: true,
  tools: ["Pipeline"],
  ...part,
});
const detail = (messages: Message[]): ChatDetail => ({ chat: CHAT, messages });

describe("the answer stream", () => {
  it("reads whole events and keeps the rest for later", () => {
    const parsed = parseEvents('data: {"type":"text","delta":"Hi"}\n\ndata: {"type":"te');

    expect(parsed.events).toEqual([{ type: "text", delta: "Hi" }]);
    expect(parsed.rest).toBe('data: {"type":"te');
  });

  it("skips what it cannot read", () => {
    expect(parseEvents("data: nonsense\n\n: comment\n\n").events).toEqual([]);
  });
});

describe("an answer's sources", () => {
  it("links only inside NxtRole or to ordinary web pages", () => {
    expect(safeHref("/jobs/1")).toBe("/jobs/1");
    expect(safeHref("https://example.com")).toBe("https://example.com");
    expect(safeHref("//evil.example")).toBeNull();
    expect(safeHref("javascript:alert(1)")).toBeNull();
  });

  it("numbers the citations it knows and drops the others", () => {
    const { container } = render(
      <AnswerText
        text="One [S2] two [S9]. <b>not bold</b>"
        sources={[{ ref: "S2", title: "T", href: "/jobs", quote: "q" }]}
      />,
    );

    expect(container.textContent).toBe("One 1 two . <b>not bold</b>");
    expect(container.querySelector("b")).toBeNull();
  });
});

describe("<AskScreen>", () => {
  it("offers suggestions in a new chat and sends nothing empty", async () => {
    await renderSignedIn(<AskScreen />, { "GET /api/chats": [ok(chats({ chats: [] }))] });

    expect(await screen.findByText("What do you want to know?")).toBeVisible();
    expect(screen.getByRole("button", { name: SUGGESTIONS[0]! })).toBeVisible();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("shows the saved answer with its sources", async () => {
    await renderSignedIn(<AskScreen />, {
      "GET /api/chats": [ok(chats())],
      "GET /api/chats/c1": [
        ok(detail([message({ id: "q", role: "user", text: "Hi" }), message()])),
      ],
    });

    expect(await screen.findByRole("link", { name: /Test company/ })).toHaveAttribute(
      "href",
      "/pipeline",
    );
    expect(screen.getByRole("list", { name: "What it looked at" })).toHaveTextContent("Pipeline");
  });

  it("waits while a change needs a decision, and saves an edited approval", async () => {
    const card = {
      status: "pending" as const,
      change: "add_round" as const,
      title: "Add an interview round",
      lines: ["Technical, 3 Dec"],
      value: "technical",
      date: "2026-12-03",
      time: "15:00",
      event_id: null,
    };
    const server = await renderSignedIn(<AskScreen />, {
      "GET /api/chats": [ok(chats())],
      "GET /api/chats/c1": [
        ok(detail([message({ card })])),
        ok(detail([message({ card: { ...card, status: "approved", event_id: "e1" } })])),
      ],
      "POST /api/chats/c1/messages/m1/decide": [ok({ event_id: "e1", message: message() })],
    });
    const group = await screen.findByRole("group", { name: "Add an interview round" });
    expect(screen.getByRole("textbox", { name: "Message" })).toBeDisabled();

    await userEvent.click(within(group).getByRole("button", { name: "Edit" }));
    const time = within(group).getByLabelText("Time");
    await userEvent.clear(time);
    await userEvent.type(time, "17:30");
    await userEvent.click(within(group).getByRole("button", { name: "Approve" }));

    expect(await screen.findByText("✓ Approved and saved")).toBeVisible();
    expect(server.calls.find((call) => call.route.endsWith("/decide"))?.body).toEqual({
      decision: "approve",
      date: "2026-12-03",
      time: "17:30",
    });
  });

  it("gives the question back when it could not be sent", async () => {
    await renderSignedIn(<AskScreen />, {
      "GET /api/chats": [ok(chats({ chats: [] }))],
      "POST /api/chats": [ok({ chat_id: "c1" })],
      "GET /api/chats/c1": [ok(detail([]))],
      "POST /api/chats/c1/messages": [problem(429, "rate_limited", "Too many questions.")],
    });
    const box = await screen.findByRole("textbox", { name: "Message" });

    await userEvent.type(box, "Hello{Enter}");

    expect(await screen.findByText("Too many questions.")).toBeVisible();
    expect(box).toHaveValue("Hello");
  });

  it("says when the AI is off", async () => {
    await renderSignedIn(<AskScreen />, {
      "GET /api/chats": [ok(chats({ chats: [], can_answer: false }))],
    });

    expect(await screen.findByText(/Ask needs the Groq key/)).toBeVisible();
    expect(screen.getByRole("textbox", { name: "Message" })).toBeDisabled();
  });
});

const network = (part: Partial<Network> = {}): Network => ({
  total: 2,
  imported_at: "2026-11-29T02:00:00Z",
  days_old: 0,
  stale: false,
  asked: 0,
  matches: [
    {
      job_id: "j1",
      title: "Test role",
      company: "Test company",
      score: 90,
      more: 0,
      people: [
        {
          id: "p1",
          name: "Test Person",
          title: "Engineer",
          company: "Test company",
          connected_on: "2024-03-12",
          profile_url: "https://www.linkedin.com/in/x",
          asked_at: null,
          version: 1,
          draft: "Hi Test,\n\nWould you refer me?",
          draft_job_id: "j1",
        },
      ],
    },
  ],
  no_one_at: ["Other company"],
  ...part,
});

describe("Network", () => {
  it("takes only a CSV of the right size", () => {
    expect(fileProblem(new File(["x"], "Connections.zip"))).toContain("unzip");
    expect(fileProblem(new File(["x"], "Connections.csv"))).toBeNull();
    expect(headline(network({ matches: [] }))).toContain("don’t know anyone");
  });

  it("explains how to get the file when there is none", async () => {
    await renderSignedIn(<NetworkScreen />, {
      "GET /api/contacts": [ok(network({ total: 0, matches: [] }))],
    });

    expect(await screen.findByText("No connections imported")).toBeVisible();
    expect(screen.getByLabelText("Import Connections.csv")).toBeInTheDocument();
  });

  it("asks before replacing the earlier import", async () => {
    const server = await renderSignedIn(<NetworkScreen />, {
      "GET /api/contacts": [ok(network())],
      "PUT /api/contacts/import": [
        problem(409, "confirm_replace", "This replaces the 2 people imported before."),
      ],
      "PUT /api/contacts/import?replace=true": [ok({ imported: 3, skipped: 0, duplicates: 0 })],
    });
    const input = await screen.findByLabelText("Import a new export");

    await userEvent.upload(input, new File(["x"], "Connections.csv", { type: "text/csv" }));
    const dialog = await screen.findByRole("dialog", { name: "Replace your contacts?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Replace" }));

    expect(await screen.findByText("3 people imported")).toBeVisible();
    expect(server.count("PUT /api/contacts/import?replace=true")).toBe(1);
  });

  it("marks a person asked only after the message was copied", async () => {
    const copy = clipboard();
    const server = await renderSignedIn(<NetworkScreen />, {
      "GET /api/contacts": [ok(network())],
      "POST /api/contacts/p1/asked": [ok({ event_id: "e1" })],
    });

    await userEvent.click(
      await screen.findByRole("button", { name: "Copy message and mark asked" }),
    );

    await waitFor(() => expect(server.count("POST /api/contacts/p1/asked")).toBe(1));
    expect(copy).toHaveBeenCalledWith("Hi Test,\n\nWould you refer me?");
    expect(screen.getByText("No one yet at Other company.", { exact: false })).toBeVisible();
  });
});

const connections = (part: Partial<Connections> = {}): Connections => ({
  tokens: [],
  tools: [{ name: "get_brief", scope: "read:brief", about: "Today’s brief" }],
  never: ["Sending anything"],
  calls: [],
  ...part,
});

describe("Connections", () => {
  it("never writes the token into a setup file", () => {
    for (const client of ["claude", "cursor", "vscode"] as const) {
      const { code } = setupFor(client, "https://example.com/mcp");
      expect(code).toContain("https://example.com/mcp");
      expect(code).not.toContain("nxr_live_");
    }
  });

  it("shows a new token once", async () => {
    await renderSignedIn(<ConnectionsSettings />, {
      "GET /api/mcp": [ok(connections())],
      "POST /api/mcp/tokens": [ok({ token: "nxr_live_secret", details: {} })],
    });
    await userEvent.click(await screen.findByRole("button", { name: "Create new token" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Name"), "Laptop");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create" }));

    expect(await screen.findByLabelText("Your new token")).toHaveTextContent("nxr_live_secret");
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByText("nxr_live_secret")).toBeNull();
  });

  it("switches a token off", async () => {
    const token = {
      id: "t1",
      name: "Laptop",
      prefix: "nxr_live_abcde",
      scopes: ["read:brief"],
      created_at: "2026-11-29T02:00:00Z",
      last_used_at: null,
    };
    const server = await renderSignedIn(<ConnectionsSettings />, {
      "GET /api/mcp": [ok(connections({ tokens: [token] })), ok(connections())],
      "DELETE /api/mcp/tokens/t1": [{ status: 204 }],
    });

    fireEvent.click(await screen.findByRole("button", { name: "Switch off Laptop" }));

    expect(await screen.findByText("No token yet.")).toBeVisible();
    expect(server.count("DELETE /api/mcp/tokens/t1")).toBe(1);
  });
});
