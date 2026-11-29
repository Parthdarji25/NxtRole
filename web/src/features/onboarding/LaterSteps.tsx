"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Button } from "@/components/ui/button";
import { Kicker } from "@/components/ui/layout";
import { AlertsContainer } from "@/features/alerts/AlertsContainer";
import { getWatches, WATCHES } from "@/features/companies/api";
import { getPreferences, PREFERENCES, saveSetupStep } from "@/features/preferences/api";
import type { Preferences } from "@/features/preferences/draft";
import { getProfile, PROFILE } from "@/features/profile/api";
import { ResumeSetup } from "@/features/profile/ResumeSetup";
import { reasonFor } from "@/lib/useAction";

import { OnboardingFrame } from "./OnboardingFrame";

/** Step 5, "When should we tell you?" */
export function AlertsStep() {
  const router = useRouter();
  return (
    <OnboardingFrame
      step={5}
      back={{ label: "Back", href: "/onboarding?step=4" }}
      skip={{ label: "Skip for now", href: "/onboarding?step=done" }}
      next={{
        label: "Finish setup",
        onClick: () => {
          saveSetupStep(5);
          router.push("/onboarding?step=done");
        },
      }}
    >
      <div className="flex flex-col gap-4 md:gap-[22px]">
        <h1 className="heading text-[36px] leading-[1.05] md:text-[52px] md:leading-none">
          When should we tell you?
        </h1>
        <p className="max-w-[600px] text-ink-2">One brief a day. Alerts only when it can’t wait.</p>
        <AlertsContainer />
      </div>
    </OnboardingFrame>
  );
}

/** What must be true before setup is finished (FR-021). */
export function missingWords(
  profile: boolean,
  preferences: Pick<Preferences, "titles" | "places">,
): { text: string; href: string }[] {
  const missing = [];
  if (!profile) missing.push({ text: "Approve your profile facts", href: "/onboarding?step=1" });
  if (preferences.titles.length === 0) {
    missing.push({ text: "Add at least one job title", href: "/onboarding?step=2" });
  }
  if (preferences.places.length === 0) {
    missing.push({ text: "Add at least one place", href: "/onboarding?step=2" });
  }
  return missing;
}

/** The finished screen: what was set up, or what is still needed. */
export function Finished() {
  const profile = useQuery({ queryKey: PROFILE, queryFn: getProfile });
  const preferences = useQuery({ queryKey: PREFERENCES, queryFn: getPreferences });
  const watches = useQuery({ queryKey: WATCHES, queryFn: getWatches });

  const failed = profile.error ?? preferences.error ?? watches.error;
  if (!profile.data || !preferences.data || !watches.data) {
    return (
      <main className="mx-auto flex min-h-dvh max-w-[640px] flex-col gap-4 px-6 py-12">
        {failed ? (
          <ErrorState
            onRetry={() =>
              void Promise.all([profile.refetch(), preferences.refetch(), watches.refetch()])
            }
          >
            {reasonFor(failed)}
          </ErrorState>
        ) : (
          <ListSkeleton rows={3} label="Checking your setup" />
        )}
      </main>
    );
  }
  const missing = missingWords(profile.data.approved !== null, preferences.data);
  const rows = [
    ["Job titles", preferences.data.titles.join(", ")],
    ["Places", preferences.data.places.join(", ")],
    ["Companies watched", String(watches.data.items.length)],
  ];

  return (
    <main className="mx-auto flex min-h-dvh max-w-[640px] flex-col items-start gap-5 px-6 py-12">
      {missing.length > 0 ? (
        <>
          <Kicker>Nearly there</Kicker>
          <h1 className="heading text-[40px] md:text-[52px] md:leading-none">
            Finish these first.
          </h1>
          <ul className="flex w-full flex-col">
            {missing.map((item) => (
              <li key={item.text} className="border-t border-rule py-3">
                <Link href={item.href} className="font-semibold">
                  {item.text} →
                </Link>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <>
          <Kicker className="text-green">✓ All set</Kicker>
          <h1 className="heading text-[40px] md:text-[52px] md:leading-none">
            Your agents are on it.
          </h1>
          <dl className="flex w-full flex-col">
            {rows.map(([term, value]) => (
              <div key={term} className="flex justify-between gap-4 border-t border-rule py-3">
                <dt className="text-ink-2">{term}</dt>
                <dd className="text-right font-semibold break-words">{value || "None"}</dd>
              </div>
            ))}
          </dl>
          <p className="text-ink-2">
            Matches appear in Jobs once your companies are read. The brief arrives with the next
            morning run.
          </p>
          <Button asChild variant="primary" size="lg">
            <Link href="/today">
              Go to Today <span aria-hidden="true">→</span>
            </Link>
          </Button>
        </>
      )}
    </main>
  );
}

/** Opening setup without a step goes back to where it stopped (FR-020). */
export function OnboardingStart() {
  const router = useRouter();
  const preferences = useQuery({ queryKey: PREFERENCES, queryFn: getPreferences });
  const step = preferences.data?.onboarding_step ?? 1;
  useEffect(() => {
    if (step > 1) router.replace(`/onboarding?step=${step}`);
  }, [router, step]);
  if (preferences.isPending || step > 1) {
    return (
      <main className="mx-auto max-w-[640px] px-6 py-12">
        <ListSkeleton rows={3} label="Opening your setup" />
      </main>
    );
  }
  return <ResumeSetup />;
}
