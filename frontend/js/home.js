// The homepage: a map of every price, grouped by district and then by area.
import { api, directions, distance, euros, fullName, h, icon, number, plural, when } from "./util.js";
import { answer, context, errorBox, fuelField, fuelName, loadLeaflet, placeField, readPlace, startFuel, stationInfo, theFuel, tiles, unit, writePlace } from "./parts.js";

const RADII = [2, 5, 10, 20];
const DISTRICT_ZOOM = 8;  // below this, one label per district
const SPLIT_ZOOM = 15;    // from this, every station on its own
const LIST = 25;
const MAINLAND = [[36.9, -9.55], [42.1, -6.15]];
const ROOM = { paddingBottomRight: [0, 62] };  // the legend
// Label positions: the district's capital, and the side with room on a small screen.
const CAPITALS = {
  "Viana do Castelo": [41.72, -8.83, "left"], Braga: [41.55, -8.43], Porto: [41.15, -8.61, "left"], "Vila Real": [41.3, -7.74, "right"],
  Bragança: [41.81, -6.76], Aveiro: [40.64, -8.65, "left"], Viseu: [40.66, -7.91], Guarda: [40.54, -7.27, "right"], Coimbra: [40.21, -8.5, "left"],
  "Castelo Branco": [39.82, -7.75, "right"], Leiria: [39.74, -8.81, "left"], Santarém: [39.24, -8.69], Portalegre: [39.29, -7.43], Lisboa: [38.72, -9.14, "left"],
  Setúbal: [38.5, -8.85, "right"], Évora: [38.6, -7.75, "right"], Beja: [38.01, -7.86], Faro: [37.02, -7.93],
};

