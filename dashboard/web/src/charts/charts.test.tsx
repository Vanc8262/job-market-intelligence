import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ShowValues } from "../components/ShowValues";
import { fullSnapshot } from "../testing/render";
import { niceAxis } from "./chartParts";
import { DotInterval, dotValues } from "./DotInterval";
import { HeatTable, heatStep, heatValues } from "./HeatTable";
import { IntervalBars, intervalValues } from "./IntervalBars";
import { RankBars, rankValues } from "./RankBars";
import { RunBars, runValues } from "./RunBars";
import { StackedBar, stackedParts, stackedValues } from "./StackedBar";

const styles = (container: HTMLElement, selector: string) =>
  [...container.querySelectorAll<HTMLElement>(selector)].map((element) => ({
    left: element.style.left,
    width: element.style.width,
    height: element.style.height,
  }));
const texts = (container: HTMLElement, selector: string) =>
  [...container.querySelectorAll(selector)].map((element) => element.textContent);

describe("niceAxis", () => {
  it("starts at zero with round ticks that cover the data", () => {
    expect(niceAxis(0.216)).toEqual([0, 0.05, 0.1, 0.15, 0.2, 0.25]);
    expect(niceAxis(0.4)).toEqual([0, 0.1, 0.2, 0.3, 0.4]);
    expect(niceAxis(0.86)).toEqual([0, 0.2, 0.4, 0.6, 0.8, 1]);
    expect(niceAxis(0.004)).toEqual([0, 0.01]);
    expect(niceAxis(0)).toEqual([0, 1]);
  });
});

describe("IntervalBars", () => {
  const rows = [
    { label: "Python", share: 0.212, low: 0.208, high: 0.216, n: 25666 },
    { label: "SQL", share: 0.1 },
  ];

  it("places bars and whiskers on a shared axis from zero", () => {
    const { container } = render(<IntervalBars rows={rows} label="Top skills" />);
    expect(texts(container, ".chart-tick")).toEqual(["0%", "5%", "10%", "15%", "20%", "25%"]);
    expect(styles(container, ".chart-bar").map((bar) => bar.width)).toEqual(["84.8%", "40%"]);
    expect(styles(container, ".chart-whisker")).toEqual([
      { left: "83.2%", width: "3.2%", height: "" },
    ]);
    const list = screen.getByRole("list", { name: "Top skills" });
    const [python, sql] = within(list).getAllByRole("listitem");
    expect(python).toHaveTextContent("Python");
    expect(python).toHaveTextContent("n 25,666");
    expect(python).toHaveTextContent("21.2%");
    expect(python).toHaveTextContent("20.8–21.6");
    expect(sql).toHaveTextContent("10.0%");
    expect(sql).not.toHaveTextContent("interval");
    expect(screen.getByText(/90% credible interval/)).toBeInTheDocument();
  });

  it("uses a given axis maximum, and never cuts the data off", () => {
    const wide = render(<IntervalBars rows={rows} max={0.8} />);
    expect(styles(wide.container, ".chart-bar")[0]!.width).toBe("26.5%");
    const narrow = render(<IntervalBars rows={rows} max={0.05} />);
    expect(styles(narrow.container, ".chart-bar")[0]!.width).toBe("84.8%");
  });

  it("shows a missing share as a dash with no bar, and says when there is nothing", () => {
    const { container, rerender } = render(<IntervalBars rows={[{ label: "Go", share: null }]} />);
    expect(container.querySelector(".chart-bar")).toBeNull();
    expect(container.querySelector(".chart-whisker")).toBeNull();
    expect(screen.getByRole("listitem")).toHaveTextContent("—");
    expect(screen.queryByText(/credible interval/)).not.toBeInTheDocument();
    rerender(<IntervalBars rows={[]} />);
    expect(screen.getByText("No rows to show.")).toBeInTheDocument();
  });

  it("builds the exact values", () => {
    expect(intervalValues(rows, "Top skills").rows).toEqual([
      ["Python", "21.2%", "20.8–21.6%", 25666],
      ["SQL", "10.0%", null, null],
    ]);
    expect(intervalValues([]).rows).toEqual([]);
  });
});

