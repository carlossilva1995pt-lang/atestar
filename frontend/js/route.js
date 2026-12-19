import { logo } from "./brands.js";
import { api, distance, duration, euros, fullName, h, icon, number, plural, since, store } from "./util.js";
import { nextWeek, outlookData } from "./outlook.js";
import { answer, context, errorBox, fuelField, fuelName, named, placeField, previewMap, readPlace, reveal, startFuel, stationInfo, stationMore, thirds, tripMap, unit, writePlace } from "./parts.js";

const MAX_DETOUR = 10;
const STRETCHES = [5, 10, 20, 25, 50, 100, 200]; // km per section of the list
const OPTIONS = {
  consumption: { label: "Consumo (L/100 km)", value: 6, min: 1, max: 50, step: .1 },
  litres: { label: "Litros a abastecer", value: 40, min: 1, max: 200 },
  fill_min: { label: "Minutos a abastecer", value: 5, min: 0, max: 60 },
  time_value: { label: "Valor do seu tempo (€/hora)", value: 10, min: 0, max: 200 },
  range_km: { label: "Autonomia atual (km)", value: "", min: 1, max: 2000, placeholder: "Opcional" },
};

export function route(root, params, setParams) {
  // Places come only from a link: every new trip starts empty. Car settings are remembered,
  // except for a shared link, which describes the whole search, and the range, which is only true today.
  const saved = (!params.has("de") && store.get("route")) || {};
  const from = readPlace(params.get("de")), to = readPlace(params.get("para"));
  let searched = false, turn = 0;
  const rerun = () => searched && run();
  /** A place was chosen: calculate once both are known, until then show it on the map. */
  const chosen = () => { if (origin.place && destination.place && context.meta.routing) run(true); else mark(); };
  const origin = placeField({ id: "from", label: "Origem", value: from, onpick: chosen });
  const destination = placeField({ id: "to", label: "Destino", value: to, locate: false, onpick: chosen });
  const fuel = fuelField(startFuel(params.get("fuel")), () => { rerun(); if (!preview.hidden) dots(); });
  const options = Object.entries(OPTIONS).map(([name, o]) => h("div", { class: "field" }, h("label", { for: name }, o.label),
    h("input", { type: "number", inputmode: "decimal", id: name, name, min: String(o.min), max: String(o.max), step: String(o.step || 1), placeholder: o.placeholder, oninput: describe, onchange: (e) => e.target.checkValidity() && rerun(),
      value: String(params.get(name) ?? (name === "range_km" ? null : saved.options?.[name]) ?? o.value) })));
  const input = (name) => options.map((el) => el.querySelector("input")).find((el) => el.name === name);
  /** What the sums assume, on the closed box: shows there is something to adjust. */
  const assumed = h("small", {});
  function describe() {
    const value = (name) => String(Number(input(name).value || OPTIONS[name].value)).replace(".", ",");
    const range = input("range_km").value && `, com ${value("range_km")}\u00a0km de autonomia`;
    assumed.replaceChildren(`A contar com ${value("consumption")}\u00a0L/100\u00a0km e ${value("litres")}\u00a0litros${range || ""}. `, h("span", { class: "invite" }, "Toque para mudar."));
    reset.hidden = Object.entries(OPTIONS).every(([name, o]) => String(input(name).value) === String(o.value));
  }
  function defaults() {
    Object.entries(OPTIONS).forEach(([name, o]) => { input(name).value = String(o.value); });
    describe(); rerun();
  }
  const reset = h("button", { type: "button", class: "link", onclick: defaults }, "Repor valores");
  describe();
  const asked = params.get("desvio") ?? saved.detour ?? MAX_DETOUR;
  const detourText = (n) => (n === 0 ? "sem desvio" : `até ${n} min`);
  const output = h("output", { for: "detour" });
  const slider = h("input", { type: "range", id: "detour", min: "0", max: String(MAX_DETOUR), step: "1", oninput: label, onchange: rerun });
  slider.value = String(asked);
  function label() { output.textContent = detourText(Number(slider.value)); slider.setAttribute("aria-valuetext", output.textContent); }
  label();
  const button = h("button", { class: "primary" }, "Calcular paragem");
  const results = h("div", { "aria-live": "polite" }), rest = h("div"); // only the answer is read aloud, not the whole list
  const previewEl = h("div", { class: "map", role: "region", "aria-label": "Mapa dos postos em Portugal continental" });
  const caption = h("p", { class: "aside" });
  const preview = h("div", { class: "preview", hidden: Boolean(from && to) }, previewEl, caption);
  let map;
  const mark = () => map?.places([origin.place, destination.place].filter(Boolean));
  async function dots() {
    const id = fuel.value;
    try {
      const { fields, stations } = await api("map", { fuel: id });
      if (id !== fuel.value) return;
      map?.stations(stations.map((s) => [s[fields.indexOf("lat")], s[fields.indexOf("lon")]]));
      caption.textContent = `Cada ponto é um posto com ${fuelName(id)}. Fonte: DGEG.`;
    } catch { caption.textContent = ""; } // the plain map is still useful
  }
  async function startPreview() {
    try { map = await previewMap(previewEl); } catch { preview.hidden = true; return; }
    mark(); dots();
  }
  const form = h("form", { onsubmit: (e) => { e.preventDefault(); run(true); } }, origin.el, destination.el, fuel.el,
    h("div", { class: "field" }, h("div", { class: "slider-head" }, h("label", { for: "detour" }, "Desvio que aceita"), output), slider),
    h("details", { class: "options wide" }, h("summary", {}, icon("car"), h("span", {}, h("strong", {}, "Ajuste ao seu carro"), assumed), icon("next")),
      h("div", { class: "options-body" }, h("p", {}, "Quanto mais certos os valores, mais certa a poupança. O consumo costuma aparecer no computador de bordo."), h("div", { class: "options-grid" }, options), reset)), button);
  root.append(h("header", { class: "page-head" }, h("h1", {}, "Onde compensa parar na sua viagem?"), h("p", {}, "Diga de onde parte e para onde vai. Comparamos o preço, o tempo do desvio e o que poupa.")));
  if (!context.meta.routing) {
    root.append(h("p", { class: "notice warn" }, "O cálculo de trajetos ainda não está disponível. Entretanto, veja os preços perto de si ou por região."));
    button.disabled = true;
  }
  root.append(h("div", { class: "planner" }, form, h("div", { class: "side" }, results, rest, preview)));
  results.append(h("div", { class: "empty" }, h("h2", {}, "O que vai ver aqui"), h("ol", {}, h("li", {}, "O melhor posto para parar e quanto poupa."), h("li", {}, "O tempo total da paragem: o desvio mais abastecer."), h("li", {}, "As alternativas, num mapa com o seu trajeto."))));
  if (!preview.hidden) startPreview();
  if (from && to && context.meta.routing) run();
  else if (!from) origin.locateIfAllowed();

  async function run(byHand) {
    const mine = ++turn;
    button.disabled = true; button.textContent = "A calcular…";
    try {
      // One at a time: the address service allows a single request per second.
      const a = await origin.resolve(), b = await destination.resolve();
      const values = Object.fromEntries(Object.keys(OPTIONS).map((k) => [k, form.elements[k].value]));
      const data = await api("route", { from: `${a.lat},${a.lon}`, to: `${b.lat},${b.lon}`, fuel: fuel.value, max_detour_min: slider.value, ...values });
      if (mine !== turn) return;
      searched = true;
      const { range_km: _today, ...car } = values;  // the range changes with every fill: never carried to the next trip
      store.set("route", { detour: Number(slider.value), options: car });
      const changed = Object.entries(values).filter(([k, v]) => v !== "" && Number(v) !== OPTIONS[k].value);
      setParams({ de: writePlace(a), para: writePlace(b), fuel: fuel.value, ...(Number(slider.value) !== MAX_DETOUR && { desvio: slider.value }), ...Object.fromEntries(changed) });
      results.replaceChildren(); rest.replaceChildren();
      preview.hidden = true;
      show(data, a, b);
      if (byHand === true) reveal(results);
    } catch (e) {
      if (mine === turn) { results.replaceChildren(errorBox(e)); rest.replaceChildren(); }
    } finally {
      if (mine === turn) { button.disabled = false; button.textContent = "Calcular paragem"; }
    }
  }

  function show(data, a, b) {
    const { best, reference, assumptions: set } = data, limits = thirds(data.stations.map((s) => s.price).sort((x, y) => x - y));
    const versus = reference?.kind === "service_area" ? "face à área de serviço mais barata do percurso" : "face à média dos postos do percurso";
    const minutes = (n) => number(n, Number.isInteger(n) ? 0 : 1);
    if (!best) {
      const hidden = data.n_beyond_detour > 0;
      const limit = set.max_detour_min;
      results.append(answer(null, hidden ? `Nenhum posto com ${fuelName(data.fuel)} ${limit === 0 ? "sem desvio" : `com desvio até ${number(limit)} min`}`
        : set.range_km && data.must_stop ? `Não encontrámos ${fuelName(data.fuel)} dentro da sua autonomia de ${number(set.range_km)} km`
        : `Não encontrámos ${fuelName(data.fuel)} neste trajeto`, [],
        hidden && limit < MAX_DETOUR && h("p", {}, "Aumente o desvio que aceita para ver mais postos."),
        h("p", {}, data.must_stop ? "Abasteça antes de partir." : `Viagem de ${duration(data.fastest_min)}, ${number(data.distance_km)} km.`)));
    } else {
      const saves = best.net_saving >= .05;
      const box = answer(saves || !best.on_route ? "Melhor paragem" : "Nenhum desvio compensa. Pare em", named(best),
        [[`${euros(best.price)}/${unit(data.fuel)}`, since(best.updated_at)], [`+${minutes(best.total_min)} min`, `${best.detour_min} de desvio + ${minutes(best.fill_min)} a abastecer`], saves && [`~${euros(best.net_saving, 2)}`, "Poupança"]],
        h("p", {}, `Viagem de ${duration(data.fastest_min)}. Com esta paragem, ${duration(best.trip_min)}.`, saves && ` Poupança ${versus}.`),
        h("a", { class: "primary", href: mapsLink(a, b, best), target: "_blank", rel: "noopener" }, "Abrir trajeto com paragem"));
      results.append(box);
      // Next Monday's direction, beside the stop it may change; not when the range forces a stop anyway.
      if (!data.must_stop) outlookData().then((o) => { const line = nextWeek(o, data.fuel); if (line && box.isConnected) box.querySelector(".primary").before(line); });
    }
    if (set.range_km && data.must_stop && best) {
      results.append(h("p", { class: "notice warn" }, `A viagem tem ${number(data.distance_km)} km e a sua autonomia é de ${number(set.range_km)} km, por isso tem de parar. Só mostramos postos que consegue alcançar.`));
    }
    if (best) {
      results.append(h("p", { class: "aside" }, `Contas feitas para ${minutes(set.litres)} litros, ${minutes(set.fill_min)} min a abastecer e ${minutes(set.consumption)} L/100 km, sem trânsito. `,
        set.time_value > 0 ? `A ordem junta a poupança e o tempo de desvio, a ${minutes(set.time_value)} € por hora. ` : "A ordem conta só a poupança. ",
        reference.kind === "service_area" ? `Comparação: ${reference.station}, ${euros(reference.price)}.` : `Comparação: média de ${reference.n_stations} postos, ${euros(reference.price)}.`));
    }
    const mapEl = h("div", { class: "map", role: "region", "aria-label": "Mapa do trajeto e dos postos" });
    rest.append(mapEl);
    const top = data.stations.find((s) => s.id === best?.id);
    const drawn = tripMap(mapEl, { stations: data.stations, best: top, places: [a, b], line: data.geometry, info: (s) => stationInfo(s, data.fuel, more(s)) });
    if (!best) return;
    rest.append(h("p", { class: "legend" }, h("span", { class: "dot low" }, "Mais barato"), h("span", { class: "dot mid" }, "Médio"), h("span", { class: "dot high" }, "Mais caro"), h("small", {}, "Entre os postos desta viagem. Fonte: DGEG.")));

    // --- the list: by stretch of the trip, so the middle is as easy to find as the ends ---
    const list = h("div", { class: "stops" });
    const VIEWS = { stretch: "Pelo percurso", best: "Melhores primeiro" };
    const chips = Object.entries(VIEWS).map(([id, name]) => h("button", { type: "button", class: "chip", onclick: () => view(id) }, name));
    function view(id) {
      chips.forEach((chip, i) => chip.setAttribute("aria-pressed", String(Object.keys(VIEWS)[i] === id)));
      list.replaceChildren(...(id === "best" ? paged(data.stations, 10) : stretches()));
    }
    rest.append(h("div", { class: "stops-head" }, h("h2", {}, `${plural(data.stations.length, "posto", "postos")} no percurso`),
      h("p", { class: "meta" }, set.max_detour_min > 0 ? `Todos os que ficam a ${number(set.max_detour_min)} min de desvio ou menos.` : "Todos os que não obrigam a desvio."),
      h("div", { class: "chips" }, chips)), list);
    view("stretch");

    function stretches() {
      const step = STRETCHES.find((km) => data.distance_km / km <= 7) || STRETCHES.at(-1), groups = new Map();
      data.stations.forEach((s) => {
        const start = Math.floor(Math.min(s.along_km, data.distance_km - .1) / step) * step;
        groups.has(start) ? groups.get(start).push(s) : groups.set(start, [s]);
      });
      return [...groups].sort(([x], [y]) => x - y).map(([start, stops]) => h("section", {},
        h("h3", {}, `Km ${start} a ${Math.min(start + step, Math.round(data.distance_km))}`, h("small", {}, `${commonest(stops.map((s) => s.municipality))}, ${plural(stops.length, "posto", "postos")}`)),
        paged(stops, 3)));
    }
    /** The first few, best first, and a button for more. */
    function paged(stops, size) {
      const items = h("ol", { class: "rows" });
      const button = h("button", { type: "button", class: "secondary more", onclick: () => add(10) });
      const add = (n) => {
        const from = items.children.length;
        items.append(...stops.slice(from, from + n).map(stop));
        const left = stops.length - items.children.length;
        button.hidden = !left; button.textContent = `Mostrar mais ${Math.min(left, 10)}`;
      };
      add(size);
      return [items, button];
    }
    function stop(s) {
      const level = s.price <= limits[0] ? "low" : s.price <= limits[1] ? "mid" : "high";
      const details = h("details", { ontoggle: () => { if (details.open && details.children.length === 1) details.append(h("div", { class: "row-more" }, h("p", { class: "meta" }, since(s.updated_at)), stationMore(s, data.fuel, { ...more(s), action: h("button", { type: "button", class: "secondary small", onclick: () => drawn.then((m) => m?.show(s)) }, "Ver no mapa") }))); } },
        h("summary", { class: "row" }, h("span", { class: `price ${level}` }, euros(s.price)), logo(s.brand),
          h("span", {}, h("strong", {}, fullName(s)), s === top && h("span", { class: "tag good" }, "Melhor opção"),
            h("small", {}, [s.municipality, s.detour_min ? `+${s.detour_min} min de desvio` : "sem desvio", s.net_saving >= .05 ? `poupa ~${euros(s.net_saving, 2)}` : s.net_saving <= -.05 && `~${euros(-s.net_saving, 2)} mais caro`, s.open_now === false && "fechado agora"].filter(Boolean).join(", "))), icon("next")));
      return h("li", {}, details);
    }
    function more(s) {
      const total = Math.max(s.total_min, 1);
      return {
        link: mapsLink(a, b, s),
        tags: [s === top && h("span", { class: "tag good" }, "Melhor opção"),
          h("span", { class: "tag" }, s.on_route ? "Área de serviço, sem desvio" : s.on_motorway ? "Numa autoestrada" : "Fora da autoestrada"),
          s.may_add_toll && h("span", { class: "tag warn" }, "Pode aumentar a portagem")],
        body: h("div", { class: "stop" },
          h("p", {}, h("strong", {}, `+${minutes(s.total_min)} min`), ` = ${s.detour_min} min de desvio + ${minutes(s.fill_min)} min a abastecer`),
          h("div", { class: "bar", "aria-hidden": "true" }, s.detour_min > 0 && h("i", { class: "detour", style: `width:${s.detour_min / total * Math.min(100, total * 3)}%` }), h("i", { style: `width:${s.fill_min / total * Math.min(100, total * 3)}%` })),
          h("p", {}, saving(s), s.detour_km >= .1 && h("span", { class: "meta" }, ` Desvio de ${distance(s.detour_km)}.`), h("span", { class: "meta" }, ` Ao km ${number(s.along_km)} do trajeto.`))),
      };
    }
    function saving(s) {
      if (s.net_saving >= .05) return ["Poupa ", h("strong", {}, `~${euros(s.net_saving, 2)}`), "."];
      if (s.net_saving <= -.05) return ["Fica ", h("strong", {}, `~${euros(-s.net_saving, 2)}`), " mais caro."];
      return "Sem poupança: é o preço de comparação.";
    }
  }
}

/** The place most stations of a stretch are in. */
function commonest(names) {
  const count = new Map();
  names.filter(Boolean).forEach((n) => count.set(n, (count.get(n) || 0) + 1));
  return [...count].sort((x, y) => y[1] - x[1])[0]?.[0] || "";
}

const mapsLink = (a, b, s) => `https://www.google.com/maps/dir/?api=1&travelmode=driving&origin=${a.lat},${a.lon}&destination=${b.lat},${b.lon}&waypoints=${s.lat},${s.lon}`;
