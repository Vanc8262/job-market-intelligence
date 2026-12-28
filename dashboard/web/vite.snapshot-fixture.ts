import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import type { Connect, Plugin } from "vite";

const FIXTURE = fileURLToPath(new URL("./src/fixtures/full.json", import.meta.url));

const serveFixture: Connect.NextHandleFunction = (request, response, next) => {
  if (request.url?.split("?")[0] !== "/snapshot.json") {
    next();
    return;
  }
  readFile(FIXTURE, "utf8").then((body) => {
    response.setHeader("Content-Type", "application/json");
    response.setHeader("Cache-Control", "no-store");
    response.end(body);
  }, next);
};

/**
 * Serves the invented fixture at /snapshot.json to `npm run dev` and `npm run preview` only.
 * It adds nothing to the build, so a deployed site never holds fixture data.
 */
export function snapshotFixture(): Plugin {
  return {
    name: "jmip-snapshot-fixture",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use(serveFixture);
    },
    configurePreviewServer(server) {
      server.middlewares.use(serveFixture);
    },
  };
}
