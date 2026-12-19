// Small helpers shared by every screen.

/** Build an element. Text is always set as text, never parsed as HTML. */
export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key in el && typeof value !== "string") el[key] = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(9).filter((c) => c != null && c !== false));
  return el;
}

// Our own drawings, so building them from text is safe.
const ICONS = {
  pin: '<path d="M12 21s7-6.2 7-11.5A7 7 0 0 0 5 9.500C5 14.800 12 21 12 21z"/><circle cx="12" cy="9.500" r="2.500"/>',
  route: '<circle cx="6" cy="19" r="2.500"/><circle cx="18" cy="5" r="2.500"/><path d="M8.500 19H15a3.500 3.500 0 0 0 0-7H9a3.500 3.500 0 0 1 0-7h6.500"/>',
  bars: '<path d="M5 20v-7M12 20V5M19 20v-10"/>',
  trend: '<path d="M4 5v14h16M7.500 14.500l4-4.500 3 2.500L20 7"/>',
  layers: '<path d="m12 3 9 4.500-9 4.500-9-4.500z"/><path d="m3 12 9 4.500 9-4.500M3 16.500 12 21l9-4.500"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.500 9.500a2.500 2.500 0 1 1 3.600 2.300c-.8.400-1.100.900-1.100 1.700M12 16.700v.1"/>',
  locate: '<circle cx="12" cy="12" r="6"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/><circle cx="12" cy="12" r="1.500"/>',
  pump: '<path d="M5 20V6a2 2 0 0 1 2-2h5a2 2 0 0 1 2 2v14M3.500 20h12M5 11h9M14 13h1.500a1.500 1.500 0 0 1 1.500 1.500V16a1.500 1.500 0 0 0 3 0V9l-3-3"/>',
  car: '<path d="M4 16v-3.500l2-5A2 2 0 0 1 7.900 6h8.200a2 2 0 0 1 1.900 1.500l2 5V16a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1zM4.500 12h15M6 17v2M18 17v2M7.500 14.500h.1M16.500 14.500h.1"/>',
  back: '<path d="M14.500 6 8.500 12l6 6"/>', next: '<path d="m9.500 6 6 6-6 6"/>',
};
export function icon(name) {
  const box = document.createElement("span");
  box.className = "icon";
  box.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg>`;
  return box;
}

export class ApiError extends Error {
  constructor(message, code) { super(message); this.code = code; }
}

export async function api(path, params = {}) {
  const query = new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== ""));
  let response;
  try {
    response = await fetch(`api/${path}?${query}`);
  } catch {
    throw new ApiError("Sem ligação. Verifique a internet e tente de novo.");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok || body === null) {
    throw new ApiError(body?.detail?.message || "Algo correu mal. Verifique os dados e tente de novo.", body?.detail?.code);
  }
  return body;
}

// Storage can be blocked (private mode, settings), so it is always optional.
export const store = {
  get(key) { try { return JSON.parse(localStorage.getItem(`atestar.${key}`)); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(`atestar.${key}`, JSON.stringify(value)); } catch { /* fine */ } },
  clear() {
    try { Object.keys(localStorage).filter((k) => k.startsWith("atestar.")).forEach((k) => localStorage.removeItem(k)); }
    catch { /* fine */ }
  },
};

// --- formatting (pt-PT) ---

const NBSP = " ";
export const number = (n, digits = 0) => n.toFixed(digits).replace(".", ",");
export const euros = (n, digits = 3) => `${number(n, digits)}${NBSP}€`;
export const distance = (km) => (km < 1 ? `${Math.round(km * 100) * 10}${NBSP}m` : `${number(km, 1)}${NBSP}km`);
export const duration = (min) => (min < 60 ? `${Math.round(min)}${NBSP}min`
  : `${Math.floor(Math.round(min) / 60)}h${String(Math.round(min) % 60).padStart(2, "0")}`);

const day = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Lisbon" });
const shortDay = new Intl.DateTimeFormat("pt-PT", { timeZone: "Europe/Lisbon", day: "2-digit", month: "2-digit" });
const clock = new Intl.DateTimeFormat("pt-PT", { timeZone: "Europe/Lisbon", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

const fullDay = new Intl.DateTimeFormat("pt-PT", { timeZone: "Europe/Lisbon", day: "2-digit", month: "2-digit", year: "numeric" });

/** How long a station's price has held, so an old date reads as "still valid", not "stale":
 * "Em vigor desde hoje às 15:40", "Em vigor desde ontem às 15:40", "Em vigor desde 15/12 (há 4 dias)". */
export function since(iso) {
  if (!iso) return "Data do preço desconhecida";
  const date = new Date(iso), now = new Date();
  const days = Math.round((Date.parse(day.format(now)) - Date.parse(day.format(date))) / 864e5);
  if (days <= 0) return `Em vigor desde hoje às ${clock.format(date)}`;
  if (days === 1) return `Em vigor desde ontem às ${clock.format(date)}`;
  const year = day.format(date).slice(0, 4) !== day.format(now).slice(0, 4);
  return `Em vigor desde ${(year ? fullDay : shortDay).format(date)} (há\u00a0${days}\u00a0dias)`;
}

/** "hoje às 15:40", "ontem às 15:40", "em 03/12 às 15:40" */
export function when(iso) {
  if (!iso) return "em data desconhecida";
  const date = new Date(iso);
  const now = new Date();
  const name = day.format(date) === day.format(now) ? "hoje"
    : day.format(date) === day.format(new Date(now - 864e5)) ? "ontem" : `em ${shortDay.format(date)}`;
  return `${name} às ${clock.format(date)}`;
}

export const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
export const fold = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

const LEGAL = /\b(unipessoal|lda|limitada|s\.\s?a)\b\.?|\bsa$/i;
const SMALL = new Set(["de", "da", "do", "dos", "das", "e"]);
const ROMAN = /^(i{1,3}|iv|v|vi{1,3}|ix|x)$/i;
/** DGEG's registered names, for reading: without legal forms (Lda, Unipessoal, S.A.), the company
 * part of a "Station - Company Lda" name, a repeated brand in brackets or all capitals. The official
 * name stays in the station's details. */
export function tidyName(name, brand = "") {
  let n = name.trim();
  const b = fold(brand).split(" ")[0];
  n = n.replace(/\s*\(([^)]*)\)\s*$/, (m, inner) => (b && fold(inner).includes(b) ? "" : m));
  const parts = n.split(/\s+-\s+/);
  const plain = parts.filter((p) => !LEGAL.test(p));
  if (plain.length && plain.length < parts.length) n = plain.join(" - ");
  n = n.replace(/,?\s*\b(unipessoal|lda|limitada)\b\.?/gi, "").replace(/,?\s*\bs\.\s?a\.?(?=\s|$|\()/gi, "").replace(/[\s,.-]+$/, "").replace(/\s{2,}/g, " ").trim();
  const letters = n.replace(/[^\p{L}]/gu, ""), upper = n.replace(/[^\p{Lu}]/gu, "");
  if (letters.length > 4 && upper.length / letters.length > .8) {
    n = n.split(" ").map((w, i) => {
      const bare = w.replace(/[^\p{L}]/gu, "");
      if (i > 0 && SMALL.has(bare.toLowerCase())) return w.toLowerCase();
      if (bare.length <= 2 || ROMAN.test(bare) || /\d/.test(w.replace(/\(.*$/, ""))) return w;
      return w.toLowerCase().replace(/(^|[-/(&'.])(\p{L})/gu, (m, p, c) => p + c.toUpperCase());
    }).join(" ");
  }
  return n || name;
}

/** Station name, tidied, with the brand when the name does not already say it. */
export function fullName(s) {
  const name = tidyName(s.name, s.brand);
  const known = s.brand === "Genérico" || s.brand === "Sem marca" || fold(name).includes(fold(s.brand).split(" ")[0]);
  return known ? name : `${name} (${s.brand})`;
}

export const directions = (s) =>
  `https://www.google.com/maps/dir/?api=1&travelmode=driving&destination=${s.lat},${s.lon}`;
