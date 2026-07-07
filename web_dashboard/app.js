import {
  esc,
  unique,
  paymentRequestRank,
  paymentRequestLabel,
} from "./ui_helpers.js";
import { renderAll as renderDashboard } from "./dashboard_renderers.js?v=20260703-2";
import { createWorkspaceFlow } from "./workspace_flow.js?v=20260703-2";
import { createWorkbookUploadFlow } from "./workbook_upload_flow.js?v=20260703-2";
import { createPortfolioFlow } from "./portfolio_flow.js?v=20260703-2";

let dashboardPayload;
let validationRegistry = null;
let currentKey;
let pendingUploadFile = null;

function currentData() {
  return dashboardPayload.datasets[currentKey];
}

function visibleDatasetKeys() {
  const validated = validationRegistry?.validated_keys;
  if (!Array.isArray(validated) || !validated.length) {
    return new Set(Object.keys(dashboardPayload.datasets));
  }
  return new Set(validated);
}

function showUploadMessage(message, kind = "") {
  const element = document.getElementById("uploadMeta");
  if (!element) return;
  element.textContent = message;
  element.className = `upload-meta${kind ? ` ${kind}` : ""}`;
}

function updateUploadButtonState() {
  const button = document.getElementById("uploadWorkbookButton");
  if (button) button.disabled = !pendingUploadFile;
}

function setLastUploadTime(fileName, timestamp = new Date()) {
  const element = document.getElementById("lastUploadTime");
  if (!element) return;
  element.textContent = fileName
    ? `Last uploaded: ${fileName} · ${timestamp.toLocaleString()}`
    : "No uploaded workbook yet.";
}

function selectedValue(id) {
  return document.getElementById(id)?.value || "__all__";
}

function monthIndex(data, month) {
  return data.time.months.indexOf(month);
}

const workspaceFlow = createWorkspaceFlow();

function activateTab(name) {
  document.querySelectorAll("[data-tab-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.tabPanel !== name;
  });
  document.querySelectorAll("[data-tab]").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.tab === name);
  });
}

function setTabsEnabled(enabled) {
  document.querySelectorAll("[data-tab]").forEach((button) => {
    button.disabled = !enabled;
  });
}

function openDashboardDataset(key) {
  const dataset = dashboardPayload?.datasets?.[key];
  if (!dataset) return;
  currentKey = key;
  populateDatasetSelect();
  resetFilters(dataset);
  renderAll();
  document.getElementById("workspaceShell").hidden = true;
  document.getElementById("dashboardShell").hidden = false;
  document.getElementById("dashboardHeaderControls").hidden = false;
  setTabsEnabled(true);
  activateTab("health");
}
window.openDashboardDataset = openDashboardDataset;

const workbookUploadFlow = createWorkbookUploadFlow({
  getPendingUploadFile: () => pendingUploadFile,
  setPendingUploadFile: (value) => {
    pendingUploadFile = value;
  },
  updateUploadButtonState,
  findDatasetKeyByBeneficiary,
  getDashboardPayload: () => dashboardPayload,
  setCurrentKey: (value) => {
    currentKey = value;
  },
  populateDatasetSelect,
  showUploadMessage,
  setLastUploadTime,
});

const portfolioFlow = createPortfolioFlow({
  findDatasetKeyByBeneficiary,
  getDashboardPayload: () => dashboardPayload,
  populateDatasetSelect,
  openDashboardDataset,
});

function populateDatasetSelect() {
  const select = document.getElementById("datasetSelect");
  const visibleKeys = visibleDatasetKeys();
  select.innerHTML = Object.values(dashboardPayload.datasets)
    .filter((dataset) => visibleKeys.has(dataset.key))
    .map((dataset) => `<option value="${esc(dataset.key)}">${esc(dataset.project.beneficiary || dataset.key)}</option>`)
    .join("");
  select.value = currentKey;
}

