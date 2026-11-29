import type { Metadata } from "next";

import { PrepareListScreen } from "@/features/prepare/PrepareScreen";

export const metadata: Metadata = { title: "Prepare" };

export default function Page() {
  return <PrepareListScreen />;
}
