// Interface pieces used by more than one screen.
import { api, directions, euros, fullName, h, icon, since, store, tidyName, when } from "./util.js";

import { logo, pinBrand } from "./brands.js";
import { stationTrend } from "./station-trend.js";

export const context = { fuels: [], meta: null };
export const fuelById = (id) => context.fuels.find((f) => f.id === Number(id));
const UNIT = { litro: "L", kg: "kg", m3: "m³" };
export const unit = (fuel) => UNIT[fuelById(fuel)?.unit] || "L";
export const fuelName = (id) => (fuelById(id)?.name || "").toLowerCase().replace("gpl", "GPL").replace("gnc", "GNC").replace("gnl", "GNL");

const QUICK = [[2101, "Gasóleo"], [3201, "Gasolina 95"], [3400, "Gasolina 98"], [1120, "GPL"]];
const isQuick = (id) => QUICK.some(([q]) => q === id);

/** The four common fuels as buttons, and everything else in a list. */
export function fuelField(selected, onchange) {
  let value = Number(selected);
  const chips = QUICK.filter(([id]) => fuelById(id)).map(([id, name]) =>
    h("button", { type: "button", class: "chip", "data-id": String(id), title: fuelById(id).name, onclick: () => pick(id) }, name));
  const rest = context.fuels.filter((f) => !isQuick(f.id));
  const select = h("select", { class: "chip", "aria-label": "Outros combustíveis", onchange: () => pick(Number(select.value)) },
    h("option", { value: "", disabled: true }, "Outros"), rest.map((f) => h("option", { value: String(f.id) }, f.name)));
  function mark() {
    chips.forEach((c) => c.setAttribute("aria-pressed", String(Number(c.dataset.id) === value)));
    select.value = isQuick(value) ? "" : String(value);
    select.classList.toggle("on", !isQuick(value));
  }
  function pick(id) { if (id === value) return; value = id; store.set("fuel", id); mark(); onchange(); }
  mark();
  return { el: h("fieldset", { class: "fuel" }, h("legend", {}, "Combustível"), h("div", { class: "chips" }, chips, select)), get value() { return value; } };
}

/** "o gasóleo simples", "a gasolina 98" */
export const theFuel = (id) => `${fuelName(id).startsWith("gasolina") ? "a" : "o"} ${fuelName(id)}`;

/** On a phone the form fills the screen, so bring the answer into view. */
export const reveal = (el) => window.innerWidth < 640 && el.scrollIntoView({ behavior: "smooth", block: "start" });

/** The fuel to start with: from the link, the last visit, or plain diesel. */
export const startFuel = (param) => [param, store.get("fuel"), 2101].map(Number).find(fuelById) ?? context.fuels[0].id;

/** The answer, first on every screen. `figures` are [value, what it is]. */
export const answer = (kicker, title, figures = [], ...rest) => h("section", { class: "answer" },
  kicker && h("p", { class: "kicker" }, kicker), h("h2", {}, title),
  figures.length > 0 && h("div", { class: "figures" }, figures.filter(Boolean).map(([value, what]) => h("div", {}, h("b", {}, value), h("span", {}, what)))), rest);
/** Something not there yet is not something broken: those get the calm notice, not the red one. */
const NOT_YET = new Set(["no_data", "no_history", "no_taxes", "routing_off"]);
export const errorBox = (error, ...more) => (NOT_YET.has(error.code)
  ? h("p", { class: "notice", role: "status" }, error.message, ...more)
  : h("p", { class: "notice error", role: "alert" }, error.message, ...more));

// --- places ---

function currentPosition() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error("Este navegador não permite obter a localização. Escreva uma morada."));
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => resolve({ lat: coords.latitude, lon: coords.longitude }),
      (e) => reject(new Error(e.code === 1
        ? "A localização está bloqueada. Autorize-a no navegador ou escreva uma morada."
        : "Não conseguimos obter a sua localização. Escreva uma morada.")),
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 });
  });
}