export function home(root, params, setParams) {
  let data, map, L, layer, popup, place = readPlace(params.get("local")), radius = RADII.find((r) => r === Number(params.get("raio"))) || 5;
  let turn = 0, groups = new Map(), here;

  const fuel = fuelField(startFuel(params.get("fuel")), load);
  const field = placeField({ id: "place", label: "Onde está?", value: place, submit: "Procurar", onpick: () => search() });
  const form = h("form", { class: "search", onsubmit: (e) => { e.preventDefault(); search(); } }, field.el);
  const panel = h("div", { class: "panel-body", "aria-live": "polite" });
  const mapEl = h("div", { class: "map big", role: "region", "aria-label": "Mapa dos preços em Portugal continental" });
  const key = h("div", { class: "key" });
  const reset = h("button", { type: "button", class: "chip whole", hidden: true, onclick: country }, icon("back"), "Ver todo o país");

  root.append(
    h("div", { class: "home" },
      h("div", { class: "intro" }, h("h1", {}, "Encontre o combustível mais barato"),
        h("p", {}, "Escolha o combustível e toque num distrito, ou diga-nos onde está."), fuel.el, form),
      h("div", { class: "stage" }, mapEl, reset, key),
      h("div", { class: "panel" }, panel)),
    below());
  load();

  async function load() {
    const mine = ++turn;
    try {
      const [fresh, lib] = await Promise.all([api("map", { fuel: fuel.value }), loadLeaflet().catch(() => null)]);
      if (mine !== turn || !root.isConnected) return;
      fresh.stations = fresh.stations.map((row) => Object.fromEntries(fresh.fields.map((name, i) => [name, row[i]])));
      fresh.stations.sort((a, b) => a.price - b.price);
      data = fresh; L = lib; groups = new Map();
      data.limits = thirds(data.stations.filter((s) => !s.suspect).map((s) => s.price));
      if (!L) mapEl.replaceChildren(errorBox(new Error("Não foi possível carregar o mapa. A lista continua a funcionar.")));
      else if (!map) start();
      map?.closePopup();
      save();
      if (place) await around(); else { draw(); list(); }
    } catch (e) {
      if (mine === turn) panel.replaceChildren(errorBox(e));
    }
  }
  const save = () => setParams({ fuel: fuel.value, ...(place && { local: writePlace(place), raio: radius }) });

  // --- map ---

  function start() {
    map = L.map(mapEl, { zoomControl: false, zoomSnap: .5, minZoom: 5.5, maxBounds: [[34.5, -14], [44.5, -2]], maxBoundsViscosity: .6 });
    L.control.zoom({ position: "bottomright", zoomInTitle: "Aproximar", zoomOutTitle: "Afastar" }).addTo(map);
    tiles(L).addTo(map);
    layer = L.layerGroup().addTo(map);
    map.fitBounds(MAINLAND, { ...ROOM, animate: false });
    map.on("moveend", () => { if (!root.isConnected) return; draw(); if (!place) list(); });
    new ResizeObserver(() => map.invalidateSize()).observe(mapEl);
  }

  /** Where the cheapest and the middle third end, for prices sorted from low to high. */
  const thirds = (prices) => [prices[Math.floor(prices.length / 3)], prices[Math.floor(prices.length * 2 / 3)]];
  const level = (price, limits = data.limits) => (price <= limits[0] ? "low" : price <= limits[1] ? "mid" : "high");

  /** Stations too close to tell apart share one label: the cheapest of them. */
  function grouped(zoom) {
    if (groups.has(zoom)) return groups.get(zoom);
    const cells = new Map(), found = [];
    for (const s of data.stations.filter((x) => !x.suspect)) {  // cheapest first
      const p = map.project([s.lat, s.lon], zoom), cx = Math.floor(p.x / 92), cy = Math.floor(p.y / 44);
      let group;
      for (let i = -1; zoom < SPLIT_ZOOM && i < 2 && !group; i++) {
        for (let j = -1; j < 2 && !group; j++) {
          group = cells.get(`${cx + i},${cy + j}`)?.find((g) => Math.abs(g.p.x - p.x) < 92 && Math.abs(g.p.y - p.y) < 44);
        }
      }
      if (group) { group.all.push(s); continue; }
      group = { p, all: [s] }; found.push(group);
      const cell = `${cx},${cy}`;
      cells.has(cell) ? cells.get(cell).push(group) : cells.set(cell, [group]);
    }
    // Compare areas with areas: next to single stations, nearly every area would look cheap.
    found.limits = thirds(found.map((g) => g.all[0].price));
    groups.set(zoom, found);
    return found;
  }

  function pin(at, className, parts, title, onpick, z = 0) {
    const el = h("div", {}, ...parts);
    const marker = L.marker(at, { icon: L.divIcon({ className: `pin ${className}`, iconSize: [0, 0], html: el }), title, alt: title, zIndexOffset: z, riseOnHover: true });
    marker.on("click keypress", (e) => { if (e.type === "click" || e.originalEvent.key === "Enter") onpick(); });
    return marker.addTo(layer);
  }

  function draw() {
    if (!map || !data) return;
    layer.clearLayers();
    const zoom = map.getZoom(), country = zoom < DISTRICT_ZOOM;
    reset.hidden = country && !place;
    if (country) {
      const ranked = byAverage();
      ranked.forEach((d, i) => {
        const [lat, lon, side = ""] = CAPITALS[d.name] || [];
        if (lat) pin([lat, lon], `area ${i < 6 ? "low" : i < 12 ? "mid" : "high"} ${side}`, [h("span", {}, d.name), h("b", {}, number(d.average, 3))], `${d.name}, média ${euros(d.average)}`, () => open(d.name), 100 - i);
      });
    } else {
      const view = map.getBounds().pad(.15);
      const areas = grouped(zoom);
      for (const { all } of areas) {
        const [s] = all;
        if (!view.contains([s.lat, s.lon])) continue;
        const more = all.length - 1;
        pin([s.lat, s.lon], level(s.price, areas.limits), [h("b", {}, number(s.price, 3)), more > 0 && h("span", {}, `+${more}`)],
          more ? `${plural(all.length, "posto", "postos")}, desde ${euros(s.price)}` : `${s.name}, ${euros(s.price)}`,
          () => (more ? zoomTo(all, zoom) : select(s)), Math.round((3 - s.price) * 1000));
      }
      if (zoom >= SPLIT_ZOOM) data.stations.filter((s) => s.suspect && view.contains([s.lat, s.lon])).forEach((s) => pin([s.lat, s.lon], "odd", [h("b", {}, `${number(s.price, 3)}?`)], `${s.name}, preço suspeito`, () => select(s)));
    }
    here?.remove(); here = null;
    if (place) {
      here = L.layerGroup([L.circle(place, { radius: radius * 1000, color: "#0b8043", weight: 1.5, fillColor: "#18a558", fillOpacity: .07, interactive: false }),
        L.circleMarker(place, { radius: 8, color: "#fff", weight: 3, fillColor: "#1769e0", fillOpacity: 1 }).bindTooltip(place.label)]).addTo(map);
    }
    key.replaceChildren(
      h("span", { class: "dot low" }, "Mais barato"), h("span", { class: "dot mid" }, "Médio"), h("span", { class: "dot high" }, "Mais caro"),
      h("small", {}, country ? `Média de ${fuelName(data.fuel)} por distrito. ` : "Preço mais baixo de cada zona. ", `Fonte: DGEG, ${when(data.last_update)}.`));
  }

  function bounds(stations) {
    // Without the outer 2%, as a few stations have wrong coordinates.
    const cut = (values) => { values.sort((a, b) => a - b); const n = Math.floor(values.length * .02); return [values[n], values[values.length - 1 - n]]; };
    const [s, n] = cut(stations.map((x) => x.lat)), [w, e] = cut(stations.map((x) => x.lon));
    return [[s, w], [n, e]];
  }
  function zoomTo(stations, from = 0) {
    const zoom = Math.max(map.getBoundsZoom(bounds(stations), false, L.point(50, 50)), from + 1);
    map.flyTo(L.latLngBounds(bounds(stations)).getCenter(), Math.min(zoom, 17), { duration: .6 });
  }
  function open(district) {
    if (!map) return;
    const inside = data.stations.filter((s) => s.district === district);
    const zoom = Math.max(map.getBoundsZoom(bounds(inside), false, L.point(16, 16)), DISTRICT_ZOOM);
    map.flyTo(L.latLngBounds(bounds(inside)).getCenter(), zoom, { duration: .7 });
  }
  function country() {
    place = null; field.clear(); save();
    map.closePopup();
    map.flyToBounds(MAINLAND, { ...ROOM, duration: .6 });
    draw(); list();
  }

  /** Station bubble: what we know at once, the rest when it arrives. */
  async function select(s) {
    if (!map) return;
    const box = h("div", { class: "bubble" }, h("p", { class: "price" }, euros(s.price), h("small", {}, `/${unit(data.fuel)}`)), h("h3", {}, fullName(s)), h("p", { class: "meta" }, "A carregar…"));
    popup = L.popup({ minWidth: 250, maxWidth: 290, maxHeight: 340, offset: [0, -26], autoPanPaddingTopLeft: [16, 66], autoPanPaddingBottomRight: [16, 16] }).setLatLng([s.lat, s.lon]).setContent(box);
    if (map.getZoom() < 12) map.setView([s.lat, s.lon], 13, { animate: false });
    popup.openOn(map);
    if (window.innerWidth < 900) mapEl.scrollIntoView({ behavior: "smooth", block: "center" });
    try {
      const full = await api(`station/${s.id}`, { fuel: data.fuel });
      box.replaceChildren(...stationInfo(full, data.fuel));
      popup.update();
    } catch (e) { box.lastChild.textContent = e.message; }
  }

  // --- panel ---

  const byAverage = () => data.districts.filter((d) => d.average != null).sort((a, b) => a.average - b.average);
  const row = (s, note) => h("li", {}, h("button", { type: "button", class: "row", onclick: () => select(s) },
    h("span", { class: `price ${s.suspect ? "odd" : level(s.price)}` }, number(s.price, 3)),
    h("span", {}, h("strong", {}, fullName(s)), h("small", {}, note)), icon("next")));

  function list() {
    if (!map || map.getZoom() < DISTRICT_ZOOM) return overview();
    const view = map.getBounds(), inside = data.stations.filter((s) => !s.suspect && view.contains([s.lat, s.lon]));
    if (!inside.length) return panel.replaceChildren(h("h2", {}, "Sem postos nesta zona"), h("p", { class: "meta" }, `Nenhum posto aqui vende ${fuelName(data.fuel)}. Afaste o mapa para ver mais.`));
    panel.replaceChildren(h("h2", {}, `${plural(inside.length, "posto", "postos")} nesta zona`),
      h("p", { class: "meta" }, inside.length > LIST ? `Os ${LIST} mais baratos. Aproxime o mapa para ver menos.` : "Do mais barato para o mais caro."),
      h("ol", { class: "rows" }, inside.slice(0, LIST).map((s) => row(s, [s.municipality, s.closed && "fechado agora"].filter(Boolean).join(", ")))));
  }

  function overview() {
    const { national } = data, ranked = byAverage();
    if (national.average == null) return panel.replaceChildren(h("h2", {}, `Sem preços fiáveis para ${fuelName(data.fuel)}`));
    const low = ranked[0]?.average, span = Math.max(ranked.at(-1)?.average - low, .001);
    panel.replaceChildren(
      h("div", { class: "figures" },
        h("div", {}, h("b", {}, euros(national.average)), h("span", {}, "Média nacional")),
        h("div", { class: "hit" }, h("b", {}, euros(national.cheapest)), h("span", {}, "Posto mais barato"))),
      h("h2", {}, "Distritos, do mais barato"), h("p", { class: "meta" }, `Preço médio d${theFuel(data.fuel)}.`),
      h("ol", { class: "rows" }, ranked.map((d) => h("li", {}, h("button", { type: "button", class: "row district", onclick: () => open(d.name) },
        h("strong", {}, d.name), h("i", { class: "meter", "aria-hidden": "true" }, h("i", { style: `width:${12 + 88 * (d.average - low) / span}%` })), h("span", {}, number(d.average, 3)), icon("next"))))));
  }

  async function search() {
    try {
      place = await field.resolve();
      save();
      await around();
      if (window.innerWidth < 900) root.querySelector(".stage").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) { panel.replaceChildren(errorBox(e)); panel.scrollIntoView({ block: "nearest" }); }
  }

  async function around() {
    const mine = ++turn;
    const found = await api("nearby", { lat: place.lat, lon: place.lon, fuel: data.fuel, radius_km: radius });
    if (mine !== turn || !root.isConnected) return;
    map?.fitBounds(L.latLng(place).toBounds(radius * 2000), { padding: [10, 10] });
    draw();
    const { best, stations, counterpart, nearest } = found, name = fuelName(data.fuel);
    const also = counterpart && h("p", {}, `${best ? "Ainda mais barato" : "Alternativa"}: ${fuelName(counterpart.fuel)} em ${fullName(counterpart)}, `, h("b", {}, euros(counterpart.price)), ` a ${distance(counterpart.distance_km)}.`);
    const skipped = best && stations.findIndex((s) => s.id === best.id) > 0;
    panel.replaceChildren(
      best ? answer("Mais barato perto de si", fullName(best), [[`${euros(best.price)}/${unit(data.fuel)}`, `Atualizado ${when(best.updated_at)}`], [distance(best.distance_km), "Em linha reta"]],
        skipped && h("p", {}, "Há preços mais baixos na lista, mas de postos fechados agora ou com um valor suspeito."), also,
        h("div", { class: "actions" }, h("a", { class: "primary", href: directions(best), target: "_blank", rel: "noopener" }, "Abrir direções"), map && h("button", { type: "button", class: "secondary", onclick: () => select(best) }, "Ver no mapa")))
        : answer(null, stations.length ? `Sem um preço fiável para ${name} a menos de ${radius} km` : `Não há ${name} a menos de ${radius} km`, [],
          nearest && h("p", {}, `O posto mais próximo é ${fullName(nearest)}, a ${distance(nearest.distance_km)}: `, h("b", {}, euros(nearest.price)), "."), also),
      h("fieldset", {}, h("legend", {}, "Distância máxima"), h("div", { class: "chips" }, RADII.map((r) => h("button", { type: "button", class: "chip", "aria-pressed": String(r === radius), onclick: () => { radius = r; save(); around().catch((e) => panel.replaceChildren(errorBox(e))); } }, `${r} km`)))),
      stations.length > 0 && h("h2", {}, `${plural(stations.length, "posto", "postos")} a menos de ${radius} km`),
      stations.length > LIST && h("p", { class: "meta" }, `Os ${LIST} mais baratos. Os outros estão no mapa.`),
      h("ol", { class: "rows" }, stations.slice(0, LIST).map((s) => row(s, [distance(s.distance_km), s.municipality, s.suspect && "preço suspeito", s.stale && "preço antigo", s.open_now === false && "fechado agora"].filter(Boolean).join(", ")))));
    panel.parentElement.scrollTop = 0;
  }

  function below() {
    const card = (picture, title, text, action) => h("li", {}, icon(picture), h("h3", {}, title), h("p", {}, text), action);
    return h("section", { class: "ways" }, h("h2", {}, "Três formas de poupar"),
      h("ul", {},
        card("locate", "Aqui perto", "Veja o posto mais barato à sua volta e abra logo as direções.",
          h("button", { type: "button", class: "link", onclick: () => { window.scrollTo({ top: 0, behavior: "smooth" }); field.locate(); } }, "Usar a minha localização")),
        card("route", "Numa viagem", "Diga de onde parte e para onde vai. Mostramos onde compensa parar, com o tempo do desvio e o que poupa.", h("a", { class: "link", href: "#/trajeto" }, "Planear viagem")),
        card("bars", "Na sua região", "Compare concelhos, distritos e marcas, e descubra quem vende mais barato.", h("a", { class: "link", href: "#/regiao" }, "Comparar preços"))),
      h("p", { class: "trust" }, `${context.meta.n_stations.toLocaleString("pt-PT")} postos, preços oficiais da DGEG recolhidos a cada hora. Grátis e sem registo.`));
  }
}
