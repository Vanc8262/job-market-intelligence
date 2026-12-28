// @vitest-environment node
import { readdirSync, readFileSync } from "node:fs";
import { expect, it } from "vitest";

const SRC = new URL("./", import.meta.url);

it("keeps every colour in theme.css", () => {
  const files = readdirSync(SRC, { recursive: true, encoding: "utf8" })
    .map((file) => file.replaceAll("\\", "/"))
    .filter((file) => /\.(css|tsx)$/.test(file) && file !== "theme.css");
  // Both kinds are found, in the folders below src too.
  expect(files).toEqual(expect.arrayContaining(["App.tsx", "charts/charts.css", "pages/lead.css"]));
  const offenders = files.filter((file) =>
    /#[0-9a-f]{3,8}\b|\b(rgb|hsl)a?\(/i.test(readFileSync(new URL(file, SRC), "utf8")),
  );
  expect(offenders).toEqual([]);
});
