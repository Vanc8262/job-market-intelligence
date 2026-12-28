import { readdir, readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { ROUTES } from "../src/routes.ts";
import { expect, expectClean, open, test } from "./support.ts";

test("the pages are reached by keyboard", async ({ page, watch }) => {
  await open(page, "/");
  const nav = page.getByRole("navigation", { name: "Pages" });
  // From the last page backwards, so every press of Enter changes the page.
  for (const { label } of [...ROUTES].reverse()) {
    const link = nav.getByRole("link", { name: label, exact: true });
    await page.locator("body").click({ position: { x: 1, y: 1 } });
    await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
    for (let presses = 0; presses < ROUTES.length * 4; presses += 1) {
      await page.keyboard.press("Tab");
      if (await link.evaluate((element) => element === document.activeElement)) break;
    }
    await expect(link).toBeFocused();
    await expect(link).not.toHaveCSS("outline-style", "none");
    await page.keyboard.press("Enter");
    await expect(link).toHaveAttribute("aria-current", "page");
  }
  await expectClean(page, watch);
});

// Chromium puts a space before the visually hidden ": about" part of these buttons' names.
test("Limits opens, and Escape closes it", async ({ page, watch }) => {
  await open(page, "/");
  const button = page.getByRole("button", { name: /^i Limits ?: where and pay$/ });
  await button.click();
  await expect(button).toHaveAttribute("aria-expanded", "true");
  const note = page.getByText("A posting with several locations may not be placed");
  await expect(note).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(button).toBeFocused();
  await expect(note).toBeHidden();
  await expectClean(page, watch);
});

test("Show values opens the exact table", async ({ page, watch }) => {
  await open(page, "/roles");
  const button = page.getByRole("button", { name: /^Show values ?: Postings by role family$/ });
  await button.press("Enter");
  const table = page.getByRole("table", { name: "Postings by role family" });
  await expect(table.getByRole("row", { name: /^Software engineering 38.0% 380$/ })).toBeVisible();
  await page.getByRole("button", { name: /^Hide values ?: Postings by role family$/ }).click();
  await expect(table).toBeHidden();
  await expectClean(page, watch);
});

test("Skills: the search and the skill in the address", async ({ page, watch }) => {
  await open(page, "/skills?skill=SQL");
  const choice = page.getByRole("combobox", { name: "Skill" });
  await expect(choice).toHaveValue("SQL");
  await choice.selectOption("Python");
  await expect(page).toHaveURL(/#\/skills\?skill=Python$/);
  await page.reload();
  await expect(choice).toHaveValue("Python");

  const search = page.getByRole("searchbox", { name: "Search these skills" });
  const rows = page.getByRole("table", { name: "Skills in the most market postings" });
  await search.fill("kube");
  await expect(rows.locator("tbody tr")).toHaveCount(1);
  await expect(rows.locator("tbody th")).toHaveText(["Kubernetes"]);
  await search.fill("zzz");
  await expect(page.getByText("No listed skills match “zzz”.")).toBeVisible();
  await expectClean(page, watch);
});

test("a missing snapshot is explained, not a blank page", async ({ page, watch }) => {
  await page.route("**/snapshot.json", (route) => route.fulfill({ status: 404, body: "" }));
  await page.goto("./");
  const alert = page.getByRole("alert");
  await expect(alert.getByRole("heading", { level: 1 })).toHaveText(
    "The market data is not available",
  );
  await expect(alert).toContainText("snapshot.json could not be loaded (HTTP 404).");
  // The browser logs the failed request itself; nothing else may go wrong.
  expect(watch.errors).toEqual([expect.stringContaining("status of 404")]);
  expect(watch.outside).toEqual([]);
});

test("the build holds no snapshot", async () => {
  const dist = fileURLToPath(new URL("../dist", import.meta.url));
  const files = (await readdir(dist, { recursive: true, withFileTypes: true }))
    .filter((entry) => entry.isFile())
    .map((entry) => join(entry.parentPath, entry.name));
  expect(files.length).toBeGreaterThan(0);
  expect(files.filter((file) => file.endsWith(".json"))).toEqual([]);
  // A fixture bundled into a script would carry its invented employer names.
  for (const file of files) {
    expect(await readFile(file, "utf8"), file).not.toContain("Example Robotics");
  }
});
