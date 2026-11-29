"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, useSyncExternalStore, type FormEvent } from "react";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { Segmented } from "@/components/ui/segmented";
import { showToast } from "@/components/ui/toast";
import { copyText } from "@/features/studio/copy";
import { api } from "@/lib/api";
import { mediumDate, shortDateTime } from "@/lib/dates";
import { reasonFor, useAction } from "@/lib/useAction";

export type Token = {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  created_at: string;
  last_used_at: string | null;
};

export type Connections = {
  tokens: Token[];
  tools: { name: string; scope: string; about: string }[];
  never: string[];
  calls: { at: string; tool: string; token: string; status: string; duration_ms: number }[];
};

const KEY = ["connections"];

export const SCOPES: { value: string; label: string; on: boolean }[] = [
  { value: "read:brief", label: "Read today’s brief", on: true },
  { value: "read:jobs", label: "Read jobs and company briefs", on: true },
  { value: "read:pipeline", label: "Read pipeline, follow-ups and interview log", on: true },
  { value: "read:notes", label: "Read your notes", on: true },
  { value: "write:draft", label: "Save a note to Studio for you to review", on: false },
];

type Client = "claude" | "cursor" | "vscode";

/** The setup for each app. The token stays in an environment variable or a prompt, never in
 * a file that could be shared. */
export function setupFor(client: Client, url: string): { code: string; note: string } {
  if (client === "claude") {
    return {
      code: `claude mcp add --transport http nxtrole ${url} \\\n  --header "Authorization: Bearer $NXTROLE_TOKEN"`,
      note: "Run it in a terminal, with your token saved in the NXTROLE_TOKEN environment variable.",
    };
  }
  if (client === "cursor") {
    const config = {
      mcpServers: {
        nxtrole: { url, headers: { Authorization: "Bearer ${env:NXTROLE_TOKEN}" } },
      },
    };
    return {
      code: `// ~/.cursor/mcp.json\n${JSON.stringify(config, null, 2)}`,
      note: "Use the global file in your home folder, not a project file, so the token never lands in a repository.",
    };
  }
  const config = {
    inputs: [
      { type: "promptString", id: "nxtrole-token", description: "NxtRole token", password: true },
    ],
    servers: {
      nxtrole: {
        type: "http",
        url,
        headers: { Authorization: "Bearer ${input:nxtrole-token}" },
      },
    },
  };
  return {
    code: `// .vscode/mcp.json\n${JSON.stringify(config, null, 2)}`,
    note: "VS Code asks for the token the first time and stores it for you.",
  };
}

const nothing = () => () => {};

