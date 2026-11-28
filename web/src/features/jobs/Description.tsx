"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";

const LONG = 600;

/** The posting's words as plain text, never as HTML (FR-049). Long ones start short. */
export function Description({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  if (!text) {
    return <p className="text-ink-3">No description was saved for this job.</p>;
  }
  const long = text.length > LONG;
  return (
    <div className="flex max-w-[640px] flex-col items-start gap-2.5">
      <p
        className={cn(
          "w-full break-words whitespace-pre-line text-ink-2",
          long && !open && "line-clamp-6",
        )}
      >
        {text}
      </p>
      {long && (
        <Button
          variant="text"
          size="sm"
          className="px-0 font-semibold text-blue"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {open ? "Show less" : "Show full description"}
        </Button>
      )}
      <p className="text-[13px] text-ink-3">A copy is saved in case the posting is taken down.</p>
    </div>
  );
}
