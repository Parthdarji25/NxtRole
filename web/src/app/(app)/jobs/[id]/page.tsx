import type { Metadata } from "next";

import { JobDetailContainer } from "@/features/jobs/JobDetailContainer";

export const metadata: Metadata = { title: "Job" };

export default async function JobPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <JobDetailContainer id={id} />;
}
