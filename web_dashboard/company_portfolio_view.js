import { esc } from "./ui_helpers.js";

const SOURCE_LABELS = {
  MAPA: "Mapa",
  EXECUCAO: "Execução",
  PESSOAL: "Pessoal/FTE",
  MOVIMENTOS: "Movimentos",
  COMPROVANTES: "Comprovantes",
  EXTRATOS: "Extratos",
  SUBSIDIOS: "Subsídios",
  AMOSTRA: "Amostra",
  DOCUMENTOS_BASE: "Docs Base",
  CANDIDATURA_INVESTIMENTO: "Candidatura",
  OTHER: "Other",
};

const STAGE_LABELS = {
  candidatura: "Candidatura",
  decisao: "Decisão",
  execucao: "Execução",
  encerramento: "Encerramento",
  unknown: "—",
};

function sourceLabel(type) {
  return SOURCE_LABELS[type] || type;
}

function completenessBar(score) {
  const pct = Math.round((score || 0) * 100);
  const tone = pct >= 80 ? "is-ok" : pct >= 50 ? "is-warn" : "is-low";
  return `<div class="completeness-bar ${tone}" title="${pct}% of expected sources found">
    <div class="completeness-fill" style="width:${pct}%"></div>
    <span>${pct}%</span>
  </div>`;
}

function sourceChips(sources) {
  if (!sources?.length) return `<span class="portfolio-muted">No classified workbooks found.</span>`;
  const byType = new Map();
  for (const source of sources) {
    if (!byType.has(source.sourceType)) byType.set(source.sourceType, []);
    byType.get(source.sourceType).push(source);
  }
  return [...byType.entries()]
    .map(
      ([type, items]) => `<span class="source-chip" title="${esc(items.map((item) => item.name).join("\n"))}">
        ${esc(sourceLabel(type))}${items.length > 1 ? ` ×${items.length}` : ""}
      </span>`,
    )
    .join("");
}

function pedidoRows(pedidos, expected) {
  if (!pedidos?.length) return `<tr><td colspan="4" class="portfolio-muted">No pedidos de pagamento folders found.</td></tr>`;
  return pedidos
    .map((pedido) => {
      const checklist = (expected || [])
        .map((type) => {
          const missing = pedido.completeness?.missing?.includes(type);
          return `<span class="check-chip ${missing ? "is-missing" : "is-present"}">${missing ? "✗" : "✓"} ${esc(sourceLabel(type))}</span>`;
        })
        .join("");
      const counts = pedido.counts || {};
      const countText = [
        counts.comprovantesPdf ? `${counts.comprovantesPdf} comprovantes` : "",
        counts.extratosPdf ? `${counts.extratosPdf} extratos` : "",
      ]
        .filter(Boolean)
        .join(" · ");
      return `<tr>
        <td><strong>${esc(pedido.pedidoKey)}</strong><br /><span class="portfolio-muted">${esc(pedido.label)}</span></td>
        <td>${esc(pedido.period || "—")}</td>
        <td>${checklist}</td>
        <td class="num">${countText || "—"}</td>
      </tr>`;
    })
    .join("");
}

export function renderCompanyView(container, portfolio, companyId, handlers) {
  const company = portfolio.companies?.[companyId];
  if (!company) {
    container.innerHTML = `<div class="empty-cell">Company not found in the portfolio inventory.</div>`;
    return;
  }
  const participations = (company.participationIds || [])
    .map((id) => portfolio.participations?.[id])
    .filter(Boolean);
  if (handlers.preferredBranch) {
    participations.sort((a, b) => (b.branch === handlers.preferredBranch) - (a.branch === handlers.preferredBranch));
  }

  const hubSources = company.pessoalHub?.sources || [];
  const hubBlock = hubSources.length
    ? `<div class="hub-sources">
        <span class="level-kicker">Afetação Pessoal (central hub)</span>
        <div>${hubSources
          .map((source) => `<span class="source-chip" title="${esc(source.path)}">${esc(source.name)}</span>`)
          .join("")}</div>
      </div>`
    : "";

  const cards = participations
    .map((participation) => {
      const expected = participation.pedidos?.[0]?.completeness?.expected || [];
      const partners = (participation.partners || [])
        .map(
          (partner) => `<div class="partner-block">
            <span class="level-kicker">Partner: ${esc(partner.name)}</span>
            <table class="pedido-table"><tbody>${pedidoRows(partner.pedidos, expected)}</tbody></table>
          </div>`,
        )
        .join("");

      let actions = "";
      if (participation.datasetKey) {
        actions = `<button type="button" class="console-button is-primary" data-open-dataset="${esc(participation.datasetKey)}">Open Dashboard</button>`;
      } else if (participation.buildSupport === "inovam_auto") {
        actions = `<button type="button" class="console-button is-primary" data-build-participation="${esc(participation.participationId)}">Build Dashboard</button>`;
      } else {
        actions = `<span class="portfolio-muted">Financial parser pending — inventory view only.</span>`;
      }

      return `<section class="panel participation-card">
        <div class="panel-head">
          <div>
            <span class="program-badge is-${esc(participation.familyId)}">${esc(participation.program)}</span>
            <h2>${esc(participation.branch)}</h2>
            <p class="small-meta">${esc(participation.path)}</p>
          </div>
          <div class="participation-meta">
            <span class="stage-chip">${esc(STAGE_LABELS[participation.stage] || participation.stage)}</span>
            ${completenessBar(participation.completeness?.score)}
          </div>
        </div>
        <div class="panel-body">
          <div class="participation-sources">${sourceChips(participation.companySources)}</div>
          <details class="pedido-details" ${participation.pedidos?.length ? "" : ""}>
            <summary>Pedidos de pagamento (${participation.pedidos?.length || 0})</summary>
            <div class="table-wrap">
              <table class="pedido-table">
                <thead><tr><th>Pedido</th><th>Period</th><th>Sources</th><th class="num">Counts</th></tr></thead>
                <tbody>${pedidoRows(participation.pedidos, expected)}</tbody>
              </table>
            </div>
            ${partners}
          </details>
          <div class="participation-actions">
            ${actions}
            <button type="button" class="console-button" data-rescan-family="${esc(participation.familyId)}" data-rescan-branch="${esc(participation.branch)}">Rescan branch</button>
            <p class="upload-meta" data-action-status="${esc(participation.participationId)}"></p>
          </div>
        </div>
      </section>`;
    })
    .join("");

  container.innerHTML = `
    <div class="company-view-head">
      <button type="button" class="console-button" data-back-to-portfolio>← Back</button>
      <div>
        <h2 class="text-headline-lg">${esc(company.displayName)}</h2>
        <p class="portfolio-muted">${esc((company.aliases || []).join(" · "))}</p>
      </div>
    </div>
    ${hubBlock}
    ${cards || `<div class="empty-cell">No participations found for this company.</div>`}
  `;

  container.querySelector("[data-back-to-portfolio]")?.addEventListener("click", handlers.onBack);
  container.querySelectorAll("[data-open-dataset]").forEach((button) => {
    button.addEventListener("click", () => handlers.onOpenDataset(button.dataset.openDataset));
  });
  container.querySelectorAll("[data-build-participation]").forEach((button) => {
    button.addEventListener("click", () => handlers.onBuild(button.dataset.buildParticipation, button));
  });
  container.querySelectorAll("[data-rescan-family]").forEach((button) => {
    button.addEventListener("click", () => handlers.onRescanBranch(button.dataset.rescanFamily, button.dataset.rescanBranch, button));
  });
}
