// The homepage: a map of every price, grouped by district and then by area.
import { api, directions, distance, euros, fullName, h, icon, number, plural, since, when } from "./util.js";
import { logo, pinBrand } from "./brands.js";
import { nextWeek, outlookData } from "./outlook.js";
import { answer, context, errorBox, followGrowth, fuelField, fuelName, gather, loadLeaflet, MAINLAND, named, placeField, readPlace, SPLIT_ZOOM, startFuel, stationInfo, theFuel, thirds, tiles, unit, writePlace } from "./parts.js";

const RADII = [2, 5, 10, 20];
const DISTRICT_ZOOM = 8;  // below this, one label per district
const PAGE = 10;
// Beside the list the legend lies on the map; on a phone it sits below.
const room = () => ({ paddingBottomRight: [0, window.innerWidth < 900 ? 0 : 62] });
// Label positions: the district's capital, and the side with room on a small screen.
const CAPITALS = {
  "Viana do Castelo": [41.72, -8.83, "left"], Braga: [41.55, -8.43], Porto: [41.15, -8.61, "left"], "Vila Real": [41.3, -7.74, "right"],
  Bragança: [41.81, -6.76], Aveiro: [40.64, -8.65, "left"], Viseu: [40.66, -7.91], Guarda: [40.54, -7.27, "right"], Coimbra: [40.21, -8.5, "left"],
  "Castelo Branco": [39.82, -7.75, "right"], Leiria: [39.74, -8.81, "left"], Santarém: [39.24, -8.69], Portalegre: [39.29, -7.43], Lisboa: [38.72, -9.14, "left"],
  Setúbal: [38.5, -8.85, "right"], Évora: [38.6, -7.75, "right"], Beja: [38.01, -7.86], Faro: [37.02, -7.93],
};

