import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Snapshot } from "../snapshot";
import { emptySnapshot, fullSnapshot, renderWithSnapshot } from "../testing/render";
import { LocationsPay } from "./LocationsPay";
import { payTitle, placeTitle, workplaceTitle } from "./locationsPay/sentences";

const data = fullSnapshot.locations_pay!;
const withData = (part: Partial<typeof data>, issues: string[] = []): Snapshot => ({
  ...fullSnapshot,
  issues,
  locations_pay: { ...data, ...part },
});
const ISSUE = "Pay by employer is not shown: Gold mixes currencies per employer.";
const list = (name: string) => within(screen.getByRole("list", { name })).getAllByRole("listitem");

describe("Locations & pay with the full fixture", () => {
  it("answers in the headings and says what was counted", () => {
    renderWithSnapshot(<LocationsPay />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "35% of postings are marked remote or hybrid; 20% state pay",
    );
    expect(screen.getByText(/^1,000 market postings:/)).toHaveTextContent(
      "200 state pay and 800 do not",
    );
    expect(
      screen.getByRole("heading", {
        name: /^50\.0% of market postings are onsite or do not state/,
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: /^California is the most common region name/ }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        name: "The median of 180 postings that state USD pay is $165,000 a year",
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "i Limits: pay" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Show values: / })).toHaveLength(3);
    expect(document.body).not.toHaveTextContent(/stated onsite/i);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("lists other currencies apart and unconverted", () => {
    renderWithSnapshot(<LocationsPay />);
    const other = screen.getByRole("table", { name: "Other currencies, not converted" });
    expect(within(other).getAllByRole("row")[1]).toHaveTextContent(
      "CAD20CAD 130,000CAD 90,000CAD 190,000",
    );
  });

  it("marks postings with no place and puts them last", () => {
    const regions = [{ label: "Unknown", postings: 600, share: 0.6 }, ...data.regions];
    renderWithSnapshot(<LocationsPay />, { snapshot: withData({ regions }) });
    const rows = list("Regions by share of market postings");
    expect(rows.at(-1)).toHaveTextContent("No region recorded");
    expect(rows.at(-1)).toHaveClass("rank-row--marked");
    expect(
      screen.getByRole("heading", { name: /^California is the most common/ }),
    ).toBeInTheDocument();
  });

  it("shows and sorts pay by employer", async () => {
    const extra = { ...data.employer_pay[0]!, employer: "Sample Analytics", median: 200000 };
    renderWithSnapshot(<LocationsPay />, {
      snapshot: withData({ employer_pay: [data.employer_pay[0]!, { ...extra, postings: 5 }] }),
    });
    const table = () => screen.getByRole("table", { name: "Stated USD pay by employer" });
    const names = () =>
      within(table())
        .getAllByRole("rowheader")
        .map((cell) => cell.textContent);
    expect(names()).toEqual(["Example Robotics", "Sample Analytics"]);
    await userEvent.click(within(table()).getByRole("button", { name: /^Median/ }));
    expect(names()).toEqual(["Sample Analytics", "Example Robotics"]);
  });

  it("says why pay by employer is withheld", () => {
    renderWithSnapshot(<LocationsPay />, { snapshot: withData({ employer_pay: [] }, [ISSUE]) });
    expect(
      screen.getByRole("heading", { name: "Pay by employer is not shown" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/currencies other than US dollars/)).toBeInTheDocument();
    expect(
      screen.queryByRole("table", { name: "Stated USD pay by employer" }),
    ).not.toBeInTheDocument();
  });

  it("gives no reason it does not have", () => {
    renderWithSnapshot(<LocationsPay />, {
      snapshot: withData({ employer_pay: [], currencies: [] }),
    });
    expect(screen.getByText("This snapshot holds no pay figure for any employer.")).toBeVisible();
    expect(
      screen.getByRole("heading", { name: "No posting states pay in US dollars" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("Locations & pay with missing data", () => {
  it.each([
    ["empty snapshot", emptySnapshot],
    ["null section", { ...fullSnapshot, locations_pay: null }],
  ])("asks its question with the %s", (_, snapshot) => {
    renderWithSnapshot(<LocationsPay />, { snapshot });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Where are the jobs, and what do they pay?",
    );
    expect(screen.getAllByText("Not available")).toHaveLength(5);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("handles empty lists and ties", () => {
    expect(workplaceTitle([])).toBe("No workplace type is listed");
    expect(placeTitle([{ label: "Unknown", postings: 1, share: 1 }], "city")).toBe(
      "No city is listed",
    );
    const row = { label: "Austin", postings: 5, share: 0.5 };
    expect(placeTitle([row, { ...row, label: "Boston" }], "city")).toMatch(/among the most common/);
    expect(payTitle(undefined)).toBe("No posting states pay in US dollars");
  });
});
