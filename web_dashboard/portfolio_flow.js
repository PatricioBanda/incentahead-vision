import { esc } from "./ui_helpers.js";
import { renderCompanyView } from "./company_portfolio_view.js?v=20260703-2";

export function createPortfolioFlow(ctx) {
  const PORTFOLIO_API = "http://127.0.0.1:8876/api/portfolio";
  const SCAN_PORTFOLIO_API = "http://127.0.0.1:8876/api/scan-portfolio";
  const SCAN_STATUS_API = "http://127.0.0.1:8876/api/scan-status";
  const SCAN_BRANCH_API = "http://127.0.0.1:8876/api/scan-branch";
  const RESOLVE_API = "http://127.0.0.1:8876/api/registry/resolve";
  const SCAN_API = "http://127.0.0.1:8876/api/scan-folder";

  const PROGRAM_ORDER = ["PT2020", "PRR", "PT2030"];
  const FAMILY_LABELS = {
    pt2020: "PT2020",
    pt2030: "PT2030",
    prr_direct: "Direct projects",
    prr_agendas: "Agendas Mobilizadoras",
  };

  let portfolio = null;
  // nav: {level: "programs"|"branches"|"companies"|"search", program, branchFamilyId, branch}
  let nav = { level: "programs" };
  let navBeforeSearch = null;
  let searchTerm = "";
  let pollTimer = null;

  function setStatus(message, kind = "") {
    const el = document.getElementById("portfolioStatusMessage");
    if (!el) return;
    el.textContent = message;
    el.className = `upload-meta${kind ? ` ${kind}` : ""}`;
  }

  function participationsList() {
    return Object.values(portfolio?.participations || {});
  }

  function completenessBarHtml(score) {
    const pct = Math.round((score || 0) * 100);
    const tone = pct >= 80 ? "is-ok" : pct >= 50 ? "is-warn" : "is-low";
    return `<div class="completeness-bar ${tone}"><div class="completeness-fill" style="width:${pct}%"></div><span>${pct}%</span></div>`;
  }

  function scannedLabel(familyIds) {
    const dates = familyIds
      .map((familyId) => portfolio?.scan?.[familyId]?.scannedAt)
      .filter(Boolean)
      .sort();
    if (!dates.length) return "never scanned";
    return `scanned ${new Date(dates.at(-1)).toLocaleDateString()}`;
  }

  /* ---------- aggregates ---------- */

  function programAggregates() {
    const byProgram = new Map();
    for (const participation of participationsList()) {
      const program = participation.program;
      if (!PROGRAM_ORDER.includes(program)) continue;
      const bucket = byProgram.get(program) || { branches: new Set(), companies: new Set(), participations: 0, scoreSum: 0, familyIds: new Set() };
      bucket.branches.add(`${participation.familyId}::${participation.branch}`);
      bucket.companies.add(participation.companyId);
      bucket.participations += 1;
      bucket.scoreSum += participation.completeness?.score || 0;
      bucket.familyIds.add(participation.familyId);
      byProgram.set(program, bucket);
    }
    return byProgram;
  }

  function branchAggregates(program) {
    const byBranch = new Map();
    for (const participation of participationsList()) {
      if (participation.program !== program) continue;
      const key = `${participation.familyId}::${participation.branch}`;
      const bucket = byBranch.get(key) || {
        familyId: participation.familyId,
        branch: participation.branch,
        companies: new Set(),
        participations: 0,
        scoreSum: 0,
        built: 0,
      };
      bucket.companies.add(participation.companyId);
      bucket.participations += 1;
      bucket.scoreSum += participation.completeness?.score || 0;
      if (participation.datasetKey) bucket.built += 1;
      byBranch.set(key, bucket);
    }
    return [...byBranch.values()].sort((a, b) => a.branch.localeCompare(b.branch));
  }

  /* ---------- navigation + breadcrumb ---------- */

  function goTo(next) {
    nav = next;
    renderCurrentLevel();
  }

  function renderBreadcrumb(companyName = null) {
    const container = document.getElementById("portfolioBreadcrumb");
    if (!container) return;
    const parts = [`<button type="button" data-crumb="programs">Programs</button>`];
    if (nav.level === "search") {
      parts.push(`<span class="crumb-current">Search: "${esc(searchTerm)}"</span>`);
    } else {
      if (nav.program) {
        if (nav.level === "branches" && !companyName) {
          parts.push(`<span class="crumb-current">${esc(nav.program)}</span>`);
        } else {
          parts.push(`<button type="button" data-crumb="branches">${esc(nav.program)}</button>`);
        }
      }
      if (nav.branch) {
        if (nav.level === "companies" && !companyName) {
          parts.push(`<span class="crumb-current">${esc(nav.branch)}</span>`);
        } else {
          parts.push(`<button type="button" data-crumb="companies">${esc(nav.branch)}</button>`);
        }
      }
      if (companyName) {
        parts.push(`<span class="crumb-current">${esc(companyName)}</span>`);
      }
    }
    container.innerHTML = parts.join(`<span class="crumb-sep">›</span>`);
    container.querySelectorAll("[data-crumb]").forEach((button) => {
      button.addEventListener("click", () => {
        const target = button.dataset.crumb;
        if (target === "programs") goTo({ level: "programs" });
        if (target === "branches") goTo({ level: "branches", program: nav.program });
        if (target === "companies") goTo({ level: "companies", program: nav.program, branchFamilyId: nav.branchFamilyId, branch: nav.branch });
      });
    });
  }

  function renderCurrentLevel() {
    const container = document.getElementById("portfolioLevel");
    const companyView = document.getElementById("companyView");
    if (!container) return;
    container.hidden = false;
    if (companyView) companyView.hidden = true;
    renderBreadcrumb();
    if (nav.level === "programs") renderPrograms(container);
    else if (nav.level === "branches") renderBranches(container);
    else if (nav.level === "companies") renderCompanies(container);
    else if (nav.level === "search") renderSearchResults(container);
  }

  /* ---------- level renderers ---------- */

  function renderPrograms(container) {
    const aggregates = programAggregates();
    if (!aggregates.size) {
      container.innerHTML = `<div class="empty-cell">No portfolio inventory yet. Open "Refresh data" and run a scan to discover programs and companies.</div>`;
      return;
    }
    container.innerHTML = `<div class="program-cards">
      ${PROGRAM_ORDER.filter((program) => aggregates.has(program))
        .map((program) => {
          const data = aggregates.get(program);
          const avg = data.participations ? data.scoreSum / data.participations : 0;
          return `<button type="button" class="program-card" data-program="${esc(program)}">
            <span class="program-card-name">${esc(program)}</span>
            <span class="program-card-stats">
              <strong>${data.companies.size}</strong> companies ·
              <strong>${data.branches.size}</strong> lines ·
              <strong>${data.participations}</strong> projects
            </span>
            ${completenessBarHtml(avg)}
            <span class="portfolio-muted">${esc(scannedLabel([...data.familyIds]))}</span>
          </button>`;
        })
        .join("")}
    </div>`;
    container.querySelectorAll("[data-program]").forEach((card) => {
      card.addEventListener("click", () => goTo({ level: "branches", program: card.dataset.program }));
    });
  }

  function renderBranches(container) {
    const branches = branchAggregates(nav.program);
    if (!branches.length) {
      container.innerHTML = `<div class="empty-cell">No lines found for ${esc(nav.program)}. Run a scan from "Refresh data".</div>`;
      return;
    }
    const groups = new Map();
    for (const branch of branches) {
      const label = nav.program === "PRR" ? FAMILY_LABELS[branch.familyId] || branch.familyId : "";
      if (!groups.has(label)) groups.set(label, []);
      groups.get(label).push(branch);
    }
    container.innerHTML = [...groups.entries()]
      .map(
        ([label, items]) => `${label ? `<h3 class="branch-group-label">${esc(label)}</h3>` : ""}
        <div class="branch-list">
          ${items
            .map(
              (branch) => `<div class="branch-row">
                <button type="button" class="branch-row-main" data-branch="${esc(branch.branch)}" data-family="${esc(branch.familyId)}">
                  <strong>${esc(branch.branch)}</strong>
                  <span class="portfolio-muted">${branch.companies.size} companies · ${branch.participations} project(s)${branch.built ? ` · ${branch.built} dashboard(s) ready` : ""}</span>
                </button>
                ${completenessBarHtml(branch.participations ? branch.scoreSum / branch.participations : 0)}
                <button type="button" class="console-button branch-rescan" data-rescan-family="${esc(branch.familyId)}" data-rescan-branch="${esc(branch.branch)}" title="Rescan this line">
                  <span class="material-symbols-outlined" style="font-size: 16px">sync</span>
                </button>
              </div>`,
            )
            .join("")}
        </div>`,
      )
      .join("");

    container.querySelectorAll("[data-branch]").forEach((button) => {
      button.addEventListener("click", () =>
        goTo({ level: "companies", program: nav.program, branchFamilyId: button.dataset.family, branch: button.dataset.branch }),
      );
    });
    container.querySelectorAll("[data-rescan-family]").forEach((button) => {
      button.addEventListener("click", async (event) => {
        event.stopPropagation();
        button.disabled = true;
        try {
          await rescanBranchRequest(button.dataset.rescanFamily, button.dataset.rescanBranch);
          renderCurrentLevel();
          setStatus(`Rescanned ${button.dataset.rescanBranch}.`, "success");
        } catch (error) {
          setStatus(`Rescan failed: ${error.message}`, "error");
          button.disabled = false;
        }
      });
    });
  }

  function companyCardHtml(company, participations) {
    const badges = [...new Set(participations.map((participation) => participation.program))]
      .map((program) => `<span class="program-badge">${esc(program)}</span>`)
      .join("");
    const scores = participations.map((participation) => participation.completeness?.score || 0);
    const avg = scores.length ? scores.reduce((total, value) => total + value, 0) / scores.length : 0;
    const hasDashboard = participations.some((participation) => participation.datasetKey);
    const hasHub = !!company.pessoalHub;
    return `<button type="button" class="portfolio-company-card" data-company-id="${esc(company.companyId)}">
      <div class="portfolio-company-top">
        <strong>${esc(company.displayName)}</strong>
        ${hasDashboard ? `<span class="inventory-status-badge is-built">Dashboard ready</span>` : ""}
      </div>
      <div class="portfolio-company-badges">${badges}${hasHub ? `<span class="program-badge is-hub">RH hub</span>` : ""}</div>
      <div class="portfolio-company-meta">
        <span>${participations.length} project(s)</span>
        ${completenessBarHtml(avg)}
      </div>
    </button>`;
  }

  function renderCompanyGrid(container, companies) {
    if (!companies.length) {
      container.innerHTML = `<div class="empty-cell">No companies found here.</div>`;
      return;
    }
    container.innerHTML = `<div class="portfolio-grid">
      ${companies
        .map(({ company, participations }) => companyCardHtml(company, participations))
        .join("")}
    </div>`;
    container.querySelectorAll("[data-company-id]").forEach((card) => {
      card.addEventListener("click", () => openCompany(card.dataset.companyId));
    });
  }

  function renderCompanies(container) {
    const matches = [];
    for (const company of Object.values(portfolio?.companies || {})) {
      const participations = (company.participationIds || [])
        .map((id) => portfolio.participations?.[id])
        .filter(Boolean);
      const inBranch = participations.filter(
        (participation) => participation.familyId === nav.branchFamilyId && participation.branch === nav.branch,
      );
      if (inBranch.length) matches.push({ company, participations });
    }
    matches.sort((a, b) => a.company.displayName.localeCompare(b.company.displayName));
    renderCompanyGrid(container, matches);
  }

  function renderSearchResults(container) {
    const term = searchTerm.toLowerCase();
    const matches = [];
    for (const company of Object.values(portfolio?.companies || {})) {
      const haystack = `${company.displayName} ${(company.aliases || []).join(" ")}`.toLowerCase();
      if (!haystack.includes(term)) continue;
      const participations = (company.participationIds || [])
        .map((id) => portfolio.participations?.[id])
        .filter(Boolean);
      matches.push({ company, participations });
    }
    matches.sort((a, b) => a.company.displayName.localeCompare(b.company.displayName));
    renderCompanyGrid(container, matches);
  }

  /* ---------- company detail ---------- */

  function openCompany(companyId) {
    const container = document.getElementById("companyView");
    const level = document.getElementById("portfolioLevel");
    if (level) level.hidden = true;
    if (container) container.hidden = false;
    const company = portfolio.companies?.[companyId];
    renderBreadcrumb(company?.displayName || companyId);
    renderCompanyView(container, portfolio, companyId, {
      preferredBranch: nav.branch || null,
      onBack: () => renderCurrentLevel(),
      onOpenDataset: (key) => ctx.openDashboardDataset(key),
      onBuild: (participationId, button) => buildParticipation(companyId, participationId, button),
      onRescanBranch: async (familyId, branch, button) => {
        button.disabled = true;
        try {
          await rescanBranchRequest(familyId, branch);
          openCompany(companyId);
          setStatus(`Rescanned ${branch}.`, "success");
        } catch (error) {
          setStatus(`Rescan failed: ${error.message}`, "error");
          button.disabled = false;
        }
      },
    });
  }

  function actionStatus(participationId, message, kind = "") {
    const el = document.querySelector(`[data-action-status="${CSS.escape(participationId)}"]`);
    if (!el) return;
    el.textContent = message;
    el.className = `upload-meta${kind ? ` ${kind}` : ""}`;
  }

  function mergeBuiltCompanies(companies) {
    const mergedKeys = [];
    for (const company of companies) {
      if (company.status !== "built" || !company.dataset) continue;
      const dataset = company.dataset;
      const existingKey = ctx.findDatasetKeyByBeneficiary(dataset.project?.beneficiary);
      const key = existingKey || dataset.key;
      dataset.key = key;
      ctx.getDashboardPayload().datasets[key] = dataset;
      mergedKeys.push(key);
    }
    if (mergedKeys.length) ctx.populateDatasetSelect();
    return mergedKeys;
  }

  async function buildParticipation(companyId, participationId, button) {
    const participation = portfolio.participations?.[participationId];
    if (!participation) return;
    button.disabled = true;
    actionStatus(participationId, "Scanning sources and building the dashboard...");
    try {
      const response = await fetch(SCAN_API, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rootPath: participation.path, beneficiary: participation.companyFolder }),
      });
      const payload = await response.json();
      if (!response.ok || !payload?.ok) throw new Error(payload?.error || "Build failed.");
      const mergedKeys = mergeBuiltCompanies(payload.companies);
      if (mergedKeys.length) {
        participation.datasetKey = mergedKeys[0];
        actionStatus(participationId, "Dashboard ready.", "success");
        openCompany(companyId);
      } else {
        const detail = payload.companies?.[0];
        actionStatus(
          participationId,
          `Could not auto-build: ${detail?.reason || "Mapa/Execução files not detected with enough confidence."}`,
          "error",
        );
        button.disabled = false;
      }
    } catch (error) {
      actionStatus(participationId, `Build failed: ${error.message}`, "error");
      button.disabled = false;
    }
  }

  async function rescanBranchRequest(familyId, branch) {
    const response = await fetch(SCAN_BRANCH_API, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ familyId, branch }),
    });
    const payload = await response.json();
    if (!response.ok || !payload?.ok) throw new Error(payload?.error || "Rescan failed.");
    portfolio = payload.portfolio;
    return payload;
  }

  /* ---------- refresh menu (scan + unresolved) ---------- */

  function renderRefreshBadge() {
    const badge = document.getElementById("refreshBadge");
    if (!badge) return;
    const count = portfolio?.unresolved?.length || 0;
    badge.hidden = !count;
    badge.textContent = count;
  }

  function renderScanTimestamps() {
    const container = document.getElementById("scanTimestamps");
    if (!container) return;
    const scan = portfolio?.scan || {};
    if (!Object.keys(scan).length) {
      container.innerHTML = `<span class="portfolio-muted">Never scanned.</span>`;
      return;
    }
    container.innerHTML = Object.entries(scan)
      .map(([familyId, meta]) => {
        const when = meta.scannedAt ? new Date(meta.scannedAt).toLocaleString() : "—";
        return `<div class="scan-timestamp-row"><span>${esc(FAMILY_LABELS[familyId] || familyId)}</span><span class="portfolio-muted">${esc(when)}${meta.errors?.length ? ` · ${meta.errors.length} error(s)` : ""}</span></div>`;
      })
      .join("");
  }

  function renderUnresolved() {
    const container = document.getElementById("portfolioUnresolved");
    if (!container) return;
    const unresolved = portfolio?.unresolved || [];
    if (!unresolved.length) {
      container.innerHTML = `<span class="portfolio-muted">All company names resolved.</span>`;
      return;
    }
    container.innerHTML = `<div class="unresolved-list">
      ${unresolved
        .map(
          (item) => `<div class="unresolved-item">
            <span>${esc(item.folderName)} <em class="portfolio-muted">(${esc(item.familyId)})</em></span>
            <span>
              ${(item.candidates || [])
                .map(
                  (candidate) => `<button type="button" class="console-button" data-merge-source="${esc(item.companyId)}" data-merge-target="${esc(candidate)}">Merge into ${esc(candidate)}</button>`,
                )
                .join("")}
            </span>
          </div>`,
        )
        .join("")}
    </div>`;

    container.querySelectorAll("[data-merge-source]").forEach((button) => {
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          const response = await fetch(RESOLVE_API, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sourceId: button.dataset.mergeSource, targetId: button.dataset.mergeTarget }),
          });
          const payload = await response.json();
          if (!response.ok || !payload?.ok) throw new Error(payload?.error || "Merge failed.");
          await fetchPortfolio();
          renderRefreshBadge();
          renderUnresolved();
          renderCurrentLevel();
          setStatus("Companies merged.", "success");
        } catch (error) {
          setStatus(`Could not merge: ${error.message}`, "error");
          button.disabled = false;
        }
      });
    });
  }

  function renderScanProgress(state) {
    const bar = document.getElementById("scanProgress");
    if (!bar) return;
    if (!state.running) {
      bar.hidden = true;
      return;
    }
    bar.hidden = false;
    const pct = state.total ? Math.round((state.done / state.total) * 100) : 0;
    bar.innerHTML = `<div class="completeness-bar is-ok" style="max-width:240px">
        <div class="completeness-fill" style="width:${pct}%"></div>
        <span>${esc(state.family || "")} ${state.done}/${state.total}</span>
      </div>
      <span class="portfolio-muted">${esc(state.message || "")}</span>`;
  }

  function pollScanStatus() {
    if (pollTimer) window.clearTimeout(pollTimer);
    pollTimer = window.setTimeout(async () => {
      try {
        const response = await fetch(SCAN_STATUS_API);
        const state = await response.json();
        renderScanProgress(state);
        if (state.running) {
          pollScanStatus();
        } else {
          await fetchPortfolio();
          renderRefreshBadge();
          renderScanTimestamps();
          renderUnresolved();
          renderCurrentLevel();
          setStatus("Scan complete.", "success");
        }
      } catch {
        pollScanStatus();
      }
    }, 2000);
  }

  async function startScan(families) {
    setStatus("Starting scan...");
    try {
      const response = await fetch(SCAN_PORTFOLIO_API, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ families }),
      });
      const payload = await response.json();
      if (!response.ok || !payload?.ok) throw new Error(payload?.error || "Could not start scan.");
      setStatus(`Scanning ${Array.isArray(families) ? families.join(", ") : "all families"}...`);
      renderScanProgress({ running: true, done: 0, total: 0, family: "", message: "starting" });
      pollScanStatus();
    } catch (error) {
      setStatus(
        `Could not start scan: ${error.message}. Start the local Python bridge with 'py .\\web_dashboard\\local_dashboard_server.py' and try again.`,
        "error",
      );
    }
  }

  /* ---------- wiring ---------- */

  async function fetchPortfolio() {
    const response = await fetch(PORTFOLIO_API);
    const payload = await response.json();
    if (!response.ok || !payload?.ok) throw new Error(payload?.error || "Could not load portfolio.");
    portfolio = payload.portfolio;
    return payload;
  }

  function bindToolbar() {
    document.getElementById("refreshMenuButton")?.addEventListener("click", () => {
      const panel = document.getElementById("refreshPanel");
      if (!panel) return;
      panel.hidden = !panel.hidden;
      if (!panel.hidden) {
        renderScanTimestamps();
        renderUnresolved();
      }
    });
    document.getElementById("scanAllButton")?.addEventListener("click", () => startScan("all"));
    document.querySelectorAll("[data-scan-family]").forEach((button) => {
      button.addEventListener("click", () => startScan([button.dataset.scanFamily]));
    });
    document.getElementById("portfolioSearch")?.addEventListener("input", (event) => {
      const value = event.target.value.trim();
      if (value.length >= 2) {
        if (nav.level !== "search") navBeforeSearch = nav;
        searchTerm = value;
        nav = { level: "search" };
        renderCurrentLevel();
      } else if (nav.level === "search") {
        nav = navBeforeSearch || { level: "programs" };
        navBeforeSearch = null;
        searchTerm = "";
        renderCurrentLevel();
      }
    });
  }

  async function init() {
    bindToolbar();
    try {
      await fetchPortfolio();
      renderRefreshBadge();
      renderCurrentLevel();
    } catch (error) {
      const container = document.getElementById("portfolioLevel");
      if (container) {
        container.innerHTML = `<div class="empty-cell">Portfolio unavailable: ${esc(error.message)}. Start the local Python bridge with 'py .\\web_dashboard\\local_dashboard_server.py' and reload.</div>`;
      }
    }
    try {
      const response = await fetch(SCAN_STATUS_API);
      const state = await response.json();
      if (state.running) {
        renderScanProgress(state);
        pollScanStatus();
      }
    } catch {
      /* bridge offline */
    }
  }

  return { init };
}
