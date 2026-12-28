/* Generated from snapshot.schema.json by "npm run gen:types". Do not edit. */

/**
 * The whole of snapshot.json.
 */
export interface Snapshot {
  built_at: string;
  built_by: BuildInfo | null;
  employers: Employers | null;
  gold_generated_at: string | null;
  issues: string[];
  limits: {
    [k: string]: string[];
  };
  locations_pay: LocationsPay | null;
  overview: Overview | null;
  pipeline: Pipeline | null;
  project: Project | null;
  roles: Roles | null;
  schema_version: "1";
  skills: Skills | null;
  stale_after_hours: number;
}
/**
 * The run and commits that produced a snapshot.
 */
export interface BuildInfo {
  data_commit: string | null;
  jmip_commit: string | null;
  run_id: string;
  run_url: string;
}
/**
 * Who is hiring.
 */
export interface Employers {
  distinct_employers: number;
  employers: EmployerRow[];
}
/**
 * One market employer.
 */
export interface EmployerRow {
  employer: string;
  postings: number;
  remote: number;
  salary_listed: number;
  share: number;
}
/**
 * Where the roles are and what they pay.
 */
export interface LocationsPay {
  cities: CountShare[];
  currencies: CurrencyPay[];
  employer_pay: EmployerPay[];
  pay_disclosed_share: number;
  postings_with_salary: number;
  postings_without_salary: number;
  regions: CountShare[];
  workplace: CountShare[];
}
/**
 * One labelled group of postings.
 */
export interface CountShare {
  label: string;
  postings: number;
  share: number;
}
/**
 * Stated pay in one currency; currencies are never converted.
 */
export interface CurrencyPay {
  average: number;
  currency: string;
  maximum: number;
  median: number;
  minimum: number;
  postings: number;
}
/**
 * Stated USD pay of one employer.
 */
export interface EmployerPay {
  currency: "USD";
  employer: string;
  maximum: number;
  median: number;
  minimum: number;
  postings: number;
}
/**
 * Home figures.
 */
export interface Overview {
  distinct_skills: number;
  employers: number;
  lead: string;
  market_postings: number;
  pay_disclosed_share: number;
  remote_or_hybrid_share: number;
  usd_median_midpoint: number | null;
  usd_postings: number;
}
/**
 * Whether today's data is healthy.
 */
export interface Pipeline {
  board_counts: {
    [k: string]: number;
  };
  boards_to_watch: BoardWatch[];
  decision_basis: string | null;
  excluded_dead_board: number;
  excluded_inactive: number;
  excluded_watchlist: number;
  lifecycle_events: {
    [k: string]: number;
  };
  next_run_at: string | null;
  quality: QualityMetric[];
  quality_passed: boolean;
  reasons: string[];
  run_finished_at: string | null;
  run_history: RunSummary[] | null;
  run_started_at: string | null;
  stages: Stage[];
  status: "green" | "amber" | "red" | "unknown";
  targets_attempted: number;
  targets_failed: number;
  targets_succeeded: number;
}
/**
 * A board that is not collecting normally.
 */
export interface BoardWatch {
  state: "stale" | "suspicious" | "dead_candidate" | "dead";
  target: string;
}
/**
 * One quality gate metric.
 */
export interface QualityMetric {
  blocking: boolean;
  comparison: "minimum" | "maximum" | "informational";
  denominator: number | null;
  name: string;
  numerator: number | null;
  passed: boolean;
  threshold: number | null;
  value: number | null;
  verdict: "pass" | "fail" | "uncertain" | "estimate" | null;
}
/**
 * One earlier run of the collection workflow, as GitHub Actions reports it.
 */
export interface RunSummary {
  conclusion: "success" | "failure" | "cancelled" | "skipped" | "unknown";
  finished_at: string | null;
  run_id: string;
  started_at: string | null;
  url: string | null;
}
/**
 * One stage of the latest run.
 */
export interface Stage {
  detail: string;
  finished_at: string | null;
  name: string;
  status: "passed" | "failed" | "unknown";
}
/**
 * Where the work stands.
 */
export interface Project {
  items: ProjectItem[];
  labels_done: number | null;
  labels_target: number | null;
}
/**
 * One phase or part of the project (also an entry of `project_status` in config).
 */
export interface ProjectItem {
  date: string | null;
  name: string;
  note: string | null;
  progress: number | null;
  status: "done" | "in_progress" | "waiting" | "not_started";
}
/**
 * Which roles are hiring.
 */
export interface Roles {
  distinct_titles: number;
  families: CountShare[];
  seniority: CountShare[];
  titles: TitleRow[];
  unclassified: CountShare;
}
/**
 * One normalized title.
 */
export interface TitleRow {
  postings: number;
  share: number;
  title: string;
  variants: number;
}
/**
 * Which skills are in demand, and how sure the estimate is.
 */
export interface Skills {
  by_family: SkillByFamily[];
  categories: CountShare[];
  coverage_share: number;
  credible_level: number;
  distinct_skills: number;
  families: string[];
  market_postings: number;
  model_stage: string;
  model_version: string;
  top: SkillShare[];
}
/**
 * One skill's row of the heat table.
 */
export interface SkillByFamily {
  cells: FamilyCell[];
  skill: string;
}
/**
 * One skill within one role family.
 */
export interface FamilyCell {
  family: string;
  family_postings: number;
  interval: Interval;
  skill_postings: number;
}
/**
 * A posterior mean share and its credible interval.
 */
export interface Interval {
  high: number;
  low: number;
  mean: number;
}
/**
 * One skill's share of market postings.
 */
export interface SkillShare {
  categories: string[];
  explicit: number | null;
  inferred: number | null;
  interval: Interval | null;
  postings: number;
  share: number;
  skill: string;
}
