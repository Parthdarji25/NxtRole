import type { Metadata } from "next";

import { PrepareScreen } from "@/features/prepare/PrepareScreen";

export const metadata: Metadata = { title: "Interview prep" };

export default async function Page({ params }: { params: Promise<{ applicationId: string }> }) {
  const { applicationId } = await params;
  return <PrepareScreen key={applicationId} id={applicationId} />;
}
