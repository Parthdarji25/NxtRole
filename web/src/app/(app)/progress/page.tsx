import type { Metadata } from "next";

import { ProgressScreen } from "@/features/progress/ProgressScreen";

export const metadata: Metadata = { title: "Progress" };

export default async function ProgressPage({
  searchParams,
}: {
  searchParams: Promise<{ tab?: string }>;
}) {
  const { tab } = await searchParams;
  return <ProgressScreen tab={tab === "log" || tab === "learn" ? tab : "overview"} />;
}
