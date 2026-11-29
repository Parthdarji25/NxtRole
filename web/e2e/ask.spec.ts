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

/** One call to the MCP server, through the web address another app would use. */
const mcp = (page: Page, token: string) =>
  page.request.post("/mcp", {
    headers: {
      authorization: `Bearer ${token}`,
      accept: "application/json, text/event-stream",
      "mcp-protocol-version": "2025-06-18",
    },
    data: {
      jsonrpc: "2.0",
      id: 1,
      method: "tools/call",
      params: { name: "get_brief", arguments: {} },
    },
  });

for (const [device, viewport, account] of [
  ["desktop", DESKTOP, "ask-desktop"],
  ["phone", PHONE, "ask-phone"],
] as const) {
  test.describe(`on a ${device}`, () => {
    test.use({ viewport, permissions: ["clipboard-read", "clipboard-write"] });

    test("ask, approve a change, find a referral and connect an app", async ({ page }) => {
      // A long journey: four screens with accessibility checks.
      test.setTimeout(240_000);
      const company = `Desk ${account}`;
      await signIn(page, account);

      await open(page, "/ask");
      await expect(page.getByText("What do you want to know?")).toBeVisible();
      await accessibleAndNotWide(page, "ask, new");
      const box = page.getByRole("textbox", { name: "Message" });
      await box.fill("Where have I applied?");
      await box.press("Enter");
      await expect(page.getByText("waiting for a reply", { exact: false })).toBeVisible();
      await expect(
        page.getByRole("link", { name: new RegExp(company) }).filter({ visible: true }),
      ).toBeVisible();
      await accessibleAndNotWide(page, "ask, answered");

      await box.fill("Add a note to call back");
      await box.press("Enter");
      const card = page.getByRole("group", { name: "Add a note" });
      await expect(card.getByText("Call back on Monday")).toBeVisible();
      await expect(box).toBeDisabled();
      await accessibleAndNotWide(page, "ask, suggestion");
      await card.getByRole("button", { name: "Edit" }).click();
      await card.getByLabel("Note").fill("Call back on Tuesday about the platform team");
      await card.getByRole("button", { name: "Approve" }).click();
      await expect(page.getByText("✓ Approved and saved")).toBeVisible();
      await expect(box).toBeEnabled();

      // The note is on the card.
      await open(page, "/pipeline");
      if (device === "phone") await press(page, /^Applied/);
      await page
        .getByRole("button", { name: new RegExp(company) })
        .filter({ visible: true })
        .click();
      await expect(page.getByRole("dialog").getByRole("textbox", { name: /notes/i })).toHaveValue(
        /platform team/,
      );

      await open(page, "/network");
      await accessibleAndNotWide(page, "network, empty");
      await page.getByLabel("Import Connections.csv").setInputFiles({
        name: "Connections.csv",
        mimeType: "text/csv",
        buffer: Buffer.from(
          "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n" +
            `Test,Friend,https://www.linkedin.com/in/test-friend,friend@example.com,${company},Engineer,12 Mar 2024\n`,
        ),
      });
      await expect(
        page.getByRole("heading", { name: "You know someone at 1 of your top matches." }),
      ).toBeVisible();
      await expect(page.getByText("friend@example.com")).toHaveCount(0);
      await press(page, "Write the message");
      await expect(page.getByText("Hi Test,", { exact: false })).toBeVisible();
      await accessibleAndNotWide(page, "network");
      await press(page, "Copy message and mark asked");
      await expect(page.getByText("Asked", { exact: true })).toBeVisible();
      expect(await page.evaluate(() => navigator.clipboard.readText())).toContain("Hi Test,");
      await press(page, "Delete all contacts");
      await press(page, "Delete all");
      await expect(page.getByText("No connections imported")).toBeVisible();

      await open(page, "/settings?section=connections");
      await press(page, "Create new token");
      const dialog = page.getByRole("dialog");
      await dialog.getByLabel("Name").fill("Test app");
      await dialog.getByRole("button", { name: "Create" }).click();
      const token = (await dialog.getByLabel("Your new token").textContent())!;
      expect(token).toMatch(/^nxr_live_/);
      await accessibleAndNotWide(page, "new token");
      await dialog.getByRole("button", { name: "Done" }).click();
      const answered = await mcp(page, token);
      expect(answered.status()).toBe(200);
      expect(await answered.text()).toContain("Today is");
      await open(page, "/settings?section=connections");
      await expect(page.getByRole("region", { name: "Recent calls" })).toContainText("get_brief");
      await accessibleAndNotWide(page, "connections");
      await press(page, "Switch off Test app");
      await expect(page.getByText("No token yet.")).toBeVisible();
      expect((await mcp(page, token)).status()).toBe(401);
    });
  });
}