/** Keyboard, mouse and screen-reader behaviour for a list under a text box (ARIA combobox). */
export function listbox(input, { name, show, pick, initial = -1 }) {
  let items = [], index = -1;
  const id = `${input.id}-list`;
  const el = h("ul", { id, role: "listbox", "aria-label": name, hidden: true });
  for (const [key, value] of Object.entries({ role: "combobox", autocomplete: "off", "aria-autocomplete": "list", "aria-expanded": "false", "aria-controls": id })) input.setAttribute(key, value);
  function mark() {
    [...el.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === index && items.length > 0)));
    if (index >= 0 && items.length) { input.setAttribute("aria-activedescendant", `${id}-${index}`); el.children[index].scrollIntoView({ block: "nearest" }); }
    else input.removeAttribute("aria-activedescendant");
  }
  function close() { el.hidden = true; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); }
  function open(found, { at = initial, empty } = {}) {
    items = found; index = at;
    if (!items.length && !empty) return close();
    // mousedown, not click: it comes before the text box loses focus.
    el.replaceChildren(...items.map((item, i) => h("li", { role: "option", id: `${id}-${i}`, onmousedown: (e) => { e.preventDefault(); close(); pick(item); } }, show(item))));
    if (!items.length) el.append(h("li", {}, empty));
    el.hidden = false; input.setAttribute("aria-expanded", "true");
    mark();
  }
  /** True when the key was used up by the list. */
  function key(e) {
    if (el.hidden || !items.length) return false;
    if (e.key === "ArrowDown") index = (index + 1) % items.length;
    else if (e.key === "ArrowUp") index = (index <= 0 ? items.length : index) - 1;
    else if (e.key === "Enter" && index >= 0) { e.preventDefault(); close(); pick(items[index]); return true; }
    else if (e.key === "Escape") { close(); return true; }
    else return false;
    e.preventDefault(); mark();
    return true;
  }
  return { el, open, close, key, get shown() { return !el.hidden; } };
}

const HERE = "A minha localização";

/** Address box with suggestions and "use my location". `onpick` runs when a place was chosen. */
export function placeField({ id, label, value, locate = true, submit, onpick }) {
  let place = value, timer, suggested = { text: "", found: [] };
  const input = h("input", { type: "text", id, enterkeyhint: "search", placeholder: "Ex.: Porto ou 4000-322", oninput: typed,
    onkeydown: (e) => list.key(e), onblur: () => list.close(), onfocus: () => { if (!place && suggested.text === text()) list.open(suggested.found); } });
  const list = listbox(input, { name: "Moradas sugeridas", show: (p) => [h("strong", {}, p.title), p.detail && h("small", {}, p.detail)], pick: choose });
  input.value = place?.label || "";
  const text = () => input.value.trim();
  const others = h("div", { class: "alternatives" });
  function choose({ lat, lon, label: name }) {
    clearTimeout(timer);
    place = { lat, lon, label: name }; input.value = name; others.replaceChildren(); list.close(); onpick();
  }
  function typed() {
    place = null; others.replaceChildren(); clearTimeout(timer);
    if (text().length < 3) return list.close();
    timer = setTimeout(look, 300); // a pause in typing, not every letter
  }
  async function look() {
    const asked = text();
    let found;
    try { found = await api("suggest", { q: asked }); } catch { return; } // the search button still works
    if (asked !== text() || place) return;
    suggested = { text: asked, found };
    if (document.activeElement === input) list.open(found);
  }
  async function find() {
    button.disabled = true; button.lastChild.textContent = "A obter a localização…";
    try { choose({ ...(await currentPosition()), label: HERE }); } catch (e) { others.replaceChildren(h("span", { role: "alert" }, e.message)); }
    button.disabled = false; button.lastChild.textContent = "Usar a minha localização";
  }
  const button = locate && h("button", { type: "button", class: "link locate", onclick: find }, icon("locate"), h("span", {}, "Usar a minha localização"));
  const box = h("div", { class: "combo places" }, input, list.el);
  return {
    el: h("div", { class: "field" }, h("label", { for: id }, label), submit ? h("div", { class: "joined" }, box, h("button", { class: "primary" }, submit)) : box, others, button),
    locate: find,
    /** The chosen place, if any. */
    get place() { return place; },
    /** Fills in the position without asking, if the visitor has already allowed it. */
    async locateIfAllowed() {
      const permission = await navigator.permissions?.query({ name: "geolocation" }).catch(() => null);
      if (permission?.state === "granted" && !place && !input.value) await find();
    },
    clear() { place = null; input.value = ""; others.replaceChildren(); list.close(); },
    /** -> {lat, lon, label}; looks the address up if none was chosen from the list. */
    async resolve() {
      clearTimeout(timer); list.close();
      if (place) return place;
      const asked = text();
      if (asked.length < 2) { input.focus(); throw new Error(`Preencha o campo «${label}».`); }
      // Already seen while typing. The list has no house numbers, so those are looked up.
      const listed = suggested.text === asked && suggested.found.length > 0 && !/\S\s+\d+\s*[a-z]?$/i.test(asked);
      const found = listed ? suggested.found : await api("geocode", { q: asked });
      if (!found.length) { input.focus(); list.close(); throw new Error(`Não encontrámos «${asked}» em Portugal continental. Experimente juntar a localidade.`); }
      const [{ lat, lon, label: name }] = found;
      place = { lat, lon, label: name };
      input.value = name;
      if (!listed && found.length > 1) others.replaceChildren("Ou seria:", ...found.slice(1, 4).map((p) => h("button", { type: "button", onclick: () => choose(p) }, p.label)));
      return place;
    },
  };
}

