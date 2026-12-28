import { readFile } from "node:fs/promises";
import type { Page } from "@playwright/test";
import { ROUTES } from "../src/routes.ts";
import { expect, expectClean, open, test } from "./support.ts";

/** What each page draws from the full fixture: charts, tables and buttons that open a panel. */
const DRAWN: Record<
  (typeof ROUTES)[number]["path"],
  { charts: number; tables: number; panels: number }
> = {
  "/": { charts: 3, tables: 2, panels: 8 },
  "/skills": { charts: 3, tables: 2, panels: 6 },
  "/roles": { charts: 2, tables: 1, panels: 3 },
  "/employers": { charts: 0, tables: 1, panels: 1 },
  "/locations-pay": { charts: 3, tables: 2, panels: 4 },
  "/pipeline": { charts: 1, tables: 5, panels: 2 },
  "/project": { charts: 0, tables: 0, panels: 0 },
};

/** The things a chart is made of, each of which must take up room. */
const MARKS = ".chart-bar, .chart-dot, .rank-bar, .stack-part, .run-bar, td[class^='heat-']";

/** The charts and tables that are empty: a chart without a drawn mark, a table without a row. */
function emptyRegions(page: Page) {
  return page.evaluate((marks) => {
    const named = (element: Element) =>
      element.closest("section")?.querySelector("h2")?.textContent ?? element.className;
    const drawn = (element: Element) => {
      const box = element.getBoundingClientRect();
      return box.width > 0 && box.height > 0;
    };
    return [
      ...[...document.querySelectorAll(".chart")]
        .filter((chart) => ![...chart.querySelectorAll(marks)].some(drawn))
        .map((chart) => `chart without marks: ${named(chart)}`),
      ...[...document.querySelectorAll("table")]
        .filter((table) => ![...table.querySelectorAll("tbody tr")].some(drawn))
        .map((table) => `table without rows: ${named(table)}`),
      ...[...document.querySelectorAll(".chart-empty")].map((e) => `empty chart: ${named(e)}`),
    ];
  }, MARKS);
}

async function expectCurrentLink(page: Page, label: string) {
  const current = page.getByRole("navigation", { name: "Pages" }).locator("[aria-current=page]");
  await expect(current).toHaveText([label]);
}

for (const { path, label } of ROUTES) {
  test(`${label}: full data draws cleanly`, async ({ page, watch }) => {
    await open(page, path);
    await expectCurrentLink(page, label);
    await expect(page.locator(".chart")).toHaveCount(DRAWN[path].charts);
    await expect(page.locator("table")).toHaveCount(DRAWN[path].tables);
    expect(await emptyRegions(page)).toEqual([]);
    await expectClean(page, watch);
  });

  test(`${label}: every panel open still fits`, async ({ page, watch }) => {
    await open(page, path);
    await expect(page.locator("button[aria-expanded]")).toHaveCount(DRAWN[path].panels);
    for (const name of [/^Show values/, /^i Limits/]) {
      // An opened button stays in the list, so each index is clicked once.
      const buttons = page.locator("button[aria-expanded]").filter({ hasText: name });
      const openers = await buttons.all();
      for (let index = 0; index < openers.length; index += 1) {
        await page.locator("button[aria-expanded=false]").filter({ hasText: name }).first().click();
      }
    }
    await expect(page.locator("button[aria-expanded=false]")).toHaveCount(0);
    expect(await emptyRegions(page)).toEqual([]);
    await expectClean(page, watch);
  });

  test(`${label}: the all-null data draws cleanly`, async ({ page, watch }) => {
    const empty = await readFile(new URL("../src/fixtures/empty.json", import.meta.url), "utf8");
    await page.route("**/snapshot.json", (route) =>
      route.fulfill({ contentType: "application/json", body: empty }),
    );
    await open(page, path);
    await expectCurrentLink(page, label);
    await expect(page.getByRole("region", { name: "Data issues" })).toBeVisible();
    await expect(page.getByText("Not available", { exact: true }).first()).toBeVisible();
    await expectClean(page, watch);
  });
}
