import { logo } from "./brands.js";
import { arrow, cents, COLOURS, lineChart, longDate, price, shortDate } from "./chart.js";
import { answer, errorBox, fuelField, fuelName, startFuel, theFuel, unit } from "./parts.js";
import { findRegion, loadRegions, regionField, regionTitle } from "./region.js";
import { api, h, number, plural, store, when } from "./util.js";

const PERIODS = [["4w", "4 semanas"], ["3m", "3 meses"], ["1y", "1 ano"], ["all", "Tudo"]];
const VIEWS = [["week", "Por semana"], ["day", "Por dia"]];
const SOURCES = [["own", "Média dos postos"], ["dgeg", "Média DGEG, desde 2015"]];
const TANK = 50, MAX_BRANDS = 5, ROWS = 12;
const capital = (t) => t.replace(/^./, (c) => c.toUpperCase());
const sunday = (monday) => new Date(Date.parse(monday) + 6 * 864e5).toISOString().slice(0, 10);

/** A row of buttons where one is chosen. */
function choice(legend, options, get, set) {
  const buttons = options.map(([id, name]) => h("button", { type: "button", class: "chip", "data-id": id, onclick: () => { if (get() !== id) set(id); } }, name));
  return { el: h("fieldset", {}, h("legend", {}, legend), h("div", { class: "chips" }, buttons)),
    mark(off = []) { buttons.forEach((b) => { b.setAttribute("aria-pressed", String(b.dataset.id === get())); b.disabled = off.includes(b.dataset.id); }); } };
}

