import type { Metadata } from "next";
import type { ReactNode } from "react";

import { SettingsLayout } from "@/components/layout/settings-layout";
import { SETTINGS_SECTIONS, type SettingsKey } from "@/content/settings";
import { AccountSettings } from "@/features/account/AccountSettings";
import { AgentSettings } from "@/features/agents/AgentSettings";
import { AiContainer } from "@/features/ai/AiContainer";
import { ConnectionsSettings } from "@/features/connections/ConnectionsSettings";
import { CalendarSettings } from "@/features/integrations/CalendarSettings";
import { GmailSetup } from "@/features/integrations/GmailSetup";
import { SearchSettingsContainer } from "@/features/preferences/SearchSettingsContainer";
import { PrivacyContainer } from "@/features/privacy/PrivacyContainer";
import { SafetyContainer } from "@/features/safety/SafetyContainer";

export const metadata: Metadata = { title: "Settings" };

/** The sections that can be used. The others arrive with the features they set. */
const SECTIONS: Partial<Record<SettingsKey, ReactNode>> = {
  search: <SearchSettingsContainer />,
  agents: <AgentSettings />,
  ai: <AiContainer />,
  privacy: <PrivacyContainer />,
  safety: <SafetyContainer />,
  accounts: <AccountSettings />,
};

/** Gmail, Google Calendar and the apps connected through MCP. */
function Connections({ calendar }: { calendar?: "connected" | "failed" }) {
  return (
    <div className="flex flex-col gap-9">
      <GmailSetup />
      <CalendarSettings result={calendar} />
      <ConnectionsSettings />
    </div>
  );
}

export default async function SettingsPage({
  searchParams,
}: {
  searchParams: Promise<{ section?: string | string[]; calendar?: string | string[] }>;
}) {
  const { section: requested, calendar } = await searchParams;
  const result = calendar === "connected" || calendar === "failed" ? calendar : undefined;
  // Only a known section name is used; anything else shows the list.
  const chosen = SETTINGS_SECTIONS.find(
    (section) => section.key === requested && !("href" in section),
  );
  const shown = chosen ?? SETTINGS_SECTIONS[0];

  return (
    <SettingsLayout shown={shown} chosen={Boolean(chosen)}>
      {shown.key === "connections" ? (
        <Connections calendar={result} />
      ) : (
        (SECTIONS[shown.key] ?? (
          <p className="border-t border-rule pt-5 text-sm text-ink-3">Nothing to set here yet.</p>
        ))
      )}
    </SettingsLayout>
  );
}
