/**
 * Speed on a mid-range phone (NFR-PERF): when the main content appears, whether the layout
 * jumps, and how much script is downloaded. Two networks are measured and printed:
 *
 * - ordinary 4G, where the main content must appear within 2.5 s;
 * - a very slow one (as Lighthouse simulates), where screens behind the sign-in do not meet
 *   that yet (docs/KNOWN_ISSUES.md KI-087); a looser limit stops them getting slower.
 */
import { expect, test, type Page } from "@playwright/test";

import { open, PHONE, signIn } from "./helpers";

const bytes = (megabits: number) => (megabits * 1024 * 1024) / 8;
const NETWORKS = {
  "4G": { latency: 60, downloadThroughput: bytes(9), uploadThroughput: bytes(3), limit: 2_500 },
  "slow 4G": {
    latency: 150,
    downloadThroughput: bytes(1.6),
    uploadThroughput: bytes(0.75),
    limit: 6_000,
  },
} as const;
const CPU_SLOWDOWN = 4;
const LAYOUT_SHIFT = 0.1;
/** Compressed script for one screen, in kilobytes. */
const SCRIPT_KB = 450;

async function midRangePhone(page: Page, network: keyof typeof NETWORKS) {
  const { latency, downloadThroughput, uploadThroughput } = NETWORKS[network];
  const session = await page.context().newCDPSession(page);
  await session.send("Network.enable");
  await session.send("Network.emulateNetworkConditions", {
    offline: false,
    latency,
    downloadThroughput,
    uploadThroughput,
  });
  await session.send("Emulation.setCPUThrottlingRate", { rate: CPU_SLOWDOWN });
}

function measure(page: Page) {
  return page.evaluate(async () => {
    const entries = (type: string) =>
      new Promise<PerformanceEntry[]>((resolve) => {
        const found: PerformanceEntry[] = [];
        new PerformanceObserver((list) => found.push(...list.getEntries())).observe({
          type,
          buffered: true,
        });
        setTimeout(() => resolve(found), 300);
      });
    const paints = await entries("largest-contentful-paint");
    const shifts = (await entries("layout-shift")) as (PerformanceEntry & {
      value: number;
      hadRecentInput: boolean;
    })[];
    const scripts = (performance.getEntriesByType("resource") as PerformanceResourceTiming[])
      .filter((entry) => entry.initiatorType === "script" || entry.name.endsWith(".js"))
      .reduce((sum, entry) => sum + entry.encodedBodySize, 0);
    return {
      largestPaint: Math.round(paints.at(-1)?.startTime ?? 0),
      shift: shifts
        .filter((each) => !each.hadRecentInput)
        .reduce((sum, each) => sum + each.value, 0),
      scriptKb: Math.round(scripts / 1024),
    };
  });
}

test.use({ viewport: PHONE });

for (const network of ["4G", "slow 4G"] as const) {
  for (const [name, path, signedIn] of [
    ["landing", "/", false],
    ["today", "/today", true],
    ["jobs", "/jobs", true],
    ["job detail", "/jobs/x1", true],
  ] as const) {
    test(`${name} is quick on ${network}`, async ({ page }) => {
      test.setTimeout(120_000);
      if (signedIn) await signIn(page, "owner");
      await midRangePhone(page, network);
      await open(page, path);

      const found = await measure(page);
      console.log(
        `PERF ${network} · ${name}: largest paint ${found.largestPaint} ms, layout shift ` +
          `${found.shift.toFixed(3)}, script ${found.scriptKb} KB`,
      );
      expect(found.largestPaint).toBeLessThan(NETWORKS[network].limit);
      expect(found.shift).toBeLessThan(LAYOUT_SHIFT);
      expect(found.scriptKb).toBeLessThan(SCRIPT_KB);
    });
  }
}
