"use strict";

// Market dashboard: Market intelligence (Gold summaries) and Pipeline operations.
const state = { market: null, operations: null, view: "intelligence", marketView: "overview", operationsView: "overview" };
const elements = {};
const VIEW_NAMES = { intelligence: "Market intelligence", operations: "Pipeline operations" };

document.addEventListener("DOMContentLoaded", () => {
  ["freshnessLabel", "viewSwitch", "pageName", "intelligencePanel", "intelligenceTabs", "intelligenceContent", "intelligenceFreshness", "qualityBadge", "operationsPanel", "operationsTabs", "operationsContent", "operationsFreshness", "operationsBadge", "refreshOperations"].forEach((id) => { elements[id] = document.getElementById(id); });
  bindEvents();
  loadData();
});

function bindEvents() {
  elements.viewSwitch.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-view]");
    if (!button) return;
    state.view = button.dataset.view;
    elements.viewSwitch.querySelectorAll("button").forEach((item) => item.classList.toggle("active", item === button));
    setDashboardView();
    render();
  });
  elements.intelligenceTabs.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-intelligence-view]");
    if (!button) return;
    state.marketView = button.dataset.intelligenceView;
    elements.intelligenceTabs.querySelectorAll("button").forEach((item) => item.classList.toggle("active", item === button));
    renderMarketIntelligence();
  });
  elements.operationsTabs.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-operations-view]");
    if (!button) return;
    state.operationsView = button.dataset.operationsView;
    elements.operationsTabs.querySelectorAll("button").forEach((item) => item.classList.toggle("active", item === button));
    renderPipelineOperations();
  });
  elements.refreshOperations.addEventListener("click", () => refreshPipelineOperations());
}

async function loadJson(url) {
  try {
    const response = await fetch(url, { cache: "no-store" });
    return response.ok ? await response.json() : null;
  } catch (error) {
    return null;
  }
}

async function loadData() {
  const [market, operations] = await Promise.all([loadJson("/api/market-intelligence"), loadJson("/api/pipeline-operations")]);
  state.market = market;
  state.operations = operations;
  elements.freshnessLabel.textContent = market ? `Gold refreshed ${formatTimestamp(market.generated_at)}` : "Gold summaries unavailable";
  elements.intelligenceFreshness.textContent = market ? `Snapshot refreshed ${formatTimestamp(market.generated_at)}` : "Market summaries unavailable. Run scripts/build_gold.py.";
  elements.operationsFreshness.textContent = operations ? `Latest evidence ${formatTimestamp(operations.generated_at)}` : "Pipeline evidence unavailable. Run the pipeline first.";
  setDashboardView();
  render();
}

function setDashboardView() {
  const intelligence = state.view !== "operations";
  elements.intelligencePanel.hidden = !intelligence;
  elements.operationsPanel.hidden = intelligence;
  elements.pageName.textContent = VIEW_NAMES[state.view] || VIEW_NAMES.intelligence;
}

function render() {
  if (state.view === "operations") renderPipelineOperations(); else renderMarketIntelligence();
}

function renderMarketIntelligence() {
  if (!state.market) { elements.intelligenceContent.innerHTML = `<div class="intel-empty">Market summaries are unavailable</div>`; return; }
  const quality = state.market.summaries.data_quality;
  elements.qualityBadge.textContent = quality.passed ? `Quality passed / ${quality.valid_records} valid records` : `${quality.failed_metrics} quality checks failed`;
  elements.qualityBadge.classList.toggle("failed", !quality.passed);
  const renderers = { overview: renderMarketOverview, skills: renderSkillsView, roles: renderRolesView, employers: renderEmployersView, locations: renderLocationsView, compensation: renderCompensationView };
  elements.intelligenceContent.innerHTML = (renderers[state.marketView] || renderers.overview)();
}

