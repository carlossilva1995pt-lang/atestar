// Interface pieces used by more than one screen.
import { api, directions, euros, fullName, h, number, store, when } from "./util.js";

export const context = { fuels: [], meta: null };
export const fuelById = (id) => context.fuels.find((f) => f.id === Number(id));
const UNIT = { litro: "L", kg: "kg", m3: "m³" };
export const unit = (fuel) => UNIT[fuelById(fuel)?.unit] || "L";
export const fuelName = (id) => (fuelById(id)?.name || "").toLowerCase().replace("gpl", "GPL").replace("gnc", "GNC").replace("gnl", "GNL");

export function fuelField(selected, onchange) {
  const option = (f) => h("option", { value: String(f.id), selected: f.id === Number(selected) }, f.name);
  const select = h("select", { id: "fuel", name: "fuel", onchange: () => { store.set("fuel", Number(select.value)); onchange(); } },
    h("optgroup", { label: "Mais usados" }, context.fuels.filter((f) => f.main).map(option)),
    h("optgroup", { label: "Outros" }, context.fuels.filter((f) => !f.main).map(option)));
  return { el: h("div", { class: "field" }, h("label", { for: "fuel" }, "Combustível"), select), get value() { return Number(select.value); } };
}

/** "o gasóleo simples", "a gasolina 98" */
export const theFuel = (id) => `${fuelName(id).startsWith("gasolina") ? "a" : "o"} ${fuelName(id)}`;

/** On a phone the form fills the screen, so bring the answer into view. */
export const reveal = (el) => window.innerWidth < 640 && el.scrollIntoView({ behavior: "smooth", block: "start" });

/** The fuel to start with: from the link, the last visit, or plain diesel. */
export const startFuel = (param) => [param, store.get("fuel"), 2101].map(Number).find(fuelById) ?? context.fuels[0].id;

export const sign = (title, ...rest) => h("section", { class: "sign" }, h("div", {}, h("h1", {}, title), rest));
export const errorBox = (error) => h("p", { class: "notice error", role: "alert" }, error.message);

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

const HERE = "A minha localização";

