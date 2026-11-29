import type { Metadata } from "next";

import { SourcesSetup } from "@/features/companies/SourcesSetup";
import { InboxStep } from "@/features/integrations/InboxStep";
import { AlertsStep, Finished, OnboardingStart } from "@/features/onboarding/LaterSteps";
import { STEP_LABELS } from "@/features/onboarding/OnboardingFrame";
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

  return <InboxStep />;
}
