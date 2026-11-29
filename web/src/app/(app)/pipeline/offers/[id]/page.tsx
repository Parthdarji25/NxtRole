import type { Metadata } from "next";

import { OfferCheckScreen } from "@/features/offers/OfferCheckScreen";

export const metadata: Metadata = { title: "Offer check" };

export default async function OfferCheckPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <OfferCheckScreen key={id} id={id} />;
}