function renderMarketOverview() {
  const { skills, titles, employers, locations, salaries, lifecycle, data_quality: quality } = state.market.summaries;
  const flexible = (locations.workplace_types || []).filter((item) => item.workplace_type === "remote" || item.workplace_type === "hybrid");
  return `<div class="intel-grid three">
    ${marketKpi("Postings analyzed", skills.records_analyzed, `${skills.excluded_inactive} inactive excluded`)}
    ${marketKpi("Distinct skills", skills.coverage.distinct_skills, `${formatPercent(skills.coverage.posting_share)} skill coverage`)}
    ${marketKpi("Remote or hybrid", flexible.reduce((total, item) => total + Number(item.posting_count || 0), 0), `${formatPercent(flexible.reduce((total, item) => total + Number(item.posting_share || 0), 0))} of postings`)}
    ${marketKpi("Employers", employers.distinct_employers, `${(lifecycle.current_counts || {}).active || 0} lifecycle-active postings`)}
    ${marketKpi("Distinct titles", titles.distinct_titles, `${titles.families.length} role families`)}
    ${marketKpi("Salary disclosed", salaries.coverage.postings_with_salary, `${formatPercent(salaries.coverage.posting_share)} of postings`)}
    <section class="intel-block">${intelHeading("Skills in demand", "Top 10 by posting count")}${rankingList(skills.skills, "skill", "posting_count", 10)}</section>
    <section class="intel-block">${intelHeading("Employer concentration", "Current active snapshot")}${rankingList(employers.employers, "employer", "posting_count", 10)}</section>
    <section class="intel-block">${intelHeading("Role demand", "Normalized titles")}${rankingList(titles.titles, "title", "posting_count", 10)}</section>
    <section class="intel-block">${intelHeading("Lifecycle activity", "Latest collection")}${rankingList(lifecycle.employer_activity, "employer", "events", 10)}</section>
    <section class="intel-block wide">${intelHeading("Data-quality gateway", quality.passed ? "All blocking checks passed" : "Review failed checks")}${qualityList(quality.metrics)}</section>
  </div>`;
}

function renderSkillsView() {
  const summary = state.market.summaries.skills;
  const bayes = summary.bayesian;
  const intervals = new Map((bayes?.skills || []).map((row) => [row.skill, row.interval]));
  const rows = (summary.skills || []).slice(0, 40).map((item) => `<tr><td><strong>${escapeHtml(item.skill)}</strong></td><td>${escapeHtml((item.categories || []).map(formatLabel).join(", ") || "Uncategorized")}</td><td class="number-cell">${number(item.posting_count)}</td><td class="number-cell">${formatPercent(item.posting_share)}</td><td class="number-cell">${intervalText(intervals.get(item.skill))}</td><td class="number-cell">${number(item.explicit_count)}</td><td class="number-cell">${number(item.inferred_count)}</td></tr>`).join("");
  return `<div class="intel-grid"><section class="intel-block">${intelHeading("Skill categories", "Share of analyzed postings")}${rankingList(summary.categories, "category", "posting_count", 10)}</section><section class="intel-block">${intelHeading("Coverage", "Canonical extraction signal")}<div class="coverage-pair"><div><strong>${number(summary.coverage.postings_with_skills)}</strong><span>Postings with skills / ${formatPercent(summary.coverage.posting_share)}</span></div><div><strong>${number(summary.coverage.distinct_skills)}</strong><span>Distinct normalized skills</span></div></div></section><section class="intel-block wide">${intelHeading("Top skills", "Explicit and inferred evidence")}${marketTable(["Skill", "Category", "Postings", "Share", `${Math.round((bayes?.credible_level || 0.9) * 100)}% interval`, "Explicit", "Inferred"], rows)}</section>${skillFamilyBlock(bayes)}</div>`;
}

function renderRolesView() {
  const summary = state.market.summaries.titles;
  const rows = (summary.titles || []).slice(0, 40).map((item) => `<tr><td><strong>${escapeHtml(item.title)}</strong></td><td class="number-cell">${number(item.posting_count)}</td><td class="number-cell">${formatPercent(item.posting_share)}</td><td class="number-cell">${number((item.raw_variants || []).length)}</td></tr>`).join("");
  return `<div class="intel-grid"><section class="intel-block">${intelHeading("Role families", "Normalized demand")}${rankingList(summary.families, "family", "posting_count", 12)}</section><section class="intel-block">${intelHeading("Seniority mix", "Current posting share")}${rankingList(summary.seniority, "level", "posting_count", 10)}</section><section class="intel-block wide">${intelHeading("Normalized titles", `${summary.distinct_titles} distinct titles`)}${marketTable(["Title", "Postings", "Share", "Variants"], rows)}</section></div>`;
}

