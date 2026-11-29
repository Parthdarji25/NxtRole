import type { Metadata } from "next";

import { CompanyScreen } from "@/features/prepare/CompanyScreen";

export const metadata: Metadata = { title: "Company brief" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <CompanyScreen key={id} id={id} />;
}