/** Position from a link, e.g. "38.67,-9.16,Almada". */
export function readPlace(text) {
  const match = /^(-?[\d.]+),(-?[\d.]+),(.*)$/s.exec(text || "");
  return match && { lat: Number(match[1]), lon: Number(match[2]), label: match[3] };
}
export const writePlace = (p) => `${p.lat.toFixed(5)},${p.lon.toFixed(5)},${p.label}`;

// --- stations ---

const DAYS = { weekday: "Dias úteis", saturday: "Sábado", sunday: "Domingo", holiday: "Feriados" };

export function stationTags(s) {
  return [
    s.suspect && h("span", { class: "tag bad" }, "Preço suspeito, confirme antes de ir"),
    s.stale && h("span", { class: "tag warn" }, "Preço antigo"),
    s.open_now === false && h("span", { class: "tag warn" }, "Fechado agora"),
  ];
}

function stationDetails(s, fuel) {
  const others = s.fuels.filter((f) => f.id !== fuel);
  return h("details", {}, h("summary", {}, "Outros preços e horário"),
    others.length > 0 && h("dl", {}, others.map((f) => [h("dt", {}, fuelById(f.id)?.name), h("dd", {}, euros(f.price), f.suspect && " (suspeito)")])),
    s.hours && h("dl", {}, Object.entries(DAYS).filter(([k]) => s.hours[k]).map(([k, name]) => [h("dt", {}, name), h("dd", {}, s.hours[k])])),
    h("p", {}, [s.address, s.locality].filter(Boolean).join(", ")));
}

// DGEG's names, shortened where they are long, and an icon for each. A name DGEG adds later
// still shows, with a plain tick.
const SERVICES = {
  "Loja de Conveniência": ["shop", "Loja de conveniência"], "Cafetaria": ["cup", "Cafetaria"],
  "Restaurante": ["food", "Restaurante"], "WC": ["wc", "WC"], "WC para deficientes": ["accessible", "WC acessível"],
  "WC com fraldário": ["baby", "WC com fraldário"], "Multibanco": ["atm", "Caixa Multibanco"],
  "Calibragem de pneus": ["tyre", "Calibragem de pneus"], "Lavagem": ["wash", "Lavagem"],
  "Assistência auto": ["tool", "Assistência auto"], "Venda de gás doméstico em garrafas": ["bottle", "Gás em garrafa"],
  "Venda de carburante de qualidade superior": ["star", "Combustível de qualidade superior"],
  "Venda de gasóleo agrícola": ["tractor", "Gasóleo agrícola"], "Venda de gasóleo para aquecimento": ["flame", "Gasóleo de aquecimento"],
  "Descanso de pesados": ["truck", "Descanso para pesados"], "AUTOvoucher": ["ticket", "AUTOvoucher"], "Via verde": ["toll", "Via Verde"],
};
const PAYMENTS = { "Dinheiro": ["cash", "Dinheiro"], "Multibanco": ["card", "Cartão Multibanco"], "MbWay": ["phone", "MB WAY"], "Outros": ["dots", "Outros meios"] };