function renderEmployersView() {
  const summary = state.market.summaries.employers;
  const rows = (summary.employers || []).map((item) => `<tr><td><strong>${escapeHtml(item.employer)}</strong></td><td class="number-cell">${number(item.posting_count)}</td><td class="number-cell">${formatPercent(item.posting_share)}</td><td class="number-cell">${number(item.remote_count)}</td><td class="number-cell">${number(item.salary_posting_count)}</td></tr>`).join("");
  return `<div class="intel-grid"><section class="intel-block">${intelHeading("Hiring volume", "Active posting count")}${rankingList(summary.employers, "employer", "posting_count", 12)}</section><section class="intel-block">${intelHeading("Remote roles", "Remote postings per employer")}${rankingList([...(summary.employers || [])].sort((a, b) => Number(b.remote_count || 0) - Number(a.remote_count || 0)), "employer", "remote_count", 12)}</section><section class="intel-block wide">${intelHeading("Employer comparison", `${summary.distinct_employers} employers`)}${marketTable(["Employer", "Postings", "Share", "Remote", "Salary listed"], rows)}</section></div>`;
}

function renderLocationsView() {
  const summary = state.market.summaries.locations;
  const rows = (summary.locations || []).slice(0, 40).map((item) => `<tr><td><strong>${escapeHtml(item.location)}</strong></td><td class="number-cell">${number(item.posting_count)}</td><td class="number-cell">${formatPercent(item.posting_share)}</td></tr>`).join("");
  return `<div class="intel-grid three"><section class="intel-block">${intelHeading("Workplace model", "Remote, hybrid, and onsite")}${rankingList(summary.workplace_types, "workplace_type", "posting_count", 10)}</section><section class="intel-block">${intelHeading("Regions", "Top normalized regions")}${rankingList(summary.regions, "region", "posting_count", 12)}</section><section class="intel-block">${intelHeading("Cities", "Top normalized cities")}${rankingList(summary.cities, "city", "posting_count", 12)}</section><section class="intel-block wide">${intelHeading("Raw location demand", `${summary.distinct_locations} distinct locations`)}${marketTable(["Location", "Postings", "Share"], rows)}</section></div>`;
}

function renderCompensationView() {
  const summary = state.market.summaries.salaries;
  const coverage = summary.coverage;
  const currencyRows = (summary.currencies || []).map((item) => `<tr><td><strong>${escapeHtml(item.currency)}</strong></td><td class="number-cell">${number(item.posting_count)}</td><td class="number-cell">${formatMoney(item.median_annual_midpoint, item.currency)}</td><td class="number-cell">${formatMoney(item.average_annual_midpoint, item.currency)}</td><td class="number-cell">${formatMoney(item.annual_minimum_observed, item.currency)}</td><td class="number-cell">${formatMoney(item.annual_maximum_observed, item.currency)}</td></tr>`).join("");
  const employerRows = (summary.employers || []).map((item) => `<tr><td><strong>${escapeHtml(item.employer)}</strong></td><td class="number-cell">${number(item.posting_count)}</td><td class="number-cell">${formatMoney(item.median_annual_midpoint, "USD")}</td><td class="number-cell">${formatMoney(item.average_annual_midpoint, "USD")}</td><td class="number-cell">${formatMoney(item.annual_minimum_observed, "USD")}</td><td class="number-cell">${formatMoney(item.annual_maximum_observed, "USD")}</td></tr>`).join("");
  return `<div class="intel-grid three">${marketKpi("Salary disclosed", coverage.postings_with_salary, formatPercent(coverage.posting_share))}${marketKpi("Not disclosed", coverage.postings_without_salary, "current postings")}${marketKpi("Currencies", (summary.currencies || []).length, "annualized values")}<section class="intel-block wide">${intelHeading("Compensation by currency", "Annualized midpoint and observed range")}${marketTable(["Currency", "Postings", "Median", "Average", "Minimum", "Maximum"], currencyRows)}</section><section class="intel-block wide">${intelHeading("Employer compensation", "Available disclosures only")}${employerRows ? marketTable(["Employer", "Postings", "Median", "Average", "Minimum", "Maximum"], employerRows) : `<div class="intel-empty">No employer compensation summaries available</div>`}</section></div>`;
}

