import { GeistSans } from "geist/font/sans";
import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { headers } from "next/headers";
import type { ReactNode } from "react";

import { ErrorReports } from "@/components/ErrorReports";
import { OfflineSupport } from "@/components/OfflineSupport";
import { Toaster } from "@/components/ui/toast";
import { THEME_SCRIPT } from "@/lib/theme";

import "./globals.css";

// The mono face is used for small labels only: it is not fetched ahead of the page, so that
// the first screen arrives sooner on a slow phone.
const GeistMono = localFont({
  src: "../../node_modules/geist/dist/fonts/geist-mono/GeistMono-Variable.woff2",
  variable: "--font-geist-mono",
  adjustFontFallback: false,
  preload: false,
  fallback: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
  weight: "100 900",
});

export const metadata: Metadata = {
  title: { default: "NxtRole", template: "%s · NxtRole" },
  description: "A personal AI job-search agent for India.",
  icons: { icon: "/icons/icon-192.png", apple: "/icons/apple-touch-icon.png" },
  appleWebApp: { capable: true, title: "NxtRole" },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#F4F1EA" },
    { media: "(prefers-color-scheme: dark)", color: "#111214" },
  ],
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Reading the request makes every page render per request, which the nonce needs.
  const nonce = (await headers()).get("x-nonce") ?? undefined;

  return (
    <html
      lang="en"
      className={`${GeistSans.variable} ${GeistMono.variable}`}
      // The theme script sets data-theme before React starts.
      suppressHydrationWarning
    >
      <head>
        {/* A fixed script of ours (no outside content) that applies the theme before painting. */}
        <script
          nonce={nonce}
          suppressHydrationWarning
          dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }}
        />
      </head>
      <body className="font-sans">
        {children}
        <Toaster />
        <ErrorReports />
        <OfflineSupport />
      </body>
    </html>
  );
}
