import type { ReactNode } from "react";

/** Onboarding step 3: the companies to watch (D-056). */
export function SourcesStep({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col gap-4 md:gap-[22px]">
      <h1 className="heading text-[36px] leading-[1.05] md:text-[52px] md:leading-none">
        Where should we look?
      </h1>
      <p className="max-w-[600px] text-ink-2">
        NxtRole reads the public job feeds of the companies you watch. It never logs in to job
        sites. You can add single jobs from the Jobs screen.
      </p>
      {children}
    </div>
  );
}
