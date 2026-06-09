const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});

const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });

const MONTH_ORDER = {
  jan: 1,
  fev: 2,
  mar: 3,
  abr: 4,
  mai: 5,
  jun: 6,
  jul: 7,
  ago: 8,
  set: 9,
  out: 10,
  nov: 11,
  dez: 12,
};

const RUBRICA_COLORS = [
  "#0f766e",
  "#d89b20",
  "#c45564",
  "#2563eb",
  "#7c3aed",
  "#15803d",
  "#ea580c",
  "#0891b2",
  "#b45309",
  "#be185d",
];

const PEDIDO_COLORS = [
  "#1d4ed8",
  "#0f766e",
  "#d89b20",
  "#c45564",
  "#7c3aed",
  "#15803d",
  "#ea580c",
  "#0891b2",
  "#b45309",
  "#be185d",
];

const COMPANY_PASTELS = ["#f6d7da", "#d9ebf7", "#dff2e3", "#f8e6c9", "#ece1f7", "#f9dfe8", "#dff3f2", "#f6ebd7"];

let dashboardPayload;
let validationRegistry = null;
let currentKey;
let pendingUploadFile = null;
let portfolioCatalog = [];
let selectedCompany = null;
let selectedProject = null;
let sourceValidationPassed = false;
let sourceSelections = { mapa: null, execucao: null, pessoal: [], movimentos: [] };
let sourceHandles = { pessoal: null, movimentos: null };

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function fileHref(path) {
  return `file:///${String(path || "").replace(/\\/g, "/")}`;
}

function sourceLinkHtml(path) {
  if (!path) return "";
  return `<span class="validation-open-link">[<a href="${esc(fileHref(path))}">open</a>]</span>`;
}

function fmt(value, type = "money") {
  if (type === "percent") return percent.format(value);
  if (type === "number") return number.format(value);
  return money.format(value || 0);
}

function normalizeText(value) {
  if (typeof value !== "string") return value;
  if (!value.includes("ÃƒÆ’Ã†â€™") && !value.includes("ÃƒÆ’Ã‚Â¢") && !value.includes("Ãƒâ€š")) return value;
  try {
    return decodeURIComponent(escape(value));
  } catch {
    return value;
  }
}