function marketKpi(label, value, detail) { const displayValue = typeof value === "number" ? number(value) : String(value ?? "0"); return `<div class="intel-kpi"><span>${escapeHtml(label)}</span><strong>${escapeHtml(displayValue)}</strong><small>${escapeHtml(detail)}</small></div>`; }
// Phase 8 B1: shrunk skill shares by role family, with credible intervals.
function skillFamilyBlock(bayes) {
  if (!bayes || !(bayes.families || []).length) return "";
  const families = bayes.families.slice(0, 5);
  const level = Math.round((bayes.credible_level || 0.9) * 100);
  const rows = (bayes.skills || []).slice(0, 12).map((row) => `<tr><td><strong>${escapeHtml(row.skill)}</strong></td>${families.map((family) => { const cell = row.by_family?.[family.family]; return cell ? `<td class="number-cell" title="Raw ${formatPercent(cell.raw_share)} (${number(cell.count)} of ${number(family.postings)}); ${level}% interval ${intervalText(cell)}">${formatPercent(cell.mean)}<small class="job-meta"> ${intervalText(cell)}</small></td>` : `<td class="number-cell">–</td>`; }).join("")}</tr>`).join("");
  return `<section class="intel-block wide">${intelHeading("Skill demand by role family", `Bayesian estimate with ${level}% interval; small families borrow strength from the rest`)}${marketTable(["Skill", ...families.map((family) => `${formatLabel(family.family)} (${number(family.postings)})`)], rows)}</section>`;
}

function intervalText(interval) { return interval ? `${formatPercent(interval.low)}–${formatPercent(interval.high)}` : "–"; }

