import { createHmac } from "node:crypto";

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

/** Sends a request signed as the Apps Script signs it. */
async function fromScript(page: Page, script: string, content: object) {
  const keyId = script.match(/keyId: "([^"]+)"/)![1]!;
  const secret = script.match(/secret: "([^"]+)"/)![1]!;
  const body = JSON.stringify(content);
  const time = String(Math.floor(Date.now() / 1000));
  const signature = createHmac("sha256", secret).update(`${time}.${body}`).digest("hex");
  return page.request.post("/api/webhooks/gmail", {
    headers: {
      "content-type": "application/json",
      "x-nxtrole-key": keyId,
      "x-nxtrole-time": time,
      "x-nxtrole-signature": signature,
    },
    data: body,
  });
}

for (const [device, viewport, account] of [
  ["desktop", DESKTOP, "gmail-desktop"],
  ["phone", PHONE, "gmail-phone"],
] as const) {
  test.describe(`on a ${device}`, () => {
    test.use({ viewport, permissions: ["clipboard-read", "clipboard-write"] });

    test("set up the Gmail script and let a rejection move the card", async ({ page }) => {
      test.setTimeout(180_000);
      const company = `Quiet ${account}`;
      await signIn(page, account);

      await open(page, "/onboarding?step=4");
      await accessibleAndNotWide(page, "inbox step");
      await press(page, "Show my script");
      const code = page.getByLabel("nxtrole-gmail.gs", { exact: true }).locator("visible=true");
      await expect(code.last()).toContainText("function run()");
      const script = (await code.last().textContent())!;
      await accessibleAndNotWide(page, "script");
      await press(page, "Copy nxtrole-gmail.gs");
      expect(await page.evaluate(() => navigator.clipboard.readText())).toContain("keyId");

      const ping = await fromScript(page, script, { ping: true });
      expect(ping.status()).toBe(202);
      expect(((await ping.json()) as { query: string }).query).toContain(company);
      const sent = await fromScript(page, script, {
        emails: [
          {
            message_id: `m-${account}`,
            from_domain: "careers.example.com",
            subject: `Your application to ${company}`,
            received_at: new Date().toISOString(),
            text: "Thank you. We regret to inform you that we will not be moving forward.",
          },
        ],
      });
      expect(sent.status()).toBe(202);

      await open(page, "/settings?section=connections");
      await expect(page.getByText(/Running · last run/)).toBeVisible();
      await expect(page.getByText("Not set up on this server", { exact: false })).toBeVisible();
      await accessibleAndNotWide(page, "connections");

      await open(page, "/pipeline");
      if (device === "phone") await press(page, /^Closed/);
      await expect(
        page.getByText("Moved by Gmail · undo inside").filter({ visible: true }),
      ).toBeVisible();
      await page
        .getByRole("button", { name: new RegExp(company) })
        .filter({ visible: true })
        .click();
      const panel = page.getByRole("dialog");
      await expect(panel.getByRole("region", { name: "From Gmail" })).toContainText(
        "Moved the card",
      );
      await accessibleAndNotWide(page, "card from gmail");
      await panel.getByRole("button", { name: /^Undo: Closed/ }).click();
      await expect(page.getByText("Change undone")).toBeVisible();
      await expect(panel.getByRole("button", { name: "Add first round →" })).toBeVisible();
    });
  });
}
