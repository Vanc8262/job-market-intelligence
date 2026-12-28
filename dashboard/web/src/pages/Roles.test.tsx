import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Snapshot } from "../snapshot";
import { emptySnapshot, fullSnapshot, renderWithSnapshot } from "../testing/render";
import { Roles } from "./Roles";
import { seniorityTitle, titlesTitle, unclassifiedTitle } from "./roles/sentences";

const roles = fullSnapshot.roles!;
const withRoles = (part: Partial<typeof roles>): Snapshot => ({
  ...fullSnapshot,
  roles: { ...roles, ...part },
});
const titles = () => screen.getByRole("table", { name: "Titles with the most market postings" });
const names = () =>
  within(titles())
    .getAllByRole("rowheader")
    .map((cell) => cell.textContent);

describe("Roles with the full fixture", () => {
  it("answers in the headings and says what was counted", () => {
    renderWithSnapshot(<Roles />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Software engineering is the largest named family, at 38% of market postings",
    );
    expect(screen.getByText(/^1,000 market postings\./)).toHaveTextContent("620 distinct titles");
    expect(
      screen.getByRole("heading", { name: /40\.0% of market postings are not classified/ }),
    ).toBeInTheDocument();
    expect(screen.getByText(/^Not classified: 400 postings/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "i Limits: role families" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("lists every family with the unclassified one marked and last", () => {
    renderWithSnapshot(<Roles />);
    const rows = within(
      screen.getByRole("list", { name: "Role families by share of market postings" }),
    ).getAllByRole("listitem");
    expect(rows).toHaveLength(roles.families.length + 1);
    expect(rows.at(-1)).toHaveTextContent("Not classified");
    expect(rows.at(-1)).toHaveClass("rank-row--marked");
  });

  it("does not call a missing level a level", () => {
    const seniority = [
      { label: "unknown", postings: 600, share: 0.6 },
      { label: "mid", postings: 400, share: 0.4 },
    ];
    renderWithSnapshot(<Roles />, { snapshot: withRoles({ seniority }) });
    expect(
      screen.getByRole("heading", { name: /^Mid is the most common level/ }),
    ).toBeInTheDocument();
    const rows = within(
      screen.getByRole("list", { name: "Seniority by share of market postings" }),
    ).getAllByRole("listitem");
    expect(rows.at(-1)).toHaveTextContent("No level found");
    expect(screen.queryByText("Unknown")).not.toBeInTheDocument();
  });

  it("sorts and searches the titles", async () => {
    renderWithSnapshot(<Roles />);
    expect(names()).toEqual(["Software Engineer", "Data Scientist"]);
    await userEvent.click(within(titles()).getByRole("button", { name: /^Title/ }));
    expect(names()).toEqual(["Data Scientist", "Software Engineer"]);
    await userEvent.type(screen.getByRole("searchbox", { name: "Search these titles" }), "soft");
    expect(names()).toEqual(["Software Engineer"]);
  });

  it("leaves the market count out when no section holds it", () => {
    renderWithSnapshot(<Roles />, {
      snapshot: { ...fullSnapshot, overview: null, skills: null },
    });
    expect(screen.queryByText(/market postings\. 620/)).not.toBeInTheDocument();
    expect(screen.getByText(/^620 distinct titles/)).toBeInTheDocument();
  });
});

describe("Roles with missing data", () => {
  it.each([
    ["empty snapshot", emptySnapshot],
    ["null section", { ...fullSnapshot, roles: null }],
  ])("asks its question with the %s", (_, snapshot) => {
    renderWithSnapshot(<Roles />, { snapshot });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "What kinds of roles are employers posting?",
    );
    expect(screen.getAllByText("Not available")).toHaveLength(3);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("survives empty lists", () => {
    renderWithSnapshot(<Roles />, {
      snapshot: withRoles({ families: [], seniority: [], titles: [] }),
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "No job title is listed" })).toBeInTheDocument();
  });
});

describe("Roles sentences", () => {
  it("handles ties and nothing", () => {
    const row = { label: "mid", postings: 5, share: 0.5 };
    expect(seniorityTitle([row, { ...row, label: "senior" }])).toMatch(/^Mid is among/);
    expect(seniorityTitle([{ ...row, label: "unknown" }])).toBe(
      "No seniority level was found in a job title",
    );
    expect(unclassifiedTitle({ ...row, postings: 0 })).toBe(
      "No market posting is left unclassified",
    );
    const title = roles.titles[0]!;
    expect(titlesTitle([title, { ...title, title: "Other" }])).toMatch(/among the most common/);
  });
});
