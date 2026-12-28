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
const ISSUE = "Pay by employer is not shown: the stored figures mix currencies.";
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
    for (const about of ["workplace", "regions and cities", "pay"]) {
      expect(screen.getByRole("button", { name: `i Limits: ${about}` })).toBeInTheDocument();
    }
    expect(screen.getAllByRole("button", { name: /^Show values: / })).toHaveLength(3);
    expect(document.body).not.toHaveTextContent(/stated onsite/i);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("lists other currencies apart and unconverted", () => {
    renderWithSnapshot(<LocationsPay />);
    const other = screen.getByRole("table", { name: "Other currencies, not converted or checked" });
    expect(within(other).getAllByRole("row")[1]).toHaveTextContent(
      "CAD20CAD 130,000",
    );
    expect(document.body).not.toHaveTextContent(/62,000|340,000.*Average|Lowest stated/);
    expect(screen.getByText(/^US dollars only/)).toHaveTextContent("not checked");
  });

  it("puts the workplace default and split names behind their limits", async () => {
    renderWithSnapshot(<LocationsPay />);
    await userEvent.click(screen.getByRole("button", { name: "i Limits: workplace" }));
    expect(screen.getByText(/do not state a workplace count as onsite/)).toBeVisible();
    expect(screen.getByText(/one place can be split across names/)).toBeVisible();
  });

  it("says amounts are treated as yearly", () => {
    renderWithSnapshot(<LocationsPay />);
    expect(screen.getByText(/treated as yearly; some may be hourly or misread/)).toBeVisible();
  });

  it("gives no median for a currency with one posting", () => {
    const one = { ...data.currencies[0]!, currency: "CHF", postings: 1, median: 123456 };
    renderWithSnapshot(<LocationsPay />, {
      snapshot: withData({ currencies: [...data.currencies, one] }),
    });
    const other = screen.getByRole("table", { name: "Other currencies, not converted or checked" });
    expect(within(other).getAllByRole("row")[2]).toHaveTextContent("CHF1— one posting");
    expect(document.body).not.toHaveTextContent("123,456");
  });

  it("draws the twelve largest names and keeps every one in the values", async () => {
    const regions = [
      ...Array.from({ length: 14 }, (_, i) => ({
        label: `Region ${i + 1}`,
        postings: 100 - i,
        share: (100 - i) / 1000,
      })),
      { label: "Unknown", postings: 5, share: 0.005 },
    ];
    renderWithSnapshot(<LocationsPay />, { snapshot: withData({ regions }) });
    const rows = list("Regions by share of market postings");
    expect(rows).toHaveLength(13);
    expect(rows.at(-1)).toHaveTextContent("No region recorded");
    expect(screen.queryByText(/counted apart/)).not.toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("button", { name: "Show values: Market postings by region" }),
    );
    const table = screen.getByRole("table", { name: "Market postings by region" });
    expect(within(table).getAllByRole("row")).toHaveLength(16);
  });

  it("says California and CA are counted apart only when both are listed", () => {
    const row = { label: "California", postings: 10, share: 0.01 };
    const { unmount } = renderWithSnapshot(<LocationsPay />, {
      snapshot: withData({ regions: [row] }),
    });
    expect(screen.queryByText(/California and CA/)).not.toBeInTheDocument();
    unmount();
    renderWithSnapshot(<LocationsPay />, {
      snapshot: withData({ regions: [row, { ...row, label: "CA" }] }),
    });
    expect(screen.getByText(/California and CA are counted apart/)).toBeInTheDocument();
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

  it("shows no lowest or highest pay for an employer", () => {
    renderWithSnapshot(<LocationsPay />);
    const table = screen.getByRole("table", { name: "Stated USD pay by employer" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).not.toContainEqual(
      expect.stringMatching(/Lowest|Highest/),
    );
    expect(within(table).getAllByRole("columnheader")).toHaveLength(3);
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
