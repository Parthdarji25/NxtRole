/** What happens when things go wrong in the middle of a task (Phase 13 edge cases). */
import { expect, test } from "@playwright/test";

import { DESKTOP, open, PHONE, signIn } from "./helpers";

test.describe("on a desktop", () => {
  test.use({ viewport: DESKTOP });

  test("refresh and back in the middle of setup keep the place", async ({ page }) => {
    await signIn(page, "owner");
    await open(page, "/onboarding?step=3");
    await page.reload();
    await expect(page.getByText("Step 3 of 5", { exact: false })).toBeVisible();
    await open(page, "/onboarding?step=4");
    await page.goBack();
    await expect(page).toHaveURL(/step=3$/);
    await page.goForward();
    await expect(page).toHaveURL(/step=4$/);
  });

  test("a sign-in that ends in the middle of a form asks to sign in again", async ({
    page,
    context,
  }) => {
    await signIn(page, "editor");
    await open(page, "/jobs");
    await page.getByRole("button", { name: "+ Add a job" }).click();
    const drawer = page.getByRole("dialog");
    await expect(drawer).toBeVisible();
    // The sign-in ends: every later request is refused and cannot be renewed.
    await context.clearCookies();
    await page.route("**/api/**", (route) =>
      route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({ detail: { code: "token_expired", message: "Sign in again." } }),
      }),
    );
    await drawer.getByRole("button", { name: /Fill (it|in the details) .*by hand/ }).click();
    await drawer.getByLabel("Job title").fill("Developer");
    await drawer.getByLabel("Company").fill("Somewhere");
    await drawer.getByRole("button", { name: "Save job" }).click();

    await expect(page).toHaveURL(/\/login\?next=%2Fjobs/);
  });

  test("times stay in India time on a computer set elsewhere", async ({ browser, baseURL }) => {
    const context = await browser.newContext({
      timezoneId: "America/New_York",
      viewport: DESKTOP,
      baseURL,
      ignoreHTTPSErrors: true,
    });
    const page = await context.newPage();
    await signIn(page, "owner");
    await open(page, "/today");
    // India's date, whatever this computer's clock says.
    const india = new Intl.DateTimeFormat("en-GB", {
      weekday: "long",
      timeZone: "Asia/Kolkata",
    }).format(new Date());
    await expect(page.locator(".kicker:visible").first()).toContainText(india, {
      ignoreCase: true,
    });
    await context.close();
  });
});

test.describe("on a phone", () => {
  test.use({ viewport: PHONE });

  test("going offline says so, and coming back recovers", async ({
    page,
    context,
    browserName,
  }) => {
    test.skip(browserName !== "chromium", "Offline service workers are tested in Chromium");
    await signIn(page, "owner");
    await open(page, "/today");
    await page.evaluate(() => navigator.serviceWorker.ready);
    await context.setOffline(true);
    await page.goto("/pipeline");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("You are offline.");
    await context.setOffline(false);
    await page.reload();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Pipeline");
  });
});