const facility = (table, name) => {
  const [mark, label] = table[name] || ["check", name];
  return h("li", {}, icon(mark), h("span", {}, label));
};

/** What the station offers and how it can be paid, folded: the icons in the summary hint at what is inside. */
function stationServices(s) {
  const services = s.services || [], payments = s.payments || [];
  if (!services.length && !payments.length) return null;
  const preview = [...services.map((n) => (SERVICES[n] || ["check"])[0]), ...payments.map((n) => (PAYMENTS[n] || ["check"])[0])];
  return h("details", { class: "facilities" },
    h("summary", {},
      h("span", { class: "facilities-title" }, "Serviços disponíveis", h("small", {}, ` (${services.length + payments.length})`)),
      h("span", { class: "facilities-peek", "aria-hidden": "true" }, preview.slice(0, 5).map(icon)),
      h("span", { class: "facilities-open" }, h("span", { class: "sr" }, "Mostrar"), icon("down"))),
    services.length > 0 && h("ul", { class: "facility-list" }, services.map((n) => facility(SERVICES, n))),
    payments.length > 0 && [h("h4", {}, "Pagamento"), h("ul", { class: "facility-list" }, payments.map((n) => facility(PAYMENTS, n)))],
    h("p", { class: "meta" }, "Segundo o que o posto comunicou à DGEG."));
}
const priceTag = (s, fuel) => h("p", { class: "price" }, euros(s.price), h("small", {}, `/${unit(fuel)}`));
const goThere = (s, link) => h("a", { class: "primary small", href: link || directions(s), target: "_blank", rel: "noopener" }, "Direções", h("span", { class: "sr" }, ` para ${s.name}`));

/** Station name with its company's logo, for headings. */
export const named = (s) => h("span", { class: "named" }, logo(s.brand), h("span", {}, fullName(s)));

/** What follows a station's name, in lists and bubbles. */
export const stationMore = (s, fuel, { tags = [], body, link, action } = {}) => [
  h("div", { class: "tags" }, tags, stationTags(s)), body, stationServices(s),
  h("div", { class: "card-foot" }, stationDetails(s, fuel), action, s.lat != null && goThere(s, link)), stationTrend(s, fuel)];

/** The contents of a station's bubble on the map: the text scrolls, the directions button stays. */
export function stationInfo(s, fuel, { tags = [], body, link } = {}) {
  const text = h("div", { class: "bubble-text", onscroll: cue }, priceTag(s, fuel), h("h3", {}, named(s)),
    h("p", { class: "meta" }, [s.locality || s.municipality, s.open_now && "aberto agora"].filter(Boolean).join(", ")),
    tidyName(s.name, s.brand) !== s.name && h("p", { class: "meta" }, `Nome registado: ${s.name}`),
    h("p", { class: "meta" }, `Fonte: DGEG. ${since(s.updated_at)}.`), body,
    h("div", { class: "tags" }, s.on_motorway && h("span", { class: "tag" }, "Autoestrada"), tags, stationTags(s)), stationServices(s), stationDetails(s, fuel), stationTrend(s, fuel));
  const below = h("button", { type: "button", class: "below", hidden: true, onclick: () => text.scrollBy({ top: text.clientHeight * .8, behavior: "smooth" }) }, "Ver mais", icon("next"));
  /** "Ver mais" shows only while there is something further down. */
  function cue() { below.hidden = text.scrollHeight - text.clientHeight - text.scrollTop < 8; }
  text.addEventListener("toggle", cue, true);
  new ResizeObserver(cue).observe(text);
  return [text, h("div", { class: "bubble-foot" }, below, goThere(s, link))];
}

