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

for (const { link, path, label } of [
  { link: "Skills in detail →", path: "skills", label: "Skills" },
  { link: "Pipeline details →", path: "pipeline", label: "Pipeline" },
]) {
  test(`"${link}" opens ${label} at the top, named and focused`, async ({ page, watch }) => {
    await open(page, "/");
    await expect(page).toHaveTitle("Overview · JMIP Market Report");
    await page.getByRole("link", { name: link }).click();
    await expect(page).toHaveURL(new RegExp(`#/${path}$`));
    await expect(page.getByRole("heading", { level: 1 })).toBeInViewport();
    await expect(page).toHaveTitle(`${label} · JMIP Market Report`);
    expect(await page.evaluate(() => window.scrollY)).toBe(0);
    await expect(page.getByRole("main")).toBeFocused();
    await expect(page.getByRole("main")).toHaveCSS("outline-style", "none");
    await expectClean(page, watch);
  });
}

test("choosing another skill neither scrolls nor moves the focus", async ({ page, watch }) => {
  await open(page, "/skills");
  const choice = page.getByRole("combobox", { name: "Skill" });
  await choice.scrollIntoViewIfNeeded();
  await choice.focus();
  const before = await page.evaluate(() => window.scrollY);
  expect(before).toBeGreaterThan(0);
  await choice.selectOption("SQL");
  await expect(page).toHaveURL(/#\/skills\?skill=SQL$/);
  await expect(choice).toBeFocused();
  expect(await page.evaluate(() => window.scrollY)).toBe(before);
  await expectClean(page, watch);
});

test("the run facts stay inside their column", async ({ page }) => {
  // Longer board health than the fixture's, as real runs have.
  const full = JSON.parse(await readFile(new URL("../src/fixtures/full.json", import.meta.url), "utf8"));
  full.pipeline.board_counts = { ok: 203, stale: 1, suspicious: 1, dead_candidate: 1 };
  await page.route("**/snapshot.json", (route) => route.fulfill({ json: full }));
  for (const path of ["/", "/pipeline"]) {
    await open(page, path);
    const spill = await page.locator(".run-facts").evaluate((table) => {
      const section = table.closest("section")!;
      return table.getBoundingClientRect().right - section.getBoundingClientRect().right;
    });
    expect(spill, path).toBeLessThanOrEqual(0.5);
  }
});

test("the build holds no snapshot", async () => {
  const dist = fileURLToPath(new URL("../dist", import.meta.url));
  const files = (await readdir(dist, { recursive: true, withFileTypes: true }))
    .filter((entry) => entry.isFile())
    .map((entry) => join(entry.parentPath, entry.name));
  expect(files.length).toBeGreaterThan(0);
  expect(files.filter((file) => file.endsWith(".json"))).toEqual([]);
  // A source map would publish the source, test names and all.
  expect(files.filter((file) => file.endsWith(".map"))).toEqual([]);
  for (const file of files) {
    const text = await readFile(file, "utf8");
    // A fixture bundled into a script would carry its invented employer names.
    expect(text, file).not.toContain("Example Robotics");
    expect(text, file).not.toContain("sourceMappingURL");
  }
});
