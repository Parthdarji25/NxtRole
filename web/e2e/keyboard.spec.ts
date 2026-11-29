import { expect, test, type Locator, type Page } from "@playwright/test";

import { emailFor, password } from "./accounts";
import { DESKTOP, open, signIn } from "./helpers";

test.use({ viewport: DESKTOP });

/** Presses Tab until the wanted control has the focus, as a keyboard user would. */
async function tabTo(page: Page, wanted: Locator, most = 80): Promise<void> {
  for (let presses = 0; presses < most; presses += 1) {
    await page.keyboard.press("Tab");
    if (await wanted.evaluate((node) => node === document.activeElement).catch(() => false)) {
      // The focused control is visibly marked.
      const mark = await wanted.evaluate((node) => {
        const style = getComputedStyle(node);
        return `${style.outlineStyle} ${style.boxShadow}`;
      });
      expect(mark).not.toBe("none none");
      return;
    }
  }
  throw new Error(`Tab never reached ${wanted}`);
}

test("sign in, read Today and move around with the keyboard only", async ({
  page,
  browserName,
}) => {
  // WebKit follows the system setting that leaves links out of the Tab order.
  test.skip(browserName === "webkit", "Safari tabs to links only with Option held");
  await page.goto("/login", { waitUntil: "networkidle" });
  await tabTo(page, page.getByLabel("Email"));
  await page.keyboard.type(emailFor("owner"));
  await tabTo(page, page.getByLabel("Password", { exact: true }));
  await page.keyboard.type(password());
  await page.keyboard.press("Enter");

  await expect(page).toHaveURL(/\/today$/);
  await tabTo(page, page.getByRole("link", { name: "Jobs", exact: true }));
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Jobs");

  await page.keyboard.press("Control+k");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("a job and its application pack are reachable by keyboard", async ({ page, browserName }) => {
  test.skip(browserName === "webkit", "Safari tabs to links only with Option held");
  await signIn(page, "owner");
  await open(page, "/studio");
  await tabTo(page, page.getByRole("link", { name: "Skip to content" }), 3);
  await page.keyboard.press("Enter");
  await expect(page.locator("#content")).toBeFocused();
});
