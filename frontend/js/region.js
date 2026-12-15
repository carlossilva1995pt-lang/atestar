import { api, euros, fold, fullName, h, plural, store, when } from "./util.js";
import { answer, errorBox, fuelField, fuelName, startFuel, stationCard, theFuel, unit } from "./parts.js";

const KIND = { national: "país", district: "distrito", municipality: "concelho" };
const title = (r) => (r.level === "national" ? "Portugal continental" : r.region);
const detail = (r) => (r.district ? `concelho, ${r.district}` : KIND[r.level]);
let regions;

/** Searchable list (ARIA combobox). Accents and case do not matter. */
function regionField(selected, onchange) {
  let current = selected, shown = [], index = 0;
  const list = h("ul", { id: "region-list", role: "listbox", "aria-label": "Regiões", hidden: true });
  const input = h("input", { type: "text", id: "region", role: "combobox", autocomplete: "off", "aria-autocomplete": "list", "aria-expanded": "false", "aria-controls": "region-list",
    onfocus: () => { input.select(); open(""); }, oninput: () => open(input.value), onblur: () => close(), onkeydown: key,
    onclick: () => list.hidden && open("") });
  const reset = () => { input.value = `${title(current)} (${KIND[current.level]})`; };
  reset();

  function open(text) {
    const q = fold(text.trim());
    const rank = (r) => { const t = fold(title(r)); return t.startsWith(q) ? 0 : t.includes(` ${q}`) ? 1 : t.includes(q) ? 2 : 9; };
    shown = regions.map((r, i) => [rank(r), i, r]).filter(([k]) => k < 9).sort((x, y) => x[0] - y[0] || x[1] - y[1]).map((x) => x[2]);
    index = q ? 0 : Math.max(0, shown.indexOf(current));
    list.replaceChildren(...shown.map((r, i) => h("li", { role: "option", id: `region-${i}`, onmousedown: (e) => { e.preventDefault(); choose(r); } }, title(r), h("small", {}, detail(r)))));
    if (!shown.length) list.append(h("li", {}, "Nenhuma região com esse nome"));
    list.hidden = false; input.setAttribute("aria-expanded", "true");
    mark();
  }
  function mark() {
    [...list.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === index && shown.length > 0)));
    if (shown.length) { input.setAttribute("aria-activedescendant", `region-${index}`); list.children[index].scrollIntoView({ block: "nearest" }); }
    else input.removeAttribute("aria-activedescendant");
  }
  function close() { list.hidden = true; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); reset(); }
  function choose(r) { current = r; close(); onchange(); }
  function key(e) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (list.hidden) return open("");
      index = (index + (e.key === "ArrowDown" ? 1 : shown.length - 1)) % Math.max(shown.length, 1); mark();
    } else if (e.key === "Enter") { e.preventDefault(); if (!list.hidden && shown[index]) choose(shown[index]); }
    else if (e.key === "Escape") close();
  }
  return { el: h("div", { class: "field" }, h("label", { for: "region" }, "Concelho ou distrito"), h("div", { class: "combo" }, input, list)), get value() { return current; } };
}

export async function region(root, params, setParams) {
  try { regions ??= await api("regions"); } catch (e) { return root.append(errorBox(e)); }
  const saved = store.get("region") || {};
  const find = (level, name) => regions.find((r) => r.level === level && r.region === name);
  let turn = 0;
  const where = regionField(find(params.get("nivel"), params.get("regiao")) || find(saved.level, saved.region) || regions[0], run);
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
    const name = fuelName(data.fuel), place = r.level === "district" ? `${r.region} (distrito)` : title(r);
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
          h("th", { scope: "row" }, b.brand, h("small", {}, b.n_stations === 1 ? "1 posto, amostra pequena" : `${b.n_stations} postos`)),
          h("td", { class: "num avg" }, euros(b.average)),
          b.n_stations === 1 ? h("td", { colSpan: 2 }, h("span", { class: "name" }, b.cheapest.name)) : [cell(b.cheapest, "Mais barato"), cell(b.most_expensive, "Mais caro")])))),
      suspect,
    ].filter(Boolean);
    function card(s) { return stationCard(s, data.fuel, { line: s.municipality, tags: [s.on_motorway && h("span", { class: "tag" }, "Autoestrada")] }); }
  }
}
