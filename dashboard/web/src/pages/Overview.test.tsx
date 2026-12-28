import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { SectionName, Snapshot } from "../snapshot";
import { emptySnapshot, fullSnapshot, renderWithSnapshot } from "../testing/render";
import { Overview } from "./Overview";
import { HowMade, runRows } from "./overview/HowMade";
import { roadmapLine } from "./overview/Roadmap";

const without = (section: SectionName): Snapshot => ({
  ...fullSnapshot,
  [section]: null,
  issues: [`Section ${section} could not be built: broken for this test.`],
});
const figures = () => screen.getByRole("list", { name: "Today's figures" });

describe("Overview with the full fixture", () => {
  it("shows the headline, its basis and the four figures", () => {
    renderWithSnapshot(<Overview />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      fullSnapshot.overview!.lead,
    );
    expect(screen.getByText("Snapshot · Sunday, December 27, 2026")).toBeInTheDocument();
    expect(screen.getByText(/^Based on 1,000 market postings from 4 employers'/)).toHaveTextContent(
      "Skill shares by role family are posterior means with 90% credible intervals; " +
        "other shares are counted. One snapshot, so no trend verdict yet.",
    );
    expect(
      screen.getByText(
        "Python: 310 of 1,000 market postings, 31.0% (90% credible interval 29.0–33.0%).",
      ),
    ).toBeInTheDocument();
    const items = within(figures()).getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([
      "1,000market postings · 4 employers",
      "3distinct skill names, listed by a source or matched in text",
      "35.0%remote or hybrid, of 1,000 postings",
      "$165.0Kmedian stated USD pay (n 180) · 20.0% of postings state pay",
    ]);
  });

  it("shows every block with its sentence, values and limits", async () => {
    renderWithSnapshot(<Overview />);
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual([
      "SQL ranges from 15% of software engineering roles to 55% of data science roles among the families shown",
      "Software engineering is the largest named family, at 38% of market postings",
      "35% of postings are marked remote or hybrid; 20% state pay",
      "Needs attention",
    ]);
    expect(screen.getAllByRole("button", { name: /^Show values: / })).toHaveLength(3);
    expect(screen.getAllByRole("button", { name: /^i Limits: / })).toHaveLength(5);
    expect(screen.getByRole("link", { name: "Skills in detail →" })).toHaveAttribute(
      "href",
      "/skills",
    );
    expect(screen.getByText("$165,000")).toBeInTheDocument();
    expect(screen.getByText(/80.0% of postings state no pay/)).toBeInTheDocument();
    const roles = within(screen.getByRole("list", { name: "Largest role families" }));
    expect(roles.getAllByRole("listitem")).toHaveLength(4);
    expect(roles.getAllByRole("listitem")[3]).toHaveTextContent("Not classified40.0%400");

    await userEvent.click(
      screen.getByRole("button", { name: "Show values: Postings by role family" }),
    );
    const table = screen.getByRole("table", { name: "Postings by role family" });
    expect(within(table).getAllByRole("row")).toHaveLength(5);
  });

  it("claims no pass for the latest run when a result is from an earlier one", () => {
    const run = fullSnapshot.pipeline!;
    const stages = run.stages.map((stage) =>
      stage.name === "Quality gate" || stage.name === "Lifecycle"
        ? { ...stage, status: "unknown" as const }
        : stage,
    );
    const rows = Object.fromEntries(runRows({ ...run, stages }));
    expect(rows["Quality checks"]).toBe("From an earlier run");
    expect(rows["New · removed postings"]).toBe("From an earlier run");
  });

  it("gives every status reason and the facts of the run", () => {
    renderWithSnapshot(<HowMade now={new Date("2026-12-29T12:00:00Z")} />);
    const reasons = within(screen.getByRole("list", { name: "Status reasons" }));
    expect(reasons.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "1 of 6 boards failed.",
      "2 boards are stale.",
      "This snapshot is more than 26 hours old.",
    ]);
    expect(runRows(fullSnapshot.pipeline!)).toEqual([
      ["Boards collected", "5 of 6"],
      ["Quality checks", "2 of 2 passed"],
      ["New · removed postings", "42 new · 23 removed"],
      ["Board health", "4\u00a0ok\u00a0· 2\u00a0stale"],
      ["Next scheduled collection, when built", "Dec 28, 5:17 AM ET"],
    ]);
  });

  it("keeps each board state in one piece", () => {
    const run = { ...fullSnapshot.pipeline!, board_counts: { ok: 203, dead_candidate: 1 } };
    const health = runRows(run).find(([name]) => name === "Board health")![1];
    // A line may break only at an ordinary space.
    expect(health.split(" ")).toEqual(["203\u00a0ok\u00a0·", "1\u00a0dead\u00a0candidate"]);
  });

  it("dashes run figures the export does not have", () => {
    const run = {
      ...fullSnapshot.pipeline!,
      run_finished_at: null,
      next_run_at: null,
      targets_attempted: 0,
      targets_succeeded: 0,
      quality: [],
      board_counts: {},
      lifecycle_events: {},
    };
    expect(runRows(run).map(([, value]) => value)).toEqual([
      "—",
      "—",
      "— new · — removed",
      "—",
      "—",
    ]);
  });
});

describe("Overview with missing data", () => {
  it("says so in every block of the empty fixture", () => {
    renderWithSnapshot(<Overview />, { snapshot: emptySnapshot });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "What does the market look like today?",
    );
    expect(screen.getByText("Snapshot · —")).toBeInTheDocument();
    // Figures, skills, roles, where and pay, the run and the roadmap.
    expect(screen.getAllByText("Not available")).toHaveLength(6);
    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Status reasons" })).toHaveTextContent(
      "Home sections could not be built",
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each(["overview", "skills", "roles", "locations_pay", "pipeline", "project"] as const)(
    "keeps the other blocks when %s is missing",
    (section) => {
      renderWithSnapshot(<Overview />, { snapshot: without(section) });
      expect(screen.getAllByText("Not available")).toHaveLength(1);
      expect(screen.getByText("broken for this test.")).toBeInTheDocument();
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
      expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(4);
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    },
  );

  it("shows a dash and words when no median pay is stated", () => {
    const snapshot: Snapshot = {
      ...fullSnapshot,
      overview: { ...fullSnapshot.overview!, usd_median_midpoint: null, usd_postings: 0 },
      locations_pay: { ...fullSnapshot.locations_pay!, currencies: [] },
    };
    renderWithSnapshot(<Overview />, { snapshot });
    expect(within(figures()).getAllByRole("listitem")[3]).toHaveTextContent(
      "—median stated USD pay: Not available",
    );
    expect(screen.getByText(/no posting states USD pay/)).toBeInTheDocument();
    expect(screen.queryByText("$0")).not.toBeInTheDocument();
  });
});

describe("headline evidence", () => {
  const line = /^Python: \d/;

  it.each([
    ["skills is missing", without("skills")],
    [
      "no row is the headline's skill",
      { ...fullSnapshot, overview: { ...fullSnapshot.overview!, lead: "Rust is rare." } },
    ],
  ])("is hidden when %s", (_, snapshot) => {
    renderWithSnapshot(<Overview />, { snapshot });
    expect(screen.queryByText(line)).not.toBeInTheDocument();
  });
});

describe("roadmapLine", () => {
  it("counts done items and names what is running, waiting and next", () => {
    expect(roadmapLine(fullSnapshot.project!.items)).toBe(
      "Roadmap: 1 of 4 items done. In progress: Example labels. " +
        "Waiting: Example review. Next: Example trends.",
    );
    expect(roadmapLine([])).toBe("No roadmap items are listed.");
  });
});
