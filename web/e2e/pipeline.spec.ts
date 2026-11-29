import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { DESKTOP, open, PHONE, settled, sideScroll, signIn } from "./helpers";

async function accessibleAndNotWide(page: Page, where: string) {
  await settled(page);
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

const press = (page: Page, name: string | RegExp) =>
  page.getByRole("button", { name }).filter({ visible: true }).click();

/** A date some days ahead, as a date box wants it. */
const ahead = (days: number) =>
  new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(
    new Date(Date.now() + days * 86_400_000),
  );

for (const [device, viewport, account] of [
  ["desktop", DESKTOP, "pipeline-desktop"],
  ["phone", PHONE, "pipeline-phone"],
] as const) {
  test.describe(`on a ${device}`, () => {
    test.use({ viewport, permissions: ["clipboard-read", "clipboard-write"] });

    test("follow up, interview, offer, offer check and progress", async ({ page }) => {
      // The longest journey: nine screens with accessibility checks.
      test.setTimeout(240_000);
      const company = `Quiet pipeline-${device}`;
      await signIn(page, account);

      // The application was sent eight days ago, so the first nudge is due.
      await open(page, "/follow-ups");
      await expect(page.getByText("First nudge · day 8")).toBeVisible();
      await expect(page.getByText("Following up on my application")).toBeVisible();
      await accessibleAndNotWide(page, "follow-ups");
      await press(page, "Copy and mark sent");
      await expect(page.getByText("Next check in 7 days", { exact: false })).toBeVisible();
      expect(await page.evaluate(() => navigator.clipboard.readText())).toContain("[Your name]");

      await open(page, "/pipeline");
      if (device === "phone") await press(page, /^Applied/);
      await page
        .getByRole("button", { name: new RegExp(company) })
        .filter({ visible: true })
        .click();
      const panel = page.getByRole("dialog");
      await expect(panel.getByText("First follow-up marked as sent")).toBeVisible();

      await panel.getByRole("button", { name: "Add first round →" }).click();
      await panel.getByLabel("Date").fill(ahead(1));
      await panel.getByLabel("Time (as in the invite)").fill("3:00 PM");
      await panel.getByRole("button", { name: "Add round" }).click();
      await expect(page.getByText(`${company} moved to Interview`)).toBeVisible();
      await expect(panel.getByText("3:00 PM IST", { exact: false }).first()).toBeVisible();
      await accessibleAndNotWide(page, "card");

      // Undo from history takes the card back, and the round can be added again.
      await panel.getByRole("button", { name: /^Undo: Added Technical/ }).click();
      await expect(page.getByText("Change undone")).toBeVisible();
      await expect(panel.getByRole("button", { name: "Add first round →" })).toBeVisible();
      await panel.getByRole("button", { name: "Add first round →" }).click();
      await panel.getByLabel("Date").fill(ahead(1));
      await panel.getByLabel("Time (as in the invite)").fill("3:00 PM");
      await panel.getByRole("button", { name: "Add round" }).click();

      await panel.getByRole("button", { name: "Record an offer →" }).click();
      await panel.getByRole("button", { name: "Save offer" }).click();
      await expect(panel.getByText("Add the fixed pay.")).toBeVisible();
      await panel.getByLabel("Fixed (₹ lakh a year)").fill("19");
      await panel.getByLabel("Joining date").fill("2026-12-15");
      await panel.getByLabel("Reply by").fill(ahead(2));
      await panel.getByRole("button", { name: "Save offer" }).click();
      await expect(panel.getByText("Offer recorded")).toBeVisible();
      await panel.getByRole("link", { name: "Offer check →" }).click();

      // 19 lakh fixed, new regime, PF on full basic: worked out by hand in test_tax.py.
      await expect(page.getByText("₹1,34,325")).toBeVisible();
      await press(page, "₹15,000 cap");
      await expect(page.getByText("₹1,42,025")).toBeVisible();
      await page
        .getByLabel("Or paste its words")
        .fill("We are pleased to offer you the role. Notice period: 90 days. Please reply soon.");
      await press(page, "Read the letter");
      await expect(page.getByRole("heading", { name: "Notice period" })).toBeVisible();
      await expect(page.getByText("Can the notice period be 60 days?")).toBeVisible();
      await accessibleAndNotWide(page, "offer check");

      await open(page, "/today");
      await expect(page.getByText(`${company} needs your answer`, { exact: false })).toBeVisible();

      await open(page, "/progress");
      await expect(page.getByText("in the last 30 days")).toBeVisible();
      await accessibleAndNotWide(page, "overview");

      await open(page, "/progress/coach");
      await expect(page.getByText("1 sent so far: too few to see a pattern.")).toBeVisible();
      await expect(page.getByText(/· too few$/).first()).toBeVisible();
      await press(page, "Add to next week");
      await expect(page.getByRole("button", { name: "✓ Added to next week" })).toBeVisible();
      await accessibleAndNotWide(page, "coach");

      await open(page, "/progress?tab=log");
      await press(page, "+ Log an interview");
      await page.getByRole("dialog").getByLabel("Company").fill(company);
      await page.getByLabel("Questions they asked (one per line)").fill("What is the event loop?");
      await press(page, "Save and draft answers");
      await page.getByRole("button", { name: /What is the event loop/ }).click();
      await expect(page.getByText("A better answer · AI suggestion")).toBeVisible();
      await press(page, "Keep this answer");
      await expect(page.getByText("Answer kept")).toBeVisible();
      await accessibleAndNotWide(page, "interview log");

      await open(page, "/progress?tab=learn");
      await expect(page.getByRole("heading", { name: "Going cold" })).toBeVisible();
      await accessibleAndNotWide(page, "learn");
    });
  });
}
