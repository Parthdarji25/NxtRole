import type { Metadata } from "next";

import { Screen } from "@/components/layout/screen";
import { SettingsMenu } from "@/components/layout/settings-menu";
import { AlertsContainer } from "@/features/alerts/AlertsContainer";
import { CompaniesContainer } from "@/features/companies/CompaniesContainer";
import { SourceHealthList } from "@/features/companies/SourceHealth";
import { RulesContainer } from "@/features/rules/RulesContainer";

export const metadata: Metadata = { title: "Sources and memory" };

export default function SourcesPage() {
  return (
    <Screen
      kicker="Settings · sources, alerts and memory"
      title="What NxtRole watches, and the rules it follows."
      phoneTitle="Sources and memory"
      lead="Your rules filter jobs before any AI runs. Nothing is learned without your OK, and every rule can be edited or deleted."
      back={{ label: "Settings", href: "/settings" }}
    >
      <div className="flex flex-col gap-8 md:flex-row md:items-start">
        <SettingsMenu
          current="sources"
          className="hidden md:flex md:w-[210px] md:shrink-0 md:gap-0.5"
        />
        <div className="flex min-w-0 flex-1 flex-col gap-8">
          <RulesContainer />
          <CompaniesContainer />
          <AlertsContainer />
          <section aria-labelledby="where" className="flex flex-col gap-2 text-sm">
            <h2 id="where" className="heading text-xl">
              Where jobs come from
            </h2>
            <p>
              <strong>Public job feeds:</strong> Greenhouse, Lever and Ashby, for the companies you
              watch.
            </p>
            <p>
              <strong>Jobs you add yourself,</strong> from a link or typed in.
            </p>
            <p className="font-semibold">
              Never: logging in to job sites or scraping pages behind a login.
            </p>
            <SourceHealthList />
          </section>
        </div>
      </div>
    </Screen>
  );
}
