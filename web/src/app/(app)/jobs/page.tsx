import type { Metadata } from "next";

import { JobsContainer } from "@/features/jobs/JobsContainer";

export const metadata: Metadata = { title: "Jobs" };

export default function JobsPage() {
  return <JobsContainer />;
}
