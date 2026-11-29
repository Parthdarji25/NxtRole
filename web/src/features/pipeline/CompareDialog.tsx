"use client";

import { useQuery } from "@tanstack/react-query";
import { Dialog as DialogPrimitive } from "radix-ui";
import Link from "next/link";

import { ErrorState, ListSkeleton } from "@/components/states/states";
import { Icon } from "@/components/ui/icons";
import { cn } from "@/lib/cn";

import { COMPARE, getComparison } from "./api";
import type { Comparison } from "./types";

export function CompareTable({ comparison }: { comparison: Comparison }) {
  return (
    <>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[420px] border-collapse">
          <thead>
            <tr>
              <th scope="col" className="px-3 py-2.5">
                <span className="sr-only">What is compared</span>
              </th>
              {comparison.offers.map((offer) => (
                <th
                  key={offer.application_id}
                  scope="col"
                  className="px-3 py-2.5 text-left align-bottom"
                >
                  <span className="heading block text-[22px] font-normal">{offer.company}</span>
                  <span className="text-xs font-normal text-ink-2">{offer.role}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {comparison.rows.map((row) => (
              <tr key={row.label}>
                <th
                  scope="row"
                  className="border-t border-rule px-3 py-2.5 text-left text-[13px] font-medium text-ink-2"
                >
                  {row.label}
                </th>
                {row.values.map((value, index) => (
                  <td
                    key={comparison.offers[index]!.application_id}
                    className={cn(
                      "border-t border-rule px-3 py-2.5 text-sm",
                      row.best === index && "font-bold text-green",
                    )}
                  >
                    {value}
                    {row.best === index && <span className="sr-only"> (the higher one)</span>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="rounded-[var(--radius-panel)] bg-blue-soft px-4 py-3.5 text-sm">
        {comparison.note}
      </p>
      <Link href="/studio" className="inline-flex min-h-11 items-center self-start font-semibold">
        Draft a negotiation email in Studio →
      </Link>
    </>
  );
}

/** Two or more offers side by side (FR-119). */
export function CompareDialog({ open, close }: { open: boolean; close: () => void }) {
  const comparison = useQuery({ queryKey: COMPARE, queryFn: getComparison, enabled: open });
  return (
    <DialogPrimitive.Root open={open} onOpenChange={(next) => !next && close()}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 animate-fade-in bg-scrim" />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          className="fixed top-[6vh] left-1/2 z-51 flex max-h-[88vh] w-[min(760px,94vw)] -translate-x-1/2 animate-fade-in flex-col gap-4 overflow-y-auto rounded-2xl border border-rule bg-paper p-5 text-ink shadow-overlay md:p-7"
        >
          <div className="flex items-start justify-between gap-3">
            <DialogPrimitive.Title className="heading text-[32px]">
              Compare offers
            </DialogPrimitive.Title>
            <DialogPrimitive.Close
              aria-label="Close"
              className="inline-flex size-11 shrink-0 items-center justify-center rounded-lg border border-rule text-ink-2"
            >
              <Icon name="close" size={16} />
            </DialogPrimitive.Close>
          </div>
          {comparison.data ? (
            <CompareTable comparison={comparison.data} />
          ) : comparison.isError ? (
            <ErrorState onRetry={() => void comparison.refetch()} />
          ) : (
            <ListSkeleton rows={3} label="Loading the offers" />
          )}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
