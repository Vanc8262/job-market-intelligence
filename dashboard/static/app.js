"use strict";

// Market dashboard: Market intelligence (Gold summaries) and Pipeline operations.
const state = { market: null, operations: null, view: "intelligence", marketView: "overview", operationsView: "overview", labels: { data: null, loading: false, stale: false, error: null, saving: false, session: [], notice: null } };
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
    state.labels.notice = null;
    if (state.operationsView === "labels") state.labels.stale = true;
    elements.operationsTabs.querySelectorAll("button").forEach((item) => item.classList.toggle("active", item === button));
    renderPipelineOperations();
  });
  elements.refreshOperations.addEventListener("click", () => {
    if (state.view === "operations" && state.operationsView === "labels") { if (!state.labels.loading) loadLabels(); return; }
    refreshPipelineOperations();
  });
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
  if (state.operationsView === "labels") {
    elements.operationsContent.classList.add("labels-mode");
    if ((!state.labels.data || state.labels.stale) && !state.labels.loading) loadLabels();
    renderLabelsView();
    return;
  }
  elements.operationsContent.classList.remove("labels-mode");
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

// Part E: posting labels. Posting text is only ever set through DOM nodes and textContent.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.entries(props).forEach(([key, value]) => {
    if (value === null || value === undefined || value === false) return;
    if (key === "class") node.className = value; else if (key === "text") node.textContent = value; else if (key in node && key !== "list") node[key] = value; else node.setAttribute(key, value);
  });
  children.flat().forEach((child) => { if (child !== null && child !== undefined && child !== false) node.append(child); });
  return node;
}

async function labelsRequest(url, method = "GET", body = null) {
  const options = { method, cache: "no-store" };
  if (body) { options.headers = { "Content-Type": "application/json" }; options.body = JSON.stringify(body); }
  let response;
  try { response = await fetch(url, options); } catch (error) { throw new Error("The dashboard server could not be reached"); }
  let payload = null;
  try { payload = await response.json(); } catch (error) { payload = null; }
  if (!response.ok) throw new Error((payload && payload.error) || `The request failed (${response.status})`);
  return payload;
}

async function loadLabels() {
  state.labels.loading = true;
  try {
    state.labels.data = await labelsRequest("/api/posting-labels");
    state.labels.error = null;
    if (state.labels.notice && state.labels.notice.error) state.labels.notice = null;
  } catch (error) {
    state.labels.error = error.message;
    if (state.labels.data) state.labels.notice = { error: true, text: `Labels could not be reloaded: ${error.message}` };
  }
  state.labels.loading = false;
  state.labels.stale = false;
  if (state.view === "operations" && state.operationsView === "labels") renderLabelsView();
}

async function submitLabel(form, head) {
  const labels = state.labels;
  const answers = readLabelForm(form, head);
  if (typeof answers === "string") { labels.notice = { error: true, text: answers }; renderLabelsView(); return; }
  labels.saving = true;
  try {
    labels.data = await labelsRequest("/api/posting-labels", "POST", { job_id: head.job_id, ...answers });
    labels.session.push(head.job_id);
    labels.notice = { error: false, text: "Label saved" };
  } catch (error) {
    labels.notice = { error: true, text: error.message };
  }
  labels.saving = false;
  renderLabelsView();
}

async function undoLabel() {
  const labels = state.labels;
  const jobId = labels.session[labels.session.length - 1];
  if (!jobId) return;
  labels.saving = true;
  try {
    labels.data = await labelsRequest("/api/posting-labels/withdraw", "POST", { job_id: jobId });
    labels.session.pop();
    labels.notice = { error: false, text: "Last label withdrawn" };
  } catch (error) {
    labels.notice = { error: true, text: error.message };
  }
  labels.saving = false;
  renderLabelsView();
}