/** Opening a section makes the bubble taller: move the map so its top stays in view. */
export function followGrowth(map, box, room = 12) {
  box.addEventListener("toggle", () => {
    const over = box.getBoundingClientRect().top - map.getContainer().getBoundingClientRect().top - 16 - room; // 16: the bubble's own edge
    if (over < 0) map.panBy([0, over]);
  }, true);
}

export function stationCard(s, fuel, { line, tags } = {}) {
  return h("li", { class: "card" },
    h("div", { class: "card-head" }, logo(s.brand), h("div", {}, h("h3", {}, fullName(s)), h("p", { class: "meta" }, line), h("p", { class: "meta" }, since(s.updated_at))), priceTag(s, fuel)),
    stationMore(s, fuel, { tags }));
}

// --- map ---

let leaflet;
export function loadLeaflet() {
  const load = (tag, props) => new Promise((resolve, reject) => {
    document.head.append(h(tag, { ...props, onload: resolve, onerror: reject }));
  });
  // Both first: without its styles the map would spill over the page.
  leaflet ??= Promise.all([load("link", { rel: "stylesheet", href: "vendor/leaflet/leaflet.css" }),
    load("script", { src: "vendor/leaflet/leaflet.js" })]).then(() => window.L);
  return leaflet;
}

export const tiles = (L, credit = "") => L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' + credit });

export const MAINLAND = [[36.9, -9.55], [42.1, -6.15]];

/** Map for before a trip is calculated: a dot per station, and the places chosen so far. */
export async function previewMap(el) {
  const L = await loadLeaflet();
  const map = L.map(el, { scrollWheelZoom: false, zoomSnap: .5 });
  tiles(L).addTo(map);
  map.fitBounds(MAINLAND, { animate: false });
  new ResizeObserver(() => map.invalidateSize()).observe(el);
  const canvas = L.canvas(), dots = L.layerGroup().addTo(map), chosen = L.layerGroup().addTo(map);
  return {
    stations(positions) {
      dots.clearLayers();
      positions.forEach((at) => L.circleMarker(at, { renderer: canvas, radius: 2.5, stroke: false, fillColor: "#0b8043", fillOpacity: .5, interactive: false }).addTo(dots));
    },
    places(list) {
      chosen.clearLayers();
      list.forEach((p) => L.circleMarker([p.lat, p.lon], { radius: 9, color: "#fff", weight: 3, fillColor: "#0b8043", fillOpacity: 1 })
        .bindTooltip(p.label, { permanent: true, direction: "top", offset: [0, -8] }).addTo(chosen));
      if (list.length) map.fitBounds(L.latLngBounds(list.map((p) => [p.lat, p.lon])), { padding: [60, 60], maxZoom: 11 });
      else map.fitBounds(MAINLAND);
    },
  };
}

export const SPLIT_ZOOM = 15;  // from this zoom, every station on its own
const LABEL = { x: 88, y: 54 };  // room one label needs, in pixels

/** Where the cheapest and the middle third end, for prices sorted from low to high. */
export const thirds = (prices) => [prices[Math.floor(prices.length / 3)], prices[Math.floor(prices.length * 2 / 3)]];

