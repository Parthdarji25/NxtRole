"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { Screen } from "@/components/layout/screen";
import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { Segmented } from "@/components/ui/segmented";
import { showToast } from "@/components/ui/toast";
import { RequireProfile } from "@/features/profile/RequireProfile";
import { deleteDocument, saveDocument } from "@/features/studio/api";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { getAccessToken } from "@/lib/session";
import { offerUndo } from "@/lib/undo";
import { reasonFor, useAction } from "@/lib/useAction";

import { ResumeEditor } from "./Editor";
import { AtsPanel, KeywordPanel, ParsePanel, ReviewPanel } from "./Panels";
import { ResumePreview } from "./Preview";
import type { ResumeBody, ResumePage } from "./types";

type View = "preview" | "edit" | "keywords" | "ats";

const VIEWS: { value: View; label: string }[] = [
  { value: "preview", label: "Preview" },
  { value: "edit", label: "Edit" },
  { value: "keywords", label: "Keywords" },
  { value: "ats", label: "ATS" },
];

export function replaceLine(body: ResumeBody, before: string, after: string): ResumeBody {
  const swap = (line: string) => (line === before ? after : line);
  return {
    ...body,
    summary: swap(body.summary),
    experience: body.experience.map((job) => ({ ...job, bullets: job.bullets.map(swap) })),
    projects: body.projects.map(swap),
  };
}

/** The .tex file, fetched with the sign-in and handed to the browser to save. */
async function downloadTex(id: string) {
  // A normal call first: it renews the sign-in if it has run out, because the
  // plain fetch below (a file, not JSON) cannot renew it itself.
  await api<unknown>("/api/resume?id=" + id);
  const response = await fetch(`/api/resume/${id}/tex`, {
    headers: { Authorization: `Bearer ${getAccessToken()}` },
    cache: "no-store",
  });
  if (!response.ok) {
    const answer = (await response.json().catch(() => null)) as {
      detail?: { message?: string };
    } | null;
    throw new Error(answer?.detail?.message ?? "The file could not be made.");
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await response.blob());
  link.download = "resume.tex";
  link.click();
  URL.revokeObjectURL(link.href);
}

