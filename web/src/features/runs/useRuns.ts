"use client";

import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { reasonFor } from "@/lib/useAction";
import { useSession } from "@/lib/useSession";

import type { Runs } from "./runs";

export type RunsState =
  { status: "loading" } | { status: "error"; message: string } | { status: "ready"; runs: Runs };

/** Reads the runs when asked to (`active`). It lives outside the screens' data cache,
 * because the side menu and the log are drawn around every screen. */
export function useRuns(active: boolean): RunsState {
  const session = useSession();
  const [state, setState] = useState<RunsState>({ status: "loading" });
  const signedIn = session.status === "signedIn";

  useEffect(() => {
    if (!active || !signedIn) return;
    let current = true;
    api<Runs>("/api/runs")
      .then((runs) => current && setState({ status: "ready", runs }))
      .catch(
        (error: unknown) => current && setState({ status: "error", message: reasonFor(error) }),
      );
    return () => {
      current = false;
    };
  }, [active, signedIn]);

  return state;
}