/** Stations too close to tell apart share one label, led by the first in the list. `alone` never shares. */
export function gather(stations, map, zoom, alone) {
  const cells = new Map(), found = [];
  for (const s of stations) {
    const p = map.project([s.lat, s.lon], zoom), cx = Math.floor(p.x / LABEL.x), cy = Math.floor(p.y / LABEL.y);
    let group;
    for (let i = -1; zoom < SPLIT_ZOOM && s !== alone && i < 2 && !group; i++) {
      for (let j = -1; j < 2 && !group; j++) {
        group = cells.get(`${cx + i},${cy + j}`)?.find((g) => Math.abs(g.p.x - p.x) < LABEL.x && Math.abs(g.p.y - p.y) < LABEL.y);
      }
    }
    if (group) { group.all.push(s); continue; }
    group = { p, all: [s] }; found.push(group);
    if (s === alone) continue;
    const cell = `${cx},${cy}`;
    cells.has(cell) ? cells.get(cell).push(group) : cells.set(cell, [group]);
  }
  return found;
}

/** The trip with every stop on it. `info(s)` gives the contents of a station's bubble. */
export async function tripMap(el, { stations, best, places, line, info }) {
  let L;
  try { L = await loadLeaflet(); } catch { el.hidden = true; return; }
  if (!el.isConnected) return;
  const map = L.map(el, { scrollWheelZoom: false, zoomControl: false, zoomSnap: .5 });
  L.control.zoom({ position: "bottomright", zoomInTitle: "Aproximar", zoomOutTitle: "Afastar" }).addTo(map);
  tiles(L, ' | © <a href="https://openrouteservice.org">openrouteservice.org</a>, HeiGIT').addTo(map);
  const path = L.polyline(line, { color: "#0b8043", weight: 5, opacity: .85 }).addTo(map);
  for (const p of places) L.circleMarker([p.lat, p.lon], { radius: 8, color: "#fff", weight: 3, fillColor: "#0b8043", fillOpacity: 1 }).bindTooltip(p.label).addTo(map);
  const layer = L.layerGroup().addTo(map), sorted = [...stations].sort((a, b) => a.price - b.price), limits = thirds(sorted.map((s) => s.price));
  function open(s) {
    const box = h("div", { class: "bubble" }, info(s));
    followGrowth(map, box);
    L.popup({ minWidth: 250, maxWidth: 290, offset: [0, -26], autoPanPadding: [12, 12] }).setLatLng([s.lat, s.lon]).setContent(box).openOn(map);
  }
  function draw() {
    layer.clearLayers();
    const zoom = map.getZoom(), view = map.getBounds().pad(.15);
    for (const { all } of gather(sorted, map, zoom, best)) {
      const [s] = all, isBest = s === best, many = all.length > 1;
      if (!view.contains([s.lat, s.lon])) continue;
      const level = s.price <= limits[0] ? "low" : s.price <= limits[1] ? "mid" : "high";
      const title = many ? `${all.length} postos, desde ${euros(s.price)}` : `${isBest ? "Melhor opção: " : ""}${fullName(s)}, ${euros(s.price)}`;
      const html = h("div", {}, !many && pinBrand(s.brand), h("div", {}, h("b", {}, euros(s.price))), (many || isBest) && h("small", {}, many ? `${all.length} postos` : "Melhor opção"));
      L.marker([s.lat, s.lon], { icon: L.divIcon({ className: `pin ${level}${isBest ? " best" : ""}`, iconSize: [0, 0], html }), title, alt: title, riseOnHover: true, zIndexOffset: isBest ? 5000 : Math.round((3 - s.price) * 1000) })
        .on("click keypress", (e) => {
          if (e.type !== "click" && e.originalEvent.key !== "Enter") return;
          if (!many) return open(s);
          const box = L.latLngBounds(all.map((x) => [x.lat, x.lon]));
          map.flyTo(box.getCenter(), Math.min(Math.max(map.getBoundsZoom(box, false, L.point(50, 50)), zoom + 1), 17), { duration: .6 });
        }).addTo(layer);
    }
  }
  map.on("moveend", draw);
  map.fitBounds(path.getBounds(), { padding: [34, 34], maxZoom: 15 });
  return { show(s) { el.scrollIntoView({ behavior: "smooth", block: "center" }); map.setView([s.lat, s.lon], Math.max(map.getZoom(), SPLIT_ZOOM), { animate: false }); open(s); } };
}
