import type { Metadata } from "next";

import { FreshScreen } from "@/features/today/FreshScreen";

export const metadata: Metadata = { title: "Fresh jobs" };

export default function FreshJobsPage() {
  return <FreshScreen />;
}
