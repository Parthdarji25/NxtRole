import type { Metadata } from "next";

import { NetworkScreen } from "@/features/network/NetworkScreen";

export const metadata: Metadata = { title: "Network" };

export default function Page() {
  return <NetworkScreen />;
}
