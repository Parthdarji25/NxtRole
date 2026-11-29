import type { Metadata } from "next";

import { SourcesSetup } from "@/features/companies/SourcesSetup";
import { AlertsStep, Finished, OnboardingStart } from "@/features/onboarding/LaterSteps";
import { OnboardingFrame, STEP_LABELS } from "@/features/onboarding/OnboardingFrame";
import { PreferencesSetup } from "@/features/preferences/PreferencesSetup";
import { ResumeSetup } from "@/features/profile/ResumeSetup";

export const metadata: Metadata = { title: "Set up NxtRole" };

export default async function OnboardingPage({
  searchParams,
}: {
  searchParams: Promise<{ step?: string | string[] }>;
}) {
  const { step } = await searchParams;
  // Without a step, setup opens where it stopped.
  if (step === undefined) return <OnboardingStart />;
  if (step === "done") return <Finished />;
  const requested = Number(step);
  // Anything that is not a whole number from 1 to 5 starts at the first step.
  const number =
    Number.isInteger(requested) && requested >= 1 && requested <= STEP_LABELS.length
      ? requested
      : 1;
  if (number === 1) return <ResumeSetup />;
  if (number === 2) return <PreferencesSetup />;
  if (number === 3) return <SourcesSetup />;
  if (number === 5) return <AlertsStep />;

  const skipTo = "/onboarding?step=5";
  return (
    <OnboardingFrame
      step={4}
      back={{ label: "Back", href: "/onboarding?step=3" }}
      // This step is optional in the mock.
      skip={{ label: "Skip for now", href: skipTo }}
      next={{ label: "Continue", href: skipTo }}
      phoneNext={{ label: "Continue", href: skipTo }}
    >
      <div className="flex flex-col gap-4 md:gap-[22px]">
        <h1 className="heading text-[36px] leading-[1.05] md:text-[52px] md:leading-none">
          Let replies update your pipeline.
        </h1>
        <p className="max-w-[600px] text-ink-2">
          A short script in your own Google account sends job emails to NxtRole. You can skip this.
        </p>
        <p className="border-y border-rule py-6 text-sm text-ink-3">This step is not ready yet.</p>
      </div>
    </OnboardingFrame>
  );
}
