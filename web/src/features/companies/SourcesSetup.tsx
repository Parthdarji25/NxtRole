"use client";

import { useRouter } from "next/navigation";

import { OnboardingFrame } from "@/features/onboarding/OnboardingFrame";
import { saveSetupStep } from "@/features/preferences/api";

import { AddCompany } from "./AddCompany";
import { SourcesStep } from "./SourcesStep";
import { useCompanies } from "./useCompanies";
import { WatchedCompanies } from "./WatchedCompanies";

/** Onboarding step 3, connected to the API. Companies are saved as they are added. */
export function SourcesSetup() {
  const router = useRouter();
  const companies = useCompanies();
  return (
    <OnboardingFrame
      step={3}
      back={{ label: "Back", href: "/onboarding?step=2" }}
      next={{
        label: "Continue",
        onClick: () => {
          saveSetupStep(4);
          router.push("/onboarding?step=4");
        },
      }}
    >
      <SourcesStep>
        <AddCompany onFind={companies.find} onAdd={companies.add} />
        <WatchedCompanies
          watches={companies.list}
          onPause={companies.pause}
          onAlerts={companies.alerts}
          onRemove={companies.remove}
        />
      </SourcesStep>
    </OnboardingFrame>
  );
}