function readLabelForm(form, head) {
  const choice = (name) => { const input = form.querySelector(`input[name="${name}"]:checked`); return input ? input.value : null; };
  const family = choice("family");
  const seniority = choice("seniority");
  const country = choice("country");
  if (!family || !seniority || !country) return "Answer the family, seniority and country questions before saving.";
  const answers = { family_correct: family === "correct", seniority, country_correct: country === "correct" };
  if (family === "wrong") {
    answers.correct_family = form.elements.correct_family.value;
    if (!answers.correct_family) return "Pick the correct family.";
  }
  if (seniority === "wrong") {
    answers.correct_seniority = form.elements.correct_seniority.value;
    if (!answers.correct_seniority) return "Pick the correct seniority, or none.";
  }
  if (country === "wrong") {
    answers.correct_country = form.elements.correct_country.value.trim();
    if (!answers.correct_country) return "Type the correct country.";
  }
  answers.wrong_skills = [...form.querySelectorAll('input[name="wrong_skill"]:checked')].map((input) => input.value);
  answers.missed_skills = form.elements.missed_skills.value.split(",").map((item) => item.trim()).filter(Boolean);
  const note = form.elements.note.value.trim();
  if (note) answers.note = note;
  return answers;
}

function renderLabelsView() {
  const labels = state.labels;
  const root = elements.operationsContent;
  if (!labels.data) {
    root.replaceChildren(el("div", { class: labels.error ? "ops-status-line failed" : "intel-empty" }, labels.error ? el("div", {}, el("strong", { text: "Labels unavailable" }), el("span", { text: labels.error })) : "Loading posting labels"));
    return;
  }
  const data = labels.data;
  const shownId = data.queue.next ? data.queue.next.job_id : null;
  if (labels.shownJobId !== shownId && labels.notice && labels.notice.error) labels.notice = null;
  labels.shownJobId = shownId;
  root.replaceChildren(el("div", { class: "intel-grid labels-grid" }, labelsProgress(data), labelsCard(data), labelsScorecard(data.scorecard, data)));
}

function labelsHeading(title, detail) { return el("div", { class: "intel-heading" }, el("h2", { text: title }), el("span", { text: detail })); }
function labelsTable(headers, rows, numericFrom = 1) {
  const head = el("tr", {}, headers.map((header, index) => el("th", { class: index >= numericFrom ? "number-cell" : "", text: header })));
  const body = rows.map((row) => el("tr", {}, row.map((cell, index) => el("td", { class: index >= numericFrom ? "number-cell" : "" }, cell))));
  return el("div", { class: "intel-table-shell" }, el("table", { class: "intel-table" }, el("thead", {}, head), el("tbody", {}, body)));
}
function rateText(rate, key = "agree") {
  if (!rate) return "–";
  if (rate.mean === undefined || rate.mean === null) return `${number(rate[key])} of ${number(rate.total)}`;
  return `${formatPercent(rate.mean)}`;
}
function rateInterval(rate) { return rate && rate.low !== undefined && rate.high !== undefined ? `${formatPercent(rate.low)}–${formatPercent(rate.high)}` : "n/a"; }

function labelsProgress(data) {
  const queue = data.queue;
  const percent = queue.target ? Math.min(100, (queue.labeled / queue.target) * 100) : 0;
  const rows = (queue.groups || []).map((group) => [formatLabel(group.family), formatLabel(group.source), number(group.labeled), number(group.target), number(group.population)]);
  const bar = el("span", { class: "labels-bar" }, el("span", { class: "labels-bar-fill" }));
  bar.firstChild.style.width = `${percent}%`;
  return el("section", { class: "intel-block wide" },
    labelsHeading("Labeling progress", queue.complete ? "Every stratum has reached its target" : `Seed ${queue.seed}, ${queue.target_per_group} per stratum`),
    el("div", { class: "labels-progress" }, el("strong", { text: `${number(queue.labeled)} of ${number(queue.target)}` }), el("span", { text: "labels toward the stratum targets" }), bar),
    el("div", { class: "ops-meta" },
      el("div", {}, el("span", { text: "Label log" }), el("strong", { text: `${data.log.path} (${number(data.log.lines)} lines)` })),
      el("div", {}, el("span", { text: "Label config" }), el("strong", { text: `version ${data.config_version}` })),
      el("div", {}, el("span", { text: "Unreadable Silver files" }), el("strong", { text: number(data.invalid_silver) }))),
    rows.length ? el("div", { class: "labels-strata" }, labelsTable(["Family", "Source", "Labeled", "Target", "Population"], rows, 2)) : el("div", { class: "intel-empty", text: "No postings to label yet" }));
}

