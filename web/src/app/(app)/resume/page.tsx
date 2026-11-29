import type { Metadata } from "next";

import { ResumeScreen } from "@/features/resume/ResumeScreen";

export const metadata: Metadata = { title: "Resume" };

export default function Page() {
  return <ResumeScreen />;
}