function normalizedSheetKey(value) {
  return String(normalizeText(value) || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

function cleanNumber(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function roundedRows(items) {
  return items
    .filter(([name, value]) => name && value)
    .map(([name, value]) => ({ name: String(normalizeText(name)), value: Math.round(value * 100) / 100 }));
}

function monthSortKey(value) {
  const [year, month] = value.split(" ");
  return Number(year) * 100 + (MONTH_ORDER[month.toLowerCase()] || 99);
}

function monthLabel(year, month) {
  if (!year || !month) return null;
  const monthText = String(month).trim();
  const monthKey = monthText.toLowerCase();
  if (!MONTH_ORDER[monthKey]) return null;
  return `${Number(year)} ${monthText}`;
}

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

function datasetProgram(dataset) {
  return normalizeText(dataset?.project?.program || dataset?.portfolio?.program || "PRR");
}

function datasetProjectName(dataset) {
  return normalizeText(dataset?.project?.name || dataset?.portfolio?.project || "Project");
}

function datasetCompanyName(dataset) {
  const raw = normalizeText(dataset?.project?.beneficiary || dataset?.portfolio?.company || dataset?.key || "Company");
  return String(raw).replace(/^\s*\d+\s*[-._]?\s*/u, "").trim();
}

function buildPortfolioCatalog() {
  const grouped = new Map();
  const visibleKeys = visibleDatasetKeys();
  Object.values(dashboardPayload.datasets)
    .filter((dataset) => visibleKeys.has(dataset.key))
    .forEach((dataset) => {
    const company = datasetCompanyName(dataset);
    const projectName = datasetProjectName(dataset);
    const program = datasetProgram(dataset);
    if (!grouped.has(company)) grouped.set(company, []);
    grouped.get(company).push({
      company,
      program,
      projectName,
      datasetKey: dataset.key,
    });
    });

  return [...grouped.entries()]
    .map(([company, projects]) => ({
      company,
      projects: projects.sort((a, b) => a.program.localeCompare(b.program) || a.projectName.localeCompare(b.projectName)),
    }))
    .sort((a, b) => a.company.localeCompare(b.company));
}

function monthIndex(data, month) {
  return data.time.months.indexOf(month);
}

function unique(values) {
  return [...new Set(values)].sort((a, b) => String(a).localeCompare(String(b)));
}

function hashText(value) {
  return String(value || "").split("").reduce((acc, char) => acc + char.charCodeAt(0), 0);
}

function colorForRubrica(name) {
  return RUBRICA_COLORS[hashText(name) % RUBRICA_COLORS.length];
}

function colorForPedido(name) {
  return PEDIDO_COLORS[hashText(name) % PEDIDO_COLORS.length];
}

function sumField(records, field) {
  return records.reduce((total, record) => total + (record[field] || 0), 0);
}

function selectedValue(id) {
  return document.getElementById(id).value;
}

function showUploadMessage(message, kind = "") {
  const el = document.getElementById("uploadMeta");
  el.textContent = message;
  el.className = `upload-meta${kind ? ` ${kind}` : ""}`;
}

function setLastUploadTime(fileName, timestamp = new Date()) {
  const el = document.getElementById("lastUploadTime");
  if (!fileName) {
    el.textContent = "No uploaded workbook yet.";
    return;
  }
  el.textContent = `Last uploaded: ${fileName} Â· ${timestamp.toLocaleString()}`;
}

function updateUploadButtonState() {
  document.getElementById("uploadWorkbookButton").disabled = !pendingUploadFile;
}

function paymentRequestRank(value) {
  const text = String(value || "");
  const match = text.match(/PTRI\s*n[Âºo]?\s*(\d+)/i) || text.match(/^(\d+)\./);
  return match ? Number(match[1]) : Number.MAX_SAFE_INTEGER;
}

function paymentRequestLabel(value) {
  return normalizeText(String(value || "").trim());
}

function paymentRequestKey(value) {
  const rank = paymentRequestRank(value);
  return Number.isFinite(rank) && rank !== Number.MAX_SAFE_INTEGER ? `PP${rank}` : "";
}

function populateDatasetSelect() {
  const select = document.getElementById("datasetSelect");
  const visibleKeys = visibleDatasetKeys();
  select.innerHTML = Object.values(dashboardPayload.datasets)
    .filter((dataset) => visibleKeys.has(dataset.key))
    .map((dataset) => `<option value="${esc(dataset.key)}">${esc(dataset.project.beneficiary || dataset.key)}</option>`)
    .join("");
  select.value = currentKey;
}

function setStepState(activeCompany = null, activeProject = null) {
  selectedCompany = activeCompany;
  selectedProject = activeProject;
  sourceValidationPassed = false;
  sourceSelections = { mapa: null, execucao: null, pessoal: [], movimentos: [] };
  sourceHandles = { pessoal: null, movimentos: null };
  document.getElementById("loadDashboardButton").disabled = true;
}

function renderCompanyStep() {
  const container = document.getElementById("companyGrid");
  container.innerHTML = portfolioCatalog
    .map(
      (item, index) => `<button type="button" class="company-card${selectedCompany === item.company ? " is-active" : ""}" data-company="${esc(item.company)}" style="--company-tone:${COMPANY_PASTELS[index % COMPANY_PASTELS.length]}">
        <strong>${esc(item.company)}</strong>
        <span>${item.projects.length} project${item.projects.length === 1 ? "" : "s"}</span>
      </button>`,
    )
    .join("");

  container.querySelectorAll("[data-company]").forEach((button) => {
    button.addEventListener("click", () => {
      setStepState(button.dataset.company, null);
      renderCompanyStep();
      renderProjectStep();
      renderSourceStep();
    });
  });
}

function renderProjectStep() {
  const container = document.getElementById("projectRows");
  if (!selectedCompany) {
    container.innerHTML = `<div class="empty-cell">Choose a company first.</div>`;
    return;
  }

  const companyEntry = portfolioCatalog.find((item) => item.company === selectedCompany);
  if (!companyEntry) {
    container.innerHTML = `<div class="empty-cell">No projects found for this company.</div>`;
    return;
  }

  const byProgram = new Map();
  companyEntry.projects.forEach((project) => {
    if (!byProgram.has(project.program)) byProgram.set(project.program, []);
    byProgram.get(project.program).push(project);
  });

  container.innerHTML = [...byProgram.entries()]
    .map(
      ([program, projects]) => `<div class="program-row">
        <div class="program-label">${esc(program)}</div>
        <div class="program-projects">
          ${projects
            .map(
              (project) => `<button type="button" class="project-chip${
                selectedProject?.datasetKey === project.datasetKey ? " is-active" : ""
              }" data-dataset-key="${esc(project.datasetKey)}">
                ${esc(project.projectName)}
              </button>`,
            )
            .join("")}
        </div>
      </div>`,
    )
    .join("");

  container.querySelectorAll("[data-dataset-key]").forEach((button) => {
    button.addEventListener("click", () => {
      const company = portfolioCatalog.find((item) => item.company === selectedCompany);
      const project = company?.projects.find((item) => item.datasetKey === button.dataset.datasetKey);
      setStepState(selectedCompany, project || null);
      renderProjectStep();
      renderSourceStep();
    });
  });
}

function sourceValuesForDataset(dataset) {
  const sourcePaths = dataset.validationSources || {};
  return {
    mapa: sourcePaths.mapaPath || dataset.project?.sourcePath || "",
    execucao: sourcePaths.execucaoPath || "",
    pessoal: sourcePaths.pessoalPath || "",
    movimentos: sourcePaths.movimentosPath || "",
  };
}

function isConfiguredDataset(dataset) {
  return !!(dataset && !dataset.project?.uploaded);
}

function useSuggestedSources() {
  if (!selectedProject) return;
  const dataset = dashboardPayload.datasets[selectedProject.datasetKey];
  const values = sourceValuesForDataset(dataset);

  sourceSelections = {
    mapa: { name: values.mapa || "Suggested Mapa source", suggestedPath: values.mapa, kind: "suggested-file" },
    execucao: { name: values.execucao || "Suggested Execução source", suggestedPath: values.execucao, kind: "suggested-file" },
    pessoal: values.pessoal ? [{ name: "Suggested Pessoal folder", suggestedPath: values.pessoal, kind: "suggested-folder" }] : [],
    movimentos: values.movimentos ? [{ name: "Suggested Movimentos folder", suggestedPath: values.movimentos, kind: "suggested-folder" }] : [],
  };

  setSourceFieldValue("sourceMapa", values.mapa || "");
  setSourceFieldValue("sourceExecucao", values.execucao || "");
  setSourceFieldValue("sourcePessoal", values.pessoal || "");
  setSourceFieldValue("sourceMovimentos", values.movimentos || "");

  setSourceHint("sourceMapaHint", values.mapa ? `Using suggested file path` : "");
  setSourceHint("sourceExecucaoHint", values.execucao ? `Using suggested file path` : "");
  setSourceHint("sourcePessoalHint", values.pessoal ? `Using suggested root folder path · pedido folders will be scanned under it` : "");
  setSourceHint("sourceMovimentosHint", values.movimentos ? `Using suggested root folder path · pedido folders will be scanned under it` : "");

  sourceValidationPassed = false;
  document.getElementById("loadDashboardButton").disabled = true;
  document.getElementById("sourceValidationMessage").textContent = "Suggested source paths applied. Validate them before loading the dashboard.";
  document.getElementById("sourceValidationMessage").className = "upload-meta";
}

function selectedFolderLabel(files) {
  const first = files?.[0];
  if (!first) return "";
  const rel = first.webkitRelativePath || "";
  return rel.includes("/") ? rel.split("/")[0] : first.name;
}

function setSourceFieldValue(inputId, value) {
  document.getElementById(inputId).value = value || "";
}

function setSourceHint(hintId, value) {
  document.getElementById(hintId).textContent = value || "";
}

function suggestedSourceHint(label, path) {
  return path ? `Suggested ${label}: ${path}` : "";
}

function resetSourcePickers() {
  sourceSelections = { mapa: null, execucao: null, pessoal: [], movimentos: [] };
  sourceHandles = { pessoal: null, movimentos: null };
  ["sourceMapaPicker", "sourceExecucaoPicker"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.value = "";
  });
}

function renderSourceStep() {
  const message = document.getElementById("sourceValidationMessage");
  if (!selectedProject) {
    ["sourceMapa", "sourceExecucao", "sourcePessoal", "sourceMovimentos"].forEach((id) => {
      document.getElementById(id).value = "";
    });
    ["sourceMapaHint", "sourceExecucaoHint", "sourcePessoalHint", "sourceMovimentosHint"].forEach((id) => setSourceHint(id, ""));
    message.textContent = "Choose a project before validating source paths.";
    message.className = "upload-meta";
    return;
  }

  const dataset = dashboardPayload.datasets[selectedProject.datasetKey];
  const values = sourceValuesForDataset(dataset);
  resetSourcePickers();
  setSourceFieldValue("sourceMapa", "");
  setSourceFieldValue("sourceExecucao", "");
  setSourceFieldValue("sourcePessoal", values.pessoal || "");
  setSourceFieldValue("sourceMovimentos", values.movimentos || "");
  setSourceHint("sourceMapaHint", values.mapa ? `Choose the mapa file for this project. Suggested source: ${values.mapa}` : "");
  setSourceHint("sourceExecucaoHint", values.execucao ? `Choose the execução file for this project. Suggested source: ${values.execucao}` : "");
  setSourceHint("sourcePessoalHint", values.pessoal ? `Derived from the project source root: ${values.pessoal}` : "");
  setSourceHint("sourceMovimentosHint", values.movimentos ? `Derived from the project source root: ${values.movimentos}` : "");

  if (isConfiguredDataset(dataset)) {
    sourceSelections = {
      mapa: null,
      execucao: null,
      pessoal: values.pessoal ? [{ name: values.pessoal, suggestedPath: values.pessoal, kind: "configured-root-folder" }] : [],
      movimentos: values.movimentos ? [{ name: values.movimentos, suggestedPath: values.movimentos, kind: "configured-root-folder" }] : [],
    };
    message.textContent = "Choose the mapa and execução files. Pessoal and movimentos will be derived from the configured project root.";
    message.className = "upload-meta";
    return;
  }

  message.textContent = "Validate the source paths before loading the dashboard.";
  message.className = "upload-meta";
}

async function validateWorkbookFile(file, expectedSheet) {
  if (file?.suggestedPath) return { ok: true, suggested: true };
  if (!file || !window.XLSX) return { ok: false, reason: "File not available." };
  try {
    const buffer = await file.arrayBuffer();
    const workbook = XLSX.read(buffer, { type: "array" });
    const expected = normalizedSheetKey(expectedSheet);
    const ok = workbook.SheetNames.some((name) => {
      const key = normalizedSheetKey(name);
      if (key === expected) return true;
      if (expected === "execucao") return key.includes("execu");
      return false;
    });
    return ok ? { ok: true } : { ok: false, reason: `Missing sheet ${expectedSheet}.` };
  } catch (error) {
    return { ok: false, reason: error.message };
  }
}

async function listDirectoryFiles(handle, prefix = "") {
  const files = [];
  if (!handle || typeof handle.values !== "function") return files;
  for await (const entry of handle.values()) {
    if (entry.kind === "file") {
      const file = await entry.getFile();
      if (!file.relativePath) {
        file.relativePath = prefix ? `${prefix}/${file.name}` : file.name;
      }
      files.push(file);
      continue;
    }
    if (entry.kind === "directory") {
      const nestedPrefix = prefix ? `${prefix}/${entry.name}` : entry.name;
      const nestedFiles = await listDirectoryFiles(entry, nestedPrefix);
      files.push(...nestedFiles);
    }
  }
  return files;
}

async function validateSourceSetup() {
  if (!selectedProject) {
    const message = document.getElementById("sourceValidationMessage");
    message.textContent = "Choose a project first.";
    message.className = "upload-meta error";
    return;
  }

  const message = document.getElementById("sourceValidationMessage");
  const dataset = dashboardPayload.datasets[selectedProject.datasetKey];
  const missing = [];
  if (!sourceSelections.mapa) missing.push("Mapa");
  if (!sourceSelections.execucao) missing.push("Execução");
  if (!sourceSelections.pessoal.length && !isConfiguredDataset(dataset)) missing.push("Pessoal");
  if (!sourceSelections.movimentos.length && !isConfiguredDataset(dataset)) missing.push("Movimentos");

  if (missing.length) {
    message.textContent = `Missing source selection: ${missing.join(", ")}.`;
    message.className = "upload-meta error";
    sourceValidationPassed = false;
    document.getElementById("loadDashboardButton").disabled = true;
    return;
  }

  message.textContent = "Validating selected sources...";
  message.className = "upload-meta";

  const mapaCheck = await validateWorkbookFile(sourceSelections.mapa, "Capa");
  if (!mapaCheck.ok) {
    message.textContent = `Mapa validation failed: ${mapaCheck.reason}`;
    message.className = "upload-meta error";
    sourceValidationPassed = false;
    document.getElementById("loadDashboardButton").disabled = true;
    return;
  }

  const execCheck = await validateWorkbookFile(sourceSelections.execucao, "Execução");
  if (!execCheck.ok) {
    message.textContent = `Execução validation failed: ${execCheck.reason}`;
    message.className = "upload-meta error";
    sourceValidationPassed = false;
    document.getElementById("loadDashboardButton").disabled = true;
    return;
  }

  const pessoalFiles = sourceHandles.pessoal
    ? await listDirectoryFiles(sourceHandles.pessoal)
    : sourceSelections.pessoal;
  const movimentosFiles = sourceHandles.movimentos
    ? await listDirectoryFiles(sourceHandles.movimentos)
    : sourceSelections.movimentos;

  const pessoalSuggested = pessoalFiles.length === 1 && pessoalFiles[0]?.suggestedPath;
  const movimentosSuggested = movimentosFiles.length === 1 && movimentosFiles[0]?.suggestedPath;

  const pessoalOk = pessoalSuggested || pessoalFiles.some((file) => /fpp[_-]?idt[_-]?pessoal/i.test(file.name));
  const movimentosOk = movimentosSuggested || movimentosFiles.some((file) => /fpp[_-]?movimentos/i.test(file.name));

  if (!pessoalOk || !movimentosOk) {
    const issues = [];
    if (!pessoalOk) issues.push("Pessoal folder missing fpp_idt_pessoal");
    if (!movimentosOk) issues.push("Movimentos folder missing fpp_movimentos");
    message.textContent = issues.join(" · ");
    message.className = "upload-meta error";
    sourceValidationPassed = false;
    document.getElementById("loadDashboardButton").disabled = true;
    return;
  }

  sourceValidationPassed = true;
  document.getElementById("loadDashboardButton").disabled = false;
  message.textContent = "OK - selected files and folders contain the source information needed to load the dashboard.";
  message.className = "upload-meta success";
}

function showDashboard() {
  if (!selectedProject || !sourceValidationPassed) return;
  currentKey = selectedProject.datasetKey;
  populateDatasetSelect();
  resetFilters(currentData());
  renderAll();
  document.getElementById("workspaceShell").hidden = true;
  document.getElementById("dashboardShell").hidden = false;
}

function showWorkspace() {
  document.getElementById("dashboardShell").hidden = true;
  document.getElementById("workspaceShell").hidden = false;
}

function attachSourcePicker(buttonId, inputId, selectionKey, inputFieldId, hintId, kind) {
  document.getElementById(buttonId).addEventListener("click", async () => {
    if (kind === "folder" && window.showDirectoryPicker) {
      try {
        const handle = await window.showDirectoryPicker();
        sourceHandles[selectionKey] = handle;
        const files = await listDirectoryFiles(handle);
        sourceSelections[selectionKey] = files;
        setSourceFieldValue(inputFieldId, handle.name || "");
        setSourceHint(hintId, `Selected folder: ${handle.name || ""} · ${files.length} files found across subfolders`);
        sourceValidationPassed = false;
        document.getElementById("loadDashboardButton").disabled = true;
        document.getElementById("sourceValidationMessage").textContent = "Validate the source paths before loading the dashboard.";
        document.getElementById("sourceValidationMessage").className = "upload-meta";
        return;
      } catch (error) {
        if (error && error.name === "AbortError") return;
      }
    }
    if (inputId) {
      document.getElementById(inputId).click();
    }
  });
  if (!inputId) return;
  document.getElementById(inputId).addEventListener("change", (event) => {
    const files = [...(event.target.files || [])];
    if (kind === "file") {
      const file = files[0] || null;
      sourceSelections[selectionKey] = file;
      setSourceFieldValue(inputFieldId, file ? file.name : "");
      setSourceHint(hintId, file ? `Selected file: ${file.name}` : "");
    } else {
      sourceHandles[selectionKey] = null;
      sourceSelections[selectionKey] = files;
      const label = selectedFolderLabel(files);
      setSourceFieldValue(inputFieldId, label);
      setSourceHint(hintId, files.length ? `Selected folder: ${label} · ${files.length} files found across subfolders` : "");
    }
    sourceValidationPassed = false;
    document.getElementById("loadDashboardButton").disabled = true;
    document.getElementById("sourceValidationMessage").textContent = "Validate the source paths before loading the dashboard.";
    document.getElementById("sourceValidationMessage").className = "upload-meta";
  });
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

function movementContributionByRubrica(data, allowedFiles) {
  const byRubrica = new Map();
  for (const record of data.movements?.records || []) {
    const fileLabel = paymentRequestLabel(record.sourceFile);
    if (allowedFiles && !allowedFiles.has(fileLabel)) continue;
    if (!record.rubrica) continue;
    if (!byRubrica.has(record.rubrica)) byRubrica.set(record.rubrica, new Map());
    const fileMap = byRubrica.get(record.rubrica);
    fileMap.set(fileLabel, (fileMap.get(fileLabel) || 0) + (record.executed || 0));
  }
  return byRubrica;
}

function renderTopMeta(data) {
  document.getElementById("projectName").textContent = normalizeText(data.project.name);
  document.getElementById("projectMeta").textContent =
    `${normalizeText(data.project.beneficiary)} Â· Code ${data.project.code} Â· Generated ${new Date(data.project.generatedAt).toLocaleString()}`;
  document.getElementById("sourceFile").textContent = normalizeText(data.project.source);
}

function renderGlobalKpis(data) {
  document.getElementById("kpis").innerHTML = [
    `<article class="kpi"><span>Total IDT eligible</span><strong>${fmt(data.kpis.eligibleTotal)}</strong></article>`,
    `<article class="kpi"><span>Total executed</span><strong>${fmt(data.kpis.executedTotal)}</strong></article>`,
    `<article class="kpi"><span>Total execution</span><strong>${fmt(data.kpis.executionRate, "percent")}</strong></article>`,
  ].join("");
}

function renderSelectedSummary(data, records) {
  const eligible = filteredApproved(data);
  const executed = sumField(records, "eligibleExecuted");
  const execution = eligible ? executed / eligible : 0;

  document.getElementById("timeSummary").innerHTML = [
    `<div class="summary-tile"><span>Selected RH eligible</span><strong>${fmt(eligible)}</strong></div>`,
    `<div class="summary-tile"><span>Selected RH executed</span><strong>${fmt(executed)}</strong></div>`,
    `<div class="summary-tile"><span>Selected RH execution</span><strong>${fmt(execution, "percent")}</strong></div>`,
  ].join("");
}

function compareChart(el, approvedRows, executedRows) {
  const executedMap = new Map(executedRows.map((row) => [row.name, row.value]));
  const approvedTotal = approvedRows.reduce((total, row) => total + row.value, 0);
  const executedTotal = executedRows.reduce((total, row) => total + row.value, 0);

  const rows = approvedRows
    .map((row) => {
      const executed = executedMap.get(row.name) || 0;
      const pct = row.value ? Math.min((executed / row.value) * 100, 100) : 0;
      return `<div class="compare-row">
        <strong>${esc(row.name)}</strong>
        <div class="bar-track progress-track" title="${fmt(executed)} executed / ${fmt(row.value)} eligible">
          <div class="bar-fill alt" style="width:${pct}%"></div>
        </div>
        <div class="bar-value">${fmt(pct / 100, "percent")}</div>
        <div class="compare-detail">${fmt(executed)} / ${fmt(row.value)}</div>
      </div>`;
    })
    .join("");

  el.innerHTML = `${rows}
    <div class="compare-total">
      <strong>Total</strong>
      <span>${fmt(executedTotal)} executed / ${fmt(approvedTotal)} eligible</span>
      <span>${approvedTotal ? fmt(executedTotal / approvedTotal, "percent") : "N/A"}</span>
    </div>`;
}

function rubricaChart(el, approvedRows, executedRows, segmentMap, visiblePedidos) {
  const executedMap = new Map(executedRows.map((row) => [row.name, row.value]));
  const approvedTotal = approvedRows.reduce((total, row) => total + row.value, 0);
  const executedTotal = executedRows.reduce((total, row) => total + row.value, 0);

  const rows = approvedRows
    .map((row) => {
      const executed = executedMap.get(row.name) || 0;
      const pct = row.value ? Math.min((executed / row.value) * 100, 100) : 0;
      const segments = (segmentMap.get(row.name) || [])
        .filter((segment) => segment.value > 0)
        .map((segment) => {
          const width = row.value ? Math.min((segment.value / row.value) * 100, 100) : 0;
          return `<div class="bar-segment" style="width:${width}%; background:${colorForPedido(segment.name)}" title="${esc(segment.name)} Â· ${fmt(segment.value)}"></div>`;
        })
        .join("");
      return `<div class="rubrica-row">
        <div class="rubrica-label">${esc(row.name)}</div>
        <div class="rubrica-body">
          <div class="bar-track progress-track" title="${fmt(executed)} executed / ${fmt(row.value)} approved">
            <div class="stack-fill" style="width:${pct}%">${segments}</div>
          </div>
          <div class="rubrica-detail-row">
            <span>${fmt(row.value)} approved</span>
            <span>${fmt(executed)} executed</span>
            <span>${fmt(pct / 100, "percent")}</span>
          </div>
        </div>
      </div>`;
    })
    .join("");

  const legend = visiblePedidos.length
    ? `<div class="pedido-legend">${visiblePedidos
        .map(
          (pedido) =>
            `<span class="legend-chip"><i style="background:${colorForPedido(pedido)}"></i>${esc(pedido)}</span>`,
        )
        .join("")}</div>`
    : "";

  el.innerHTML = `${legend}${rows}
    <div class="compare-total">
      <strong>Total</strong>
      <span>${fmt(executedTotal)} executed / ${fmt(approvedTotal)} approved</span>
      <span>${approvedTotal ? fmt(executedTotal / approvedTotal, "percent") : "N/A"}</span>
    </div>`;
}

function renderWpCompare(data, records) {
  const wp = selectedValue("wpFilter");
  const executedByWp = new Map();
  for (const record of records) {
    executedByWp.set(record.wp, (executedByWp.get(record.wp) || 0) + (record.eligibleExecuted || 0));
  }

  const approvedSource = data.financial.rhEligibleByWp || data.financial.idtEligibleByWp || [];
  const approvedRows = approvedSource.filter((row) => wp === "__all__" || row.name === wp);
  const executedRows = approvedRows.map((row) => ({ name: row.name, value: executedByWp.get(row.name) || 0 }));
  const approvedTotal = approvedRows.reduce((total, row) => total + row.value, 0);
  const executedTotal = executedRows.reduce((total, row) => total + row.value, 0);

  document.getElementById("executionRate").textContent = approvedTotal
    ? `${fmt(executedTotal)} / ${fmt(approvedTotal)} Â· ${fmt(executedTotal / approvedTotal, "percent")}`
    : "N/A";
  compareChart(document.getElementById("wpCompare"), approvedRows, executedRows);
}

function approvedRubricaRows(data) {
  const groups = new Map();

  for (const row of data.financial.approvedByWpRubrica || []) {
    if (!row.rubrica) continue;
    if (row.rubrica === "Custos com pessoal") continue;
    groups.set(row.rubrica, (groups.get(row.rubrica) || 0) + (row.approved || 0));
  }

  return [...groups.entries()]
    .map(([name, value]) => ({ name, value: Math.round(value * 100) / 100 }))
    .sort((a, b) => b.value - a.value || a.name.localeCompare(b.name));
}

function executedRubricaRows(data, allowedFiles) {
  const groups = new Map();

  for (const record of data.movements?.records || []) {
    if (!record.rubrica) continue;
    if (allowedFiles && !allowedFiles.has(paymentRequestLabel(record.sourceFile))) continue;
    groups.set(record.rubrica, (groups.get(record.rubrica) || 0) + (record.executed || 0));
  }

  return [...groups.entries()]
    .map(([name, value]) => ({ name, value: Math.round(value * 100) / 100 }))
    .sort((a, b) => b.value - a.value || a.name.localeCompare(b.name));
}

function renderRubricaChart(data) {
  const movementScope = selectedMovementScope(data);
  const approvedRows = approvedRubricaRows(data);
  const executedRows = executedRubricaRows(data, movementScope.allowed);
  const contributionMap = movementContributionByRubrica(data, movementScope.allowed);
  const visiblePedidos = [...movementScope.allowed].sort(
    (a, b) => paymentRequestRank(a) - paymentRequestRank(b) || a.localeCompare(b),
  );
  const approvedTotal = approvedRows.reduce((total, row) => total + row.value, 0);
  const executedTotal = executedRows.reduce((total, row) => total + row.value, 0);
  const movementFiles = data.movements?.files?.length || 0;
  const latestMovementMonth = (data.movements?.records || [])
    .filter((record) => movementScope.allowed.has(paymentRequestLabel(record.sourceFile)))
    .map((record) => record.month)
    .filter(Boolean)
    .sort((a, b) => monthSortKey(a) - monthSortKey(b))
    .at(-1);
  const scopeLabel =
    movementScope.selected === "__all__"
      ? "All pedidos cumulative"
      : `Through ${movementScope.latest}`;

  document.getElementById("rubricaChartMeta").textContent = approvedRows.length
    ? `Global non-RH view Â· ${approvedRows.length} rubricas Â· ${fmt(executedTotal)} executed / ${fmt(approvedTotal)} approved Â· ${scopeLabel} Â· values through ${latestMovementMonth || "latest loaded file"} Â· ${movementScope.count || movementFiles} payment-request files`
    : "No non-RH rubricas loaded";
  const segmentRows = new Map(
    [...contributionMap.entries()].map(([rubrica, perFileMap]) => [
      rubrica,
      visiblePedidos.map((pedido) => ({ name: pedido, value: perFileMap.get(pedido) || 0 })),
    ]),
  );
  rubricaChart(document.getElementById("rubricaCompare"), approvedRows, executedRows, segmentRows, visiblePedidos);
}

function diffClass(diffRatio, thresholds) {
  if (diffRatio >= thresholds.error) return "diff-error";
  if (diffRatio >= thresholds.warn) return "diff-warn";
  return "";
}

function renderValidationTable(tableId, title, matrixRows, periods, thresholds) {
  const table = document.getElementById(tableId);
  if (!matrixRows?.length) {
    table.innerHTML = `<tbody><tr><td class="empty-cell">No validation data available.</td></tr></tbody>`;
    return;
  }

  const visiblePeriods = periods || [];

  const hasOverallRow = matrixRows.some((row) => row.name === "Overall");
  const detailRows = hasOverallRow ? matrixRows.filter((row) => row.name !== "Overall") : matrixRows;
  const overallRow = hasOverallRow ? matrixRows.find((row) => row.name === "Overall") : null;

  const overall = {
    cells: visiblePeriods.map((_, index) =>
      detailRows.reduce(
        (acc, row) => {
          acc.source += row.cells[index]?.source || 0;
          acc.rebuilt += row.cells[index]?.rebuilt || 0;
          return acc;
        },
        { source: 0, rebuilt: 0 },
      ),
    ),
    total: detailRows.reduce(
      (acc, row) => {
        acc.source += row.total?.source || 0;
        acc.rebuilt += row.total?.rebuilt || 0;
        return acc;
      },
      { source: 0, rebuilt: 0 },
    ),
  };

  table.innerHTML = `
    <thead>
      <tr>
        <th class="section-label">${esc(title)}</th>
        ${visiblePeriods.map((period) => `<th>${esc(period.label)}</th>`).join("")}
        <th>Total</th>
      </tr>
    </thead>
    <tbody>
      ${detailRows
        .map((row) => {
          const cells = row.cells
            .slice(0, visiblePeriods.length)
            .map((cell) => {
              const klass = diffClass(cell.diffRatio, thresholds);
              return `<td class="validation-cell ${klass}">
                <strong>Calc ${fmt(cell.rebuilt)}</strong>
                <span>Report ${fmt(cell.source)}</span>
                <em>Diff ${fmt(cell.diffRatio, "percent")}</em>
              </td>`;
            })
            .join("");
          const totalClass = diffClass(row.total.diffRatio, thresholds);
          return `<tr>
            <td><strong>${esc(row.name)}</strong></td>
            ${cells}
            <td class="validation-cell ${totalClass}">
              <strong>Calc ${fmt(row.total.rebuilt)}</strong>
              <span>Report ${fmt(row.total.source)}</span>
              <em>Diff ${fmt(row.total.diffRatio, "percent")}</em>
            </td>
          </tr>`;
        })
        .join("")}
      ${
        overallRow
          ? `<tr class="validation-overall-row">
        <td><strong>${esc(overallRow.name)}</strong></td>
        ${overallRow.cells
          .slice(0, visiblePeriods.length)
          .map((cell) => {
            const klass = diffClass(cell.diffRatio, thresholds);
            return `<td class="validation-cell ${klass}">
              <strong>Calc ${fmt(cell.rebuilt)}</strong>
              <span>Report ${fmt(cell.source)}</span>
              <em>Diff ${fmt(cell.diffRatio, "percent")}</em>
            </td>`;
          })
          .join("")}
        <td class="validation-cell ${diffClass(overallRow.total.diffRatio, thresholds)}">
          <strong>Calc ${fmt(overallRow.total.rebuilt)}</strong>
          <span>Report ${fmt(overallRow.total.source)}</span>
          <em>Diff ${fmt(overallRow.total.diffRatio, "percent")}</em>
        </td>
      </tr>`
          : `<tr class="validation-overall-row">
        <td><strong>Overall</strong></td>
        ${overall.cells
          .map((cell) => {
            const diffRatio = cell.source ? Math.abs(cell.rebuilt - cell.source) / cell.source : cell.rebuilt ? 1 : 0;
            const klass = diffClass(diffRatio, thresholds);
            return `<td class="validation-cell ${klass}">
              <strong>Calc ${fmt(cell.rebuilt)}</strong>
              <span>Report ${fmt(cell.source)}</span>
              <em>Diff ${fmt(diffRatio, "percent")}</em>
            </td>`;
          })
          .join("")}
        ${(() => {
          const diffRatio = overall.total.source ? Math.abs(overall.total.rebuilt - overall.total.source) / overall.total.source : overall.total.rebuilt ? 1 : 0;
          const klass = diffClass(diffRatio, thresholds);
          return `<td class="validation-cell ${klass}">
            <strong>Calc ${fmt(overall.total.rebuilt)}</strong>
            <span>Report ${fmt(overall.total.source)}</span>
            <em>Diff ${fmt(diffRatio, "percent")}</em>
          </td>`;
        })()}
      </tr>`
      }
    </tbody>`;
}

function renderValidationSourceTable(data) {
  const container = document.getElementById("validationSourceTable");
  const rhMatrix = data.validation?.pessoalMatrix || data.validation?.rhMatrix || [];
  const periods = data.validation?.periods || [];

  if (!rhMatrix.length) {
    container.innerHTML = `<div class="empty-cell">No mapa values available.</div>`;
    return;
  }

  const mapaRows = rhMatrix
    .map((row) => {
      const rebuiltCells = row.cells.slice(0, periods.length).map((cell) => `<td class="num">${fmt(cell.rebuilt)}</td>`).join("");
      return `<tr>
        <td><strong>${esc(row.name)}</strong></td>
        ${rebuiltCells}
        <td class="num"><strong>${fmt(row.total.rebuilt)}</strong></td>
        </tr>`;
    })
    .join("");

  const mapaOverall = {
    cells: periods.map((_, index) => rhMatrix.reduce((total, row) => total + (row.cells[index]?.rebuilt || 0), 0)),
    total: rhMatrix.reduce((total, row) => total + (row.total?.rebuilt || 0), 0),
  };

  container.innerHTML = `
    <table class="validation-table">
      <thead>
        <tr>
          <th class="section-label">Mapa rebuilt RH money</th>
          ${periods.map((period) => `<th>${esc(period.label)}</th>`).join("")}
          <th>Total</th>
        </tr>
      </thead>
      <tbody>
        ${mapaRows}
        <tr class="validation-overall-row">
          <td><strong>Overall</strong></td>
          ${mapaOverall.cells.map((value) => `<td class="num"><strong>${fmt(value)}</strong></td>`).join("")}
          <td class="num"><strong>${fmt(mapaOverall.total)}</strong></td>
        </tr>
      </tbody>
    </table>`;
}

function renderMovementReferenceTable(data) {
  const container = document.getElementById("movementReferenceTable");
  const referenceRows = data.movements?.referenceRows || [];
  const visiblePeriods = data.validation?.periods || [];

  if (!referenceRows.length || !visiblePeriods.length) {
    container.innerHTML = "";
    return;
  }

  const periodKeys = visiblePeriods.map((period) => period.key);
  const investmentRows = data.movements?.pedidoInvestmentRows || [];
  const valuesByOrder = new Map();
  for (const record of investmentRows) {
    const orderNumber = Number(record.orderNumber);
    const pedido = record.pedido;
    if (!orderNumber || !pedido || !periodKeys.includes(pedido)) continue;
    if (!valuesByOrder.has(orderNumber)) valuesByOrder.set(orderNumber, new Map());
    const bucket = valuesByOrder.get(orderNumber);
    const value = Number(record.investmentAmount || 0);
    bucket.set(pedido, (bucket.get(pedido) || 0) + value);
  }

  const totals = visiblePeriods.map((period) =>
    referenceRows.reduce((sum, row) => sum + (valuesByOrder.get(Number(row.orderNumber))?.get(period.key) || 0), 0),
  );
  const grandTotal = totals.reduce((sum, value) => sum + value, 0);

  container.innerHTML = `
    <table class="validation-table movement-reference-table">
      <thead>
        <tr>
          <th class="section-label">Nº ordem (mapa investim)</th>
          ${visiblePeriods.map((period) => `<th>${esc(period.label)}</th>`).join("")}
          <th>Total</th>
        </tr>
      </thead>
      <tbody>
        ${referenceRows
          .map((row) => {
            const values = visiblePeriods.map((period) => valuesByOrder.get(Number(row.orderNumber))?.get(period.key) || 0);
            const total = values.reduce((sum, value) => sum + value, 0);
            return `<tr>
            <td>${esc(row.label || "")}</td>
            ${values.map((value) => `<td class="num">${value ? fmt(value) : ""}</td>`).join("")}
            <td class="num"><strong>${total ? fmt(total) : ""}</strong></td>
          </tr>`;
          })
          .join("")}
        <tr class="validation-overall-row">
          <td><strong>Overall</strong></td>
          ${totals.map((value) => `<td class="num"><strong>${value ? fmt(value) : ""}</strong></td>`).join("")}
          <td class="num"><strong>${fmt(grandTotal)}</strong></td>
        </tr>
      </tbody>
    </table>`;
}

function renderValidationSection(data) {
  const section = document.getElementById("validationSection");
  const validation = data.validation;
  if (!validation) {
    section.style.display = "none";
    return;
  }

  section.style.display = "";
  const thresholds = {
    warn: validation.thresholdWarn || 0.01,
    error: validation.thresholdError || 0.02,
  };
  document.getElementById("validationMeta").textContent =
    `Source: ExecuÃ§Ã£o workbook Â· showing all pedidos Â· red above ${fmt(thresholds.error, "percent")} Â· amber above ${fmt(thresholds.warn, "percent")}`;

  renderValidationTable("validationSummaryTable", "ExecuÃ§Ã£o comparison", validation.summaryMatrix, validation.periods, thresholds);
  renderValidationTable("validationRhTable", "Pessoal Â· RH by WP", validation.pessoalMatrix || validation.rhMatrix, validation.periods, thresholds);
  renderValidationSourceTable(data);
  renderMovementReferenceTable(data);
}

function renderMatrix(data, records) {
  const months = filteredMonths(data);
  const people = unique(records.map((record) => record.person));
  const hoursByCell = new Map();
  const moneyByPerson = new Map();
  let max = 0;

  for (const record of records) {
    const key = `${record.person}|${record.month}`;
    const value = (hoursByCell.get(key) || 0) + record.hours;
    hoursByCell.set(key, value);
    moneyByPerson.set(record.person, (moneyByPerson.get(record.person) || 0) + (record.eligibleExecuted || 0));
    max = Math.max(max, value);
  }

  const heat = (value) => {
    if (!value || !max) return "heat-0";
    const bucket = Math.ceil((value / max) * 4);
    return `heat-${Math.max(1, Math.min(4, bucket))}`;
  };

  document.getElementById("matrixMeta").textContent = `${people.length} collaborators Â· ${months.length} months`;
  document.getElementById("peopleMatrix").innerHTML = `
    <thead>
      <tr>
        <th>Person</th>
        ${months.map((month) => `<th class="num">${esc(month)}</th>`).join("")}
        <th class="num">Hours</th>
        <th class="num">Executed</th>
      </tr>
    </thead>
    <tbody>
      ${people
        .map((person) => {
          let rowTotal = 0;
          const cells = months
            .map((month) => {
              const value = Math.round((hoursByCell.get(`${person}|${month}`) || 0) * 100) / 100;
              rowTotal += value;
              return `<td class="num ${heat(value)}">${value ? fmt(value, "number") : ""}</td>`;
            })
            .join("");
          return `<tr>
            <td>${esc(person)}</td>
            ${cells}
            <td class="num"><strong>${fmt(rowTotal, "number")}</strong></td>
            <td class="num"><strong>${fmt(moneyByPerson.get(person) || 0)}</strong></td>
          </tr>`;
        })
        .join("")}
    </tbody>`;
}

function renderAll() {
  const data = currentData();
  const records = selectedRecords(data);
  renderTopMeta(data);
  renderGlobalKpis(data);
  renderWpCompare(data, records);
  renderSelectedSummary(data, records);
  renderMatrix(data, records);
  renderRubricaChart(data);
  renderValidationSection(data);
}

function collaboratorName(value) {
  const text = normalizeText(value);
  if (typeof text !== "string") return null;
  const clean = text.trim();
  if (clean.startsWith("AG") && clean.includes(" - ")) {
    return clean.split(" - ", 2)[1].trim() || clean.split(" - ", 2)[0].trim();
  }
  return null;
}

function beneficiaryFromSheet(rows) {
  for (let i = 12; i < Math.min(rows.length, 90); i += 1) {
    if (normalizeText(rows[i]?.[0]) === "x") {
      return normalizeText(rows[i]?.[1] || "");
    }
  }
  return "";
}

function eligibleFromMode(originalEligible, changedEligible, mode) {
  if (mode === "changed_only") return changedEligible;
  if (mode === "original_only") return originalEligible;
  return changedEligible || originalEligible;
}

function buildDatasetFromWorkbook(workbook, fileName, existingDataset = null) {
  const investSheet = workbook.Sheets["Investimentos"];
  const capaSheet = workbook.Sheets["Capa"];
  if (!investSheet || !capaSheet) {
    throw new Error("Workbook needs at least 'Investimentos' and 'Capa' sheets.");
  }

  const investRows = XLSX.utils.sheet_to_json(investSheet, { header: 1, raw: true });
  const capaRows = XLSX.utils.sheet_to_json(capaSheet, { header: 1, raw: true });
  const eligibleMode = existingDataset?.rules?.eligibleMode || "prefer_changed_else_original";

  const idtEligibleByWp = new Map();
  const personMonthWpHours = new Map();
  const personMonthWpMoney = new Map();
  const projectMonths = new Set();
  const peopleHours = new Map();
  const peopleMoney = new Map();
  const personWpMoney = new Map();

  for (let rowIndex = 8; rowIndex < investRows.length; rowIndex += 1) {
    const row = investRows[rowIndex] || [];
    const wp = normalizeText(row[1]);
    const tipologia = normalizeText(row[2]);
    const originalEligible = cleanNumber(row[6]);
    const changedEligible = cleanNumber(row[14]);
    const eligible = eligibleFromMode(originalEligible, changedEligible, eligibleMode);
    if (wp && tipologia === "IDT" && eligible) {
      idtEligibleByWp.set(wp, (idtEligibleByWp.get(wp) || 0) + eligible);
    }
  }

  const blocked = new Set([
    "WP 1",
    "WP 9",
    "WP 10",
    "WP 11",
    "WP 14",
    "WP 16",
    "WP 17",
    "WP 18",
    "WP 19",
    "WP 20",
    "WP 21",
    "WP 22",
    "Total",
    "Taxa imputaÃƒÂ§ÃƒÂ£o",
    "Taxa SS",
    "SalÃƒÂ¡rio base",
    "Valor ElegÃƒÂ­vel",
    "Horas trabalhÃƒÂ¡veis",
    "Faltas",
    "Ano",
  ]);

  workbook.SheetNames.filter((name) => name.startsWith("Mapa de horas_WP")).forEach((sheetName) => {
    const wp = normalizeText(sheetName.replace("Mapa de horas_", ""));
    const rows = XLSX.utils.sheet_to_json(workbook.Sheets[sheetName], { header: 1, raw: true });
    let currentPerson = null;
    let currentYears = [];
    let currentMonths = [];

    for (let rowIndex = 0; rowIndex < rows.length; rowIndex += 1) {
      const row = rows[rowIndex] || [];
      const label = normalizeText(row[1]);
      const nextLabel = normalizeText(rows[rowIndex + 1]?.[1]);
      let person = collaboratorName(label);
      if (!person && typeof label === "string" && nextLabel === "Ano") {
        const raw = label.trim();
        if (raw && !blocked.has(raw) && !raw.startsWith("Atividade")) {
          person = raw;
        }
      }

      if (person) {
        currentPerson = person;
        currentYears = [];
        currentMonths = [];
        continue;
      }

      if (label === "Ano") {
        currentYears = [];
        let activeYear = null;
        for (const value of row.slice(2, 59)) {
          if (typeof value === "number") activeYear = Number(value);
          currentYears.push(activeYear);
        }
        continue;
      }

      if (typeof label === "string" && label.toLowerCase().includes("calend")) {
        currentMonths = row.slice(2, 59);
        continue;
      }

      if (typeof label === "string" && label.toLowerCase().includes("valor eleg") && currentPerson) {
        row.slice(2, 59).forEach((value, index) => {
          const amount = cleanNumber(value);
          const period = monthLabel(currentYears[index], currentMonths[index]);
          if (!amount || !period) return;
          projectMonths.add(period);
          const cellKey = `${currentPerson}|${wp}|${period}`;
          const wpKey = `${currentPerson}|${wp}`;
          personMonthWpMoney.set(cellKey, (personMonthWpMoney.get(cellKey) || 0) + amount);
          peopleMoney.set(currentPerson, (peopleMoney.get(currentPerson) || 0) + amount);
          personWpMoney.set(wpKey, (personWpMoney.get(wpKey) || 0) + amount);
        });
        continue;
      }

      if (typeof label === "string" && label.trim().toLowerCase().startsWith("atividade") && currentPerson) {
        row.slice(2, 59).forEach((value, index) => {
          const hours = cleanNumber(value);
          const period = monthLabel(currentYears[index], currentMonths[index]);
          if (!hours || !period) return;
          projectMonths.add(period);
          const cellKey = `${currentPerson}|${wp}|${period}`;
          personMonthWpHours.set(cellKey, (personMonthWpHours.get(cellKey) || 0) + hours);
          peopleHours.set(currentPerson, (peopleHours.get(currentPerson) || 0) + hours);
        });
      }
    }
  });

  const months = [...projectMonths].sort((a, b) => monthSortKey(a) - monthSortKey(b));
  const monthIndexMap = new Map(months.map((month, index) => [month, index]));
  const records = [];

  for (const [key, hours] of personMonthWpHours.entries()) {
    const [person, wp, month] = key.split("|");
    records.push({
      person,
      wp,
      month,
      monthIndex: monthIndexMap.get(month) || 0,
      hours: Math.round(hours * 100) / 100,
      eligibleExecuted: Math.round((personMonthWpMoney.get(key) || 0) * 100) / 100,
    });
  }

  const executedByWp = new Map();
  for (const [key, value] of personWpMoney.entries()) {
    const [, wp] = key.split("|");
    executedByWp.set(wp, (executedByWp.get(wp) || 0) + value);
  }

  const projectName = normalizeText(capaRows[5]?.[2] || "Uploaded project");
  const projectCode = capaRows[6]?.[2] || "";
  const beneficiary = beneficiaryFromSheet(capaRows) || fileName.replace(/\.[^.]+$/, "");

  const eligibleTotal = [...idtEligibleByWp.values()].reduce((sum, value) => sum + value, 0);
  const executedTotal = [...peopleMoney.values()].reduce((sum, value) => sum + value, 0);
  const hoursTotal = [...peopleHours.values()].reduce((sum, value) => sum + value, 0);
  const uploadKey = `upload_${Date.now()}`;

  return {
    key: uploadKey,
    project: {
      name: projectName,
      beneficiary,
      code: projectCode,
      source: fileName,
      generatedAt: new Date().toISOString(),
      uploaded: true,
    },
    kpis: {
      eligibleTotal: Math.round(eligibleTotal * 100) / 100,
      executedTotal: Math.round(executedTotal * 100) / 100,
      executionRate: eligibleTotal ? Math.round((executedTotal / eligibleTotal) * 10000) / 10000 : 0,
      hoursTotal: Math.round(hoursTotal * 100) / 100,
      collaboratorsTotal: peopleHours.size,
    },
    financial: {
      idtEligibleByWp: roundedRows([...idtEligibleByWp.entries()].sort((a, b) => String(a[0]).localeCompare(String(b[0])))),
      executedByWpFromHours: roundedRows([...executedByWp.entries()].sort((a, b) => String(a[0]).localeCompare(String(b[0])))),
      approvedByWpRubrica: [],
    },
    movements: {
      files: [],
      records: [],
    },
    rules: {
      eligibleMode,
    },
    time: {
      months,
      records: records.sort((a, b) => a.monthIndex - b.monthIndex || a.person.localeCompare(b.person) || a.wp.localeCompare(b.wp)),
    },
  };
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

function handleWorkbookPicked(event) {
  const file = event.target.files?.[0] || null;
  pendingUploadFile = file;
  updateUploadButtonState();
  if (!file) {
    showUploadMessage("Upload another Excel workbook to add it as a selectable company.");
    return;
  }
  showUploadMessage(`${file.name} selected. Click 'Add To Dashboard' to import it.`);
}

async function confirmWorkbookUpload() {
  const file = pendingUploadFile;
  if (!file) {
    showUploadMessage("Choose an Excel workbook first.", "error");
    return;
  }
  if (!window.XLSX) {
    showUploadMessage("Workbook import is unavailable because the spreadsheet library did not load.", "error");
    return;
  }

  showUploadMessage(`Reading ${file.name}...`);
  try {
    const buffer = await file.arrayBuffer();
    const workbook = XLSX.read(buffer, { type: "array" });
    const provisionalDataset = buildDatasetFromWorkbook(workbook, file.name);
    const existingKey = findDatasetKeyByBeneficiary(provisionalDataset.project.beneficiary);
    const existingDataset = existingKey ? dashboardPayload.datasets[existingKey] : null;
    const dataset = buildDatasetFromWorkbook(workbook, file.name, existingDataset);

    if (existingKey) {
      dataset.key = existingKey;
      dashboardPayload.datasets[existingKey] = dataset;
      currentKey = existingKey;
    } else {
      dashboardPayload.datasets[dataset.key] = dataset;
      currentKey = dataset.key;
    }

    portfolioCatalog = buildPortfolioCatalog();
    populateDatasetSelect();
    renderCompanyStep();
    renderProjectStep();
    renderSourceStep();
    showUploadMessage(
      existingKey
        ? `${file.name} updated the existing company in the dashboard.`
        : `${file.name} added to the dashboard selector.`,
      "success",
    );
    setLastUploadTime(file.name);
  } catch (error) {
    showUploadMessage(`Could not import ${file.name}: ${error.message}`, "error");
  } finally {
    pendingUploadFile = null;
    document.getElementById("workbookUpload").value = "";
    updateUploadButtonState();
  }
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
  portfolioCatalog = buildPortfolioCatalog();

  populateDatasetSelect();
  resetFilters(currentData());
  renderAll();
  renderCompanyStep();
  renderProjectStep();
  renderSourceStep();
  setLastUploadTime("");
  updateUploadButtonState();

  document.getElementById("datasetSelect").addEventListener("change", (event) => {
    currentKey = event.target.value;
    resetFilters(currentData());
    renderAll();
  });

  document.getElementById("workbookUpload").addEventListener("change", handleWorkbookPicked);
  document.getElementById("uploadWorkbookButton").addEventListener("click", confirmWorkbookUpload);
  document.getElementById("validateSourcesButton").addEventListener("click", validateSourceSetup);
  document.getElementById("useSuggestedSourcesButton").addEventListener("click", useSuggestedSources);
  document.getElementById("loadDashboardButton").addEventListener("click", showDashboard);
  document.getElementById("backToWorkspaceButton").addEventListener("click", showWorkspace);
  attachSourcePicker("pickSourceMapa", "sourceMapaPicker", "mapa", "sourceMapa", "sourceMapaHint", "file");
  attachSourcePicker("pickSourceExecucao", "sourceExecucaoPicker", "execucao", "sourceExecucao", "sourceExecucaoHint", "file");
  attachSourcePicker("pickSourcePessoal", null, "pessoal", "sourcePessoal", "sourcePessoalHint", "folder");
  attachSourcePicker("pickSourceMovimentos", null, "movimentos", "sourceMovimentos", "sourceMovimentosHint", "folder");

  ["personFilter", "wpFilter", "yearFilter", "fromMonthFilter", "untilMonthFilter", "movementFileFilter"].forEach((id) => {
    document.getElementById(id).addEventListener("change", () => renderAll());
  });
}

load().catch((error) => {
  document.body.innerHTML = `<main class="shell"><section class="panel"><h1>Dashboard data failed to load</h1><p class="meta">${error.message}</p></section></main>`;
});

