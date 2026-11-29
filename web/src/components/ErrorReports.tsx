"use client";

import { useEffect } from "react";

import { startErrorReports } from "@/lib/errorReports";

/** Starts error reporting once, when it is set up. Draws nothing. */
export function ErrorReports() {
  useEffect(() => {
    void startErrorReports();
  }, []);
  return null;
}
