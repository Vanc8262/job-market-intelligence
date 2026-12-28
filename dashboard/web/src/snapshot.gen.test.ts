// @vitest-environment node
import { readFile } from "node:fs/promises";
import { expect, it } from "vitest";
import { generateTypes, TYPES_PATH } from "../scripts/gen-types.mjs";

it("snapshot.gen.ts matches the committed schema (run npm run gen:types)", async () => {
  // A Windows checkout may hold CRLF line endings.
  const committed = (await readFile(TYPES_PATH, "utf8")).replaceAll("\r\n", "\n");
  expect(committed).toBe(await generateTypes());
});
