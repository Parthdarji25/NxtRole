"use client";

import { useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { FormProblem } from "@/components/ui/form-problem";
import { api } from "@/lib/api";
import { mediumDate } from "@/lib/dates";
import { useAction } from "@/lib/useAction";

import { refreshAfterEmail, waits, type Email } from "./api";

const DONE_WORDS: Record<Email["action"], string> = {
  auto_moved: "Moved the card",
  proposed: "Suggested a change",
  job_added: "Added jobs",
  needs_look: "Needs your look",
  ignored: "Nothing to do",
};

/** Job emails and what became of each. Only the subject and sender are kept (FR-188). */
export function EmailList({ emails }: { emails: Email[] }) {
  const queries = useQueryClient();
  const act = useAction(async (path: string, body?: unknown) => {
    await api(path, { method: "POST", body });
    await refreshAfterEmail(queries);
  });
  return (
    <div className="flex flex-col">
      <FormProblem>{act.problem}</FormProblem>
      <ul>
        {emails.map((email) => (
          <li key={email.id} className="flex flex-col gap-1.5 border-t border-rule py-3 text-sm">
            <span className="font-semibold break-words">{email.subject || "(no subject)"}</span>
            <span className="text-[13px] text-ink-3">
              {email.sender_domain} · {mediumDate(new Date(email.received_at))} ·{" "}
              {DONE_WORDS[email.action]}
            </span>
            {email.note && <span className="break-words text-ink-2">{email.note}</span>}
            {waits(email) && (
              <div className="flex flex-wrap gap-2">
                {email.proposal_id && email.proposal_status === "pending" && (
                  <>
                    <Button
                      size="sm"
                      variant="primary"
                      disabled={act.busy}
                      onClick={() => void act.run(`/api/proposals/${email.proposal_id}/approve`)}
                    >
                      Approve
                    </Button>
                    <Button
                      size="sm"
                      disabled={act.busy}
                      onClick={() => void act.run(`/api/proposals/${email.proposal_id}/reject`)}
                    >
                      Reject
                    </Button>
                  </>
                )}
                {email.choices.map((choice) => (
                  <Button
                    key={choice.id}
                    size="sm"
                    disabled={act.busy}
                    onClick={() =>
                      void act.run(`/api/integrations/gmail/emails/${email.id}/choose`, {
                        application_id: choice.id,
                      })
                    }
                  >
                    {choice.company} · {choice.role}
                  </Button>
                ))}
                {email.action === "needs_look" && (
                  <Button
                    size="sm"
                    disabled={act.busy}
                    aria-label={`Done with: ${email.subject}`}
                    onClick={() => void act.run(`/api/integrations/gmail/emails/${email.id}/done`)}
                  >
                    Done
                  </Button>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
