import type { Metadata } from "next";

import { CoachScreen } from "@/features/progress/CoachScreen";

export const metadata: Metadata = { title: "Weekly coach" };

export default function CoachPage() {
  return <CoachScreen />;
}
