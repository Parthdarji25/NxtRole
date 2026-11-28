"use client";

import { useQuery } from "@tanstack/react-query";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { api } from "@/lib/api";
import { reasonFor } from "@/lib/useAction";

import { AiSettings, type Ai, type Evals } from "./AiSettings";

/** Settings > AI models, connected to the API. */
export function AiContainer() {
  const ai = useQuery({ queryKey: ["ai"], queryFn: () => api<Ai>("/api/settings/ai") });
  const evals = useQuery({
    queryKey: ["evals"],
    queryFn: () => api<Evals>("/api/settings/evals"),
  });

  if (ai.data && evals.data) {
    return <AiSettings ai={ai.data} evals={evals.data} now={new Date()} />;
  }
  const failed = ai.error ?? evals.error;
  if (failed) {
    return (
      <ErrorState onRetry={() => void Promise.all([ai.refetch(), evals.refetch()])}>
        {reasonFor(failed)}
      </ErrorState>
    );
  }
  return <ListSkeleton rows={3} label="Loading the AI settings" />;
}
