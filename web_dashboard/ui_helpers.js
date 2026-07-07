export const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});

export const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
export const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });

export const MONTH_ORDER = {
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

export const RUBRICA_COLORS = [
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

export const PEDIDO_COLORS = [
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

export const COMPANY_PASTELS = ["#f6d7da", "#d9ebf7", "#dff2e3", "#f8e6c9", "#ece1f7", "#f9dfe8", "#dff3f2", "#f6ebd7"];

export function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function fmt(value, type = "money") {
  if (type === "percent") return percent.format(value);
  if (type === "number") return number.format(value);
  return money.format(value || 0);
}

export function normalizeText(value) {
  if (typeof value !== "string") return value;
  if (!value.includes("ÃƒÆ’Ã†â€™") && !value.includes("ÃƒÆ’Ã‚Â¢") && !value.includes("Ãƒâ€š")) return value;
  try {
    return decodeURIComponent(escape(value));
  } catch {
    return value;
  }
}

export function normalizedSheetKey(value) {
  return String(normalizeText(value) || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

export function getHeaderMap(row) {
  const map = {};
  if (!Array.isArray(row)) return map;
  row.forEach((cell, index) => {
    if (cell !== null && cell !== undefined) {
      const key = normalizedSheetKey(cell);
      if (key) map[key] = index;
    }
  });
  return map;
}

export function findColumnIndex(headerMap, aliases) {
  for (const alias of aliases) {
    const key = normalizedSheetKey(alias);
    if (headerMap[key] !== undefined) return headerMap[key];
  }
  return -1;
}

export function cleanNumber(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

export function roundedRows(items) {
  return items
    .filter(([name, value]) => name && value)
    .map(([name, value]) => ({ name: String(normalizeText(name)), value: Math.round(value * 100) / 100 }));
}

export function monthSortKey(value) {
  const [year, month] = value.split(" ");
  return Number(year) * 100 + (MONTH_ORDER[month.toLowerCase()] || 99);
}

export function monthLabel(year, month) {
  if (!year || !month) return null;
  const monthText = String(month).trim();
  const monthKey = monthText.toLowerCase();
  if (!MONTH_ORDER[monthKey]) return null;
  return `${Number(year)} ${monthText}`;
}

export function unique(values) {
  return [...new Set(values)].sort((a, b) => String(a).localeCompare(String(b)));
}

export function hashText(value) {
  return String(value || "").split("").reduce((acc, char) => acc + char.charCodeAt(0), 0);
}

export function colorForRubrica(name) {
  return RUBRICA_COLORS[hashText(name) % RUBRICA_COLORS.length];
}

export function colorForPedido(name) {
  return PEDIDO_COLORS[hashText(name) % PEDIDO_COLORS.length];
}

export function sumField(records, field) {
  return records.reduce((total, record) => total + (record[field] || 0), 0);
}

export function paymentRequestRank(value) {
  const text = String(value || "");
  const match = text.match(/PTRI\s*n[Âºo]?\s*(\d+)/i) || text.match(/^(\d+)\./);
  return match ? Number(match[1]) : Number.MAX_SAFE_INTEGER;
}

export function paymentRequestLabel(value) {
  return normalizeText(String(value || "").trim());
}

export function paymentRequestKey(value) {
  const rank = paymentRequestRank(value);
  return Number.isFinite(rank) && rank !== Number.MAX_SAFE_INTEGER ? `PP${rank}` : "";
}

export function collaboratorName(value) {
  const text = normalizeText(value);
  if (typeof text !== "string") return null;
  const cleaned = text.trim();
  if (cleaned.startsWith("AG") && cleaned.includes(" - ")) {
    return cleaned.split(" - ", 2)[1].trim() || cleaned.split(" - ", 2)[0].trim();
  }
  return null;
}

export function beneficiaryFromSheet(rows) {
  for (let i = 12; i < Math.min(rows.length, 90); i += 1) {
    if (normalizeText(rows[i]?.[0]) === "x") {
      return normalizeText(rows[i]?.[1] || "");
    }
  }
  return "";
}

export function eligibleFromMode(originalEligible, changedEligible, mode) {
  if (mode === "changed_only") return changedEligible;
  if (mode === "original_only") return originalEligible;
  return changedEligible || originalEligible;
}
