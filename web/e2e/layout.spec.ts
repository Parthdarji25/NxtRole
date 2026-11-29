import { expect, test } from "@playwright/test";

import { ROUTES, sideScroll, THEMES, visit } from "./helpers";

// The tablet widths (D-014): the side menu shows icons at 768px and words from 1024px.
for (const width of [768, 1024] as const) {
  for (const theme of THEMES) {
    test.describe(`at ${width}px in ${theme}`, () => {
      test.use({ viewport: { width, height: 900 }, colorScheme: theme });

      test("every screen fits, with one main heading", async ({ page }) => {
        test.setTimeout(240_000);
        for (const route of ROUTES) {
          await visit(page, route);
          await expect(page.getByRole("heading", { level: 1 }), route.path).toHaveCount(1);
          expect(await sideScroll(page), route.path).toBe(0);
        }
      });
    });
  }
}
