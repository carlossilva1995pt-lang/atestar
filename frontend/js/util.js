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
  down: '<path d="m6 9.500 6 6 6-6"/>',
  // Station services and payment methods, as DGEG lists them
  wc: '<circle cx="7" cy="4.500" r="1.800"/><path d="M5 8.500h4V14H8v6.500H6V14H5zM12 3v18"/><circle cx="17" cy="4.500" r="1.800"/><path d="M15.500 8.500h3L20 14h-1.500v6.500h-3V14H14z"/>',
  accessible: '<circle cx="12" cy="4" r="1.800"/><path d="M11 7v6h5l2 6"/><path d="M8 10.500a5.500 5.500 0 1 0 7.800 6"/>',
  baby: '<circle cx="12" cy="8.500" r="4.500"/><path d="M10.300 8h.1M13.700 8h.1M10.600 10.300c.9.600 1.900.600 2.800 0M6.500 21c0-3 2.400-5 5.500-5s5.500 2 5.500 5"/>',
  bottle: '<path d="M9 3h6v3H9zM7 9a3 3 0 0 1 3-3h4a3 3 0 0 1 3 3v10a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2zM7 12.500h10"/>',
  shop: '<path d="M5 8h14l-1 12.500H6z"/><path d="M9 8V6.500a3 3 0 0 1 6 0V8"/>',
  tyre: '<circle cx="12" cy="12" r="8.500"/><circle cx="12" cy="12" r="3.500"/><path d="M12 3.500v5M12 15.500v5M3.500 12h5M15.500 12h5"/>',
  cup: '<path d="M5 9h11v5a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5z"/><path d="M16 10.500h1.500a2.500 2.500 0 0 1 0 5H16M8 3.500v2.500M11 3.500v2.500M14 3.500v2.500"/>',
  atm: '<rect x="4" y="4" width="16" height="9" rx="2"/><path d="M8 13v7h8v-7M10 16.500h4"/>',
  star: '<path d="m12 3.500 2.600 5.300 5.900.900-4.300 4.100 1 5.800-5.200-2.700-5.200 2.700 1-5.800-4.300-4.100 5.900-.900z"/>',
  tractor: '<circle cx="7.500" cy="16" r="4"/><circle cx="18" cy="17.500" r="2.500"/><path d="M5 12V6h6l2 6h6v3.500M11 6v6M11.500 16h4"/>',
  wash: '<path d="M4 18v-3l1.500-4h13L20 15v3zM6.500 18v2M17.500 18v2M8 3c0 1.500-1.500 2-1.500 3.300a1.500 1.500 0 0 0 3 0C9.500 5 8 4.500 8 3zM16 3c0 1.500-1.500 2-1.500 3.300a1.500 1.500 0 0 0 3 0C17.500 5 16 4.500 16 3z"/>',
  flame: '<path d="M12 21a6 6 0 0 0 6-6c0-4-3-6-4-10-2 2-3 4-3 6-1-1-1.500-2-1.500-3C7.500 10 6 12.500 6 15a6 6 0 0 0 6 6z"/>',
  tool: '<path d="M15 4a4 4 0 0 0-3.800 5.300L4 16.500 7.500 20l7.200-7.200A4 4 0 0 0 20 9l-2.500 2.500-3-3L17 6a4 4 0 0 0-2-2z"/>',
  food: '<path d="M7 3v8M5 3v5a2 2 0 0 0 4 0V3M7 11v10M17 21V3c-2 1.500-3 4-3 7v3h3"/>',
  truck: '<path d="M3 6h11v10H3zM14 9h4l3 3.500V16h-7"/><circle cx="7" cy="17.500" r="1.800"/><circle cx="17" cy="17.500" r="1.800"/>',
  ticket: '<path d="M4 7h16v3a2 2 0 0 0 0 4v3H4v-3a2 2 0 0 0 0-4zM14 7.500v1.500M14 11.300v1.400M14 15v1.500"/>',
  toll: '<rect x="4" y="6" width="16" height="12" rx="3"/><path d="m8.500 10 3.500 5 3.500-5"/>',
  cash: '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.500"/><path d="M6.500 9.500h.1M17.500 14.500h.1"/>',
  card: '<rect x="3" y="5.500" width="18" height="13" rx="2"/><path d="M3 10h18M6.500 15h4"/>',
  phone: '<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 17.500h2"/>',
  dots: '<circle cx="6" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="18" cy="12" r="1"/>',
  check: '<circle cx="12" cy="12" r="9"/><path d="m8.500 12 2.500 2.500 4.500-5"/>',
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
