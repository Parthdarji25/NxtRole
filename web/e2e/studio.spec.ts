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

for (const [device, viewport, account] of [
  ["desktop", DESKTOP, "studio-desktop"],
  ["phone", PHONE, "studio-phone"],
] as const) {
  test.describe(`on a ${device}`, () => {
    test.use({ viewport, permissions: ["clipboard-read", "clipboard-write"] });

    test("prepare, make a pack, write drafts, build a resume", async ({ page }) => {
      // A long journey: nine screens with accessibility checks.
      test.setTimeout(240_000);
      const company = `Desk ${account}`;
      await signIn(page, account);

      // From the interview list to the preparation.
      await open(page, "/prepare");
      await accessibleAndNotWide(page, "interviews");
      await page.getByRole("link", { name: new RegExp(company) }).click();
      await expect(page.getByRole("heading", { name: company })).toBeVisible();
      await press(page, "Research the company");
      // The test server fetches no web page, so the brief says what it could not find.
      await expect(page.getByRole("region", { name: "Not found" })).toBeVisible();
      await accessibleAndNotWide(page, "preparation");

      await press(page, /Questions$/);
      await press(page, "Predict questions");
      await expect(page.getByText("How would you build a checkout screen?")).toBeVisible();
      await press(page, "Start mock interview");
      const mock = page.getByRole("dialog", { name: "Mock interview" });
      await mock.getByLabel("Your answer").fill("I build web pages with React.");
      await mock.getByRole("button", { name: "Get feedback" }).click();
      await expect(mock.getByText("End with what changed because of your work.")).toBeVisible();
      await accessibleAndNotWide(page, "mock interview");
      await page.keyboard.press("Escape");

      // A pack from the job, its blanks filled, then approved.
      await open(page, "/jobs");
      if (device === "phone") {
        // On a phone the list leads straight to the job's page.
        await page.getByRole("link", { name: /Checkout Developer/ }).click();
      } else {
        await page.getByRole("button", { name: /Checkout Developer/ }).click();
        await page
          .getByRole("article", { name: /Checkout Developer/ })
          .getByRole("link", { name: "Trust check and more" })
          .click();
      }
      await press(page, "Make application pack");
      await expect(page.getByRole("heading", { name: `Your pack for ${company}` })).toBeVisible();
      await expect(page.getByText("0 invented", { exact: false })).toBeVisible();
      await expect(page.getByRole("button", { name: "Approve pack" })).toBeDisabled();
      await accessibleAndNotWide(page, "pack");
      // On a phone the pack is shown one part at a time.
      if (device === "phone") await press(page, "Answers · 2");
      await page.getByLabel("Notice period").fill("30 days");
      await page.getByLabel("Expected CTC").fill("20 lakh a year");
      await press(page, "Save changes");
      await press(page, "Approve pack");
      await expect(page.getByText("Approved. Saved to Studio", { exact: false })).toBeVisible();
      await press(page, "Copy all answers");
      await expect(page.getByText("Copied. Paste it", { exact: false })).toBeVisible();
      expect(await page.evaluate(() => navigator.clipboard.readText())).toContain("30 days");
      await accessibleAndNotWide(page, "approved pack");

      // A message draft: finished by the owner, approved, and only then marked sent.
      await open(page, "/studio");
      await press(page, "+ New draft");
      await page.getByRole("dialog").getByRole("button", { name: "Write the draft" }).click();
      const draft = page.getByRole("region", { name: "Draft" });
      await expect(draft.getByLabel("Subject")).toHaveValue("Application for the role");
      await expect(draft.getByRole("button", { name: "Approve" })).toBeDisabled();
      await draft
        .getByLabel("Message")
        .fill("Hello,\n\nI build web pages with React and would like to talk.\n\nThank you");
      await draft.getByRole("button", { name: "Save changes" }).click();
      await draft.getByRole("button", { name: "Approve" }).click();
      await draft.getByRole("button", { name: "Copy and mark sent" }).click();
      await expect(page.getByText("Send it from your own email", { exact: false })).toBeVisible();
      await accessibleAndNotWide(page, "studio");

      // The resume: saved, downloaded as LaTeX, and printed alone.
      await open(page, "/resume");
      await press(page, "Save this resume");
      await page.getByRole("dialog").getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByRole("button", { name: "Download .tex" })).toBeEnabled();
      const download = page.waitForEvent("download");
      await press(page, "Download .tex");
      expect((await download).suggestedFilename()).toBe("resume.tex");
      await accessibleAndNotWide(page, "resume");
      await page.emulateMedia({ media: "print" });
      await expect(page.locator("#resume-page")).toBeVisible();
      await expect(page.getByRole("button", { name: "Download PDF" })).toBeHidden();
      await page.emulateMedia({ media: "screen" });

      // Overnight packs can be switched off.
      await open(page, "/settings?section=agents");
      const packs = page.getByRole("switch", { name: "Overnight application packs" });
      await packs.click();
      await expect(packs).not.toBeChecked();
      await accessibleAndNotWide(page, "agent settings");
    });
  });
}
