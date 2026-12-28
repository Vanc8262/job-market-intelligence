import { describe, expect, it } from "vitest";
import type { CountShare, SkillByFamily } from "../../snapshot";
import { largestFamilyTitle, skillSpreadTitle, statesNoPay, wherePayTitle } from "./sentences";

const skill = (name: string, means: Record<string, number>): SkillByFamily => ({
  skill: name,
  cells: Object.entries(means).map(([family, mean]) => ({
    family,
    family_postings: 100,
    skill_postings: Math.round(mean * 100),
    interval: { mean, low: mean, high: mean },
  })),
});

const group = (label: string, postings: number): CountShare => ({
  label,
  postings,
  share: postings / 100,
});

describe("skillSpreadTitle", () => {
  const families = ["data_science", "it_support"];

  it("names the skill with the widest spread", () => {
    const skills = [
      skill("Python", { data_science: 0.7, it_support: 0.5 }),
      skill("machine learning", { data_science: 0.72, it_support: 0.05 }),
    ];
    expect(skillSpreadTitle(skills, families)).toBe(
      "Machine learning ranges from 5% of IT support roles to 72% of data science roles",
    );
  });

  it("gives a tie to the skill and the family listed first", () => {
    const skills = [
      skill("SQL", { data_science: 0.5, it_support: 0.25 }),
      skill("iOS", { data_science: 0.5, it_support: 0.25 }),
    ];
    expect(skillSpreadTitle(skills, families)).toMatch(/^SQL ranges from 25% of IT support/);
    const even = [skill("dbt", { data_science: 0.4, it_support: 0.4 })];
    expect(skillSpreadTitle(even, families)).toBe("dbt is in 40% of roles in each family shown");
  });

  it("handles one family and nothing at all", () => {
    const skills = [skill("SQL", { data_science: 0.5, it_support: 0.1 })];
    expect(skillSpreadTitle(skills, ["data_science"])).toBe("SQL is in 50% of data science roles");
    expect(skillSpreadTitle([], families)).toBe("Skill shares by role family");
    expect(skillSpreadTitle(skills, [])).toBe("Skill shares by role family");
  });
});

describe("largestFamilyTitle", () => {
  it("names the largest, the tied, or says there is none", () => {
    expect(largestFamilyTitle([group("sales", 10), group("data_science", 25)])).toBe(
      "Data science is the largest family, at 25% of market postings",
    );
    expect(largestFamilyTitle([group("sales", 20), group("data_science", 20)])).toBe(
      "Sales and data science lead, at 20% of market postings each",
    );
    expect(largestFamilyTitle([group("a", 5), group("b", 5), group("c", 5)])).toBe(
      "3 families lead, at 5% of market postings each",
    );
    expect(largestFamilyTitle([])).toBe("No posting is in a named role family");
  });
});

describe("wherePayTitle", () => {
  it("names the most common stated workplace, with ties and none", () => {
    expect(wherePayTitle([group("onsite", 50), group("unknown", 60)], 0.2)).toBe(
      "Onsite is the most common workplace, at 50%; 20% of postings state pay",
    );
    expect(wherePayTitle([group("onsite", 40), group("hybrid", 40)], 0.2)).toBe(
      "Onsite and hybrid are the most common workplaces, at 40% each; 20% of postings state pay",
    );
    expect(wherePayTitle([], null)).toBe("No workplace type is stated; — of postings state pay");
  });

  it("states the share without pay as the complement", () => {
    expect(statesNoPay(0.1239)).toBe("87.6%");
  });
});
