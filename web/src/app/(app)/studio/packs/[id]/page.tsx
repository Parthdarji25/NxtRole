import type { Metadata } from "next";

import { PackScreen } from "@/features/studio/PackScreen";

export const metadata: Metadata = { title: "Application pack" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <PackScreen key={id} id={id} />;
}
