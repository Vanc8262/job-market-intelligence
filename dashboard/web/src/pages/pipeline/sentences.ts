/** The answers above each Pipeline block: plain wording of stored values. */
import { count, DASH, fineShare } from "../../format";
import type { Pipeline, QualityMetric } from "../../snapshot";
import type { HeaderStatus, Light } from "../../status";

const plural = (n: number, one: string, many = `${one}s`) =>
  `${count(n)} ${n === 1 ? one : many}`;

export function statusTitle({ text, reasons }: HeaderStatus): string {
  return reasons.length === 0
    ? `${text}: no reason for attention is recorded`
    : `${text}, with ${plural(reasons.length, "reason")} recorded`;
}

export const STAGE_WORDS: Record<
  Pipeline["stages"][number]["status"],
  { light: Light; text: string }
> = {
  passed: { light: "green", text: "Passed" },
  failed: { light: "red", text: "Failed" },
  unknown: { light: "unknown", text: "Unknown" },
};

/** A stage is unknown when its output is from an earlier run than the latest collection. */
export function fromEarlierRun(stages: Pipeline["stages"], name: string): boolean {
  return stages.some((stage) => stage.name === name && stage.status === "unknown");
}

export function stagesTitle(stages: Pipeline["stages"]): string {
  if (stages.length === 0) return "No stage is listed";
  const of = (status: string) => stages.filter((stage) => stage.status === status).length;
  const all = plural(stages.length, "stage");
  const failed = of("failed");
  const unknown = of("unknown");
  if (failed > 0) {
    const rest = unknown > 0 ? `, and ${count(unknown)} unknown` : "";
    return `${count(failed)} of ${all} failed${rest}`;
  }
  if (unknown > 0) return `${count(unknown)} of ${all} ${unknown === 1 ? "is" : "are"} unknown`;
  return stages.length === 1 ? "The one stage passed" : `All ${all} passed`;
}

/** The states in the order the dead-board rule lists them, with what each one means. */
export const BOARD_STATES = [
  { state: "ok", text: "OK", meaning: "None of the states below." },
  {
    state: "stale",
    text: "Stale",
    meaning: "Several attempts in a row failed or found no postings.",
  },
  {
    state: "suspicious",
    text: "Suspicious",
    meaning: "The board answers, but has listed no postings for days.",
  },
  {
    state: "dead_candidate",
    text: "Dead candidate",
    meaning: "Long without a successful collection, or repeatedly not found. A person decides.",
  },
  {
    state: "dead",
    text: "Dead",
    meaning: "Confirmed by a person; left out of market figures and the feed.",
  },
] as const;

export function stateText(state: string): string {
  return BOARD_STATES.find((row) => row.state === state)?.text ?? state;
}

export function boardTotals(counts: Record<string, number>) {
  const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
  return { total, other: total - (counts.ok ?? 0) };
}

export function boardsTitle(counts: Record<string, number>): string {
  const { total, other } = boardTotals(counts);
  if (total === 0) return "Board states are not recorded";
  if (other === 0) return total === 1 ? "The one board is OK" : `All ${count(total)} boards are OK`;
  return `${count(other)} of ${plural(total, "board")} ${other === 1 ? "is" : "are"} not OK`;
}

/** A metric with a numerator and no denominator is a count; every other one is a share. */
function isCount(metric: QualityMetric): boolean {
  return metric.numerator !== null && metric.denominator === null;
}

export function metricName(name: string): string {
  const words = name
    .replaceAll("_", " ")
    .replace(/\burl\b/, "URL")
    .replace(/\bid\b/, "ID");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function metricValue(metric: QualityMetric): string {
  return isCount(metric) ? count(metric.value) : fineShare(metric.value);
}

export function metricCounts({ numerator, denominator }: QualityMetric): string {
  if (numerator === null) return DASH;
  return denominator === null ? count(numerator) : `${count(numerator)} of ${count(denominator)}`;
}

export function metricThreshold(metric: QualityMetric): string {
  if (metric.comparison === "informational") return "None: reported only";
  if (metric.threshold === null) return DASH;
  const bound = isCount(metric) ? count(metric.threshold) : fineShare(metric.threshold);
  return `${metric.comparison === "minimum" ? "At least" : "At most"} ${bound}`;
}

/** A reported-only figure is stored as passed, but there was nothing to pass. */
export function ruleResult({ comparison, passed, value }: QualityMetric): string {
  if (value === null) return "Not measured";
  if (comparison === "informational") return "Not a check";
  return passed ? "Passed" : "Failed";
}

const VERDICTS = { pass: "Pass", fail: "Fail", uncertain: "Uncertain", estimate: "Estimate only" };

export function verdictText({ verdict }: QualityMetric): string {
  return verdict === null ? "No verdict" : VERDICTS[verdict];
}

export function basisNote(basis: string | null): string {
  if (basis === "rules") {
    return "The thresholds decided the gate. A Bayesian verdict is advice and changes nothing.";
  }
  if (basis === "bayesian") {
    return "A Bayesian verdict decided each check that has one; the thresholds decided the rest.";
  }
  return "What decided the gate is not recorded.";
}

/** The lifecycle's event types, in the order a posting meets them. */
export const EVENTS: Record<string, { text: string; meaning: string }> = {
  discovered: { text: "New", meaning: "Seen for the first time." },
  changed: { text: "Changed", meaning: "Its content changed." },
  missing: { text: "Missing", meaning: "Not found in this run; not yet removed." },
  removed: { text: "Removed", meaning: "Not found for enough runs in a row." },
  reactivated: { text: "Reactivated", meaning: "Seen again after being missing or removed." },
  superseded: {
    text: "Superseded",
    meaning: "An older record replaced after a title or location edit.",
  },
};

export function lifecycleTitle(events: Record<string, number>): string {
  if (Object.keys(events).length === 0) return "No lifecycle events are recorded";
  return (
    `${count(events.discovered)} new and ${count(events.removed)} removed postings ` +
    "in the latest lifecycle run"
  );
}

export function runsTitle(runs: Pipeline["run_history"]): string {
  if (runs === null) return "How did recent runs go?";
  if (runs.length === 0) return "No run is listed";
  const passed = runs.filter((run) => run.conclusion === "success").length;
  return `${count(passed)} of ${plural(runs.length, "listed run")} passed`;
}

export function issuesTitle(issues: string[]): string {
  return issues.length === 0
    ? "The export recorded no issues"
    : `The export recorded ${plural(issues.length, "issue")}`;
}