/** Address box with "use my location". `onpick` runs when a place was chosen by button. */
export function placeField({ id, label, value, locate = true, onpick }) {
  let place = value;
  const input = h("input", { type: "text", id, autocomplete: "off", enterkeyhint: "search", placeholder: "Morada ou localidade",
    oninput: () => { place = null; others.replaceChildren(); } });
  input.value = place?.label || "";
  const others = h("div", { class: "alternatives" });
  const pick = (p) => { place = p; input.value = p.label; others.replaceChildren(); onpick(); };
  const button = locate && h("button", { type: "button", class: "locate", onclick: async () => {
    button.disabled = true; button.textContent = "A obter a localização…";
    try { pick({ ...(await currentPosition()), label: HERE }); } catch (e) { others.replaceChildren(h("span", { role: "alert" }, e.message)); }
    button.disabled = false; button.textContent = "Usar a minha localização";
  } }, "Usar a minha localização");
  return {
    el: h("div", { class: "field" }, h("label", { for: id }, label), input, others, button),
    /** -> {lat, lon, label}; looks the address up if needed. */
    async resolve() {
      if (place) return place;
      const text = input.value.trim();
      if (text.length < 2) { input.focus(); throw new Error(`Preencha o campo «${label}».`); }
      const found = await api("geocode", { q: text });
      if (!found.length) { input.focus(); throw new Error(`Não encontrámos «${text}» em Portugal continental. Experimente juntar a localidade.`); }
      [place] = found;
      input.value = place.label;
      if (found.length > 1) others.replaceChildren("Ou seria:", ...found.slice(1, 4).map((p) => h("button", { type: "button", onclick: () => pick(p) }, p.label)));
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

export function stationCard(s, fuel, { line, tags = [], body, link } = {}) {
  const others = s.fuels.filter((f) => f.id !== fuel);
  return h("li", { class: "card", id: `posto-${s.id}` },
    h("div", { class: "card-head" },
      h("div", { class: "price" }, euros(s.price), h("small", {}, `/${unit(fuel)}`)),
      h("div", {}, h("h3", {}, fullName(s)), h("p", { class: "meta" }, line), h("p", { class: "meta" }, `Atualizado ${when(s.updated_at)}`))),
    h("div", { class: "tags" }, tags, stationTags(s)),
    body,
    h("div", { class: "card-foot" },
      h("details", {}, h("summary", {}, "Detalhes"),
        others.length > 0 && h("dl", {}, others.map((f) => [h("dt", {}, fuelById(f.id)?.name), h("dd", {}, euros(f.price), f.suspect && " (suspeito)")])),
        s.hours && h("dl", {}, Object.entries(DAYS).filter(([k]) => s.hours[k]).map(([k, name]) => [h("dt", {}, name), h("dd", {}, s.hours[k])])),
        s.services.length > 0 && h("p", {}, s.services.join(", ")),
        h("p", {}, [s.address, s.locality].filter(Boolean).join(", "))),
      s.lat != null && h("a", { href: link || directions(s), target: "_blank", rel: "noopener" }, "Direções", h("span", { class: "sr" }, ` para ${s.name}`))));
}

// --- map ---

let leaflet;
function loadLeaflet() {
  const load = (tag, props) => new Promise((resolve, reject) => {
    document.head.append(h(tag, { ...props, onload: resolve, onerror: reject }));
  });
  // Both first: without its styles the map would spill over the page.
  leaflet ??= Promise.all([load("link", { rel: "stylesheet", href: "vendor/leaflet/leaflet.css" }),
    load("script", { src: "vendor/leaflet/leaflet.js" })]).then(() => window.L);
  return leaflet;
}

/** Map with price pins. Choosing a pin highlights the station's card. */
export async function drawMap(el, { stations, best, places = [], line, radiusKm }) {
  let L;
  try { L = await loadLeaflet(); } catch { el.hidden = true; return; }
  if (!el.isConnected) return;
  const map = L.map(el, { scrollWheelZoom: false, zoomControl: false });
  L.control.zoom({ zoomInTitle: "Aproximar", zoomOutTitle: "Afastar" }).addTo(map);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' + (line ? ' | © <a href="https://openrouteservice.org">openrouteservice.org</a>, HeiGIT' : ""),
  }).addTo(map);
  const bounds = L.latLngBounds(places.map((p) => [p.lat, p.lon]));
  if (line) bounds.extend(L.polyline(line, { color: "#0a4a94", weight: 5, opacity: .85 }).addTo(map).getBounds());
  if (radiusKm) bounds.extend(L.latLng(places[0]).toBounds(radiusKm * 2000));
  for (const p of places) {
    L.circleMarker([p.lat, p.lon], { radius: 8, color: "#fff", weight: 3, fillColor: "#0a4a94", fillOpacity: 1 }).bindTooltip(p.label).addTo(map);
  }
  let active;
  const choose = (s, marker) => {
    document.querySelectorAll(".card.active, .pin.active").forEach((x) => x.classList.remove("active"));
    marker.getElement()?.classList.add("active"); active = marker;
    const card = document.getElementById(`posto-${s.id}`);
    card?.classList.add("active");
    card?.scrollIntoView({ block: "center", behavior: "smooth" });
  };
  // Cheapest last, so its pin sits on top.
  [...stations].reverse().forEach((s) => {
    if (s.lat == null) return;
    bounds.extend([s.lat, s.lon]);
    const isBest = s.id === best?.id;
    const marker = L.marker([s.lat, s.lon], {
      icon: L.divIcon({ className: `pin${isBest ? " best" : ""}`, iconSize: [0, 0], html: `<b>${number(s.price, 3)}</b>` }),
      zIndexOffset: isBest ? 1000 : 0, title: `${s.name}, ${euros(s.price)}`, alt: `${s.name}, ${euros(s.price)}`,
    }).on("click keypress", (e) => { if (e.type === "click" || e.originalEvent.key === "Enter") choose(s, marker); }).addTo(map);
  });
  map.fitBounds(bounds, { padding: [34, 34], maxZoom: 15 });
  return map;
}