function SaveAs({
  body,
  jobId,
  first,
  saved,
}: {
  body: ResumeBody;
  jobId: string | null;
  first: boolean;
  saved: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState(first ? "Master resume" : "");
  const save = useAction(async () => {
    const made = await api<{ document_id: string }>("/api/resume", {
      method: "POST",
      body: { title, body, job_id: first ? null : jobId },
    });
    setOpen(false);
    saved(made.document_id);
    showToast("Saved");
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    if (title.trim()) void save.run();
  }
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <Button variant={first ? "primary" : "outline"} onClick={() => setOpen(true)}>
        {first ? "Save this resume" : "Save as a new version"}
      </Button>
      {open && (
        <DialogContent
          title="Name this resume"
          description="Named versions let you keep one for each kind of job."
        >
          <form onSubmit={submit} className="flex flex-col gap-3">
            <Field label="Name">
              {(control) => (
                <Input
                  {...control}
                  maxLength={120}
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                />
              )}
            </Field>
            <FormProblem>{save.problem}</FormProblem>
            <div className="flex gap-3">
              <Button type="submit" variant="ink" loading={save.busy} disabled={!title.trim()}>
                Save
              </Button>
              <DialogClose asChild>
                <Button>Cancel</Button>
              </DialogClose>
            </div>
          </form>
        </DialogContent>
      )}
    </Dialog>
  );
}

function Builder({
  page,
  choose,
  jobId,
  tailor,
}: {
  page: ResumePage;
  choose: (id: string) => void;
  jobId: string;
  tailor: (job: string) => void;
}) {
  const queries = useQueryClient();
  const [body, setBody] = useState(page.body);
  const [from, setFrom] = useState(`${page.id}:${page.version}`);
  const [view, setView] = useState<View>("preview");
  const [edits, setEdits] = useState(0);
  // Another resume, or a saved or undone change: show what is stored.
  if (from !== `${page.id}:${page.version}`) {
    setFrom(`${page.id}:${page.version}`);
    setBody(page.body);
    setEdits((n) => n + 1);
  }
  const changed = JSON.stringify(body) !== JSON.stringify(page.body);
  const refresh = () => queries.invalidateQueries({ queryKey: ["resume"] });
  const change = useAction(
    async (task: () => Promise<{ event_id: string | null }>, saved: string) => {
      const done = await task();
      await refresh();
      offerUndo({ eventId: done.event_id, saved, undone: "Change undone", refresh });
    },
  );
  const download = useAction(async () => {
    try {
      await downloadTex(page.id!);
    } catch (error) {
      showToast(error instanceof Error ? error.message : reasonFor(error));
    }
  });
  const locked = page.blanks.length > 0 || changed;
  const panel = (name: View) => cn(view !== name && "max-lg:hidden");

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end gap-3 print:hidden">
        {page.resumes.length > 0 && (
          <Field label="Resume">
            {(control) => (
              <Select
                {...control}
                value={page.id ?? ""}
                onChange={(event) => choose(event.target.value)}
              >
                {page.resumes.map((each) => (
                  <option key={each.id} value={each.id}>
                    {each.title}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
        <Field label="Tailor for">
          {(control) => (
            <Select {...control} value={jobId} onChange={(event) => tailor(event.target.value)}>
              <option value="">No particular job</option>
              {page.jobs.map((job) => (
                <option key={job.id} value={job.id}>
                  {job.company} · {job.title}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <div className="ml-auto flex flex-wrap gap-2.5">
          {page.id && changed && (
            <Button
              variant="primary"
              loading={change.busy}
              onClick={() =>
                void change.run(() => saveDocument(page.id!, page.version, body), "Resume saved")
              }
            >
              Save changes
            </Button>
          )}
          <SaveAs
            body={body}
            jobId={jobId || null}
            first={page.id === null}
            saved={(id) => {
              void refresh();
              choose(id);
            }}
          />
          <Button disabled={locked} onClick={() => window.print()}>
            Download PDF
          </Button>
          <Button
            disabled={locked || page.id === null}
            loading={download.busy}
            onClick={() => void download.run()}
          >
            Download .tex
          </Button>
        </div>
      </div>
      {(page.blanks.length > 0 || changed || page.id === null) && (
        <p role="status" className="text-sm text-ink-2 print:hidden">
          {page.blanks.length > 0
            ? `Fill in ${page.blanks.join(", ")} before you send it. Exports stay locked until then.`
            : changed
              ? "Save your changes to download them."
              : "Built from your approved facts. Save it to download a .tex file."}
        </p>
      )}
      <FormProblem>{change.problem}</FormProblem>
      <Segmented
        label="Resume panels"
        className="self-start lg:hidden print:hidden"
        value={view}
        onChange={setView}
        options={VIEWS}
      />
      <div className="flex flex-wrap items-start gap-8">
        <div className={cn("min-w-0 flex-[999_1_520px]", panel("preview"), "print:block")}>
          <ResumePreview body={body} />
        </div>
        <div className="flex min-w-0 flex-[1_1_340px] flex-col gap-5 print:hidden">
          <div className={panel("keywords")}>
            <KeywordPanel
              keywords={page.keywords}
              busy={change.busy}
              learn={(skill) =>
                void change.run(
                  () =>
                    api("/api/progress/learn", {
                      method: "PUT",
                      body: { skill, planned: true },
                    }),
                  `${skill} added to your learning plan`,
                )
              }
            />
          </div>
          {page.id && jobId && (
            <div className={panel("keywords")}>
              <ReviewPanel
                key={`${page.id}:${jobId}`}
                resumeId={page.id}
                jobId={jobId}
                apply={(before, after) => {
                  setBody((now) => replaceLine(now, before, after));
                  setEdits((n) => n + 1);
                }}
              />
            </div>
          )}
          <div className={panel("ats")}>
            <div className="flex flex-col gap-5">
              <AtsPanel ats={page.ats} />
              <ParsePanel />
            </div>
          </div>
          <section aria-label="Edit content" className={panel("edit")}>
            <h2 className="heading pb-3 text-2xl max-lg:hidden">Edit content</h2>
            <ResumeEditor key={`${from}:${edits}`} body={body} onChange={setBody} />
            {page.id && (
              <button
                type="button"
                className="hit-target mt-4 text-[13px] text-ink-3 underline"
                onClick={() =>
                  void change.run(() => deleteDocument(page.id!, page.version), "Resume deleted")
                }
              >
                Delete this resume
              </button>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}

function Resume() {
  const [chosen, setChosen] = useState<string | null>(null);
  const [job, setJob] = useState("");
  const query = new URLSearchParams();
  if (chosen) query.set("id", chosen);
  if (job) query.set("job_id", job);
  const address = query.toString() ? `/api/resume?${query}` : "/api/resume";
  const page = useQuery({
    queryKey: ["resume", chosen, job],
    queryFn: () => api<ResumePage>(address),
    placeholderData: (previous) => previous,
    retry: false,
  });
  if (!page.data) {
    return page.isError ? (
      <ErrorState
        onRetry={() => {
          setChosen(null);
          void page.refetch();
        }}
      >
        {reasonFor(page.error)}
      </ErrorState>
    ) : (
      <ListSkeleton rows={4} label="Loading your resume" />
    );
  }
  return (
    <Builder
      page={page.data}
      choose={setChosen}
      jobId={job || page.data.keywords?.job.id || ""}
      tailor={setJob}
    />
  );
}

/** The resume builder (FR-140 to FR-146). */
export function ResumeScreen() {
  return (
    <Screen
      title="Resume"
      lead="One master resume, tailored per job. Exports to LaTeX and PDF."
      back={{ label: "More", href: "/more" }}
    >
      <RequireProfile>
        <Resume />
      </RequireProfile>
    </Screen>
  );
}