function NewToken({ done }: { done: () => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState(() => SCOPES.filter((s) => s.on).map((s) => s.value));
  const [secret, setSecret] = useState<string | null>(null);
  const make = useAction(async () => {
    const made = await api<{ token: string }>("/api/mcp/tokens", {
      method: "POST",
      body: { name, scopes },
    });
    setSecret(made.token);
    done();
  });
  function close(next: boolean) {
    setOpen(next);
    // The token is forgotten as soon as the box closes.
    if (!next) {
      setSecret(null);
      setName("");
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (name.trim() && scopes.length) void make.run();
  }
  return (
    <Dialog open={open} onOpenChange={close}>
      <Button variant="ink" className="self-start" onClick={() => setOpen(true)}>
        Create new token
      </Button>
      {open && (
        <DialogContent
          title={secret ? "Copy your token now" : "New access token"}
          description={
            secret
              ? "You will not see it again. NxtRole keeps only a hash of it."
              : "An AI app uses it to read NxtRole. You can switch it off at any time."
          }
        >
          {secret ? (
            <div className="flex flex-col gap-3">
              <code
                aria-label="Your new token"
                className="rounded-lg bg-paper-2 p-3 font-mono text-xs break-all"
              >
                {secret}
              </code>
              <div className="flex gap-3">
                <Button
                  variant="primary"
                  onClick={() =>
                    void copyText(secret).then((copied) =>
                      showToast(copied ? "Token copied" : "It could not be copied."),
                    )
                  }
                >
                  Copy
                </Button>
                <DialogClose asChild>
                  <Button>Done</Button>
                </DialogClose>
              </div>
            </div>
          ) : (
            <form onSubmit={submit} className="flex flex-col gap-3">
              <Field label="Name" hint="For example: Claude on my laptop">
                {(control) => (
                  <Input
                    {...control}
                    maxLength={60}
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                  />
                )}
              </Field>
              <fieldset className="flex flex-col">
                <legend className="pb-1 text-[13px] font-semibold">What it may do</legend>
                {SCOPES.map((scope) => (
                  <label key={scope.value} className="flex min-h-11 items-center gap-2.5 text-sm">
                    <input
                      type="checkbox"
                      checked={scopes.includes(scope.value)}
                      onChange={(event) =>
                        setScopes(
                          event.target.checked
                            ? [...scopes, scope.value]
                            : scopes.filter((s) => s !== scope.value),
                        )
                      }
                    />
                    {scope.label}
                  </label>
                ))}
              </fieldset>
              <FormProblem>{make.problem}</FormProblem>
              <div className="flex gap-3">
                <Button
                  type="submit"
                  variant="primary"
                  loading={make.busy}
                  disabled={!name.trim() || scopes.length === 0}
                >
                  Create
                </Button>
                <DialogClose asChild>
                  <Button>Cancel</Button>
                </DialogClose>
              </div>
            </form>
          )}
        </DialogContent>
      )}
    </Dialog>
  );
}

function Setup() {
  const [client, setClient] = useState<Client>("claude");
  // The address of this site; unknown while the page is first drawn.
  const url = useSyncExternalStore(
    nothing,
    () => `${window.location.origin}/mcp`,
    () => "/mcp",
  );
  const shown = setupFor(client, url);
  return (
    <section aria-label="Add it to your AI tool" className="flex flex-col gap-2.5">
      <h3 className="kicker">Add it to your AI tool</h3>
      <p className="text-sm md:hidden">Open Settings on a computer for the setup commands.</p>
      <div className="hidden flex-col gap-2.5 md:flex">
        <Segmented
          label="Which app"
          className="self-start"
          value={client}
          onChange={setClient}
          options={[
            { value: "claude", label: "Claude Code" },
            { value: "cursor", label: "Cursor" },
            { value: "vscode", label: "VS Code" },
          ]}
        />
        <pre
          tabIndex={0}
          aria-label="Setup"
          className="overflow-x-auto rounded-lg bg-paper-2 p-3 font-mono text-xs whitespace-pre-wrap"
        >
          {shown.code}
        </pre>
        <p className="text-[13px] text-ink-2">{shown.note}</p>
      </div>
    </section>
  );
}

/** Settings > Connections (FR-178 to FR-183). */
export function ConnectionsSettings() {
  const queries = useQueryClient();
  const found = useQuery({ queryKey: KEY, queryFn: () => api<Connections>("/api/mcp") });
  const refresh = () => queries.invalidateQueries({ queryKey: KEY });
  const revoke = useAction(async (id: string) => {
    try {
      await api(`/api/mcp/tokens/${id}`, { method: "DELETE" });
      showToast("Switched off. It stopped working at once.");
    } catch (error) {
      showToast(reasonFor(error));
    }
    await refresh();
  });
  if (!found.data) {
    return found.isError ? (
      <ErrorState onRetry={() => void found.refetch()} />
    ) : (
      <ListSkeleton rows={3} label="Loading connections" />
    );
  }
  const { tokens, tools, never, calls } = found.data;
  return (
    <div className="flex flex-col gap-7">
      <section aria-label="Access tokens" className="flex flex-col gap-3">
        <h3 className="kicker">MCP server · personal access tokens</h3>
        <p className="text-sm text-ink-2">
          Lets Claude and other AI apps read NxtRole. Every request needs your token, and calls are
          listed below.
        </p>
        {tokens.length === 0 && <p className="text-sm text-ink-3">No token yet.</p>}
        <ul>
          {tokens.map((token) => (
            <li
              key={token.id}
              className="flex flex-wrap items-center justify-between gap-3 border-t border-rule py-3"
            >
              <span className="flex min-w-0 flex-col">
                <span className="font-semibold break-words">{token.name}</span>
                <span className="font-mono text-xs text-ink-3">
                  {token.prefix}… ·{" "}
                  {token.last_used_at
                    ? `last used ${mediumDate(new Date(token.last_used_at))}`
                    : "never used"}
                </span>
                <span className="text-[13px] text-ink-2">{token.scopes.join(", ")}</span>
              </span>
              <Button
                size="sm"
                disabled={revoke.busy}
                aria-label={`Switch off ${token.name}`}
                onClick={() => void revoke.run(token.id)}
              >
                Switch off
              </Button>
            </li>
          ))}
        </ul>
        <NewToken done={() => void refresh()} />
      </section>
      <Setup />
      <section aria-label="Tools shared" className="flex flex-col">
        <h3 className="kicker pb-1.5">Tools shared over MCP</h3>
        <ul>
          {tools.map((tool) => (
            <li key={tool.name} className="flex flex-col border-t border-rule py-2">
              <span className="flex flex-wrap justify-between gap-2">
                <span className="font-mono text-xs">{tool.name}</span>
                <Badge tone={tool.scope.startsWith("write") ? "amber" : "blue"}>{tool.scope}</Badge>
              </span>
              <span className="text-[13px] text-ink-2">{tool.about}</span>
            </li>
          ))}
        </ul>
        <p className="border-t border-rule pt-2 text-xs text-ink-3">
          Never shared: {never.join(", ").toLowerCase()}.
        </p>
      </section>
      <section aria-label="Recent calls" className="flex flex-col">
        <h3 className="kicker pb-1.5">Recent calls</h3>
        {calls.length === 0 && <p className="text-sm text-ink-3">No call yet.</p>}
        <ul>
          {calls.map((call, index) => (
            <li
              key={`${call.at}:${index}`}
              className="flex flex-wrap justify-between gap-2 border-t border-rule py-2 text-[13px]"
            >
              <span>
                <span className="font-mono text-xs">{call.tool}</span> · {call.token}
              </span>
              <span className={call.status === "ok" ? "text-ink-3" : "text-amber"}>
                {call.status} · {shortDateTime(new Date(call.at))}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
