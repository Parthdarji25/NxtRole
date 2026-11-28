import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { DESKTOP, open, PHONE, sideScroll, signIn } from "./helpers";

// The job board is a recorded response of a public board, answered by the test server.
const COMPANY = "Groww";
const TITLE = /Content - Intern/;

const heading = (page: Page, name: string) => page.getByRole("heading", { name, exact: true });
const press = (page: Page, name: string | RegExp) =>
  page.getByRole("button", { name }).filter({ visible: true }).click();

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

async function watchTheCompany(page: Page) {
  await page.getByLabel("Company name or careers page").fill(COMPANY);
  await press(page, "Find their job feed");
  await expect(page.getByText("Check that this is the company you mean")).toBeVisible();
  await press(page, `Add ${COMPANY}`);
  await expect(page.getByText(`${COMPANY} added`, { exact: true })).toBeVisible();
}

test.describe("on a desktop", () => {
  test.use({ viewport: DESKTOP });

  test("watch a company, read its jobs and check one", async ({ page }) => {
    // A long journey with several accessibility checks: about 40 seconds.
    test.setTimeout(120_000);
    await signIn(page, "jobs-desktop");
    await open(page, "/jobs");
    await page.getByRole("link", { name: "Watch companies" }).click();

    await watchTheCompany(page);
    await expect(page.getByText(/^Checked /)).toBeVisible();
    await accessibleAndNotWide(page, "sources");

    await open(page, "/jobs");
    await page.getByRole("button", { name: TITLE }).click();
    const panel = page.getByRole("article", { name: TITLE });
    await expect(panel).toBeVisible();
    await accessibleAndNotWide(page, "list");
    await panel.getByRole("link", { name: "Trust check and more" }).click();

    await expect(heading(page, "Trust check")).toBeVisible();
    await expect(page.getByText("Asks for no money")).toBeVisible();
    await accessibleAndNotWide(page, "job");

    await press(page, "Save");
    await expect(page.getByRole("button", { name: "✓ Saved" })).toBeVisible();
    await press(page, "Location");
    await expect(page.getByText("Moved out of your list")).toBeVisible();
    await page
      .getByRole("listitem")
      .filter({ hasText: "Moved out of your list" })
      .getByRole("button", { name: "Undo" })
      .click();
    await expect(page.getByText("Change undone")).toBeVisible();
    await expect(page.getByRole("button", { name: "Location", pressed: false })).toBeVisible();
    // The change survives a reload, and the undone one stays undone.
    await page.reload();
    await expect(page.getByRole("button", { name: "✓ Saved" })).toBeVisible();

    // No profile yet, so no score; the owner's own answer is saved all the same.
    await expect(page.getByText("Approve your profile first", { exact: false })).toBeVisible();
    await press(page, "Good fit");
    await expect(page.getByText("Your answer is saved")).toBeVisible();
    await page.reload();
    await expect(page.getByRole("button", { name: "Good fit", pressed: true })).toBeVisible();

    // A rule hides jobs and says so, and its removal brings them back.
    await open(page, "/settings/sources");
    await press(page, "+ Add a rule");
    await page.getByLabel("Word in the job title").fill("manager");
    await press(page, "Add rule");
    await expect(page.getByText("Hid 1 job this month")).toBeVisible();
    await accessibleAndNotWide(page, "rules");

    await open(page, "/jobs");
    await expect(page.getByText("1 hidden by your rules", { exact: false })).toBeVisible();

    // Search finds it all the same.
    await page.keyboard.press("Control+k");
    await page.getByRole("searchbox").fill("internal audit");
    const search = page.getByRole("dialog", { name: "Search" });
    await expect(search.getByRole("link", { name: /Internal Audit/ })).toBeVisible();
    await accessibleAndNotWide(page, "search");
    await search.getByRole("link", { name: /Internal Audit/ }).click();
    await expect(page.getByText("Hidden by your rules:", { exact: false })).toBeVisible();

    await open(page, "/settings/sources");
    await press(page, /^Delete: Hide job titles/);
    await expect(page.getByText("Rule deleted")).toBeVisible();

    await open(page, "/settings?section=ai");
    await expect(page.getByText("Match scores agree with you")).toBeVisible();
    await accessibleAndNotWide(page, "AI settings");
  });

  test("a job added by hand with a fee is flagged and hidden", async ({ page }) => {
    await signIn(page, "jobs-desktop");
    await open(page, "/jobs");
    await press(page, "+ Add a job");

    // A site that needs a login is never read.
    await page.getByLabel("Paste the job link").fill("https://www.linkedin.com/jobs/view/1");
    await press(page, "Get details");
    await press(page, "Fill in the details by hand");
    await page.getByLabel("Job title").fill("Data entry from home");
    // By role: a job already listed behind the drawer has a "Company" tab as well.
    await page.getByRole("textbox", { name: "Company", exact: true }).fill("Test desk");
    await page
      .getByLabel("Job description (optional)")
      .fill("Pay a registration fee of Rs 999 to start. <b>Work from home.</b>");
    await accessibleAndNotWide(page, "add a job");
    await press(page, "Save job");

    await expect(heading(page, "Data entry from home")).toBeVisible();
    await expect(page.getByText("Don’t pay anything", { exact: false })).toBeVisible();
    await expect(
      page.getByText(/Pay a registration fee of Rs 999 to start\./).first(),
    ).toBeVisible();
    // The posting's words are shown as text.
    await expect(
      page.getByRole("paragraph").filter({ hasText: "<b>Work from home.</b>" }),
    ).toBeVisible();
    await expect(page.getByRole("link", { name: /official/ })).toHaveCount(0);
    await accessibleAndNotWide(page, "risky job");

    await press(page, "Wrong call? Tell us");
    await press(page, "Save report");
    await expect(page.getByText("Saved. The rule will get a test.")).toBeVisible();

    await open(page, "/settings?section=safety");
    await expect(page.getByRole("link", { name: /Data entry from home/ })).toBeVisible();
    await accessibleAndNotWide(page, "safety rules");
    await press(page, "Show anyway: Data entry from home");
    await expect(page.getByText("Nothing is hidden now.")).toBeVisible();
    await open(page, "/jobs");
    await expect(page.getByRole("button", { name: /Data entry from home/ })).toBeVisible();
  });
});

test.describe("on a phone", () => {
  test.use({ viewport: PHONE });

  test("setup step 3, then the list and a job", async ({ page }) => {
    await signIn(page, "jobs-phone");
    await open(page, "/onboarding?step=3");
    await watchTheCompany(page);
    await accessibleAndNotWide(page, "step 3");
    await press(page, "Continue");
    await expect(page).toHaveURL(/step=4/);

    await open(page, "/jobs");
    await accessibleAndNotWide(page, "phone list");
    await press(page, /^Companies/);
    await press(page, new RegExp(`^${COMPANY}`));
    await page.getByRole("link", { name: TITLE }).click();
    await expect(heading(page, "Trust check")).toBeVisible();
    await accessibleAndNotWide(page, "phone job");

    // "Back" returns to the same view of the list.
    await page.getByRole("link", { name: "Jobs" }).first().click();
    await expect(page.getByRole("button", { name: /All companies/ })).toBeVisible();

    // Phones search from the top of Today.
    await open(page, "/today");
    await press(page, "Search");
    await page.getByRole("searchbox").fill("illustrator");
    await expect(page.getByRole("link", { name: /Creative Illustrator/ })).toBeVisible();
    await accessibleAndNotWide(page, "phone search");
  });
});
