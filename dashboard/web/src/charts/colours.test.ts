// @vitest-environment node
import { readdirSync, readFileSync } from "node:fs";
import { expect, it } from "vitest";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");
const theme = read("../theme.css");

function variable(name: string): string {
  return theme.match(new RegExp(`--${name}: (#[0-9a-f]{6});`, "i"))![1]!;
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const value = parseInt(hex.slice(at, at + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

function contrast(a: string, b: string): number {
  const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (high! + 0.05) / (low! + 0.05);
}

it("keeps text on every heat step at 4.5:1 or better", () => {
  const css = read("./HeatTable.css");
  for (const step of [1, 2, 3, 4, 5]) {
    const rule = css.match(new RegExp(`\\.heat-${step} \\{([^}]*)\\}`))![1]!;
    const [, ground] = rule.match(/background: var\(--([\w-]+)\)/)!;
    const [, text] = rule.match(/\bcolor: var\(--([\w-]+)\)/)!;
    expect(contrast(variable(ground!), variable(text!))).toBeGreaterThanOrEqual(4.5);
  }
});

it("takes every chart colour from the theme", () => {
  const sheets = readdirSync(new URL("./", import.meta.url)).filter((f) => f.endsWith(".css"));
  expect(sheets.length).toBeGreaterThan(1);
  for (const sheet of sheets) {
    expect(read(`./${sheet}`)).not.toMatch(/#[0-9a-f]{3,8}\b|\b(rgb|hsl)a?\(/i);
  }
});
