import { logo } from "./brands.js";
import { api, euros, fold, h, plural, store, when } from "./util.js";
import { answer, errorBox, fuelField, fuelName, listbox, startFuel, stationCard, theFuel, unit } from "./parts.js";

const KIND = { national: "país", district: "distrito", municipality: "concelho" };
export const regionTitle = (r) => (r.level === "national" ? "Portugal continental" : r.region);
const detail = (r) => (r.district ? `concelho, ${r.district}` : KIND[r.level]);
let regions;
export const loadRegions = async () => (regions ??= await api("regions"));
export const findRegion = (level, name) => regions.find((r) => r.level === level && r.region === name);

/** Searchable list of regions. Accents and case do not matter. */
export function regionField(selected, onchange) {
  let current = selected;
  const input = h("input", { type: "text", id: "region", onfocus: () => { input.select(); open(""); }, oninput: () => open(input.value),
    onblur: reset, onclick: () => list.shown || open(""), onkeydown: (e) => { if (!list.key(e) && ["ArrowDown", "ArrowUp"].includes(e.key)) { e.preventDefault(); open(""); } } });
  const list = listbox(input, { name: "Regiões", show: (r) => [regionTitle(r), h("small", {}, detail(r))], pick: (r) => { current = r; reset(); onchange(); } });
  function reset() { list.close(); input.value = `${regionTitle(current)} (${KIND[current.level]})`; }
  reset();
  function open(text) {
    const q = fold(text.trim());
    const rank = (r) => { const t = fold(regionTitle(r)); return t.startsWith(q) ? 0 : t.includes(` ${q}`) ? 1 : t.includes(q) ? 2 : 9; };
    const shown = regions.map((r, i) => [rank(r), i, r]).filter(([k]) => k < 9).sort((x, y) => x[0] - y[0] || x[1] - y[1]).map((x) => x[2]);
    list.open(shown, { at: q ? 0 : Math.max(0, shown.indexOf(current)), empty: "Nenhuma região com esse nome" });
  }
  return { el: h("div", { class: "field" }, h("label", { for: "region" }, "Concelho ou distrito"), h("div", { class: "combo" }, input, list.el)), get value() { return current; } };
}

export async function region(root, params, setParams) {
  try { await loadRegions(); } catch (e) { return root.append(errorBox(e)); }
  const saved = store.get("region") || {};
  let turn = 0;
  const where = regionField(findRegion(params.get("nivel"), params.get("regiao")) || findRegion(saved.level, saved.region) || regions[0], run);
  const fuel = fuelField(startFuel(params.get("fuel")), run);
  const results = h("div", { "aria-live": "polite" });
  root.append(h("header", { class: "page-head" }, h("h1", {}, "Compare preços na sua região"), h("p", {}, "Escolha um concelho ou distrito para ver a média, os extremos e as marcas mais baratas.")),
    h("form", { class: "across", onsubmit: (e) => e.preventDefault() }, where.el, fuel.el), results);
  run();

  async function run() {
    const mine = ++turn, r = where.value;
    try {
      const data = await api("region-summary", { level: r.level, region: r.region, fuel: fuel.value });
      if (mine !== turn) return;
      store.set("region", { level: r.level, region: r.region });
      setParams({ nivel: r.level, regiao: r.region, fuel: fuel.value });
      results.replaceChildren(...show(data, r));
    } catch (e) {
      if (mine === turn) results.replaceChildren(errorBox(e));
    }
  }

  function show(data, r) {
    const name = fuelName(data.fuel), place = r.level === "district" ? `${r.region} (distrito)` : regionTitle(r);
    const other = data.counterpart && h("p", {}, `${fuelName(data.counterpart.fuel)}: média de ${euros(data.counterpart.average)} em ${plural(data.counterpart.n_stations, "posto", "postos")}.`.replace(/^./, (c) => c.toUpperCase()));
    const suspect = data.suspect.length > 0 && h("section", { style: "margin-top:24px" }, h("h2", { class: "title" }, "Fora das contas: preços suspeitos"),
      h("ul", { class: "list" }, data.suspect.map((s) => card(s))));
    if (data.average === null) return [answer(null, `${place}: não há postos com ${name}`, [], other), suspect].filter(Boolean);
    const { cheapest, most_expensive: dearest } = data;
    const cell = (s, label) => h("td", { "data-label": label }, euros(s.price), h("span", { class: "name" }, s.name));
    return [
      answer(`${theFuel(data.fuel)} em`.replace(/^./, (c) => c.toUpperCase()), place, [[`${euros(data.average)}/${unit(data.fuel)}`, "Preço médio"], [euros(cheapest.price), "Mais barato"], [euros(dearest.price), "Mais caro"]], other),
      h("p", { class: "aside" }, `${plural(data.n_stations, "posto", "postos")}. Preços recolhidos da DGEG ${when(data.last_update)}.`),
      h("div", { class: "pair" },
        h("section", {}, h("h2", {}, "Posto mais barato"), h("ul", { class: "list" }, card(cheapest))),
        h("section", {}, h("h2", {}, "Posto mais caro"), h("ul", { class: "list" }, card(dearest)))),
      h("table", {}, h("caption", {}, "Marcas, da mais cara para a mais barata"),
        h("thead", {}, h("tr", {}, ["Marca", "Média", "Posto mais barato", "Posto mais caro"].map((t, i) => h("th", { scope: "col", class: i === 1 && "num" }, t)))),
        h("tbody", {}, data.brands.map((b) => h("tr", {},
          h("th", { scope: "row" }, h("span", { class: "named" }, logo(b.brand), h("span", {}, b.brand, h("small", {}, b.n_stations === 1 ? "1 posto, amostra pequena" : `${b.n_stations} postos`)))),
          h("td", { class: "num avg" }, euros(b.average)),
          b.n_stations === 1 ? h("td", { colSpan: 2 }, h("span", { class: "name" }, b.cheapest.name)) : [cell(b.cheapest, "Mais barato"), cell(b.most_expensive, "Mais caro")])))),
      suspect,
    ].filter(Boolean);
    function card(s) { return stationCard(s, data.fuel, { line: s.municipality, tags: [s.on_motorway && h("span", { class: "tag" }, "Autoestrada")] }); }
  }
}
