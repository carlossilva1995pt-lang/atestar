import { api, distance, euros, fullName, h, plural, store, directions } from "./util.js";
import { drawMap, errorBox, fuelField, fuelName, placeField, readPlace, reveal, sign, startFuel, stationCard, unit, writePlace } from "./parts.js";

const RADII = [2, 5, 10, 20];
const PAGE = 20;

export function nearby(root, params, setParams) {
  const saved = store.get("nearby") || {};
  const start = readPlace(params.get("local")) || saved.place;
  const startRadius = RADII.find((r) => r === Number(params.get("raio") || saved.radius)) || 5;
  let searched = false, turn = 0;

  const place = placeField({ id: "place", label: "Onde está?", value: start, onpick: () => run(true) });
  const fuel = fuelField(startFuel(params.get("fuel")), () => searched && run());
  const radii = RADII.map((r) => h("label", {}, h("input", { type: "radio", name: "radius", value: String(r), checked: r === startRadius, onchange: () => searched && run() }), `${r} km`));
  const button = h("button", { class: "primary" }, "Ver preços");
  const results = h("div", { "aria-live": "polite" });
  const form = h("form", { onsubmit: (e) => { e.preventDefault(); run(true); } },
    h("div", { class: "wide" }, place.el), fuel.el,
    h("fieldset", {}, h("legend", {}, "Distância máxima"), h("div", { class: "radios" }, radii)), button);
  root.append(form, results);
  if (start) run(); else root.prepend(h("h1", { class: "sr" }, "Combustível mais barato perto de mim"));

  async function run(byHand) {
    const mine = ++turn;
    button.disabled = true;
    try {
      const at = await place.resolve();
      const radius = Number(form.elements.radius.value);
      const data = await api("nearby", { lat: at.lat, lon: at.lon, fuel: fuel.value, radius_km: radius });
      if (mine !== turn) return;
      searched = true;
      root.querySelector("h1.sr")?.remove();
      store.set("nearby", { place: at, radius });
      setParams({ local: writePlace(at), fuel: fuel.value, raio: radius });
      results.replaceChildren();
      show(data, at, radius);
      if (byHand === true) reveal(results);
    } catch (e) {
      if (mine === turn) results.replaceChildren(errorBox(e));
    } finally {
      if (mine === turn) button.disabled = false;
    }
  }

  function show(data, at, radius) {
    const { best, stations, counterpart, nearest } = data;
    const name = fuelName(data.fuel);
    const also = counterpart && h("p", {}, `${best ? "Ainda mais barato" : "Alternativa"}: ${fuelName(counterpart.fuel)} em ${fullName(counterpart)}, `,
      h("b", {}, euros(counterpart.price)), ` a ${distance(counterpart.distance_km)}.`);
    if (!best) {
      results.append(sign(stations.length ? `Sem um preço fiável para ${name} a menos de ${radius} km` : `Não há ${name} a menos de ${radius} km`,
        nearest && h("p", {}, `O posto mais próximo é ${fullName(nearest)}, a ${distance(nearest.distance_km)}: `, h("b", {}, euros(nearest.price)), "."), also));
    } else {
      const skipped = stations.findIndex((s) => s.id === best.id);
      results.append(sign(["Mais barato perto de si: ", fullName(best), ", ", h("span", { class: "nb" }, `${euros(best.price)}/${unit(data.fuel)}`), h("span", { class: "nb" }, `, a ${distance(best.distance_km)}`)],
        skipped > 0 && h("p", {}, "Há preços mais baixos na lista, mas de postos fechados agora ou com um valor suspeito."), also,
        h("a", { class: "go", href: directions(best), target: "_blank", rel: "noopener" }, "Abrir direções")));
    }
    if (!stations.length) return;
    const map = h("div", { class: "map", role: "region", "aria-label": "Mapa dos postos" });
    const list = h("ol", { class: "list" });
    const more = h("button", { type: "button", class: "secondary more", onclick: () => fill() });
    const fill = () => {
      const from = list.children.length;
      list.append(...stations.slice(from, from + PAGE).map((s) => stationCard(s, data.fuel, {
        line: [distance(s.distance_km), s.municipality].filter(Boolean).join(", "),
        tags: [s.id === best?.id && h("span", { class: "tag good" }, "Melhor opção"), s.on_motorway && h("span", { class: "tag" }, "Autoestrada")] })));
      const left = stations.length - list.children.length;
      more.hidden = !left; more.textContent = `Mostrar mais ${Math.min(left, PAGE)} de ${left}`;
    };
    fill();
    results.append(h("p", { class: "aside" }, `${plural(stations.length, "posto", "postos")} com ${name}, do mais barato para o mais caro. Distância em linha reta.`),
      h("div", { class: "split" }, map, h("div", {}, list, more)));
    const shown = stations.slice(0, 30);
    drawMap(map, { stations: !best || shown.some((s) => s.id === best.id) ? shown : [best, ...shown], best, places: [at], radiusKm: radius });
  }
}
