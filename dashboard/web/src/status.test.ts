import { describe, expect, it } from "vitest";
import type { Pipeline, Snapshot } from "./snapshot";
import { headerStatus } from "./status";
import { emptySnapshot, fullSnapshot } from "./testing/render";

const BUILT = new Date(fullSnapshot.built_at).getTime();
const hoursLater = (hours: number, extraMs = 0) => new Date(BUILT + hours * 3_600_000 + extraMs);

function withStatus(status: Pipeline["status"], reasons: string[] = []): Snapshot {
  return { ...fullSnapshot, pipeline: { ...fullSnapshot.pipeline!, status, reasons } };
}

describe("headerStatus", () => {
  it("takes the status and reasons of the pipeline section", () => {
    for (const status of ["green", "amber", "red", "unknown"] as const) {
      expect(headerStatus(withStatus(status, ["Why."]), hoursLater(1))).toMatchObject({
        light: status,
        reasons: ["Why."],
      });
    }
  });

  it("has words for every light", () => {
    const words = (["green", "amber", "red", "unknown"] as const).map(
      (status) => headerStatus(withStatus(status), hoursLater(1)).text,
    );
    expect(words).toEqual(["Healthy", "Needs attention", "Failed", "Status unknown"]);
  });

  it("stays green at exactly the limit and turns amber just after it", () => {
    expect(headerStatus(withStatus("green"), hoursLater(26)).light).toBe("green");
    const late = headerStatus(withStatus("green"), hoursLater(26, 1));
    expect(late.light).toBe("amber");
    expect(late.reasons).toEqual(["This snapshot is more than 26 hours old."]);
  });

  it("does not soften red or claim to know an unknown status because of age", () => {
    expect(headerStatus(withStatus("red", ["A stage failed."]), hoursLater(30)).light).toBe("red");
    expect(headerStatus(withStatus("unknown"), hoursLater(30)).light).toBe("unknown");
  });

  it("is unknown without a pipeline when every Home section is there", () => {
    const status = headerStatus({ ...fullSnapshot, pipeline: null }, hoursLater(1));
    expect(status.light).toBe("unknown");
  });

  it.each(["overview", "skills", "roles", "locations_pay", "project"] as const)(
    "is red without a pipeline when %s is missing too",
    (section) => {
      const snapshot = { ...fullSnapshot, pipeline: null, [section]: null };
      expect(headerStatus(snapshot, hoursLater(1)).light).toBe("red");
    },
  );

  it("ignores a missing Employers section, which is not on Home", () => {
    const snapshot = { ...fullSnapshot, pipeline: null, employers: null };
    expect(headerStatus(snapshot, hoursLater(1)).light).toBe("unknown");
  });

  it("is red for the empty fixture", () => {
    expect(headerStatus(emptySnapshot, hoursLater(1)).light).toBe("red");
  });
});
