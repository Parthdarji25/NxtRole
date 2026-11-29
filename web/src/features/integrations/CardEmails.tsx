"use client";

import { useQuery } from "@tanstack/react-query";

import { ErrorState, ListSkeleton } from "@/components/states/states";

import { getGmail, GMAIL } from "./api";
import { EmailList } from "./EmailList";

/** "From Gmail" on a pipeline card. */
export function CardEmails({ applicationId }: { applicationId: string }) {
  const gmail = useQuery({
    queryKey: [...GMAIL, applicationId],
    queryFn: () => getGmail(applicationId),
  });
  return (
    <section aria-label="From Gmail" className="flex flex-col">
      <h3 className="kicker pb-1.5">From Gmail</h3>
      {gmail.data ? (
        <EmailList emails={gmail.data.emails} />
      ) : gmail.isError ? (
        <ErrorState onRetry={() => void gmail.refetch()} />
      ) : (
        <ListSkeleton rows={1} label="Loading the emails" />
      )}
    </section>
  );
}