function choiceRow(name, value, text, checked = false, onChange = null) {
  const input = el("input", { type: "radio", name, value, checked });
  if (onChange) input.addEventListener("change", onChange);
  return el("label", { class: "choice" }, input, el("span", { text }));
}
function selectBox(name, placeholder, options) {
  const select = el("select", { name, "aria-label": placeholder }, el("option", { value: "", text: placeholder }), options.map(([value, text]) => el("option", { value, text })));
  return select;
}
function question(title, predicted, ...body) {
  return el("fieldset", { class: "label-question" }, el("legend", { text: title }), el("div", { class: "label-model" }, el("span", { text: "Model says" }), el("strong", { text: predicted })), ...body);
}
function revealWhen(form, name, value, target) {
  const sync = () => { const input = form.querySelector(`input[name="${name}"]:checked`); target.hidden = !(input && input.value === value); };
  form.addEventListener("change", sync);
  sync();
}

function labelsCard(data) {
  const labels = state.labels;
  const head = data.queue.next;
  const notice = labels.notice ? el("div", { class: `labels-notice${labels.notice.error ? " error" : ""}`, role: labels.notice.error ? "alert" : "status", text: labels.notice.text }) : null;
  const undo = el("button", { type: "button", class: "labels-secondary", text: `Undo last${labels.session.length ? ` (${labels.session.length} this session)` : ""}`, disabled: labels.saving || !labels.session.length });
  undo.addEventListener("click", undoLabel);
  if (!head) {
    return el("section", { class: "intel-block wide" }, labelsHeading("Next posting", data.queue.complete ? "Queue complete" : "Nothing to label"), el("div", { class: "intel-empty", text: data.queue.complete ? "Every stratum has reached its target. Raise target_per_group in config/labels.yaml to label more." : "No labelable postings in Silver. Run the pipeline first." }), notice, el("div", { class: "labels-actions" }, undo));
  }
  const form = el("form", { class: "label-form", autocomplete: "off" });
  const safeUrl = typeof head.url === "string" && /^https?:\/\//i.test(head.url);
  const link = safeUrl ? el("a", { href: head.url, target: "_blank", text: head.title }) : el("span", { text: head.title });
  if (safeUrl) link.rel = "noopener noreferrer";
  const wrongFamily = el("div", { class: "label-detail" }, selectBox("correct_family", "Pick the right family", data.families.map((family) => [family, formatLabel(family)])));
  const wrongSeniority = el("div", { class: "label-detail" }, selectBox("correct_seniority", "Pick the right level", [...data.seniority_levels, data.no_seniority_value].map((level) => [level, level === data.no_seniority_value ? "None (no level stated)" : formatLabel(level)])));
  const wrongCountry = el("div", { class: "label-detail" }, el("input", { type: "text", name: "correct_country", placeholder: "Correct country", maxLength: 80, "aria-label": "Correct country" }));
  const skills = head.predicted_skills.length
    ? el("div", { class: "label-skills" }, head.predicted_skills.map((skill) => el("label", { class: "choice skill-check" }, el("input", { type: "checkbox", name: "wrong_skill", value: skill }), el("span", { text: skill }), el("small", { text: "not asked for" }))))
    : el("p", { class: "job-meta", text: "The model found no skills in this posting." });
  const save = el("button", { type: "submit", class: "labels-primary", text: labels.saving ? "Saving" : "Save label", disabled: labels.saving });
  form.append(...[
    question("1. Role family", head.predicted_family ? formatLabel(head.predicted_family) : "none",
      el("div", { class: "choices" }, choiceRow("family", "correct", "Correct"), choiceRow("family", "wrong", "Wrong")), wrongFamily),
    question("2. Seniority", head.predicted_seniority ? formatLabel(head.predicted_seniority) : "none",
      el("div", { class: "choices" }, choiceRow("seniority", "correct", "Correct"), choiceRow("seniority", "wrong", "Wrong"), choiceRow("seniority", "unclear", "Can't tell")), wrongSeniority),
    question("3. Skills", `${head.predicted_skills.length} predicted`, skills, el("label", { class: "label-text" }, el("span", { text: "Skills the model missed (comma separated)" }), el("input", { type: "text", name: "missed_skills", maxLength: 300, placeholder: "e.g. Airflow, dbt" }))),
    question("4. Country", head.predicted_country || "none",
      el("div", { class: "choices" }, choiceRow("country", "correct", "Correct"), choiceRow("country", "wrong", "Wrong")), wrongCountry),
    el("label", { class: "label-text" }, el("span", { text: "Note (optional)" }), el("input", { type: "text", name: "note", maxLength: 300 })),
    notice,
    el("div", { class: "labels-actions" }, save, undo)].filter(Boolean));
  revealWhen(form, "family", "wrong", wrongFamily);
  revealWhen(form, "seniority", "wrong", wrongSeniority);
  revealWhen(form, "country", "wrong", wrongCountry);
  form.addEventListener("submit", (event) => { event.preventDefault(); if (!labels.saving) submitLabel(form, head); });
  const card = el("div", { class: "label-posting" },
    el("h3", {}, link),
    el("p", { class: "label-company", text: `${head.company || "Company not stated"} / ${head.location || "Location not stated"}` }),
    el("p", { class: "job-meta", text: `Source ${formatLabel(head.source)} / ${head.job_id}` }),
    el("p", { class: "label-excerpt", text: head.description_excerpt || "No description text." }));
  return el("section", { class: "intel-block wide label-card" }, labelsHeading("Next posting", "Check the model's four answers"), el("div", { class: "label-layout" }, card, form));
}

