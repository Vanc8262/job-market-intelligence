import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import full from "./fixtures/full.json";
import { fetchSnapshot, parseSnapshot } from "./snapshot";
import { SnapshotProvider, useSnapshot } from "./snapshotContext";

function respond(body: string, status = 200) {
  const fetchMock = vi.fn().mockResolvedValue(new Response(body, { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function Lead() {
  return <p>{useSnapshot().overview?.lead}</p>;
}

afterEach(() => vi.unstubAllGlobals());

describe("snapshot loader", () => {
  it("loads ./snapshot.json", async () => {
    const fetchMock = respond(JSON.stringify(full));
    await expect(fetchSnapshot()).resolves.toMatchObject({ schema_version: "1" });
    expect(fetchMock).toHaveBeenCalledWith("./snapshot.json", expect.anything());
  });

  it("refuses an unknown schema version with a clear message", () => {
    expect(() => parseSnapshot({ ...full, schema_version: "2" })).toThrow(
      'reads snapshot version 1, but the data is version "2"',
    );
    expect(() => parseSnapshot(null)).toThrow("not a market snapshot");
  });

  it("shows loading, then the children", async () => {
    respond(JSON.stringify(full));
    render(
      <SnapshotProvider>
        <Lead />
      </SnapshotProvider>,
    );
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
    expect(await screen.findByText(full.overview.lead)).toBeInTheDocument();
  });

  it.each([
    ["{}", 200, "not a market snapshot"],
    ['{"schema_version":"9"}', 200, 'data is version "9"'],
    ["<html>", 200, "not valid JSON"],
    ["", 404, "HTTP 404"],
  ])("shows an error for %j (%i)", async (body, status, message) => {
    respond(body, status);
    render(
      <SnapshotProvider>
        <Lead />
      </SnapshotProvider>,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  });
});