describe("HeatTable", () => {
  const { by_family: skills, families } = fullSnapshot.skills!;

  it("steps at 15, 30, 50 and 70, the lower bound included", () => {
    expect(
      [0, 0.1494, 0.15, 0.2994, 0.3, 0.4994, 0.5, 0.6994, 0.7, 1].map(heatStep),
    ).toEqual([1, 1, 2, 2, 3, 3, 4, 4, 5, 5]);
  });

  it("steps on the printed figure, so shade and number agree", () => {
    expect([0.14996, 0.29996, 0.49996, 0.69996].map(heatStep)).toEqual([2, 3, 4, 5]);
    const cell = skills[0]!.cells[0]!;
    const near = { ...cell, interval: { ...cell.interval, mean: 0.29996 } };
    render(<HeatTable skills={[{ skill: "Python", cells: [near] }]} families={[cell.family]} />);
    expect(screen.getByRole("cell")).toHaveTextContent("30.0%");
    expect(screen.getByRole("cell")).toHaveClass("heat-3");
  });

  it("is a table with n per family, intervals, a key and a dash for a missing cell", () => {
    const short = [skills[0]!, { skill: "SQL", cells: [skills[1]!.cells[0]!] }];
    render(<HeatTable skills={short} families={families} />);
    const table = screen.getByRole("table", { name: /role family/ });
    const headers = within(table).getAllByRole("columnheader");
    expect(headers.map((header) => header.textContent)).toEqual([
      "Skill",
      "Data sciencen 120",
      "Software engineeringn 380",
    ]);
    const cells = within(table).getAllByRole("cell");
    expect(cells.map((cell) => cell.textContent)).toEqual([
      "75.0%71.0–79.0",
      "36.8%32.8–40.8",
      "55.0%51.0–59.0",
      "—",
    ]);
    expect(cells.map((cell) => cell.className)).toEqual(["heat-5", "heat-3", "heat-4", ""]);
    expect(within(table).getByRole("rowheader", { name: "Python" })).toBeInTheDocument();
    for (const step of ["under 15%", "15–30%", "30–50%", "50–70%", "70% and up"]) {
      expect(screen.getByText(step)).toBeInTheDocument();
    }
  });

  it("works with one family and says when there is nothing", () => {
    const { rerender } = render(<HeatTable skills={skills.slice(0, 1)} families={["security"]} />);
    expect(screen.getByRole("columnheader", { name: /Security/ })).toHaveTextContent("n —");
    rerender(<HeatTable skills={[]} families={families} />);
    expect(screen.getByText("No rows to show.")).toBeInTheDocument();
  });

  it("builds one row of values per skill and family", () => {
    expect(heatValues(skills.slice(0, 1), ["data_science", "security"]).rows).toEqual([
      ["Python · Data science", "75.0%", "71.0–79.0%", 90, 120],
      ["Python · Security", "—", "—", null, null],
    ]);
  });
});

describe("DotInterval", () => {
  const rows = [
    { label: "Security", n: 490, mean: 0.2, low: 0.17, high: 0.23 },
    { label: "Data science", n: 426, mean: 0.779, low: 0.746, high: 0.812 },
  ];

  it("sorts by mean, highest first, and places the dot and line on 0 to 100%", () => {
    const { container } = render(<DotInterval rows={rows} />);
    expect(texts(container, ".chart-name")).toEqual(["Data science", "Security"]);
    expect(texts(container, ".chart-tick")).toEqual(["0%", "25%", "50%", "75%", "100%"]);
    expect(styles(container, ".chart-dot").map((dot) => dot.left)).toEqual(["77.9%", "20%"]);
    expect(styles(container, ".chart-whisker")[0]).toEqual({
      left: "74.6%",
      width: "6.6%",
      height: "",
    });
    expect(screen.getByText(/Bracket below it/)).toBeInTheDocument();
    expect(screen.getByRole("list")).toHaveAccessibleName(/by role family/);
    expect(screen.getAllByRole("listitem")[0]).toHaveTextContent("n 426");
    expect(rows[0]!.label).toBe("Security");
  });

  it("draws a narrow interval as its own bracket", () => {
    const { container } = render(
      <DotInterval rows={[{ label: "Sales", n: 9000, mean: 0.4, low: 0.395, high: 0.405 }]} />,
    );
    expect(styles(container, ".chart-whisker")).toEqual([
      { left: "39.5%", width: "1%", height: "" },
    ]);
  });

  it("gives values in the order drawn, and handles no rows", () => {
    expect(dotValues(rows).rows).toEqual([
      ["Data science", "77.9%", "74.6–81.2%", 426],
      ["Security", "20.0%", "17.0–23.0%", 490],
    ]);
    render(<DotInterval rows={[]} />);
    expect(screen.getByText("No rows to show.")).toBeInTheDocument();
  });
});

describe("StackedBar", () => {
  const parts = [
    { label: "Onsite", share: 0.5, postings: 500 },
    { label: "Remote", share: 0.3, postings: 300 },
  ];

  it("adds an Unknown remainder only when the parts miss 1 by more than 0.005", () => {
    const labels = (last: number) =>
      stackedParts([parts[0]!, { label: "Remote", share: last, postings: 1 }]).map((p) => p.label);
    expect(labels(0.496)).toEqual(["Onsite", "Remote"]);
    expect(labels(0.495)).toEqual(["Onsite", "Remote"]);
    expect(labels(0.494)).toEqual(["Onsite", "Remote", "Unknown"]);
    expect(labels(0.51)).toEqual(["Onsite", "Remote"]);
    expect(stackedParts([])).toEqual([]);
  });

  it("draws the parts and a worded legend", () => {
    const { container } = render(<StackedBar parts={parts} label="Workplace mix" />);
    expect(styles(container, ".stack-part").map((part) => part.width)).toEqual([
      "50%",
      "30%",
      "20%",
    ]);
    const items = within(screen.getByRole("list", { name: "Workplace mix" })).getAllByRole(
      "listitem",
    );
    expect(items.map((item) => item.textContent)).toEqual([
      "Onsite 50.0% · 500 postings",
      "Remote 30.0% · 300 postings",
      "Unknown 20.0%",
    ]);
    expect(container.querySelectorAll(".fill-unknown")).toHaveLength(2);
    expect(stackedValues(parts).rows).toEqual([
      ["Onsite", "50.0%", 500],
      ["Remote", "30.0%", 300],
      ["Unknown", "20.0%", null],
    ]);
  });

  it("works with one part and none", () => {
    const { container, rerender } = render(
      <StackedBar parts={[{ label: "Onsite", share: 1, postings: 1 }]} />,
    );
    expect(screen.getByRole("listitem")).toHaveTextContent("Onsite 100.0% · 1 posting");
    expect(container.querySelectorAll(".stack-part")).toHaveLength(1);
    rerender(<StackedBar parts={[]} />);
    expect(screen.getByText("No rows to show.")).toBeInTheDocument();
  });
});

