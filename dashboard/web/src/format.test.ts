import { describe, expect, it } from "vitest";
import * as format from "./format";

describe("formatters", () => {
  it("format counts and shares with a true minus sign", () => {
    expect(format.count(25666)).toBe("25,666");
    expect(format.count(-10)).toBe("−10");
    expect(format.count(0)).toBe("0");
    expect(format.share(0.212)).toBe("21.2%");
    expect(format.share(0)).toBe("0.0%");
    expect(format.share(-0.015)).toBe("−1.5%");
    expect(format.wholePercent(0.779)).toBe("78%");
    expect(format.interval({ low: 0.208, high: 0.216 })).toBe("20.8–21.6%");
  });

  it("format money without converting currencies", () => {
    expect(format.money(226800)).toBe("$226,800");
    expect(format.money(130000, "CAD")).toBe("CAD 130,000");
    expect(format.money(-5)).toBe("−$5");
    expect(format.moneyCompact(226800)).toBe("$226.8K");
    expect(format.moneyCompact(130000, "CAD")).toBe("CAD 130.0K");
    expect(format.moneyCompact(950)).toBe("$950");
    expect(format.moneyCompact(999_960)).toBe("$1.0M");
  });

  it("format moments in New York time, winter and summer", () => {
    expect(format.dateTime("2026-12-27T11:26:13Z")).toBe("Dec 27, 6:26 AM ET");
    expect(format.dateTime("2026-07-01T23:05:00Z")).toBe("Jul 1, 7:05 PM ET");
    expect(format.date("2026-12-16")).toBe("Dec 16, 2026");
    expect(format.date("2026-12-27T02:00:00Z")).toBe("Dec 26, 2026");
  });

  it("give run lengths and short days", () => {
    expect(format.duration("2026-12-27T10:17:00Z", "2026-12-27T11:20:00Z")).toBe("63 min");
    expect(format.duration("2026-12-27T11:20:00Z", "2026-12-27T10:17:00Z")).toBe("—");
    expect(format.duration(null, "2026-12-27T10:17:00Z")).toBe("—");
    expect(format.shortDate("2026-12-27T02:00:00Z")).toBe("Dec 26");
    expect(format.shortDate(null)).toBeNull();
    expect(format.intervalFigures({ low: 0.208, high: 0.216 })).toBe("20.8–21.6");
    expect(format.intervalFigures(null)).toBe("—");
  });

  it("count the hours since a moment", () => {
    const now = new Date("2026-12-28T13:30:00Z");
    expect(format.ageHours("2026-12-27T11:30:00Z", now)).toBe(26);
    expect(format.age("2026-12-27T11:00:00Z", now)).toBe("26 hours");
    expect(format.age("2026-12-28T12:00:00Z", now)).toBe("1 hour");
  });

  it("name role families", () => {
    expect(format.familyLabel("data_science")).toBe("Data science");
    expect(format.familyLabel("machine_learning")).toBe("Machine learning");
    expect(format.familyLabel("it_support")).toBe("IT support");
    expect(format.familyLabel("other")).toBe("Not classified");
  });

  it("show an em dash for a missing value, never zero", () => {
    const now = new Date();
    for (const missing of [null, undefined]) {
      expect([
        format.count(missing),
        format.share(missing),
        format.wholePercent(missing),
        format.interval(missing),
        format.money(missing),
        format.moneyCompact(missing),
        format.dateTime(missing),
        format.date(missing),
        format.age(missing, now),
        format.familyLabel(missing),
      ]).toEqual(Array(10).fill("—"));
      expect(format.ageHours(missing, now)).toBeNull();
    }
    expect(format.count(Number.NaN)).toBe("—");
    expect(format.dateTime("not a date")).toBe("—");
  });
});

describe("longDate", () => {
  it("names the weekday in New York and dashes a missing moment", () => {
    expect(format.longDate("2026-12-27T11:25:00Z")).toBe("Sunday, December 27, 2026");
    expect(format.longDate("2026-12-27T03:00:00Z")).toBe("Saturday, December 26, 2026");
    expect(format.longDate(null)).toBe("—");
  });
});

describe("skillLabel", () => {
  it("capitalises plain words and phrases only", () => {
    const names = ["statistics", "machine learning", "dbt", "iOS", "SQL", "iOS development"];
    expect(names.map(format.skillLabel)).toEqual(
      ["Statistics", "Machine learning", "dbt", "iOS", "SQL", "iOS development"],
    );
  });
});
