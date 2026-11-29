"use client";

import { useState } from "react";

import { OnboardingFrame } from "@/features/onboarding/OnboardingFrame";
import { cn } from "@/lib/cn";

import { GmailSetup } from "./GmailSetup";

type Choice = "gmail" | "skip";

const CHOICES: { value: Choice; kicker: string; title: string; words: string }[] = [
  {
    value: "gmail",
    kicker: "Recommended · no domain needed",
    title: "Gmail script",
    words:
      "A short script in your own Google account checks Gmail every 15 minutes and sends job emails to NxtRole. It only reads emails that match the job filter.",
  },
  {
    value: "skip",
    kicker: "Optional",
    title: "Skip for now",
    words: "Move Pipeline cards by hand. You can add the script any time in Settings.",
  },
];

/** Setup step 4, "Let replies update your pipeline" (FR-184, FR-185). */
export function InboxStep() {
  const [choice, setChoice] = useState<Choice>("gmail");
  const next = "/onboarding?step=5";
  return (
    <OnboardingFrame
      step={4}
      back={{ label: "Back", href: "/onboarding?step=3" }}
      skip={{ label: "Skip for now", href: next }}
      next={{ label: "Continue", href: next }}
      phoneNext={{ label: "Continue", href: next }}
    >
      <div className="flex flex-col gap-4 md:gap-[22px]">
        <h1 className="heading text-[36px] leading-[1.05] md:text-[52px] md:leading-none">
          Let replies update your pipeline.
        </h1>
        <p className="max-w-[600px] text-ink-2">
          When a company emails you, NxtRole moves the card or asks you about it.
        </p>
        <div role="group" aria-label="How to add job emails" className="grid gap-3 md:grid-cols-2">
          {CHOICES.map((each) => (
            <button
              key={each.value}
              type="button"
              aria-pressed={choice === each.value}
              onClick={() => setChoice(each.value)}
              className={cn(
                "flex flex-col gap-2 rounded-[var(--radius-panel)] border p-5 text-left",
                choice === each.value ? "border-ink bg-card" : "border-rule",
              )}
            >
              <span className="kicker">{each.kicker}</span>
              <span className="heading text-[26px] leading-tight">{each.title}</span>
              <span className="text-sm text-ink-2">{each.words}</span>
            </button>
          ))}
        </div>
        {choice === "gmail" ? (
          <div className="rounded-[var(--radius-panel)] border border-rule bg-card p-5">
            <GmailSetup emails={false} />
          </div>
        ) : (
          <p className="text-sm text-ink-3">
            Pipeline won’t move on its own until the script is added. Everything else works as
            normal.
          </p>
        )}
      </div>
    </OnboardingFrame>
  );
}
