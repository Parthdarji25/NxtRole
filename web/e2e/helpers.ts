import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

import { emailFor, password, type Account } from "./accounts";
import routes from "./routes.json" with { type: "json" };

export type Route = {
  path: string;
  name: string;
  desktopMock: string | null;
  phoneMock: string | null;
  signedIn?: boolean;
};

export const ROUTES: Route[] = routes;
export const DESKTOP = { width: 1440, height: 900 };
export const PHONE = { width: 390, height: 844 };
export const THEMES = ["light", "dark"] as const;

/**
 * Signs this browser in without using the screen: the refresh cookie lands in the browser,
 * and the next screen restores the sign-in from it, as after a real visit.
 */
export async function signIn(page: Page, account: Account = "owner"): Promise<void> {
  const response = await page.request.post("/api/auth/login", {
    data: { email: emailFor(account), password: password() },
  });
  expect(response.status()).toBe(200);
}

const isChromium = (page: Page) => page.context().browser()?.browserType().name() === "chromium";

/** Only Chromium lets a test grant and read the clipboard. */
export const CLIPBOARD = async (
  { browserName }: { browserName: string },
  provide: (permissions: string[]) => Promise<void>,
) => provide(browserName === "chromium" ? ["clipboard-read", "clipboard-write"] : []);

export async function expectCopied(page: Page, text: string): Promise<void> {
  if (!isChromium(page)) return;
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain(text);
}

/** Opens a page and waits until it is fully drawn. */
export async function open(page: Page, path: string): Promise<void> {
  await page.goto(path, { waitUntil: "networkidle" });
  // The placeholders are gone. A job board being read for the first time takes a while on
  // a busy computer.
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0, { timeout: 25_000 });
  await page.evaluate(() => document.fonts.ready);
}

/** Signs in or out as the route needs, then opens it. */
export async function visit(page: Page, route: Route, account: Account = "owner"): Promise<void> {
  if (route.signedIn) await signIn(page, account);
  else await page.context().clearCookies();
  await open(page, route.path);
}

/** Waits for fades and colour changes to finish, so that colours are read as people see them. */
export async function settled(page: Page): Promise<void> {
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((animation) => animation.effect?.getTiming().iterations !== Infinity)
        .map((animation) => animation.finished.catch(() => undefined)),
    ),
  );
}

/** How far the page is wider than the screen, in pixels. 0 means no sideways scrolling. */
export function sideScroll(page: Page): Promise<number> {
  return page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
}

/**
 * No accessibility problem and no sideways scrolling. The scan runs in Chromium only: it is
 * heavy, and Firefox crashed with it on a computer short of memory.
 */
export async function accessibleAndNotWide(page: Page, where: string): Promise<void> {
  // A screen still arriving has no title yet.
  await expect(page).toHaveTitle(/NxtRole/);
  await settled(page);
  if (isChromium(page)) {
    const result = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      // Messages fade in and out; their colours are checked on the screens that show them.
      .exclude("[data-sonner-toaster]")
      .analyze();
    expect(
      result.violations.map((violation) => `${violation.id} ${violation.nodes[0]?.target}`),
      where,
    ).toEqual([]);
  }
  expect(await sideScroll(page), where).toBe(0);
}
