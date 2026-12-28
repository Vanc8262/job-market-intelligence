import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { EmployerRow, Snapshot } from "../snapshot";
import { emptySnapshot, fullSnapshot, renderWithSnapshot } from "../testing/render";
import { Employers } from "./Employers";
import { concentrationTitle } from "./employers/sentences";

/** Invented employers: Employer 01 has the most postings, each share 0.02. */
const many: EmployerRow[] = Array.from({ length: 25 }, (_, i) => ({
  employer: `Employer ${String(i + 1).padStart(2, "0")}`,
  postings: 100 - i,
  share: 0.02,
  remote: i,
  salary_listed: 25 - i,
}));
const withRows = (employers: EmployerRow[], distinct = employers.length): Snapshot => ({
  ...fullSnapshot,
  employers: { distinct_employers: distinct, employers },
});
const table = () => screen.getByRole("table", { name: "Employers with the most market postings" });
const names = () =>
  within(table())
    .getAllByRole("rowheader")
    .map((cell) => cell.textContent);

describe("Employers with the full fixture", () => {
  it("names the largest employer when fewer than ten are listed", () => {
    renderWithSnapshot(<Employers />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Example Robotics has the most postings: 42.0% of market postings",
    );
    expect(screen.getByText(/^4 employers have market postings/)).toHaveTextContent("1,000");
    expect(
      screen.getByRole("heading", { name: "All 4 employers with market postings" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "i Limits: employers" })).toBeInTheDocument();
    const cells = within(table()).getAllByRole("row")[1]!.children;
    expect([...cells].map((cell) => cell.textContent)).toEqual([
      "Example Robotics",
      "420",
      "42.0%",
      "60",
      "110",
    ]);
  });

  it("adds the ten largest stored shares", () => {
    renderWithSnapshot(<Employers />, { snapshot: withRows(many, 40) });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "The 10 employers with the most postings account for 20.0% of market postings",
    );
    expect(
      screen.getByRole("heading", { name: "The 25 employers with the most postings, of 40" }),
    ).toBeInTheDocument();
  });

  it("sorts, searches and shows all", async () => {
    renderWithSnapshot(<Employers />, { snapshot: withRows(many) });
    expect(names()).toHaveLength(20);
    const remote = () => within(table()).getByRole("button", { name: /^Marked remote/ });
    await userEvent.click(remote());
    expect(names()[0]).toBe("Employer 25");
    expect(remote().closest("th")).toHaveAttribute("aria-sort", "descending");
    await userEvent.click(remote());
    expect(names()[0]).toBe("Employer 01");
    expect(remote().closest("th")).toHaveAttribute("aria-sort", "ascending");
    await userEvent.click(screen.getByRole("button", { name: "Show all 25" }));
    expect(names()).toHaveLength(25);
    await userEvent.type(
      screen.getByRole("searchbox", { name: "Search these employers" }),
      "yer 07",
    );
    expect(names()).toEqual(["Employer 07"]);
  });

  it("never shows a watchlist label", () => {
    const hidden = { ...many[0]!, employer: "watchlist#invented" };
    renderWithSnapshot(<Employers />, { snapshot: withRows([hidden, many[1]!]) });
    expect(screen.queryByText(/watchlist#/)).not.toBeInTheDocument();
    expect(names()).toEqual(["Employer 02"]);
  });
});

describe("Employers with missing data", () => {
  it.each([
    ["empty snapshot", emptySnapshot],
    ["null section", { ...fullSnapshot, employers: null }],
  ])("asks its question with the %s", (_, snapshot) => {
    renderWithSnapshot(<Employers />, { snapshot });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Who is hiring, and how concentrated is it?",
    );
    expect(screen.getAllByText("Not available")).toHaveLength(1);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("says when no employer is listed, and when the first places tie", () => {
    expect(concentrationTitle([])).toBe("No employer has market postings");
    expect(concentrationTitle([many[0]!, { ...many[1]!, postings: 100 }])).toBe(
      "2 employers tie for the most postings, with 2.0% of market postings each",
    );
  });
});