describe("RankBars", () => {
  const rows = [
    { label: "Software engineering", postings: 380, share: 0.25 },
    { label: "Not classified", postings: 400, share: 0.5 },
  ];

  it("keeps the given order, scales to the largest and hatches the highlight", () => {
    const { container } = render(<RankBars rows={rows} highlight="Not classified" />);
    expect(styles(container, ".rank-bar").map((bar) => bar.width)).toEqual(["50%", "100%"]);
    const items = screen.getAllByRole("listitem");
    expect(items.map((item) => item.className)).toEqual(["rank-row", "rank-row rank-row--marked"]);
    expect(items[0]).toHaveTextContent("Software engineering");
    expect(items[0]).toHaveTextContent("25.0%");
    expect(items[0]).toHaveTextContent("380 postings");
    expect(screen.getByRole("list")).toHaveAccessibleName("Ranked shares of market postings");
  });

  it("builds values and handles one row and none", () => {
    expect(rankValues(rows).rows[0]).toEqual(["Software engineering", "25.0%", 380]);
    const { rerender } = render(<RankBars rows={rows.slice(0, 1)} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    rerender(<RankBars rows={[]} />);
    expect(screen.getByText("No rows to show.")).toBeInTheDocument();
  });
});

describe("RunBars", () => {
  const runs = fullSnapshot.pipeline!.run_history!;
  const older = runs[1]!;
  const unfinished = {
    ...older,
    run_id: "1",
    started_at: "2026-12-25T10:17:00Z",
    finished_at: null,
    conclusion: "unknown" as const,
  };
  const short = { ...older, finished_at: "2026-12-26T10:48:30Z" };

  it("draws one bar per run, oldest to newest, with its outcome in words", () => {
    const given = [short, runs[0]!, unfinished];
    const { container } = render(<RunBars runs={given} />);
    expect(given).toEqual([short, runs[0], unfinished]);
    const items = screen.getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([
      "—UnknownDec 25",
      "32 minFailedDec 26",
      "63 minPassedDec 27",
    ]);
    expect(styles(container, ".run-bar").map((bar) => bar.height)).toEqual(["50%", "100%"]);
    expect(screen.getByRole("region")).toHaveAccessibleName(/oldest to newest/);
    expect(screen.getByRole("list")).not.toHaveAccessibleName();
    expect(screen.getByText(/oldest on the left, newest on the right/)).toBeInTheDocument();
  });

  it("opens scrolled to the newest run", () => {
    const width = vi.spyOn(Element.prototype, "scrollWidth", "get").mockReturnValue(900);
    render(<RunBars runs={runs} />);
    expect(screen.getByRole("region").scrollLeft).toBe(900);
    width.mockRestore();
  });

  it("builds values", () => {
    expect(runValues([runs[0]!]).rows).toEqual([
      ["1000000027", "Dec 27, 5:17 AM ET", "Dec 27, 6:20 AM ET", "63 min", "Passed"],
    ]);
    expect(runValues(null).rows).toEqual([]);
  });

  it("says when history is not collected, or is empty", () => {
    const { rerender } = render(<RunBars runs={null} />);
    expect(screen.getByText("Run history is not collected yet.")).toBeInTheDocument();
    rerender(<RunBars runs={[]} />);
    expect(screen.getByText("No runs to show.")).toBeInTheDocument();
  });
});

describe("values beside a chart", () => {
  it("open as the table the helper describes", async () => {
    render(<ShowValues {...rankValues([{ label: "Sales", postings: 7, share: 0.1 }], "Families")} />);
    await userEvent.click(screen.getByRole("button", { name: "Show values: Families" }));
    expect(screen.getByRole("rowheader", { name: "Sales" })).toBeInTheDocument();
    expect(screen.getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["10.0%", "7"]);
  });
});

describe("skill names in the heat table", () => {
  const rows = [{ skill: "machine learning", cells: [] }];

  it("start with a capital in chart rows and in the values", () => {
    render(<HeatTable skills={rows} families={["security"]} />);
    expect(screen.getByRole("rowheader", { name: "Machine learning" })).toBeInTheDocument();
    expect(heatValues(rows, ["security"]).rows[0]![0]).toBe("Machine learning · Security");
  });
});
