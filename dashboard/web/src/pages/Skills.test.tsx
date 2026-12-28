import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useLocation } from "react-router";
import { describe, expect, it } from "vitest";
import type { Snapshot, SkillShare } from "../snapshot";
import { emptySnapshot, fullSnapshot, renderWithSnapshot } from "../testing/render";
import { Skills } from "./Skills";
import { categoriesTitle, oneSkillTitle, topSkillsTitle } from "./skills/sentences";

const skills = fullSnapshot.skills!;
const withSkills = (part: Partial<typeof skills>): Snapshot => ({
  ...fullSnapshot,
  skills: { ...skills, ...part },
});

/** Invented rows: skill01 has the most postings. */
const many: SkillShare[] = Array.from({ length: 25 }, (_, i) => ({
  ...skills.top[0]!,
  skill: `skill${String(i + 1).padStart(2, "0")}`,
  postings: 100 - i,
}));

/** Three rows with a different order in every column, one of them with gaps. */
const row = (
  skill: string,
  postings: number,
  value: number | null,
  category: string | null,
): SkillShare => ({
  skill,
  postings,
  share: postings / 1000,
  interval: value === null ? null : { mean: value / 100, low: value / 100, high: 0.9 },
  explicit: value,
  inferred: value,
  categories: category ? [category] : [],
});
const mixed = [
  row("beta", 30, 2, "cloud"),
  row("Alpha", 10, 3, "ai"),
  row("gamma", 20, null, null),
];

const table = () => screen.getByRole("table", { name: "Skills in the most market postings" });
const names = () =>
  within(table())
    .getAllByRole("rowheader")
    .map((cell) => cell.textContent);
const header = (name: RegExp) => within(table()).getByRole("button", { name });