function labelsScorecard(card, data) {
  const family = card.family;
  const overall = family.overall;
  const rule = card.publish_rule;
  const ready = card.publish_ready;
  const intervalLabel = overall.mean !== undefined ? rateInterval(overall) : "n/a";
  const summary = el("section", { class: "intel-block wide" },
    labelsHeading("Family accuracy", `${number(card.sampled)} sampled labels, ${number(card.unsampled)} unsampled`),
    el("div", { class: "labels-kpis" },
      labelKpi("Family correct", overall.mean !== undefined ? formatPercent(overall.mean) : "–", overall.mean !== undefined ? `90% interval ${intervalLabel}` : `${number(overall.agree)} of ${number(overall.total)} so far`),
      labelKpi("Coverage", formatPercent(overall.coverage), `${number(overall.groups_used)} of ${number(overall.groups)} strata labeled`),
      labelKpi("Publish ready", ready ? "Yes" : "Not yet", `Needs interval low >= ${formatPercent(rule.minimum_family_low)} and coverage >= ${formatPercent(rule.minimum_coverage)}`)),
    el("p", { class: "job-meta", text: `Now: interval low ${rule.family_low === null || rule.family_low === undefined ? "n/a" : formatPercent(rule.family_low)}, coverage ${rule.coverage === null || rule.coverage === undefined ? "n/a" : formatPercent(rule.coverage)}. Rates weight each stratum by its population.` }));
  const familyRows = Object.entries(family.by_family || {}).map(([name, entry]) => [formatLabel(name), `${number(entry.rate.agree)} of ${number(entry.rate.total)}`, rateText(entry.rate), rateInterval(entry.rate), Object.entries(entry.confusion || {}).filter(([truth]) => truth !== name).slice(0, 3).map(([truth, count]) => `${formatLabel(truth)} x${count}`).join(", ") || "none"]);
  const familyBlock = el("section", { class: "intel-block wide" }, labelsHeading("By predicted family", "True family of postings the model put here"), familyRows.length ? labelsTable(["Predicted family", "Correct", "Rate", "90% interval", "Mistaken for"], familyRows) : el("div", { class: "intel-empty", text: "No sampled labels yet" }));
  const senior = card.seniority;
  const country = card.country;
  const rates = el("section", { class: "intel-block" }, labelsHeading("Seniority and country", "Population-weighted rates"),
    el("div", { class: "ops-meta" },
      el("div", {}, el("span", { text: "Seniority correct" }), el("strong", { text: `${rateText(senior)} (${rateInterval(senior)})` })),
      el("div", {}, el("span", { text: "Seniority judged / unclear" }), el("strong", { text: `${number(senior.total)} / ${number(senior.unclear)}` })),
      el("div", {}, el("span", { text: "Country correct" }), el("strong", { text: `${rateText(country)} (${rateInterval(country)})` })),
      el("div", {}, el("span", { text: "Country labels" }), el("strong", { text: number(country.total) }))));
  const skillRows = (card.skills || []).slice(0, 15).map((row) => [row.skill, `${number(row.present)} of ${number(row.total)}`, rateText(row, "present"), rateInterval(row)]);
  const skills = el("section", { class: "intel-block" }, labelsHeading("Skill precision", "Top predicted skills"), skillRows.length ? labelsTable(["Skill", "Present", "Precision", "90% interval"], skillRows) : el("div", { class: "intel-empty", text: "No predicted skills labeled yet" }));
  const missed = el("section", { class: "intel-block" }, labelsHeading("Most missed skills", "Typed by the labeler"), (card.missed || []).length ? labelsTable(["Skill", "Postings"], card.missed.slice(0, 15).map((row) => [row.skill, number(row.count)])) : el("div", { class: "intel-empty", text: "No missed skills recorded" }));
  const replay = card.replay;
  const changes = (list) => list.map((item) => `${item.title}: ${formatLabel(item.then)} to ${formatLabel(item.now)} (truth ${formatLabel(item.truth)})`);
  const replayBlock = el("section", { class: "intel-block" }, labelsHeading("Replay against today's rules", "In-sample: the rules were tuned on these postings"),
    el("div", { class: "ops-meta" },
      el("div", {}, el("span", { text: "Family agrees, then" }), el("strong", { text: `${number(replay.family_agree_then)} of ${number(replay.labels)}` })),
      el("div", {}, el("span", { text: "Family agrees, now" }), el("strong", { text: `${number(replay.family_agree_now)} of ${number(replay.labels)}` })),
      el("div", {}, el("span", { text: "Fixed" }), el("strong", { text: number(replay.fixed_count) })),
      el("div", {}, el("span", { text: "Regressed" }), el("strong", { text: number(replay.regressed_count) }))),
    el("p", { class: "job-meta", text: `Seniority agrees then ${number(replay.seniority_agree_then)}, now ${number(replay.seniority_agree_now)} of ${number(replay.seniority_judged)} judged. A replay on labeled postings cannot show out-of-sample accuracy.` }),
    (replay.fixed || []).length ? el("p", { class: "job-meta", text: `Fixed: ${changes(replay.fixed).join("; ")}` }) : null,
    (replay.regressed || []).length ? el("p", { class: "job-meta", text: `Regressed: ${changes(replay.regressed).join("; ")}` }) : null);
  const versions = card.model_versions;
  const versionRows = (versions.labels || []).map((row) => [`titles ${row.titles_version}, locations ${row.locations_version}, skills ${String(row.skills_sha).slice(0, 8)}`, number(row.labels)]);
  const current = versions.current;
  const versionBlock = el("section", { class: "intel-block wide" }, labelsHeading("Model versions", `Current: titles ${current.titles_version}, locations ${current.locations_version}, skills ${String(current.skills_sha).slice(0, 8)}`), versionRows.length ? labelsTable(["Versions the labels were made under", "Labels"], versionRows) : el("div", { class: "intel-empty", text: "No labels yet" }));
  return el("div", { class: "labels-scorecard wide" }, summary, el("div", { class: "intel-grid" }, familyBlock, rates, replayBlock, skills, missed, versionBlock));
}

function labelKpi(label, value, detail) { return el("div", { class: "intel-kpi" }, el("span", { text: label }), el("strong", { text: value }), el("small", { text: detail })); }
// end labels view
