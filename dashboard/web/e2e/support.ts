import { expect, test as base, type Page } from "@playwright/test";

/** What the browser complained about or asked for while a test ran. */
export interface Watch {
  errors: string[];
  outside: string[];
}

/**
 * Every test watches its page. Requests to another origin are recorded and stopped, so a
 * broken page is reported without anything leaving the machine.
 */
export const test = base.extend<{ watch: Watch }>({
  watch: [
    async ({ context, page, baseURL }, use) => {
      const watch: Watch = { errors: [], outside: [] };
      const origin = new URL(baseURL!).origin;
      await context.route(
        (url) => url.origin !== origin,
        (route) => route.abort(),
      );
      context.on("request", (request) => {
        if (new URL(request.url()).origin !== origin) watch.outside.push(request.url());
      });
      page.on("pageerror", (error) => watch.errors.push(`page error: ${error.message}`));
      page.on("console", (message) => {
        if (message.type() === "error") watch.errors.push(`console: ${message.text()}`);
      });
      await use(watch);
    },
    { auto: true },
  ],
});

export { expect };

/** Opens a page and waits until its data is drawn and its fonts have loaded. */
export async function open(page: Page, path: string): Promise<void> {
  await page.goto(`./#${path}`);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
}

/** The page is clean: no error, no outside request, no failed panel, no sideways scroll. */
export async function expectClean(page: Page, watch: Watch): Promise<void> {
  await expect(page.locator(".failed-panel")).toHaveCount(0);
  const widths = await page.evaluate(() => ({
    content: document.documentElement.scrollWidth,
    window: document.documentElement.clientWidth,
  }));
  expect(widths.content, "the document scrolls sideways").toBeLessThanOrEqual(widths.window);
  expect(watch.errors).toEqual([]);
  expect(watch.outside, "requests to another origin").toEqual([]);
}