export async function trends(root, params, setParams) {
  let regions;
  try { regions = await loadRegions(); } catch (e) { return root.append(errorBox(e)); }
  const one = (key, options, other) => (options.some(([id]) => id === params.get(key)) ? params.get(key) : other);
  const state = { period: one("periodo", PERIODS, "3m"), view: one("vista", VIEWS, "week"), source: one("fonte", SOURCES, null),
    brands: (params.get("marcas") || "").split("|").filter(Boolean).slice(0, MAX_BRANDS) };
  const slots = new Map();  // a brand keeps its colour while others come and go
  let turn = 0, shown;

  const where = regionField(findRegion(params.get("nivel"), params.get("regiao")) || regions[0], run);
  const fuel = fuelField(startFuel(params.get("fuel")), run);
  const set = (key) => (value) => { state[key] = value; run(); };
  const period = choice("Período", PERIODS, () => state.period, set("period"));
  const view = choice("Vista", VIEWS, () => state.view, set("view"));
  const source = choice("Dados", SOURCES, () => shown?.source, set("source"));
  source.el.className = "source";
  const summary = h("span", {}), brandList = h("div", { class: "brand-list" });
  const brands = h("details", { class: "options brands" }, h("summary", {}, summary), h("div", { class: "options-body" }, h("p", {}, `Escolha até ${MAX_BRANDS} marcas para as comparar.`), brandList));
  const top = h("div", { "aria-live": "polite" }), results = h("div", {});
  const tools = h("div", { class: "tools", hidden: true }, brands, period.el, view.el, source.el);
  root.append(h("header", { class: "page-head" }, h("h1", {}, "Histórico dos preços"), h("p", {}, "Veja se o combustível está a subir ou a descer, semana a semana, no país, no seu distrito ou no seu concelho.")),
    h("form", { class: "across", onsubmit: (e) => e.preventDefault() }, where.el, fuel.el), top, tools, results);
  run();

  async function run() {
    const mine = ++turn, r = where.value, national = r.level === "national" && !state.brands.length;
    if (["1y", "all"].includes(state.period)) state.view = "week";
    const ask = (from) => api("trends", { level: r.level, region: r.region, brands: state.brands.join("|"), fuel: fuel.value, period: state.period, granularity: state.view, source: from });
    try {
      let data = await ask(national && state.source === "dgeg" ? "dgeg" : "own");
      // Our own history is new: until it has two weeks to compare, start with DGEG's.
      if (national && !state.source && !data.series[0].previous && data.dgeg_available) data = await ask("dgeg");
      if (mine !== turn) return;
      shown = data;
      setParams({ nivel: r.level, regiao: r.region, fuel: fuel.value, periodo: state.period, vista: state.view,
        ...(state.brands.length && { marcas: state.brands.join("|") }), ...(national && state.source && { fonte: state.source }) });
      for (const b of [...slots.keys()]) if (!state.brands.includes(b)) slots.delete(b);
      for (const b of state.brands) if (!slots.has(b)) slots.set(b, COLOURS.findIndex((_, i) => ![...slots.values()].includes(i)));
      period.mark();
      view.mark(["1y", "all"].includes(state.period) ? ["day"] : []);
      source.el.hidden = !(national && data.dgeg_available);
      source.mark();
      showBrands(data);
      const [first, ...rest] = show(data, r).filter(Boolean);
      top.replaceChildren(first);
      results.replaceChildren(...rest);
      tools.hidden = false;
    } catch (e) {
      if (mine === turn) { top.replaceChildren(errorBox(e, e.code === "no_history" && [" Entretanto, veja ", h("a", { href: "#/preco" }, "o que compõe o preço"), " e porque muda à segunda-feira."])); results.replaceChildren(); }
    }
  }

  function showBrands(data) {
    summary.replaceChildren(h("strong", {}, state.brands.length ? `Marcas: ${state.brands.join(", ")}` : "Comparar marcas"), h("small", {}, state.brands.length ? "Toque para mudar" : "Agora: todas juntas"));
    const names = data.brands.map((b) => b.brand);
    // A brand chosen elsewhere may not exist here; keep it listed so it can be removed.
    const all = [...state.brands.filter((b) => !names.includes(b)).map((brand) => ({ brand, n_stations: 0 })), ...data.brands];
    brandList.replaceChildren(state.brands.length ? h("button", { type: "button", class: "link", onclick: () => { state.brands = []; run(); } }, "Voltar a todas juntas") : "",
      h("div", { class: "chips" }, all.map((b) => {
        const on = state.brands.includes(b.brand);
        return h("button", { type: "button", class: "chip", "aria-pressed": String(on), disabled: !on && state.brands.length >= MAX_BRANDS,
          onclick: () => { state.brands = on ? state.brands.filter((x) => x !== b.brand) : [...state.brands, b.brand]; run(); } }, b.brand, h("small", {}, String(b.n_stations)));
      })));
  }

  function show(data, r) {
    const name = fuelName(data.fuel), place = r.level === "district" ? `${r.region} (distrito)` : regionTitle(r);
    const per = `cênt./${unit(data.fuel)}`, dgeg = data.source === "dgeg", many = data.series.length > 1;
    const change = (c) => (c == null ? "–" : `${arrow(c)} ${cents(c).replace("cênt.", per)}`);
    const tank = (c) => (unit(data.fuel) === "L" && c ? `${c > 0 ? "+" : "−"}${number(Math.abs(c) * TANK / 100, 2)} € num depósito de ${TANK} L` : null);
    const label = (s) => (s.brand === "ALL" ? (dgeg ? "Média DGEG" : "Média") : s.brand);
    if (!data.series.some((s) => s.latest)) return [answer(null, `${place}: ainda não há histórico de ${name}`, [], h("p", {}, "Experimente uma região maior ou outro combustível."))];
    const colour = (s) => COLOURS[s.brand === "ALL" ? 0 : slots.get(s.brand)];
    const week = data.series.find((s) => s.latest).latest.date;
    const thisWeek = week === data.this_week, weekName = thisWeek ? "Esta semana" : `Semana de ${shortDate(week)}`, beforeName = thisWeek ? "Semana passada" : "Semana anterior";

    const out = [];
    if (!many) {
      const s = data.series[0], now = s.latest, c = now.change_cents;
      out.push(answer(`${capital(theFuel(data.fuel))} em`, s.brand === "ALL" ? place : `${place}, ${s.brand}`, [
        [`${price(now.average)}/${unit(data.fuel)}`, weekName],
        s.previous && [price(s.previous.average), beforeName],
        c != null && [change(c), tank(c) || "Variação"],
        [price(now.low), "Posto mais barato"], [price(now.high), "Posto mais caro"]],
      h("p", {}, [c == null && "Ainda não há uma semana anterior para comparar.", thisWeek && now.n_days < 7 && `Semana em curso: ${plural(now.n_days, "dia", "dias")} até agora.`].filter(Boolean).join(" ")),
      versus(s)));
    } else {
      out.push(h("table", { class: "compare" }, h("caption", {}, `${capital(name)} em ${place}: ${weekName.toLowerCase()}`),
        h("thead", {}, h("tr", {}, ["Marca", "Média", "Variação", "Mais barato", "Mais caro", "Face à média da região"].map((t, i) => h("th", { scope: "col", class: i && "num" }, t)))),
        h("tbody", {}, data.series.map((s) => h("tr", {}, h("th", { scope: "row" }, h("span", { class: "named" }, logo(s.brand), h("span", {}, s.brand, h("small", {}, s.latest ? plural(s.latest.n_stations, "posto", "postos") : "sem postos aqui")))),
          cell(price(s.latest?.average), "Média", "avg"), cell(change(s.latest?.change_cents), "Variação"), cell(price(s.latest?.low), "Mais barato"), cell(price(s.latest?.high), "Mais caro"),
          cell(s.vs_region_cents == null ? "–" : cents(s.vs_region_cents), "Face à média da região"))))));
    }

    const daily = data.granularity === "day", lines = data.series.filter((s) => s.points.length);
    const find = (s, date) => s.points.find((p) => p.date === date);
    const dayName = (date) => (daily ? longDate(date) : `Semana de ${shortDate(date)} a ${longDate(sunday(date))}`);
    const plot = h("div", { class: "chart" });
    const title = `${capital(name)}, preço médio por ${daily ? "dia" : "semana"}`;
    out.push(h("section", { class: "trend" }, h("h2", {}, title), h("p", { class: "meta" }, `${place}, em euros por ${{ L: "litro", kg: "quilo", "m³": "metro cúbico" }[unit(data.fuel)]}. Dados desde ${longDate(data.since)}.`),
      Math.max(...lines.map((s) => s.points.length), 0) < 2 ? h("p", { class: "notice" }, `O gráfico aparece quando houver ${daily ? "dois dias" : "duas semanas"} de dados.`) : plot,
      many && h("ul", { class: "legend" }, data.series.map((s) => h("li", { style: `--c:${colour(s)}` }, s.brand)))));
    if (Math.max(...lines.map((s) => s.points.length), 0) >= 2) {
      lineChart(plot, { label: `Gráfico: ${title}, ${place}. Os valores estão na tabela abaixo.`,
        lines: lines.map((s) => ({ name: label(s), colour: colour(s), points: Object.fromEntries(s.points.map((p) => [p.date, p.average])) })),
        tip: (date) => [dayName(date), ...lines.map((s) => { const p = find(s, date); return p && `${many ? `${s.brand}: ` : ""}${price(p.average)}${p.change_cents == null ? "" : `, ${change(p.change_cents)}`}`; })],
      }).catch(() => plot.replaceChildren(h("p", { class: "notice" }, "O gráfico não carregou. Os valores estão na tabela.")));
    }
    out.push(table());
    out.push(h("p", { class: "aside" }, dgeg
      ? "Média nacional publicada pela DGEG, antes de descontos e ponderada pelos litros vendidos. É outra medida, por isso não coincide com a média dos postos."
      : "Média simples dos preços afixados nos postos, sem os preços suspeitos. Cada semana vai de segunda a domingo.", ` Fonte: DGEG. Preços recolhidos ${when(data.last_update)}.`));
    return out;

    function versus(s) {
      const lines = [[s.brand !== "ALL" && s.vs_region_cents, `a média de ${place}`], [r.level !== "national" && s.vs_national_cents, "a média nacional"]]
        .filter(([c]) => c !== false && c != null)
        .map(([c, what]) => (c === 0 ? `Igual ${what.replace(/^a /, "à ")}.` : `${number(Math.abs(c), 1)} ${per} ${c > 0 ? "acima" : "abaixo"} d${what}.`));
      return lines.length > 0 && h("p", {}, lines.join(" "));
    }
    function cell(text, what, extra = "") { return h("td", { class: `num ${extra}`, "data-label": what }, text); }

    function table() {
      const dates = [...new Set(lines.flatMap((s) => s.points.map((p) => p.date)))].sort().reverse();
      const first = daily ? "Dia" : "Semana", body = h("tbody", {}), full = (p) => p && !daily && p.n_days < 7;
      const heads = many ? data.series.map((s) => s.brand) : ["Média", "Variação", "Mínimo", "Máximo", "Postos"];
      const row = (date) => {
        const p = !many && find(data.series[0], date), some = many ? data.series.map((s) => find(s, date)).find(Boolean) : p;
        const note = full(some) && (date === data.this_week ? "em curso" : `${plural(some.n_days, "dia", "dias")} de dados`);
        return h("tr", {}, h("th", { scope: "row" }, daily ? longDate(date) : `${shortDate(date)} a ${longDate(sunday(date))}`, note && h("small", {}, ` ${note}`)),
          many ? data.series.map((s) => { const q = find(s, date); return cell(q ? [price(q.average), h("small", { class: "name" }, change(q.change_cents))] : "–", s.brand); })
            : [cell(price(p.average), "Média", "avg"), cell(change(p.change_cents), "Variação"), cell(price(p.low), "Mínimo"), cell(price(p.high), "Máximo"), cell(p.n_stations == null ? "–" : String(p.n_stations), "Postos")]);
      };
      const more = h("button", { type: "button", class: "secondary", onclick: () => add(52) });
      function add(n) {
        body.append(...dates.slice(body.children.length, body.children.length + n).map(row));
        more.hidden = body.children.length >= dates.length;
        more.textContent = `Ver mais ${daily ? "dias" : "semanas"}`;
      }
      add(ROWS);
      return h("section", { class: "history" }, h("table", {}, h("caption", {}, daily ? "Dia a dia" : "Semana a semana"), h("thead", {}, h("tr", {}, h("th", { scope: "col" }, first), heads.map((t) => h("th", { scope: "col", class: "num" }, t)))), body), more);
    }
  }
}