function populateFilters(data) {
  const people = unique(data.time.records.map((record) => record.person));
  const wps = unique(data.time.records.map((record) => record.wp));
  const years = unique(data.time.months.map((month) => month.split(" ")[0]));

  document.getElementById("personFilter").innerHTML = [
    `<option value="__all__">All people</option>`,
    ...people.map((value) => `<option value="${esc(value)}">${esc(value)}</option>`),
  ].join("");

  document.getElementById("wpFilter").innerHTML = [
    `<option value="__all__">All WPs</option>`,
    ...wps.map((value) => `<option value="${esc(value)}">${esc(value)}</option>`),
  ].join("");

  document.getElementById("yearFilter").innerHTML = [
    `<option value="__all__">All years</option>`,
    ...years.map((value) => `<option value="${esc(value)}">${esc(value)}</option>`),
  ].join("");

  document.getElementById("fromMonthFilter").innerHTML = [
    `<option value="__all__">Project start</option>`,
    ...data.time.months.map((value) => `<option value="${esc(value)}">${esc(value)}</option>`),
  ].join("");

  document.getElementById("untilMonthFilter").innerHTML = [
    `<option value="__all__">Project end</option>`,
    ...data.time.months.map((value) => `<option value="${esc(value)}">${esc(value)}</option>`),
  ].join("");

  const movementFiles = unique((data.movements?.files || []).map((value) => paymentRequestLabel(value))).sort(
    (a, b) => paymentRequestRank(a) - paymentRequestRank(b) || a.localeCompare(b),
  );
  document.getElementById("movementFileFilter").innerHTML = [
    `<option value="__all__">All pedidos (cumulative)</option>`,
    ...movementFiles.map((value) => `<option value="${esc(value)}">${esc(value)}</option>`),
  ].join("");
}

function resetFilters(data) {
  populateFilters(data);
  document.getElementById("personFilter").value = "__all__";
  document.getElementById("wpFilter").value = "__all__";
  document.getElementById("yearFilter").value = "__all__";
  document.getElementById("fromMonthFilter").value = "__all__";
  document.getElementById("untilMonthFilter").value = "__all__";
  document.getElementById("movementFileFilter").value = "__all__";
}

function selectedRangeBounds(data) {
  const year = selectedValue("yearFilter");
  const fromMonth = selectedValue("fromMonthFilter");
  const untilMonth = selectedValue("untilMonthFilter");
  const fromIndex = fromMonth === "__all__" ? null : monthIndex(data, fromMonth);
  const untilIndex = untilMonth === "__all__" ? null : monthIndex(data, untilMonth);
  const rangeActive = fromIndex !== null || untilIndex !== null;
  const start = Math.min(fromIndex ?? 0, untilIndex ?? data.time.months.length - 1);
  const end = Math.max(fromIndex ?? 0, untilIndex ?? data.time.months.length - 1);
  return { year, rangeActive, start, end };
}

function filteredMonths(data) {
  const { year, rangeActive, start, end } = selectedRangeBounds(data);
  if (rangeActive) {
    return data.time.months.filter((_, index) => index >= start && index <= end);
  }
  return data.time.months.filter((month) => year === "__all__" || month.startsWith(`${year} `));
}

function selectedRecords(data) {
  const person = selectedValue("personFilter");
  const wp = selectedValue("wpFilter");
  const { year, rangeActive, start, end } = selectedRangeBounds(data);

  return data.time.records.filter((record) => {
    return (
      (person === "__all__" || record.person === person) &&
      (wp === "__all__" || record.wp === wp) &&
      (rangeActive ? record.monthIndex >= start && record.monthIndex <= end : year === "__all__" || record.month.startsWith(`${year} `))
    );
  });
}

function filteredApproved(data) {
  const wp = selectedValue("wpFilter");
  const rows = data.financial.rhEligibleByWp || data.financial.idtEligibleByWp || [];
  if (wp === "__all__") {
    return rows.reduce((total, row) => total + row.value, 0);
  }
  return rows.reduce((total, row) => total + (row.name === wp ? row.value : 0), 0);
}