describe("Skills with the full fixture", () => {
  it("answers in the heading and says what was counted", () => {
    renderWithSnapshot(<Skills />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Python, SQL and Kubernetes appear in the most market postings",
    );
    expect(screen.getByText(/^1,000 market postings\./)).toHaveTextContent(
      "72.0% of them have at least one skill listed or matched. 3 distinct skill names were " +
        "listed by a source or matched from a fixed list.",
    );
    expect(screen.getByText(/^Share is counted/)).toHaveTextContent(
      "interval is the posterior's",
    );
    expect(screen.getByText("Advisory.").parentElement).toHaveTextContent(
      "stage B1, version 1, at a 90% credible level",
    );
    expect(screen.getAllByRole("button", { name: /^i Limits: / })).toHaveLength(3);
    expect(screen.getAllByRole("button", { name: /^Show values: / })).toHaveLength(3);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows each skill's figures in the table", () => {
    renderWithSnapshot(<Skills />);
    const cells = within(table()).getAllByRole("row")[1]!.children;
    expect([...cells].map((cell) => cell.textContent)).toEqual([
      "Python",
      "310",
      "31.0%",
      "29.0–33.0%",
      "280",
      "30",
      "Programming",
    ]);
  });

  it("names posterior means in the family values", async () => {
    renderWithSnapshot(<Skills />);
    await userEvent.click(
      screen.getByRole("button", { name: "Show values: Python by role family" }),
    );
    const values = screen.getByRole("table", { name: "Python by role family" });
    expect(
      within(values)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual([
      "Role family",
      "Posterior mean share",
      "90% interval",
      "Postings naming the skill",
      "n",
    ]);
    expect(within(values).getAllByRole("row")[1]).toHaveTextContent(
      "Data science75.0%71.0–79.0%90120",
    );
  });
});

describe("Top skills table", () => {
  it("searches stored names whatever the case, and announces the count", async () => {
    renderWithSnapshot(<Skills />);
    const search = screen.getByRole("searchbox", { name: "Search these skills" });
    await userEvent.type(search, "sq");
    expect(names()).toEqual(["SQL"]);
    expect(screen.getByRole("status")).toHaveTextContent("Showing 1 of 1 matching skills");
    await userEvent.clear(search);
    await userEvent.type(search, "zzz");
    expect(screen.getByText("No listed skill matches “zzz”.")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Showing 0 of 0 matching skills");
  });

  it.each([
    [/^Skill/, ["Alpha", "Beta", "Gamma"], ["Gamma", "Beta", "Alpha"]],
    [/^Postings/, ["Beta", "Gamma", "Alpha"], ["Alpha", "Gamma", "Beta"]],
    [/^Share/, ["Beta", "Gamma", "Alpha"], ["Alpha", "Gamma", "Beta"]],
    [/interval/, ["Alpha", "Beta", "Gamma"], ["Beta", "Alpha", "Gamma"]],
    [/^Explicit/, ["Alpha", "Beta", "Gamma"], ["Beta", "Alpha", "Gamma"]],
    [/^Inferred/, ["Alpha", "Beta", "Gamma"], ["Beta", "Alpha", "Gamma"]],
    [/^Categories/, ["Alpha", "Beta", "Gamma"], ["Beta", "Alpha", "Gamma"]],
  ])("sorts %s both ways with missing values last", async (column, first, second) => {
    renderWithSnapshot(<Skills />, { snapshot: withSkills({ top: mixed }) });
    // Postings is sorted on arrival, so its first click turns it round.
    if (!column.test("Postings")) await userEvent.click(header(column));
    expect(names()).toEqual(first);
    await userEvent.click(header(column));
    expect(names()).toEqual(second);
  });

  it.each([
    [/^Skill/, "ascending", "descending"],
    [/^Postings/, "ascending", "descending"],
    [/^Share/, "descending", "ascending"],
    [/interval/, "descending", "ascending"],
    [/^Explicit/, "descending", "ascending"],
    [/^Inferred/, "descending", "ascending"],
    [/^Categories/, "ascending", "descending"],
  ])("states the direction of %s in aria-sort", async (column, first, second) => {
    renderWithSnapshot(<Skills />, { snapshot: withSkills({ top: mixed }) });
    const th = () => header(column).closest("th");
    await userEvent.click(header(column));
    expect(th()).toHaveAttribute("aria-sort", first);
    await userEvent.click(header(column));
    expect(th()).toHaveAttribute("aria-sort", second);
    const others = within(table())
      .getAllByRole("columnheader")
      .filter((cell) => cell !== th());
    for (const cell of others) expect(cell).not.toHaveAttribute("aria-sort");
  });

  it("sorts from the keyboard", async () => {
    renderWithSnapshot(<Skills />, { snapshot: withSkills({ top: mixed }) });
    header(/^Skill/).focus();
    await userEvent.keyboard("{Enter}");
    expect(names()).toEqual(["Alpha", "Beta", "Gamma"]);
    expect(screen.getByRole("status")).toHaveTextContent("sorted by skill, ascending");
  });

  it("says that the interval sorts by its lower end", async () => {
    renderWithSnapshot(<Skills />, { snapshot: withSkills({ top: mixed }) });
    await userEvent.click(header(/interval/));
    expect(screen.getByRole("status")).toHaveTextContent(
      "sorted by the interval's lower end, descending",
    );
  });

  it("keeps Show all while searching and after the search is cleared", async () => {
    renderWithSnapshot(<Skills />, { snapshot: withSkills({ top: many }) });
    const search = screen.getByRole("searchbox", { name: "Search these skills" });
    // Every invented name starts with "skill", so this matches all 25.
    await userEvent.type(search, "skill");
    expect(names()).toHaveLength(20);
    await userEvent.click(screen.getByRole("button", { name: "Show all 25" }));
    expect(screen.getByRole("status")).toHaveTextContent("Showing 25 of 25 matching skills");
    await userEvent.type(search, "2");
    expect(names()).toHaveLength(6);
    expect(screen.queryByRole("button", { name: /^Show (all|the first)/ })).not.toBeInTheDocument();
    await userEvent.clear(search);
    expect(names()).toHaveLength(25);
  });

  it("says text matching made nearly every count only when it did", () => {
    const rare = many.map((item) => ({ ...item, explicit: 1, inferred: item.postings - 1 }));
    const { unmount } = renderWithSnapshot(<Skills />, { snapshot: withSkills({ top: rare }) });
    expect(screen.getByText(/^Nearly every count/)).toHaveTextContent("not a requirement");
    unmount();
    renderWithSnapshot(<Skills />);
    expect(screen.queryByText(/Nearly every/)).not.toBeInTheDocument();
    expect(screen.getByText("A mention of a skill is not a requirement.")).toBeInTheDocument();
  });

  it("shows 20 rows until asked for all", async () => {
    renderWithSnapshot(<Skills />, { snapshot: withSkills({ top: many }) });
    expect(names()).toHaveLength(20);
    expect(screen.getByRole("status")).toHaveTextContent("Showing 20 of 25 skills");
    await userEvent.click(screen.getByRole("button", { name: "Show all 25" }));
    expect(names()).toHaveLength(25);
    await userEvent.click(screen.getByRole("button", { name: "Show the first 20" }));
    expect(names()).toHaveLength(20);
  });
});

describe("one skill by family", () => {
  function Address() {
    return <output data-testid="address">{useLocation().search}</output>;
  }
  const render = (path: string) =>
    renderWithSnapshot(
      <>
        <Skills />
        <Address />
      </>,
      { path },
    );
  const select = () => screen.getByRole("combobox", { name: "Skill" });

  it("reads the skill from the address, whatever its case", () => {
    render("/skills?skill=sql");
    expect(select()).toHaveValue("SQL");
    expect(
      screen.getByRole("list", { name: "SQL: share by role family, highest first" }),
    ).toHaveTextContent("55.0%");
    expect(screen.queryByText(/No family estimate for/)).not.toBeInTheDocument();
  });

  const symbols = ["C#", "C++"].map((skill) => ({ ...skills.by_family[0]!, skill }));
  const withSymbols = withSkills({ by_family: [...skills.by_family, ...symbols] });
  const renderSymbols = (path: string) =>
    renderWithSnapshot(
      <>
        <Skills />
        <Address />
      </>,
      { path, snapshot: withSymbols },
    );

  it.each(["C++", "C#"])("carries %s through the address and back", async (skill) => {
    const first = renderSymbols("/skills");
    await userEvent.selectOptions(select(), skill);
    const address = screen.getByTestId("address").textContent!;
    expect(address).toBe(`?skill=${encodeURIComponent(skill)}`);
    first.unmount();
    renderSymbols(`/skills${address}`);
    expect(select()).toHaveValue(skill);
  });

  it("reads a hand-typed C++", () => {
    renderSymbols("/skills?skill=C++");
    expect(select()).toHaveValue("C++");
    expect(screen.queryByText(/No family estimate for/)).not.toBeInTheDocument();
  });

  it("falls back to the first skill for an unknown one", () => {
    render("/skills?skill=COBOL");
    expect(select()).toHaveValue("Python");
    expect(screen.getByText(/No family estimate for “COBOL”; showing Python/)).toBeInTheDocument();
  });

  it("writes the chosen skill to the address", async () => {
    render("/skills");
    await userEvent.selectOptions(select(), "SQL");
    expect(screen.getByTestId("address")).toHaveTextContent("?skill=SQL");
    expect(select()).toHaveValue("SQL");
  });

  it("names the families without an estimate", () => {
    renderWithSnapshot(<Skills />, {
      snapshot: withSkills({ families: [...skills.families, "security"] }),
    });
    expect(screen.getByText(/No estimate for: Security\./)).toBeInTheDocument();
  });
});

describe("Skills with missing data", () => {
  it("asks its question and says each block is missing", () => {
    renderWithSnapshot(<Skills />, { snapshot: emptySnapshot });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Which skills are in demand, and how sure are we?",
    );
    expect(screen.getAllByText("Not available")).toHaveLength(4);
    expect(screen.queryByText("Advisory.")).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("survives a skills section with no rows", () => {
    renderWithSnapshot(<Skills />, {
      snapshot: withSkills({ top: [], by_family: [], categories: [] }),
    });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("No skill was found");
    expect(screen.getByText("No skill has a role family estimate.")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("Skills sentences", () => {
  it("handles one, two and tied entries", () => {
    expect(topSkillsTitle(skills.top.slice(0, 1))).toBe(
      "Python is the only skill found in market postings",
    );
    expect(topSkillsTitle(skills.top.slice(0, 2))).toBe(
      "Python and SQL appear in the most market postings",
    );
    expect(oneSkillTitle(skills.by_family[0]!, skills.families)).toBe(
      "Python ranges from 37% of software engineering roles to 75% of data science roles " +
        "(posterior means)",
    );
    expect(oneSkillTitle(skills.by_family[0]!, ["data_science"])).toBe("Python by role family");
    const cloud = { label: "cloud", postings: 5, share: 0.5 };
    expect(categoriesTitle([cloud, { ...cloud, label: "ai" }])).toBe(
      "Cloud is among the most common categories, in 50% of market postings",
    );
  });
});
