import { NextResponse, type NextRequest } from "next/server";

import { buildContentSecurityPolicy } from "@/lib/csp";
import { reportOrigin } from "@/lib/errorReports";

/** Gives every page request its own nonce and content security policy. */
export function proxy(request: NextRequest) {
  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const policy = buildContentSecurityPolicy({
    nonce,
    isDevelopment: process.env.NODE_ENV === "development",
    isHttps:
      request.nextUrl.protocol === "https:" || request.headers.get("x-forwarded-proto") === "https",
    reportOrigin: reportOrigin(),
    uploadOrigin: reportOrigin(process.env.NEXT_PUBLIC_STORAGE_ORIGIN ?? ""),
  });

  // Next.js reads the nonce from the request headers and puts it on its own scripts.
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", policy);

  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", policy);
  return response;
}

export const config = {
  matcher: [
    {
      // Pages only: not the API or MCP forwarding, static files or the icon.
      source: "/((?!api|mcp|_next/static|_next/image|favicon.ico).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
