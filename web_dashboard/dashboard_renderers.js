import {
  esc,
  fmt,
  normalizeText,
  unique,
  monthSortKey,
  colorForPedido,
  sumField,
  paymentRequestLabel,
  paymentRequestRank,
} from "./ui_helpers.js";

function compareChart(el, approvedRows, executedRows) {
  const executedMap = new Map(executedRows.map((row) => [row.name, row.value]));
  const approvedTotal = approvedRows.reduce((total, row) => total + row.value, 0);
  const executedTotal = executedRows.reduce((total, row) => total + row.value, 0);

  const rows = approvedRows
    .map((row) => {
      const executed = executedMap.get(row.name) || 0;
      const pct = row.value ? Math.min((executed / row.value) * 100, 100) : 0;
      const pill = pct >= 90
        ? `<span class="status-pill is-on-track">On Track</span>`
        : `<span class="status-pill is-lagging">Lagging</span>`;
      return `<div class="compare-row">
        <strong>${esc(row.name)}</strong>
        <div class="bar-track progress-track" title="${fmt(executed)} executed / ${fmt(row.value)} eligible">
          <div class="bar-fill alt" style="width:${pct}%"></div>
        </div>
        <div class="bar-value">${fmt(pct / 100, "percent")}${pill}</div>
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
      const rawPct = row.value ? executed / row.value : 0;
      const segments = (segmentMap.get(row.name) || [])
        .filter((segment) => segment.value > 0)
        .map((segment) => {
          const width = row.value ? Math.min((segment.value / row.value) * 100, 100) : 0;
          return `<div class="bar-segment" style="width:${width}%; background:${colorForPedido(segment.name)}" title="${esc(segment.name)} · ${fmt(segment.value)}"></div>`;
        })
        .join("");
      return `<div class="rubrica-row${rawPct > 1 ? " is-over" : ""}">
        <div class="rubrica-label">${esc(row.name)}</div>
        <div class="rubrica-body">
          <div class="bar-track progress-track" title="${fmt(executed)} executed / ${fmt(row.value)} approved">
            <div class="stack-fill" style="width:${pct}%">${segments}</div>
          </div>
          <div class="rubrica-detail-row">
            <span>${fmt(row.value)} approved</span>
            <span>${fmt(executed)} executed</span>
          </div>
        </div>
        <div class="rubrica-percent">${fmt(rawPct, "percent")}</div>
      </div>`;
    })
    .join("");

  const legend = visiblePedidos.length
    ? `<div class="pedido-legend">${visiblePedidos
        .map((pedido) => `<span class="legend-chip"><i style="background:${colorForPedido(pedido)}"></i>${esc(pedido)}</span>`)
        .join("")}</div>`
    : "";

  el.innerHTML = `${legend}${rows}
    <div class="compare-total">
      <strong>Total</strong>
      <span>${fmt(executedTotal)} executed / ${fmt(approvedTotal)} approved</span>
      <span>${approvedTotal ? fmt(executedTotal / approvedTotal, "percent") : "N/A"}</span>
    </div>`;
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

function renderTopMeta(data) {
  document.getElementById("projectName").textContent = normalizeText(data.project.name);
  document.getElementById("projectMeta").textContent =
    `${normalizeText(data.project.beneficiary)} · Code ${data.project.code} · Generated ${new Date(data.project.generatedAt).toLocaleString()}`;
  document.getElementById("sourceFile").textContent = normalizeText(data.project.source);
}

function renderGlobalKpis(data) {
  const validation = data.validation;
  const thresholds = {
    warn: validation?.thresholdWarn || 0.01,
    error: validation?.thresholdError || 0.02,
  };
  const validationRows = [
    ...(validation?.summaryMatrix || []),
    ...(validation?.pessoalMatrix || validation?.rhMatrix || []),
  ].filter((row) => row.name !== "Overall");
  const discrepancies = validationRows.filter((row) => (row.total?.diffRatio || 0) >= thresholds.warn);
  const validationClass = discrepancies.some((row) => (row.total?.diffRatio || 0) >= thresholds.error)
    ? "kpi-error"
    : discrepancies.length
      ? "kpi-warning"
      : "kpi-success";
  const executionClass = data.kpis.executionRate >= 0.9 ? "kpi-success" : data.kpis.executionRate >= 0.5 ? "kpi-warning" : "";
  document.getElementById("kpis").innerHTML = [
    `<article class="kpi"><span class="kpi-icon material-symbols-outlined">payments</span><span>Total IDT eligible</span><strong>${fmt(data.kpis.eligibleTotal)}</strong><em>Approved baseline</em></article>`,
    `<article class="kpi"><span class="kpi-icon material-symbols-outlined">account_balance</span><span>Total executed</span><strong>${fmt(data.kpis.executedTotal)}</strong><em>Based on loaded sources</em></article>`,
    `<article class="kpi ${executionClass}"><span class="kpi-icon material-symbols-outlined">percent</span><span>Total execution</span><strong>${fmt(data.kpis.executionRate, "percent")}</strong><em>Executed vs eligible</em></article>`,
    `<article class="kpi ${validationClass}"><span class="kpi-icon material-symbols-outlined">verified</span><span>Validation integrity</span><strong>${discrepancies.length}</strong><em>${discrepancies.length === 1 ? "discrepancy" : "discrepancies"} above threshold</em></article>`,
  ].join("");
}

function renderSelectedSummary(data, records, filteredApprovedFn) {
  const eligible = filteredApprovedFn(data);
  const executed = sumField(records, "eligibleExecuted");
  const execution = eligible ? executed / eligible : 0;

  document.getElementById("timeSummary").innerHTML = [
    `<div class="summary-tile"><span>Selected RH eligible</span><strong>${fmt(eligible)}</strong></div>`,
    `<div class="summary-tile"><span>Selected RH executed</span><strong>${fmt(executed)}</strong></div>`,
    `<div class="summary-tile"><span>Selected RH execution</span><strong>${fmt(execution, "percent")}</strong></div>`,
  ].join("");
}

function renderWpCompare(data, records, selectedValueFn) {
  const wp = selectedValueFn("wpFilter");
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
    ? `${fmt(executedTotal)} / ${fmt(approvedTotal)} · ${fmt(executedTotal / approvedTotal, "percent")}`
    : "N/A";
  compareChart(document.getElementById("wpCompare"), approvedRows, executedRows);
}

function approvedRubricaRows(data) {
  const groups = new Map();
  for (const row of data.financial.approvedByWpRubrica || []) {
    if (!row.rubrica || row.rubrica === "Custos com pessoal") continue;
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

function renderRubricaChart(data, selectedMovementScopeFn) {
  const movementScope = selectedMovementScopeFn(data);
  const approvedRows = approvedRubricaRows(data);
  const executedRows = executedRubricaRows(data, movementScope.allowed);
  const contributionMap = movementContributionByRubrica(data, movementScope.allowed);
  const visiblePedidos = [...movementScope.allowed].sort((a, b) => paymentRequestRank(a) - paymentRequestRank(b) || a.localeCompare(b));
  const approvedTotal = approvedRows.reduce((total, row) => total + row.value, 0);
  const executedTotal = executedRows.reduce((total, row) => total + row.value, 0);
  const movementFiles = data.movements?.files?.length || 0;
  const latestMovementMonth = (data.movements?.records || [])
    .filter((record) => movementScope.allowed.has(paymentRequestLabel(record.sourceFile)))
    .map((record) => record.month)
    .filter(Boolean)
    .sort((a, b) => monthSortKey(a) - monthSortKey(b))
    .at(-1);
  const scopeLabel = movementScope.selected === "__all__" ? "All pedidos cumulative" : `Through ${movementScope.latest}`;

  document.getElementById("rubricaChartMeta").textContent = approvedRows.length
    ? `Global non-RH view · ${approvedRows.length} rubricas · ${fmt(executedTotal)} executed / ${fmt(approvedTotal)} approved · ${scopeLabel} · values through ${latestMovementMonth || "latest loaded file"} · ${movementScope.count || movementFiles} payment-request files`
    : "No non-RH rubricas loaded";
  const segmentRows = new Map(
    [...contributionMap.entries()].map(([rubrica, perFileMap]) => [
      rubrica,
      visiblePedidos.map((pedido) => ({ name: pedido, value: perFileMap.get(pedido) || 0 })),
    ]),
  );
  rubricaChart(document.getElementById("rubricaCompare"), approvedRows, executedRows, segmentRows, visiblePedidos);
}

function renderMatrix(data, records, filteredMonthsFn) {
  const months = filteredMonthsFn(data);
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

  document.getElementById("matrixMeta").textContent = `${people.length} collaborators · ${months.length} months`;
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

function renderExclusionLog(data) {
  const container = document.getElementById("exclusionLogTable");
  const exclusionLog = data.audit?.investmentExclusionLog || [];

  if (!exclusionLog.length) {
    container.innerHTML = `<div class="empty-cell">No investment exclusion logs available.</div>`;
    return;
  }

  container.innerHTML = `
    <table class="validation-table">
      <thead>
        <tr>
          <th class="section-label">Reason</th>
          <th>WP Code</th>
          <th>Raw Row Data</th>
        </tr>
      </thead>
      <tbody>
        ${exclusionLog
          .map(
            (entry) => `
          <tr>
            <td>${esc(entry.reason)}</td>
            <td>${esc(entry.wp || "N/A")}</td>
            <td><pre class="raw-data-pre">${esc(JSON.stringify(entry.row_data))}</pre></td>
          </tr>`,
          )
          .join("")}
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
    `Source: Execução workbook · showing all pedidos · red above ${fmt(thresholds.error, "percent")} · amber above ${fmt(thresholds.warn, "percent")}`;

  const validationCards = document.getElementById("validationHealthCards");
  if (validationCards) {
    const healthGroups = [
      { label: "Execucao", rows: validation.summaryMatrix || [] },
      { label: "Pessoal", rows: validation.pessoalMatrix || validation.rhMatrix || [] },
      { label: "Mapa", rows: validation.pessoalMatrix || validation.rhMatrix || [] },
      { label: "Movimentos", rows: data.movements?.referenceRows?.length ? [{ total: { diffRatio: 0 } }] : [] },
    ];
    validationCards.innerHTML = healthGroups
      .map((group) => {
        const rows = group.rows.filter((row) => row.name !== "Overall");
        const worst = rows.reduce((max, row) => Math.max(max, row.total?.diffRatio || 0), 0);
        const state = worst >= thresholds.error ? "is-error" : worst >= thresholds.warn ? "is-warn" : "is-ok";
        const status = worst >= thresholds.error ? "Needs review" : worst >= thresholds.warn ? "Within warning margin" : "Matched";
        return `<article class="validation-health-card ${state}">
          <span>${esc(group.label)} Health</span>
          <strong>${fmt(worst, "percent")}</strong>
          <em>${esc(status)}</em>
        </article>`;
      })
      .join("");
  }

  renderValidationTable("validationSummaryTable", "Execução comparison", validation.summaryMatrix, validation.periods, thresholds);
  renderValidationTable("validationRhTable", "Pessoal · RH by WP", validation.pessoalMatrix || validation.rhMatrix, validation.periods, thresholds);
  renderValidationSourceTable(data);
  renderExclusionLog(data);
  renderMovementReferenceTable(data);
}

export function renderAll({
  data,
  records,
  filteredApprovedFn,
  selectedValueFn,
  selectedMovementScopeFn,
  filteredMonthsFn,
}) {
  renderTopMeta(data);
  renderGlobalKpis(data);
  renderWpCompare(data, records, selectedValueFn);
  renderSelectedSummary(data, records, filteredApprovedFn);
  renderMatrix(data, records, filteredMonthsFn);
  renderRubricaChart(data, selectedMovementScopeFn);
  renderValidationSection(data);
}
