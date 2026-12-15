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

export class ApiError extends Error {}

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
    throw new ApiError(body?.detail?.message || "Algo correu mal. Verifique os dados e tente de novo.");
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

/** Station name, with the brand when the name does not already say it. */
export function fullName(s) {
  const known = s.brand === "Genérico" || s.brand === "Sem marca" || fold(s.name).includes(fold(s.brand).split(" ")[0]);
  return known ? s.name : `${s.name} (${s.brand})`;
}

export const directions = (s) =>
  `https://www.google.com/maps/dir/?api=1&travelmode=driving&destination=${s.lat},${s.lon}`;
