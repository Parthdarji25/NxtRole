import type { Metadata } from "next";

import { FollowUpsScreen } from "@/features/followups/FollowUpsScreen";

export const metadata: Metadata = { title: "Follow-ups" };

export default function FollowUpsPage() {
  return <FollowUpsScreen />;
}
