import type { Metadata } from "next";

import { PipelineScreen } from "@/features/pipeline/PipelineScreen";

export const metadata: Metadata = { title: "Pipeline" };

export default async function PipelinePage({
  searchParams,
}: {
  searchParams: Promise<{ card?: string }>;
}) {
  const { card } = await searchParams;
  return <PipelineScreen initialCard={card && /^[0-9a-f-]{36}$/.test(card) ? card : null} />;
}
