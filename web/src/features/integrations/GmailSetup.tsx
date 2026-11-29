"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { FormProblem } from "@/components/ui/form-problem";
import { showToast } from "@/components/ui/toast";
import { copyText } from "@/features/studio/copy";
import { api } from "@/lib/api";
import { shortDateTime } from "@/lib/dates";
import { useAction } from "@/lib/useAction";

import { getGmail, GMAIL, type Gmail } from "./api";
import { EmailList } from "./EmailList";

type Script = { script: string; manifest: string };

export function statusWords(gmail: Gmail): string {
  if (!gmail.set_up) return "Not set up. Pipeline will not move on its own.";
  if (!gmail.last_seen_at) return "Waiting for the script’s first message.";
  const seen = `Running · last run ${shortDateTime(new Date(gmail.last_seen_at))}`;
  if (!gmail.last_email_at) return `${seen} · no job email yet`;
  const count = gmail.last_count;
  return `${seen} · ${count} job ${count === 1 ? "email" : "emails"} last time`;
}

function Code({ label, text }: { label: string; text: string }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between gap-3">
        <span className="text-[13px] font-semibold">{label}</span>
        <Button
          size="sm"
          aria-label={`Copy ${label}`}
          onClick={() =>
            void copyText(text).then((done) =>
              showToast(done ? "Copied" : "It could not be copied."),
            )
          }
        >
          Copy
        </Button>
      </div>
      <pre
        tabIndex={0}
        aria-label={label}
        className="max-h-48 overflow-auto rounded-lg bg-paper-2 p-3 font-mono text-[11px]"
      >
        {text}
      </pre>
    </div>
  );
}

function Instructions({ script }: { script: Script }) {
  return (
    <div className="flex flex-col gap-3.5">
      <p className="text-sm">
        Shown this once: it holds your personal key. The script can only read your mail, and sends
        NxtRole job-site alerts and mail naming companies you applied to.
      </p>
      <ol className="flex list-decimal flex-col gap-1 pl-5 text-sm text-ink-2">
        <li>
          Open script.google.com with the Google account you use for job emails and create a new
          project.
        </li>
        <li>
          In Project Settings, tick “Show appsscript.json manifest file in editor”, then replace
          that file with the manifest below.
        </li>
        <li>Replace Code.gs with the script below and save.</li>
        <li>
          Choose the function “install”, press Run and allow access. It then runs every 15 minutes.
        </li>
      </ol>
      <Code label="nxtrole-gmail.gs" text={script.script} />
      <Code label="appsscript.json" text={script.manifest} />
    </div>
  );
}

/** The Gmail script: making it, its status and the job emails (FR-184 to FR-186). */
export function GmailSetup({ emails = true }: { emails?: boolean }) {
  const queries = useQueryClient();
  const gmail = useQuery({ queryKey: GMAIL, queryFn: () => getGmail() });
  const [script, setScript] = useState<Script | null>(null);
  const [asking, setAsking] = useState(false);
  const make = useAction(async () => {
    const made = await api<Script>("/api/integrations/gmail/key", { method: "POST" });
    setScript(made);
    setAsking(false);
    await queries.invalidateQueries({ queryKey: GMAIL });
  });
  const off = useAction(async () => {
    await api("/api/integrations/gmail", { method: "DELETE" });
    setScript(null);
    await queries.invalidateQueries({ queryKey: GMAIL });
    showToast("Gmail disconnected. The old script no longer works.");
  });
  if (!gmail.data) {
    return gmail.isError ? (
      <ErrorState onRetry={() => void gmail.refetch()} />
    ) : (
      <ListSkeleton rows={2} label="Loading Gmail" />
    );
  }
  const found = gmail.data;
  return (
    <section aria-label="Gmail script" className="flex flex-col gap-3">
      <h3 className="kicker">Gmail script · your own Google account</h3>
      <p role="status" className="text-sm">
        {statusWords(found)}
      </p>
      <FormProblem>{make.problem ?? off.problem}</FormProblem>
      <div className="flex flex-wrap gap-2.5">
        <Button
          variant={found.set_up ? "outline" : "ink"}
          loading={make.busy}
          onClick={() => (found.set_up ? setAsking(true) : void make.run())}
        >
          {found.set_up ? "Create new key" : "Show my script"}
        </Button>
        {found.set_up && (
          <>
            <Button loading={gmail.isFetching} onClick={() => void gmail.refetch()}>
              Test connection
            </Button>
            <Button loading={off.busy} onClick={() => void off.run()}>
              Disconnect
            </Button>
          </>
        )}
      </div>
      {script && <Instructions script={script} />}
      <Dialog open={asking} onOpenChange={setAsking}>
        {asking && (
          <DialogContent
            title="Make a new key?"
            description="The script you have now stops working. Paste the new one in its place."
          >
            <div className="flex gap-3">
              <Button variant="ink" loading={make.busy} onClick={() => void make.run()}>
                Make a new key
              </Button>
              <DialogClose asChild>
                <Button>Keep the old one</Button>
              </DialogClose>
            </div>
          </DialogContent>
        )}
      </Dialog>
      {emails && found.emails.length > 0 && (
        <div className="flex flex-col pt-2">
          <h4 className="kicker pb-1">Recent job emails</h4>
          <EmailList emails={found.emails} />
        </div>
      )}
    </section>
  );
}