export function home(root, params, setParams) {
  let data, map, L, layer, popup, place = readPlace(params.get("local")), radius = RADII.find((r) => r === Number(params.get("raio"))) || 5;
  let turn = 0, groups = new Map(), here, bestId = null;

  const fuel = fuelField(startFuel(params.get("fuel")), load);
  const field = placeField({ id: "place", label: "Onde está?", value: place, submit: "Procurar", onpick: () => search() });
  const form = h("form", { class: "search", onsubmit: (e) => { e.preventDefault(); search(); } }, field.el);
  // The answer to a search, right under the search: above the map on a phone, above the list beside it.
  const lead = h("div", { class: "lead", "aria-live": "polite" });
  const panel = h("div", { class: "panel-body" });
  const mapEl = h("div", { class: "map big", role: "region", "aria-label": "Mapa dos preços em Portugal continental" });
  const key = h("div", { class: "key" });
  const reset = h("button", { type: "button", class: "chip whole", hidden: true, onclick: country }, icon("back"), "Ver todo o país");

  const ways = below();
  root.append(
    h("div", { class: "home" },
      h("div", { class: "intro" }, h("h1", {}, "Encontre o combustível mais barato"),
        h("p", {}, "Escolha o combustível e toque num distrito, ou diga-nos onde está."), fuel.el, form),
      lead,
      h("div", { class: "stage" }, mapEl, reset, key),
      h("div", { class: "panel" }, panel)),
    ways);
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
    map.fitBounds(MAINLAND, { ...room(), animate: false });
    map.on("moveend", () => { if (!root.isConnected) return; draw(); if (!place) list(); });
    new ResizeObserver(() => map.invalidateSize()).observe(mapEl);
  }

  const level = (price, limits = data.limits) => (price <= limits[0] ? "low" : price <= limits[1] ? "mid" : "high");

  /** Stations too close to tell apart share one label: the cheapest of them. */
  function grouped(zoom) {
    if (groups.has(zoom)) return groups.get(zoom);
    const found = gather(data.stations.filter((x) => !x.suspect), map, zoom);  // cheapest first
    // Compare areas with areas: next to single stations, nearly every area would look cheap.
    found.limits = thirds(found.map((g) => g.all[0].price));
    groups.set(zoom, found);
    return found;
  }

  /** The number of stations, in its own part of the label so it never reads as a price. */
  const count = (n) => h("small", {}, plural(n, "posto", "postos"));

  function pin(at, className, parts, title, onpick, z = 0, brand) {
    const el = h("div", {}, brand && pinBrand(brand), h("div", {}, parts.filter((p) => p && p.tagName !== "SMALL")), parts.find((p) => p?.tagName === "SMALL"));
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
        if (lat) pin([lat, lon], `area ${i < 6 ? "low" : i < 12 ? "mid" : "high"} ${side}`, [h("span", {}, d.name), h("b", {}, h("em", {}, "média "), euros(d.average)), count(d.n_stations)], `${d.name}: média ${euros(d.average)}, ${plural(d.n_stations, "posto", "postos")}`, () => open(d.name), 100 - i);
      });
      spread([...mapEl.querySelectorAll(".pin.area > div")]);
    } else {
      const view = map.getBounds().pad(.15);
      const areas = grouped(zoom);
      for (const { all } of areas) {
        const [s] = all;
        if (!view.contains([s.lat, s.lon])) continue;
        const best = place && all.some((x) => x.id === bestId);
        pin([s.lat, s.lon], `${level(s.price, areas.limits)}${best ? " best" : ""}`, [h("b", {}, euros(s.price)), all.length > 1 && count(all.length)],
          all.length > 1 ? `${plural(all.length, "posto", "postos")}, desde ${euros(s.price)}` : `${fullName(s)}, ${euros(s.price)}`,
          () => (all.length > 1 ? zoomTo(all, zoom) : select(s)), best ? 5000 : Math.round((3 - s.price) * 1000), all.length === 1 && s.brand);
      }
      if (zoom >= SPLIT_ZOOM) data.stations.filter((s) => s.suspect && view.contains([s.lat, s.lon])).forEach((s) => pin([s.lat, s.lon], "odd", [h("b", {}, `${euros(s.price)}?`)], `${fullName(s)}, preço suspeito`, () => select(s), 0, s.brand));
    }
    here?.remove(); here = null;
    if (place) {
      here = L.layerGroup([L.circle(place, { radius: radius * 1000, color: "#0b8043", weight: 1.5, fillColor: "#18a558", fillOpacity: .07, interactive: false }),
        L.circleMarker(place, { radius: 8, color: "#fff", weight: 3, fillColor: "#1769e0", fillOpacity: 1 }).bindTooltip(place.label)]).addTo(map);
    }
    key.replaceChildren(
      h("span", { class: "dot low" }, "Mais barato"), h("span", { class: "dot mid" }, "Médio"), h("span", { class: "dot high" }, "Mais caro"),
      h("small", {}, country ? `Preço médio por distrito (${fuelName(data.fuel)}). ` : "Preço mais baixo e número de postos de cada zona. ", `Fonte: DGEG, ${when(data.last_update)}.`));
  }

  /** Nudge labels apart, a little at a time, until none covers another. */
  function spread(labels) {
    const boxes = labels.map((el) => { const r = el.getBoundingClientRect(); return { el, x: r.x + r.width / 2, y: r.y + r.height / 2, w: r.width + 4, h: r.height + 4, dx: 0, dy: 0 }; });
    for (let pass = 0, moved = true; moved && pass < 200; pass++) {
      moved = false;
      boxes.forEach((a, i) => boxes.slice(i + 1).forEach((b) => {
        const x = b.x + b.dx - a.x - a.dx, y = b.y + b.dy - a.y - a.dy;
        const overX = (a.w + b.w) / 2 - Math.abs(x), overY = (a.h + b.h) / 2 - Math.abs(y);
        if (overX <= .5 || overY <= .5) return;
        moved = true;
        const [axis, push] = overX < overY ? ["dx", overX * Math.sign(x || 1)] : ["dy", overY * Math.sign(y || 1)];
        a[axis] -= push / 4; b[axis] += push / 4;
      }));
    }
    boxes.forEach((b) => { b.el.style.translate = `${b.dx.toFixed(1)}px ${b.dy.toFixed(1)}px`; });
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
    show();
    const inside = data.stations.filter((s) => s.district === district);
    const zoom = Math.max(map.getBoundsZoom(bounds(inside), false, L.point(16, 16)), DISTRICT_ZOOM);
    map.flyTo(L.latLngBounds(bounds(inside)).getCenter(), zoom, { duration: .7 });
  }
  function country() {
    place = null; bestId = null; field.clear(); save(); lead.replaceChildren(); ways.hidden = false; show();
    map.closePopup();
    map.flyToBounds(MAINLAND, { ...room(), duration: .6 });
    draw(); list();
  }

  /** After a choice, bring its result into view: on a phone the answer after a search, otherwise the map. */
  function show(target = root.querySelector(".stage")) {
    if (window.innerWidth < 900) target.scrollIntoView({ behavior: smooth(), block: "start" });
    else if (panel.getBoundingClientRect().top < 65) panel.scrollIntoView({ behavior: smooth(), block: "start" });
  }
  const smooth = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");

  /** Station bubble: what we know at once, the rest when it arrives. */
  async function select(s) {
    if (!map) return;
    const box = h("div", { class: "bubble" }, h("p", { class: "price" }, euros(s.price), h("small", {}, `/${unit(data.fuel)}`)), h("h3", {}, named(s)), h("p", { class: "meta" }, "A carregar…"));
    followGrowth(map, box, 66);
    popup = L.popup({ minWidth: 250, maxWidth: 290, offset: [0, -26], autoPanPaddingTopLeft: [16, 66], autoPanPaddingBottomRight: [16, 16] }).setLatLng([s.lat, s.lon]).setContent(box);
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
    h("span", { class: `price ${s.suspect ? "odd" : level(s.price)}` }, euros(s.price)), logo(s.brand),
    h("span", {}, h("strong", {}, fullName(s)), h("small", {}, note)), icon("next")));

  /** The first few stations, and a button for more: the page stays short. */
  function rows(stations, note) {
    const items = h("ol", { class: "rows" });
    const more = h("button", { type: "button", class: "secondary more", onclick: () => add() });
    const add = () => {
      const from = items.children.length;
      items.append(...stations.slice(from, from + PAGE).map((s) => row(s, note(s))));
      const left = stations.length - items.children.length;
      more.hidden = !left; more.textContent = `Mostrar mais ${Math.min(left, PAGE)}`;
    };
    add();
    return [items, more];
  }

  function list() {
    if (!map || map.getZoom() < DISTRICT_ZOOM) return overview();
    const view = map.getBounds(), inside = data.stations.filter((s) => !s.suspect && view.contains([s.lat, s.lon]));
    if (!inside.length) return panel.replaceChildren(h("h2", {}, "Sem postos nesta zona"), h("p", { class: "meta" }, `Nenhum posto aqui vende ${fuelName(data.fuel)}. Afaste o mapa para ver mais.`));
    panel.replaceChildren(h("h2", {}, `${plural(inside.length, "posto", "postos")} nesta zona`),
      h("p", { class: "meta" }, "Do mais barato para o mais caro."),
      ...rows(inside, (s) => [s.municipality, s.closed && "fechado agora"].filter(Boolean).join(", ")));
  }

  function overview() {
    const { national } = data, ranked = byAverage();
    if (national.average == null) return panel.replaceChildren(h("h2", {}, `Sem preços fiáveis para ${fuelName(data.fuel)}`));
    const low = ranked[0]?.average, span = Math.max(ranked.at(-1)?.average - low, .001);
    const cheapest = data.stations.find((s) => !s.suspect);
    panel.replaceChildren(
      h("p", { class: "today" }, `Hoje, ${theFuel(data.fuel)} custa em média `, h("b", {}, `${euros(national.average)}/${unit(data.fuel)}`), " no continente.",
        cheapest && [" O preço mais baixo do país é ",
          h("button", { type: "button", class: "link inline", onclick: () => select(cheapest) }, `${euros(cheapest.price)}, em ${fullName(cheapest)}`), "."]),
      h("h2", {}, "Distritos, do mais barato"), h("p", { class: "meta" }, `Preço médio d${theFuel(data.fuel)}.`),
      h("ol", { class: "rows" }, ranked.map((d) => h("li", {}, h("button", { type: "button", class: "row district", onclick: () => open(d.name) },
        h("span", {}, h("strong", {}, d.name), h("small", {}, plural(d.n_stations, "posto", "postos"))), h("i", { class: "meter", "aria-hidden": "true" }, h("i", { style: `width:${12 + 88 * (d.average - low) / span}%` })), h("span", { class: "nb" }, euros(d.average)), icon("next"))))));
  }

  async function search() {
    try {
      place = await field.resolve();
      save();
      await around();
      show(lead);
    } catch (e) { lead.replaceChildren(errorBox(e)); lead.scrollIntoView({ block: "nearest" }); }
  }

  async function around() {
    const mine = ++turn;
    const found = await api("nearby", { lat: place.lat, lon: place.lon, fuel: data.fuel, radius_km: radius });
    if (mine !== turn || !root.isConnected) return;
    map?.fitBounds(L.latLng(place).toBounds(radius * 2000), { padding: [10, 10] });
    const { best, stations, counterpart, nearest } = found, name = fuelName(data.fuel);
    const monday = best && nextWeek(await outlookData(), data.fuel);  // asked once per visit, so no real wait
    if (mine !== turn || !root.isConnected) return;
    const also = counterpart && h("p", {}, `${best ? "Ainda mais barato" : "Alternativa"}: ${fuelName(counterpart.fuel)} em ${fullName(counterpart)}, `, h("b", {}, euros(counterpart.price)), ` a ${distance(counterpart.distance_km)}.`);
    const skipped = best && stations.findIndex((s) => s.id === best.id) > 0;
    bestId = best?.id ?? null;
    // What the cheapest is worth: against the other stations around, in cents a litre and euros a tank.
    const others = stations.filter((s) => !s.suspect), mean = others.reduce((t, s) => t + s.price, 0) / (others.length || 1);
    const gap = best && others.length > 2 ? mean - best.price : 0;
    const worth = gap >= .005 && h("p", { class: "worth" }, h("b", {}, `${number(gap * 100, 1)} cênt./${unit(data.fuel)} abaixo`), ` da média dos ${others.length} postos a menos de ${radius} km`,
      unit(data.fuel) === "L" ? [": num depósito de 50 L, poupa ", h("b", {}, euros(gap * 50, 2)), "."] : ".");
    ways.hidden = true;
    draw();
    lead.replaceChildren(
      best ? answer("Mais barato perto de si", named(best), [[`${euros(best.price)}/${unit(data.fuel)}`, since(best.updated_at)], [distance(best.distance_km), "Em linha reta"]], worth, monday,
        skipped && h("p", {}, "Há preços mais baixos na lista, mas de postos fechados agora ou com um valor suspeito."), also,
        h("div", { class: "actions" }, h("a", { class: "primary", href: directions(best), target: "_blank", rel: "noopener" }, "Abrir direções"), map && h("button", { type: "button", class: "secondary", onclick: () => select(best) }, "Ver no mapa")),
        h("p", { class: "meta" }, `Fonte: DGEG, preços verificados ${when(found.last_update)}.`))
        : answer(null, stations.length ? `Sem um preço fiável para ${name} a menos de ${radius} km` : `Não há ${name} a menos de ${radius} km`, [],
          nearest && h("p", {}, `O posto mais próximo é ${fullName(nearest)}, a ${distance(nearest.distance_km)}: `, h("b", {}, euros(nearest.price)), "."), also),
      h("fieldset", { class: "radius" }, h("legend", {}, "Distância máxima"), h("div", { class: "chips" }, RADII.map((r) => h("button", { type: "button", class: "chip", "aria-pressed": String(r === radius), onclick: () => { radius = r; save(); around().catch((e) => lead.replaceChildren(errorBox(e))); } }, `${r} km`)))));
    panel.replaceChildren(
      stations.length > 0 && h("h2", {}, `${plural(stations.length, "posto", "postos")} a menos de ${radius} km`),
      ...rows(stations, (s) => [distance(s.distance_km), s.municipality, s.suspect && "preço suspeito", s.stale && "preço antigo", s.open_now === false && "fechado agora"].filter(Boolean).join(", ")));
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
