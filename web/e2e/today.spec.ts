import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { DESKTOP, open, PHONE, sideScroll, signIn } from "./helpers";

async function accessibleAndNotWide(page: Page, where: string) {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    // Messages fade in and out; their colours are checked on the screens that show them.
    .exclude("[data-sonner-toaster]")
    .analyze();
  expect(
    result.violations.map((violation) => `${violation.id} ${violation.nodes[0]?.target}`),
    where,
  ).toEqual([]);
  expect(await sideScroll(page), where).toBe(0);
}

for (const [device, viewport, account] of [
  ["desktop", DESKTOP, "today-desktop"],
  ["phone", PHONE, "today-phone"],
] as const) {
  test.describe(`on a ${device}`, () => {
    test.use({ viewport });

    test("Today, alerts, the agent log and the end of setup", async ({ page }) => {
      // Five screens with accessibility checks.
      test.setTimeout(120_000);
      await signIn(page, account);
      await open(page, "/today");
      await expect(page.getByText("No brief yet")).toBeVisible();
      await accessibleAndNotWide(page, "today");

      await page.getByRole("button", { name: "Agent log" }).filter({ visible: true }).click();
      await expect(
        page.getByRole("dialog", { name: "Agent log" }).getByText("Nothing has run yet", {
          exact: false,
        }),
      ).toBeVisible();
      await page.keyboard.press("Escape");

      await open(page, "/today/fresh");
      await expect(page.getByText("No fresh jobs right now")).toBeVisible();
      await expect(page.getByText("at most 5 a day", { exact: false })).toBeVisible();
      await accessibleAndNotWide(page, "fresh");

      await open(page, "/settings/sources");
      const brief = page.getByRole("switch", { name: "Morning brief at 7:00 AM IST" });
      await brief.click();
      await expect(page.getByText("Alerts saved")).toBeVisible();
      await page.reload();
      await expect(brief).not.toBeChecked();
      // No keys on this test server, so alerts cannot be turned on, and the screen says why.
      await expect(page.getByText("not set up on the server", { exact: false })).toBeVisible();
      await accessibleAndNotWide(page, "alerts");

      await open(page, "/onboarding?step=5");
      await expect(page.getByRole("heading", { name: "When should we tell you?" })).toBeVisible();
      await accessibleAndNotWide(page, "step 5");

      await open(page, "/onboarding?step=done");
      await expect(page.getByRole("heading", { name: "Finish these first." })).toBeVisible();
      await accessibleAndNotWide(page, "finished");

      // The app can be installed: the manifest and the alert worker are served.
      const manifest = await page.request.get("/manifest.webmanifest");
      expect((await manifest.json()).name).toBe("NxtRole");
      expect((await page.request.get("/sw.js")).ok()).toBe(true);
      expect((await page.request.get("/icons/icon-512.png")).ok()).toBe(true);
    });
  });
}
