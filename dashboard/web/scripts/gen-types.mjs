// Writes src/snapshot.gen.ts from snapshot.schema.json (npm run gen:types).
import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import { resolve } from "node:path";
import { compile } from "json-schema-to-typescript";

export const SCHEMA_PATH = fileURLToPath(new URL("../snapshot.schema.json", import.meta.url));
export const TYPES_PATH = fileURLToPath(new URL("../src/snapshot.gen.ts", import.meta.url));

const BANNER = `/* Generated from snapshot.schema.json by "npm run gen:types". Do not edit. */`;

/**
 * Pydantic titles every property, and the generator turns each title into a type alias.
 * Only the root and the $defs entries keep theirs, so the output is one type per model.
 */
function withoutPropertyTitles(node, keep) {
  if (Array.isArray(node)) return node.map((item) => withoutPropertyTitles(item, false));
  if (node === null || typeof node !== "object") return node;
  const result = {};
  for (const [key, value] of Object.entries(node)) {
    if (key === "title" && typeof value === "string" && !keep) continue;
    if (key === "$defs" || key === "properties") {
      // The keys here are names (of models or fields), not schema keywords.
      result[key] = Object.fromEntries(
        Object.entries(value).map(([name, child]) => [
          name,
          withoutPropertyTitles(child, key === "$defs"),
        ]),
      );
    } else {
      result[key] = withoutPropertyTitles(value, false);
    }
  }
  return result;
}

/** Return the text of snapshot.gen.ts for the committed schema. */
export async function generateTypes() {
  const schema = JSON.parse(await readFile(SCHEMA_PATH, "utf8"));
  return compile(withoutPropertyTitles(schema, true), "Snapshot", {
    bannerComment: BANNER,
    additionalProperties: false,
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  await writeFile(TYPES_PATH, await generateTypes(), "utf8");
}