function intelHeading(title, detail) { return `<div class="intel-heading"><h2>${escapeHtml(title)}</h2><span>${escapeHtml(detail)}</span></div>`; }
function rankingList(items, labelKey, valueKey, limit = 10, formatter = number) {
  const selected = (items || []).slice(0, limit); const maximum = Math.max(...selected.map((item) => Number(item[valueKey] || 0)), 1);
  return `<div class="ranking-list">${selected.map((item) => `<div class="ranking-row"><span class="ranking-label" title="${escapeHtml(formatLabel(item[labelKey]))}">${escapeHtml(formatLabel(item[labelKey]))}</span><span class="ranking-track"><span class="ranking-fill" style="--bar-value:${Math.max(2, Number(item[valueKey] || 0) / maximum * 100)}%"></span></span><span class="ranking-value">${escapeHtml(formatter(item[valueKey]))}</span></div>`).join("")}</div>`;
}
// Headers take the alignment of their column: numeric cells (and their headers) align right.
function marketTable(headers, rows) {
  const firstRow = (rows.match(/<tr[^>]*>([\s\S]*?)<\/tr>/) || [])[1] || "";
  const numeric = (firstRow.match(/<td[^>]*>/g) || []).map((cell) => /number-cell/.test(cell));
  return `<div class="intel-table-shell"><table class="intel-table"><thead><tr>${headers.map((header, index) => `<th${numeric[index] ? ' class="number-cell"' : ""}>${escapeHtml(header)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>`;
}
function qualityList(metrics) { return `<div class="quality-list">${(metrics || []).map((item) => `<div class="quality-row"><span>${escapeHtml(formatLabel(item.name))}</span><span class="${item.passed ? "quality-pass" : "quality-fail"}">${item.passed ? "Passed" : "Failed"} / ${escapeHtml(formatMetricValue(item.value))}</span></div>`).join("")}</div>`; }
function formatMetricValue(value) { return Number(value) <= 1 ? formatPercent(value) : number(value); }

async function refreshPipelineOperations(silent = false) {
  const button = elements.refreshOperations;
  if (!silent) { button.disabled = true; button.classList.add("refresh-spin"); elements.operationsFreshness.textContent = "Refreshing operational status"; }
  try {
    const response = await fetch("/api/pipeline-operations", { cache: "no-store" });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Operational status could not be refreshed");
    state.operations = result;
    elements.operationsFreshness.textContent = `Latest evidence ${formatTimestamp(result.generated_at)}`;
    renderPipelineOperations();
  } catch (error) {
    elements.operationsFreshness.textContent = error.message;
    elements.operationsContent.innerHTML = `<div class="ops-status-line failed"><div><strong>Refresh failed</strong><span>${escapeHtml(error.message)}</span></div></div>`;
  } finally {
    if (!silent) { button.disabled = false; button.classList.remove("refresh-spin"); }
  }
}

function renderPipelineOperations() {
  if (!state.operations) { elements.operationsContent.innerHTML = `<div class="intel-empty">Operational summaries are unavailable</div>`; return; }
  const operations = state.operations;
  elements.operationsBadge.textContent = operations.status === "healthy" ? "Pipeline healthy" : operations.status === "stale" ? "Evidence stale" : "Attention required";
  elements.operationsBadge.classList.toggle("failed", operations.status === "failed");
  elements.operationsBadge.classList.toggle("stale", operations.status === "stale");
  const renderers = { overview: renderOperationsOverview, collection: renderCollectionOperations, quality: renderQualityOperations, lifecycle: renderLifecycleOperations, outputs: renderGoldOperations };
  elements.operationsContent.innerHTML = (renderers[state.operationsView] || renderers.overview)();
}

function renderOperationsOverview() {
  const { collection, quality, lifecycle, gold, status } = state.operations;
  const eventTotal = Object.values(lifecycle.event_counts || {}).reduce((total, value) => total + Number(value || 0), 0);
  const statusCopy = status === "healthy" ? "The latest collection, lifecycle, Gold build, and quality gateway completed without recorded failures." : status === "stale" ? "The latest persisted outputs passed, but one or more stages are older than the 36-hour freshness target." : "One or more pipeline stages require review. Open the focused monitoring views for details.";
  const freshness = state.operations.freshness || {};
  const stages = [
    ["Collection", operationStageStatus(!collection.targets_failed, freshness.collection), `${number(collection.postings_extracted)} postings extracted across ${number(collection.targets_attempted)} targets`, collection.finished_at, freshness.collection],
    ["Silver validation", operationStageStatus(!quality.invalid_records, freshness.quality), `${number(quality.valid_records)} valid / ${number(quality.invalid_records)} invalid records`, quality.generated_at, freshness.quality],
    ["Lifecycle", operationStageStatus(!(lifecycle.failures || []).length, freshness.lifecycle), `${number(lifecycle.tracked_postings)} tracked / ${number(eventTotal)} latest events`, lifecycle.observed_at, freshness.lifecycle],
    ["Gold build", operationStageStatus(!(gold.failures || []).length, freshness.gold), `${number(gold.records_analyzed)} analyzed / ${number(Object.keys(gold.datasets || {}).length)} datasets`, gold.generated_at, freshness.gold],
    ["Quality gateway", operationStageStatus(quality.passed, freshness.quality), `${number((quality.metrics || []).filter((item) => item.passed).length)} of ${number((quality.metrics || []).length)} checks passed`, quality.generated_at, freshness.quality],
  ];
  const alertCount = Number(collection.targets_failed || 0) + Number(collection.search_failures || 0) + Number(collection.posting_failures || 0) + Number(quality.failed_metrics || 0) + (lifecycle.failures || []).length + (gold.failures || []).length;
  return `<div class="intel-grid three">
    <section class="ops-status-line ${status === "failed" ? "failed" : status === "stale" ? "stale" : ""} wide"><div><strong>${status === "healthy" ? "Latest pipeline evidence is healthy" : status === "stale" ? "Pipeline evidence is stale" : "Pipeline attention required"}</strong><span>${escapeHtml(statusCopy)}</span></div></section>
    ${marketKpi("Run duration", formatDuration(collection.started_at, collection.finished_at), `${number(collection.search_attempts)} search attempts`)}
    ${marketKpi("References discovered", collection.references_discovered, `${number(collection.references_selected)} selected`)}
    ${marketKpi("Unique postings", collection.unique_postings, `${number(collection.raw_records_saved)} new raw snapshots`)}
    ${marketKpi("Valid Silver records", quality.valid_records, `${number(quality.invalid_records)} invalid`)}
    ${marketKpi("Lifecycle tracked", lifecycle.tracked_postings, `${number(eventTotal)} latest events`)}
    ${marketKpi("Operational alerts", alertCount, alertCount ? "Review failed stages" : "No recorded failures")}
    <section class="intel-block wide">${intelHeading("Stage status", "Latest persisted evidence")}<div class="ops-stage-list">${stages.map(([name, stageStatus, detail, timestamp, stageFreshness]) => stageRow(name, stageStatus, detail, timestamp, stageFreshness)).join("")}</div></section>
    <section class="intel-block">${intelHeading("Collection run", collection.profile_name || "Collection profile")}${opsMeta([["Run ID", collection.run_id], ["Queries", (collection.query_names || []).join(", ")], ["Per-target limit", collection.per_target_limit], ["Failure rate", formatPercent(collection.extraction_failure_rate)]])}</section>
    <section class="intel-block">${intelHeading("Gold build", "Latest build")}${opsMeta([["Run ID", gold.run_id], ["Input fingerprint", gold.input_fingerprint], ["Silver records", gold.silver_records_found], ["Inactive excluded", gold.excluded_inactive]])}</section>
  </div>`;
}

function operationStageStatus(passed, freshness) { if (!passed) return "failed"; return freshness?.status === "fresh" ? "passed" : "stale"; }

function renderCollectionOperations() {
  const collection = state.operations.collection;
  const rows = (collection.targets || []).map((target) => `<tr><td><strong>${escapeHtml(target.target || "Unknown")}</strong><span class="job-meta">${escapeHtml(formatLabel(target.source))}</span></td><td>${targetBadge(target)}</td><td class="number-cell">${number(target.references_discovered)}</td><td class="number-cell">${number(target.references_selected)}</td><td class="number-cell">${number(target.postings_extracted)}</td><td class="number-cell">${number(target.raw_records_saved)}</td><td class="number-cell">${number(target.posting_failures)}</td><td>${escapeHtml(target.error || "None")}</td></tr>`).join("");
  return `<div class="intel-grid"><section class="intel-block">${intelHeading("Run details", formatTimestamp(collection.finished_at))}${opsMeta([["Run ID", collection.run_id], ["Profile", collection.profile_name], ["Duration", formatDuration(collection.started_at, collection.finished_at)], ["Target limit", collection.per_target_limit], ["Search attempts", collection.search_attempts], ["Search failures", collection.search_failures]])}</section><section class="intel-block">${intelHeading("Query profile", `${number((collection.query_names || []).length)} configured searches`)}<div class="chip-list">${(collection.query_names || []).map((query) => `<span class="skill-chip">${escapeHtml(formatLabel(query))}</span>`).join("")}</div></section>${boardHealthBlock(state.operations.board_states)}<section class="intel-block wide">${intelHeading("Extractor targets", `${number(collection.targets_succeeded)} succeeded / ${number(collection.targets_failed)} failed`)}${marketTable(["Target", "Status", "Discovered", "Selected", "Extracted", "Raw saved", "Failures", "Error"], rows)}</section></div>`;
}

// Dead-board rule: per-target board states from the GitHub and laptop run summaries.
const BOARD_STATE_LABELS = { ok: "OK", stale: "Stale", suspicious: "Suspicious", dead_candidate: "Dead candidate", dead: "Dead" };
function boardHealthBlock(boardStates) {
  const states = boardStates || {};
  const counts = states.counts || {};
  const targets = states.targets || {};
  const names = (items) => (items || []).length ? `<div class="chip-list">${items.map((name) => `<span class="skill-chip">${escapeHtml(name)}</span>`).join("")}</div>` : `<span class="job-meta">None</span>`;
  const lists = [["Awaiting confirmation", states.awaiting_confirmation, "dead candidates; confirm with dead_since in config"], ["Stale", targets.stale, "failed or found 0 postings on several runs in a row"], ["Suspicious", targets.suspicious, "answers, but with 0 postings for days on end"], ["Dead", targets.dead, "confirmed; out of the feed and market statistics"], ["Revived", states.revived, "answered with postings again after being dead or a dead candidate"]];
  return `<section class="intel-block wide">${intelHeading("Board health", "Latest GitHub and laptop runs")}${opsMeta(Object.entries(BOARD_STATE_LABELS).map(([key, label]) => [label, number(counts[key])]))}${marketTable(["List", "Boards", "Meaning"], lists.map(([label, items, detail]) => `<tr><td><strong>${escapeHtml(label)}</strong></td><td>${names(items)}</td><td>${escapeHtml(detail)}</td></tr>`).join(""))}</section>`;
}

function renderQualityOperations() {
  const quality = state.operations.quality;
  const bayes = quality.bayesian;
  const bayesChecks = new Map((bayes?.checks || []).map((check) => [check.name, check]));
  const rows = (quality.metrics || []).map((metric) => `<tr><td><strong>${escapeHtml(formatLabel(metric.name))}</strong><span class="job-meta">${metric.blocking ? "Blocking" : "Advisory"}</span></td><td>${opsBadge(metric.passed ? "Passed" : "Failed", metric.passed ? "" : "failed")}</td><td class="number-cell">${escapeHtml(formatQualityValue(metric.value, metric))}</td><td class="number-cell">${escapeHtml(formatLabel(metric.comparison))} ${escapeHtml(formatQualityValue(metric.threshold, metric))}</td><td class="number-cell">${metric.available ? "Yes" : "No"}</td><td>${bayesianCell(bayesChecks.get(metric.name), metric, Boolean(bayes))}</td></tr>`).join("");
  const failed = quality.failed_metrics || [];
  return `<div class="intel-grid"><section class="ops-status-line ${quality.passed ? "" : "failed"} wide"><div><strong>${quality.passed ? "Quality gateway passed" : `${number(failed.length)} blocking checks failed`}</strong><span>${number(quality.valid_records)} valid records, ${number(quality.invalid_records)} invalid records, generated ${escapeHtml(formatTimestamp(quality.generated_at))}.</span></div></section><section class="intel-block wide">${intelHeading("Quality metrics", `${number((quality.metrics || []).length)} evaluated checks`)}${marketTable(["Metric", "Status", "Current", "Threshold", "Available", "Bayesian (B1)"], rows)}</section>${bayesianEmployerBlock(bayes)}</div>`;
}

function renderLifecycleOperations() {
  const lifecycle = state.operations.lifecycle;
  const counts = lifecycle.current_counts || {};
  const eventCounts = lifecycle.event_counts || {};
  const rows = (lifecycle.events || []).slice(0, 75).map((event) => `<tr><td>${opsBadge(formatLabel(event.event_type), event.event_type === "missing" || event.event_type === "removed" ? "warning" : "")}</td><td><strong>${escapeHtml(event.title || "Unknown")}</strong><span class="job-meta">${escapeHtml(event.employer || "Unknown employer")}</span></td><td>${escapeHtml(event.target_name || "Unknown")}</td><td>${escapeHtml(formatLabel(event.previous_status || "new"))} -> ${escapeHtml(formatLabel(event.current_status))}</td><td>${escapeHtml(formatTimestamp(event.detected_at))}</td></tr>`).join("");
  return `<div class="intel-grid three">${marketKpi("Active", counts.active, "currently observed")}${marketKpi("Missing", counts.missing, "awaiting removal threshold")}${marketKpi("Removed", counts.removed, "confirmed unavailable")}<section class="intel-block">${intelHeading("Latest transitions", "Event counts")}${rankingList(Object.entries(eventCounts).map(([event_type, count]) => ({ event_type, count })), "event_type", "count", 10)}</section><section class="intel-block">${intelHeading("Employer activity", "Latest lifecycle run")}${rankingList(lifecycle.employer_activity || [], "employer", "events", 12)}</section><section class="intel-block wide">${intelHeading("Recent lifecycle events", `${number((lifecycle.events || []).length)} transitions`)}${rows ? marketTable(["Event", "Posting", "Target", "Transition", "Detected"], rows) : `<div class="intel-empty">No lifecycle transitions in the latest run</div>`}</section></div>`;
}

function renderGoldOperations() {
  const gold = state.operations.gold;
  const rows = Object.entries(gold.datasets || {}).map(([name, dataset]) => `<tr><td><strong>${escapeHtml(formatLabel(name))}</strong></td><td>${escapeHtml(dataset.key || "Unknown")}</td><td>${escapeHtml(dataset.path || "Unknown")}</td><td>${opsBadge("Available")}</td></tr>`).join("");
  return `<div class="intel-grid"><section class="intel-block">${intelHeading("Build provenance", formatTimestamp(gold.generated_at))}${opsMeta([["Run ID", gold.run_id], ["Input fingerprint", gold.input_fingerprint], ["Records analyzed", gold.records_analyzed]])}</section><section class="intel-block">${intelHeading("Build exclusions", "Canonical validation")}${opsMeta([["Silver records found", gold.silver_records_found], ["Inactive excluded", gold.excluded_inactive], ["Invalid Silver", gold.invalid_silver_records], ["Build failures", (gold.failures || []).length]])}</section><section class="intel-block wide">${intelHeading("Published Gold datasets", `${number(Object.keys(gold.datasets || {}).length)} outputs`)}${marketTable(["Dataset", "Storage key", "Relative path", "Status"], rows)}</section></div>`;
}

function stageRow(name, status, detail, timestamp, freshness) { const age = freshness?.age_hours == null ? "age unavailable" : `${number(freshness.age_hours)}h old`; return `<div class="ops-stage"><span class="stage-indicator ${status}"></span><strong>${escapeHtml(name)}${status === "stale" ? `<small>${escapeHtml(age)}</small>` : ""}</strong><span>${escapeHtml(detail)}</span><time>${escapeHtml(formatTimestamp(timestamp))}</time></div>`; }
// Phase 8 B1: probability that each rate truly meets its threshold.
function bayesianCell(check, metric, hasBayes = true) {
  if (!hasBayes) return `<span class="job-meta">Not in this report</span>`;
  if (!check) return `<span class="job-meta">${metric?.name === "minimum_records" ? "Not modeled: a count, not a rate" : "–"}</span>`;
  if (check.verdict === "estimate") return `${opsBadge("Estimate", "neutral")}<span class="job-meta"> ${formatPercent(check.posterior.mean)} · ${intervalText(check.posterior)}</span>`;
  const style = check.verdict === "fail" ? "failed" : check.verdict === "uncertain" ? "warning" : "";
  const detail = check.probability_meets === null || check.probability_meets === undefined ? "all-or-nothing rule" : `P(meets) ${formatPercent(check.probability_meets)}`;
  return `${opsBadge(formatLabel(check.verdict), style)}<span class="job-meta"> ${escapeHtml(detail)} · ${intervalText(check.posterior)}</span>`;
}

function bayesianEmployerBlock(bayes) {
  if (!bayes) return `<section class="intel-block wide">${intelHeading("Bayesian quality checks (B1)", "Not available yet")}<div class="intel-empty">This quality report was generated before the Bayesian checks existed. They appear after the next collection run, or now if you run scripts\\check_data_quality.py.</div></section>`;
  const rows = (bayes.checks || []).filter((check) => check.comparison !== "informational").flatMap((check) => (check.by_employer?.rows || []).filter((row) => row.verdict !== "pass").slice(0, 5).map((row) => `<tr><td><strong>${escapeHtml(formatLabel(check.name))}</strong></td><td>${escapeHtml(row.employer)}</td><td class="number-cell">${number(row.successes)} / ${number(row.trials)}</td><td class="number-cell">${formatPercent(row.posterior.mean)} <small class="job-meta">${intervalText(row.posterior)}</small></td><td>${opsBadge(formatLabel(row.verdict), row.verdict === "fail" ? "failed" : "warning")}</td></tr>`)).join("");
  const mode = bayes.mode === "enforce" ? "Bayesian verdicts decide coverage checks" : "Advisory: rule thresholds still decide pass or fail";
  return `<section class="intel-block wide">${intelHeading("Employers below threshold (Bayesian)", mode)}${rows ? marketTable(["Check", "Employer", "Postings", "Estimated rate", "Verdict"], rows) : `<div class="intel-empty">No employer is likely or possibly below a threshold</div>`}</section>`;
}

function targetBadge(target) { if (target.succeeded) return opsBadge("Passed"); if (String(target.outcome || "").startsWith("skipped")) return opsBadge("Skipped", "neutral"); return opsBadge("Failed", "failed"); }
function opsBadge(label, style = "") { return `<span class="ops-badge ${style}">${escapeHtml(label)}</span>`; }
function opsMeta(items) { return `<div class="ops-meta">${items.map(([label, value]) => `<div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value ?? "Not available")}</strong></div>`).join("")}</div>`; }
function formatDuration(start, end) { const seconds = Math.max(0, (new Date(end) - new Date(start)) / 1000); if (!Number.isFinite(seconds)) return "Unknown"; if (seconds < 60) return `${Math.round(seconds)} sec`; const minutes = Math.floor(seconds / 60); const remainder = Math.round(seconds % 60); return `${minutes}m ${remainder}s`; }
function formatQualityValue(value, metric) { return metric.denominator != null || Number(metric.threshold) <= 1 ? formatPercent(value) : number(value); }

function formatLabel(value) { return String(value || "unknown").replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase()); }
function number(value) { return Number(value || 0).toLocaleString("en-US", { maximumFractionDigits: 1 }); }
function formatPercent(value) { return `${(Number(value || 0) * 100).toFixed(1)}%`; }
function formatMoney(value, currency = "USD") { return new Intl.NumberFormat("en-US", { style: "currency", currency, maximumFractionDigits: 0 }).format(Number(value || 0)); }
function formatTimestamp(value) { return value ? new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(new Date(value)) : "Unknown"; }
function escapeHtml(value) { return String(value ?? "").replace(/[&<>'"]/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[character]); }
