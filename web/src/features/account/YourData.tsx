"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/field";
import { FormProblem } from "@/components/ui/form-problem";
import { useAction } from "@/lib/useAction";

export const CONFIRM_WORD = "DELETE";

function DeleteForm({ onDelete }: { onDelete: (password: string) => Promise<unknown> }) {
  const [password, setPassword] = useState("");
  const [word, setWord] = useState("");
  const remove = useAction(onDelete);
  const ready = password !== "" && word === CONFIRM_WORD;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (ready) void remove.run(password);
  }

  return (
    <form onSubmit={submit} method="post" className="flex flex-col gap-4">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="delete-password">Your password</Label>
        <Input
          id="delete-password"
          type="password"
          autoComplete="current-password"
          value={password}
          maxLength={128}
          onChange={(event) => setPassword(event.target.value)}
        />
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="delete-word">Type {CONFIRM_WORD} to confirm</Label>
        <Input
          id="delete-word"
          autoComplete="off"
          autoCapitalize="characters"
          value={word}
          maxLength={20}
          onChange={(event) => setWord(event.target.value)}
        />
      </div>
      <FormProblem>{remove.problem}</FormProblem>
      <div className="flex flex-wrap justify-end gap-3">
        <DialogClose asChild>
          <Button type="button">Keep my account</Button>
        </DialogClose>
        <Button type="submit" variant="ink" loading={remove.busy} disabled={!ready}>
          Delete everything
        </Button>
      </div>
    </form>
  );
}

/** Settings > Accounts, "Your data": export and delete (FR-202, FR-203). */
export function YourData({
  onExport,
  onDelete,
}: {
  onExport: () => Promise<unknown>;
  onDelete: (password: string) => Promise<unknown>;
}) {
  const exportData = useAction(onExport);
  return (
    <section aria-labelledby="data-title" className="flex flex-col items-start gap-3">
      <h3 id="data-title" className="heading text-xl">
        Your data
      </h3>
      <div className="flex flex-wrap gap-3">
        <Button
          loading={exportData.busy}
          aria-describedby="data-note"
          onClick={() => void exportData.run()}
        >
          Export my data
        </Button>
        <Dialog>
          <DialogTrigger asChild>
            <Button variant="text" aria-describedby="data-note">
              Delete my account and data
            </Button>
          </DialogTrigger>
          <DialogContent
            title="Delete your account and data?"
            description="Your profile, resume files, applications, notes, drafts, contacts, chats and history are removed at once. This cannot be undone. Export first if you want a copy."
          >
            <DeleteForm onDelete={onDelete} />
          </DialogContent>
        </Dialog>
      </div>
      <p id="data-note" className="text-[13px] text-ink-3">
        The export is a zip file with your records and the files you uploaded.
      </p>
      <FormProblem>{exportData.problem}</FormProblem>
    </section>
  );
}
