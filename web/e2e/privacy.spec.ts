/** Your data: the export and the deletion of the account (FR-202, FR-203). */
import { expect, test } from "@playwright/test";

import { emailFor, password } from "./accounts";
import { accessibleAndNotWide, DESKTOP, open, PHONE, signIn } from "./helpers";

for (const [device, viewport, account] of [
  ["desktop", DESKTOP, "privacy-desktop"],
  ["phone", PHONE, "privacy-phone"],
] as const) {
  test.describe(`on a ${device}`, () => {
    test.use({ viewport });

    test("export the data, then delete the account", async ({ page }) => {
      test.setTimeout(120_000);
      await signIn(page, account);
      await open(page, "/settings?section=privacy");
      await expect(page.getByText("Deleted 30 days after they were last used")).toBeVisible();
      await accessibleAndNotWide(page, "privacy");
      await page.getByRole("link", { name: "Export or delete your data" }).click();

      const saved = page.waitForEvent("download");
      await page.getByRole("button", { name: "Export my data" }).click();
      expect((await saved).suggestedFilename()).toMatch(/^nxtrole-export-.*\.zip$/);

      await page.getByRole("button", { name: "Delete my account and data" }).click();
      const dialog = page.getByRole("dialog", { name: "Delete your account and data?" });
      await accessibleAndNotWide(page, "delete");
      const remove = dialog.getByRole("button", { name: "Delete everything" });
      await expect(remove).toBeDisabled();
      await dialog.getByLabel("Your password").fill(password());
      await dialog.getByLabel("Type DELETE to confirm").fill("DELETE");
      await remove.click();

      await expect(page).toHaveURL(/\/login/);
      await page.getByLabel("Email").fill(emailFor(account));
      await page.getByLabel("Password", { exact: true }).fill(password());
      await page.getByRole("button", { name: "Sign in" }).click();
      await expect(page.getByRole("main").getByRole("alert")).toContainText("not right");
    });
  });
}
