// @vitest-environment node
import type { AddressInfo } from "node:net";
import { createServer } from "vite";
import { expect, it } from "vitest";
import { snapshotFixture } from "../vite.snapshot-fixture";
import full from "./fixtures/full.json";

it("serves the fixture only from the dev and preview servers", () => {
  const plugin = snapshotFixture();
  expect(plugin.apply).toBe("serve");
  // No build hook, so a production dist cannot receive the fixture.
  expect(Object.keys(plugin).sort()).toEqual([
    "apply",
    "configurePreviewServer",
    "configureServer",
    "name",
  ]);
});

it("answers /snapshot.json on the dev server", async () => {
  const server = await createServer({
    configFile: false,
    logLevel: "silent",
    plugins: [snapshotFixture()],
    server: { host: "127.0.0.1", port: 0 },
  });
  try {
    await server.listen();
    const { port } = server.httpServer!.address() as AddressInfo;
    const response = await fetch(`http://127.0.0.1:${port}/snapshot.json`);
    expect(await response.json()).toEqual(full);
  } finally {
    await server.close();
  }
});