function selectedMovementScope(data) {
  const selected = selectedValue("movementFileFilter");
  const files = unique((data.movements?.files || []).map((value) => paymentRequestLabel(value))).sort(
    (a, b) => paymentRequestRank(a) - paymentRequestRank(b) || a.localeCompare(b),
  );
  if (selected === "__all__") {
    return { selected, allowed: new Set(files), latest: files.at(-1) || null, count: files.length, cumulative: true };
  }
  const index = files.indexOf(selected);
  const allowedFiles = index >= 0 ? files.slice(0, index + 1) : [];
  return {
    selected,
    allowed: new Set(allowedFiles),
    latest: selected,
    count: allowedFiles.length,
    cumulative: true,
  };
}


function renderAll() {
  const data = currentData();
  const records = selectedRecords(data);

  renderDashboard({
    data,
    records,
    filteredApprovedFn: filteredApproved,
    selectedValueFn: selectedValue,
    selectedMovementScopeFn: selectedMovementScope,
    filteredMonthsFn: filteredMonths,
  });
}

function findDatasetKeyByBeneficiary(beneficiary) {
  const target = String(beneficiary || "").trim().toLowerCase();
  if (!target) return null;
  const match = Object.entries(dashboardPayload.datasets).find(([, dataset]) => {
    const label = String(dataset.project?.beneficiary || "").trim().toLowerCase();
    return label === target;
  });
  return match ? match[0] : null;
}

async function load() {
  dashboardPayload = window.DASHBOARD_DATA || (await fetch("dashboard-data.json").then((response) => response.json()));
  validationRegistry = window.INOVAM_VALIDATION_STATUS || null;
  if (!validationRegistry) {
    try {
      validationRegistry = await fetch("inovam_validation_status.json").then((response) => response.json());
    } catch {
      validationRegistry = null;
    }
  }
  currentKey = dashboardPayload.defaultKey;
  if (!visibleDatasetKeys().has(currentKey)) {
    currentKey = validationRegistry?.validated_keys?.[0] || currentKey;
  }

  populateDatasetSelect();
  try {
    resetFilters(currentData());
    renderAll();
  } catch (error) {
    console.error("Dashboard render failed during boot:", error);
    showUploadMessage(`Dashboard preview failed during boot: ${error.message}`, "error");
  }
  setLastUploadTime("");
  updateUploadButtonState();

  document.getElementById("datasetSelect").addEventListener("change", (event) => {
    currentKey = event.target.value;
    resetFilters(currentData());
    renderAll();
  });

  document.getElementById("workbookUpload").addEventListener("change", workbookUploadFlow.handleWorkbookPicked);
  document.getElementById("uploadWorkbookButton").addEventListener("click", workbookUploadFlow.confirmWorkbookUpload);
  document.getElementById("backToWorkspaceButton").addEventListener("click", workspaceFlow.showWorkspace);

  document.querySelectorAll("[data-tab]").forEach((button) => {
    button.addEventListener("click", () => activateTab(button.dataset.tab));
  });
  document.querySelectorAll("[data-tab-jump]").forEach((button) => {
    button.addEventListener("click", () => activateTab(button.dataset.tabJump));
  });
  setTabsEnabled(false);

  portfolioFlow.init();

  ["personFilter", "wpFilter", "yearFilter", "fromMonthFilter", "untilMonthFilter", "movementFileFilter"].forEach((id) => {
    document.getElementById(id).addEventListener("change", () => renderAll());
  });
}

load().catch((error) => {
  document.body.innerHTML = `<main style="padding:32px;font-family:Inter,sans-serif"><h1 style="font-size:20px;font-weight:700">Dashboard data failed to load</h1><p style="color:#424753;margin-top:8px">${error.message}</p></main>`;
});
