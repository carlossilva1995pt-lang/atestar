import { COLOURS, lineChart, longDate, price, shortDate } from "./chart.js";
import { api, h, number } from "./util.js";

/** A station's price over time, inside its card. Nothing is fetched until it is opened. */
export function stationTrend(s, fuel) {
  let days = 30, turn = 0;
  const body = h("div", { class: "station-trend" });
  const box = h("details", { ontoggle: () => { if (box.open && !body.children.length) run(); } }, h("summary", {}, "Evolução do preço"), body);
  return box;

  async function run() {
    const mine = ++turn;
    if (!body.children.length) body.append(h("p", {}, "A carregar…"));
    try {
      const data = await api(`station/${s.id}/trend`, { fuel, days });
      if (mine !== turn) return;
      show(data);
      box.dispatchEvent(new Event("toggle"));  // it grew: the map bubble moves to stay in view
    } catch (e) {
      if (mine === turn) body.replaceChildren(h("p", {}, e.message));
    }
  }

  function show(data) {
    const pick = (n) => h("button", { type: "button", class: "chip", "aria-pressed": String(n === days), onclick: () => { if (n !== days) { days = n; run(); } } }, `${n} dias`);
    const plot = h("div", { class: "chart" }), enough = data.points.length > 1;
    body.replaceChildren(h("p", {}, sentence(data)), ...(enough ? [plot] : [h("p", {}, "O gráfico aparece quando houver dois dias de dados.")]),
      h("div", { class: "chips" }, pick(30), pick(90)), h("p", { class: "meta" }, `Preço médio de cada dia. Fonte: DGEG. Dados desde ${longDate(data.since)}.`));
    if (!enough) return;
    const line = (key) => Object.fromEntries(data.points.filter((p) => p[key] != null).map((p) => [p.date, p[key]]));
    const by = new Map(data.points.map((p) => [p.date, p]));
    lineChart(plot, { height: 170, label: `Gráfico: preço de ${s.name} e média do concelho. ${sentence(data)}`,
      lines: [{ name: "Posto", colour: COLOURS[0], points: line("price") }, { name: "Concelho", colour: "#557066", dashed: true, points: line("municipality") }],
      tip: (date) => { const p = by.get(date); return [shortDate(date), `Este posto: ${price(p.price)}`, `Concelho: ${price(p.municipality)}`]; },
    }).catch(() => plot.replaceChildren(h("p", {}, "O gráfico não carregou.")));
  }

  function sentence({ difference_cents: c, n_stations, n_days, since, days: asked }) {
    if (c == null) return "Ainda não há dados para comparar com a média do concelho.";
    if (n_stations === 1) return "É o único posto do concelho com este combustível, por isso não há média para comparar.";
    const time = n_days >= asked ? `nos últimos ${asked} dias` : n_days === 1 ? "hoje" : `desde ${shortDate(since)}`;
    return c === 0 ? `Este posto esteve, em média, ao preço médio do concelho ${time}.`
      : `Este posto esteve, em média, ${number(Math.abs(c), 1)} cênt. ${c > 0 ? "acima" : "abaixo"} da média do concelho ${time}.`;
  }
}
