import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { fineShare } from "../format";
import type { Snapshot } from "../snapshot";
import { emptySnapshot, fullSnapshot, renderWithSnapshot } from "../testing/render";
import { Pipeline } from "./Pipeline";
import { boardsTitle, stagesTitle, statusTitle } from "./pipeline/sentences";

const run = fullSnapshot.pipeline!;
const withRun = (part: Partial<typeof run>): Snapshot => ({
  ...fullSnapshot,
  pipeline: { ...run, ...part },
});
const row = (table: string, header: string) =>
  within(screen.getByRole("table", { name: table })).getByRole("rowheader", { name: header })
    .parentElement;
const QUALITY = "Quality checks of the latest build";

describe("Pipeline with the full fixture", () => {
  it("says the status, every reason and when the run happened", () => {
    renderWithSnapshot(<Pipeline />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      /^Needs attention, with \d reasons recorded$/,
    );
    const reasons = screen.getByRole("list", { name: "Status reasons" });
    for (const reason of run.reasons) expect(reasons).toHaveTextContent(reason);
    expect(row("The latest run", "Duration")).toHaveTextContent("63 min");
    expect(row("The latest run", "Boards")).toHaveTextContent("5 of 6 collected, 1 failed");
    expect(screen.getByRole("link", { name: "1000000001" })).toHaveAttribute(
      "href",
      fullSnapshot.built_by!.run_url,
    );
    expect(row("The latest run", "Data commit")).toHaveTextContent("1111111");
    expect(screen.getByRole("button", { name: "i Limits: pipeline status" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows stages, boards and the watchlist line", () => {
    renderWithSnapshot(<Pipeline />);
    expect(screen.getByRole("heading", { name: "All 5 stages passed" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "2 of 6 boards are not OK" })).toBeInTheDocument();
    expect(row("Boards by state", "Stale")).toHaveTextContent("2");
    expect(row("Boards to watch", run.boards_to_watch[1]!.target)).toHaveTextContent("Stale");
    expect(screen.getByText(/private employers are never named/)).toBeInTheDocument();
    expect(screen.queryByText(/not listed/)).not.toBeInTheDocument();
  });

  it("shows each check with its threshold, verdict and whether it blocks", () => {
    renderWithSnapshot(<Pipeline />);
    expect(row(QUALITY, "Minimum records")).toHaveTextContent(
      "Passed1,1801,180At least 50No verdictYes",
    );
    expect(row(QUALITY, "Skill coverage")).toHaveTextContent(
      "Passed80.6%290 of 360At least 50.0%PassYes",
    );
    expect(row(QUALITY, "Salary coverage")).toHaveTextContent(
      "Not a check20.0%236 of 1,180None: reported onlyEstimate onlyNo",
    );
  });

  it("shows lifecycle events and run history with its values", async () => {
    renderWithSnapshot(<Pipeline />);
    expect(
      screen.getByRole("heading", { name: /^42 new and 23 removed postings/ }),
    ).toBeInTheDocument();
    expect(row("Lifecycle events", "Superseded")).toHaveTextContent("1");
    expect(screen.getByRole("heading", { name: "1 of 2 listed runs passed" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show values: Run history" }));
    expect(screen.getByRole("table", { name: "Run history" })).toHaveTextContent("Failed");
    expect(
      screen.getByRole("heading", { name: "The export recorded no issues" }),
    ).toBeInTheDocument();
  });
});

describe("Pipeline when things are wrong or missing", () => {
  it("names a failed stage and a failed check in words", () => {
    const stages = run.stages.map((stage) =>
      stage.name === "Gold" ? { ...stage, status: "failed" as const } : stage,
    );
    const quality = [{ ...run.quality[0]!, passed: false, verdict: null }];
    renderWithSnapshot(<Pipeline />, {
      snapshot: withRun({ status: "red", stages, quality, quality_passed: false }),
    });
    expect(screen.getByRole("heading", { name: "1 of 5 stages failed" })).toBeInTheDocument();
    expect(
      within(screen.getByRole("list", { name: "Stages of the latest run" })).getByText("Failed"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "The quality gate failed" }),
    ).toBeInTheDocument();
    expect(row(QUALITY, "Minimum records")).toHaveTextContent("Minimum recordsFailed");
  });

  it("claims no pass for results that are from an earlier run", () => {
    const stages = run.stages.map((stage) =>
      stage.name === "Quality gate" || stage.name === "Lifecycle"
        ? { ...stage, status: "unknown" as const }
        : stage,
    );
    renderWithSnapshot(<Pipeline />, { snapshot: withRun({ stages }) });
    for (const name of [
      "The quality checks are from an earlier run",
      "The lifecycle counts are from an earlier run",
    ]) {
      expect(screen.getByRole("heading", { name })).toBeInTheDocument();
    }
    expect(screen.queryByRole("heading", { name: /quality gate passed/ })).not.toBeInTheDocument();
    expect(screen.getAllByText(/do not describe the latest collection/)).toHaveLength(2);
  });

  it("says a check without a value was not measured", () => {
    const quality = [{ ...run.quality[2]!, value: null }];
    renderWithSnapshot(<Pipeline />, { snapshot: withRun({ quality }) });
    expect(row(QUALITY, "Salary coverage")).toHaveTextContent("Salary coverageNot measured");
  });

  it("says run history is not collected yet and offers no values", () => {
    renderWithSnapshot(<Pipeline />, { snapshot: withRun({ run_history: null }) });
    expect(screen.getByText("Run history is not collected yet.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Show values/ })).not.toBeInTheDocument();
  });

  it("dashes what is not stored and counts boards it cannot name", () => {
    renderWithSnapshot(<Pipeline />, {
      snapshot: {
        ...withRun({
          run_started_at: null,
          run_finished_at: null,
          targets_attempted: 0,
          board_counts: { ok: 4, stale: 3 },
        }),
        built_by: null,
        issues: ["A synthetic issue."],
      },
    });
    expect(row("The latest run", "Boards")).toHaveTextContent("—");
    expect(row("The latest run", "Snapshot build run")).toHaveTextContent("Not recorded");
    expect(row("Boards by state", "Dead")).toHaveTextContent("—");
    expect(screen.getByText("Counted as not OK but not listed: 1.")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "The export recorded 1 issue" }),
    ).toBeInTheDocument();
  });

  it.each([
    ["empty snapshot", emptySnapshot],
    ["null section", { ...fullSnapshot, pipeline: null }],
  ])("asks its question with the %s", (_, snapshot) => {
    renderWithSnapshot(<Pipeline />, { snapshot });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Is today's data healthy?",
    );
    expect(screen.getAllByText("Not available")).toHaveLength(6);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("Pipeline sentences", () => {
  it("handles none and unknown", () => {
    expect(statusTitle({ light: "green", text: "Healthy", reasons: [] })).toMatch(/^Healthy: no/);
    expect(stagesTitle([])).toBe("No stage is listed");
    expect(stagesTitle([{ ...run.stages[0]!, status: "unknown" }])).toBe("1 of 1 stage is unknown");
    expect(boardsTitle({})).toBe("Board states are not recorded");
    expect(boardsTitle({ ok: 3 })).toBe("All 3 boards are OK");
    expect(boardsTitle({ ok: 1 })).toBe("The one board is OK");
  });

  it("never rounds a partial share to none or all", () => {
    expect(fineShare(0.9999)).toBe("99.99%");
    expect(fineShare(0.0004)).toBe("0.04%");
    expect(fineShare(1)).toBe("100.0%");
    expect(fineShare(0)).toBe("0.0%");
  });
});
