// "O preço": what a litre is made of, who decides each part, and what moves it.
import { answer, errorBox } from "./parts.js";
import { api, euros, h, number, store, when } from "./util.js";

const TANK = 50;
const FUELS = [[3201, "Gasolina 95"], [2101, "Gasóleo"]];
const UNITS = [["litro", "Por litro"], ["deposito", `Por depósito de ${TANK} L`]];
const DIESEL = [2101, 2105];

const date = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
const cents = (euro, digits = 1) => `${number(euro * 100, digits)} cênt.`;
const sign = (euro) => (euro > 0 ? "+" : "−");
/** A change, in cents per litre and euros per tank: never as a percentage. */
const signed = (euro) => (Math.abs(euro) < 0.0005 ? ["Igual ao de hoje"]
  : [`${sign(euro)}${number(Math.abs(euro) * 100, 1)} cênt. por litro`, `${sign(euro)}${number(Math.abs(euro) * TANK, 2)} € por depósito de ${TANK} L`]);

/** Whole percentages that add up to 100. */
function shares(parts, total) {
  const raw = parts.map((p) => (p / total) * 100);
  const whole = raw.map(Math.floor);
  const order = raw.map((r, i) => [r - whole[i], i]).sort((a, b) => b[0] - a[0]);
  const missing = 100 - whole.reduce((a, b) => a + b, 0);
  for (let k = 0; k < missing; k++) whole[order[k][1]]++;
  return whole;
}

/** The four layers, with what each one is. `d` is the breakdown from the server. */
function layers(d) {
  const a = d.average;
  const diesel = d.kind === "gasoleo";
  return [
    {
      id: "product", name: "Combustível, transporte e margens", label: "Produto e margens", short: "Produto", colour: "#0b8043", value: a.product,
      what: `É tudo o que não é imposto: ${diesel ? "o gasóleo já refinado" : "a gasolina já refinada"}, os biocombustíveis misturados, o transporte até ao posto e o lucro de quem o vende.`,
      inside: [
        ["O produto refinado", `Portugal compra e vende ${diesel ? "gasóleo" : "gasolina"} ao preço dos mercados internacionais do Noroeste da Europa e do Mediterrâneo, cotado em dólares por tonelada. É a parte que mais muda de semana para semana.`],
        ["Biocombustíveis", "A lei obriga a misturar combustíveis renováveis: 13 % da energia vendida em 2025 e 2026. São mais caros do que o combustível fóssil."],
        ["Logística e reservas", "Descarga, armazenagem, transporte até ao posto e as reservas de emergência que o país é obrigado a manter, geridas pela ENSE."],
        ["Margens", "O que ganham as petrolíferas e os donos dos postos, depois de pagarem salários, rendas e a manutenção do posto. É aqui que um posto se distingue de outro."],
      ],
      who: "O mercado internacional decide o produto. As petrolíferas e os postos decidem as margens: cada posto escolhe o seu preço, e a concorrência na zona pesa muito.",
      moves: ["O preço do petróleo e dos produtos refinados", "O valor do euro face ao dólar", "Guerras, cortes de produção da OPEP+ e paragens de refinarias", "A procura: verão, inverno rigoroso, crescimento económico", "A concorrência entre postos perto uns dos outros"],
    },
    {
      id: "isp", name: "Imposto sobre os produtos petrolíferos (ISP)", label: "ISP", short: "ISP", colour: "#af6000", value: a.isp,
      what: `Um valor fixo por litro, igual em todos os postos do continente: ${cents(a.isp)} por litro desde ${date(d.isp.since)}. Não depende do preço: se o combustível ficar mais caro, o ISP fica igual.`,
      inside: [
        ["Rede de estradas", `${cents(a.road)} de cada litro estão reservados para a Infraestruturas de Portugal, para construir e manter as estradas.`],
        d.isp.relief > 0 && ["Desconto em vigor", `Desde março, o Governo baixa o ISP quando o preço sobe muito, para devolver o IVA a mais que cobra. Neste momento o ISP e o IVA estão ${cents(d.isp.relief)} por litro abaixo do normal.`],
      ].filter(Boolean),
      who: "O Governo, por portaria dos ministros das Finanças e do Ambiente, dentro dos limites que a Assembleia da República aprova no Orçamento do Estado. Muitas vezes é revisto à sexta-feira, para valer a partir de segunda.",
      moves: ["Decisões do Governo, quase todas as semanas enquanto houver desconto", "O Orçamento do Estado de cada ano", "As regras mínimas da União Europeia"],
    },
    {
      id: "co2", name: "Taxa de carbono", label: "Taxa de carbono", short: "CO₂", colour: "#7a5cd0", value: a.co2,
      what: `Também é um valor fixo por litro, pelo CO₂ que o combustível liberta ao ser queimado: ${number(d.co2.eur_per_tonne, 2)} € por tonelada de CO₂, ou ${cents(a.co2)} por litro de ${diesel ? "gasóleo" : "gasolina"}.`,
      inside: [["Porquê diferente", `Um litro de gasóleo liberta mais CO₂ do que um de gasolina, por isso paga um pouco mais: o fator legal é ${number(d.co2.factor, 2)} kg de CO₂ por litro.`]],
      who: "O valor por tonelada segue o preço das licenças de emissão do mercado europeu de carbono. A Autoridade Tributária publica-o todos os anos, até 30 de novembro, para o ano seguinte.",
      moves: ["Muda uma vez por ano, a 1 de janeiro", "O preço do carbono na Europa"],
    },
    {
      id: "vat", name: "IVA", label: "IVA", short: "IVA", colour: "#2974d0", value: a.vat,
      what: `${number(d.vat_rate * 100, 0)} % sobre tudo o resto, incluindo os outros impostos. Ao contrário do ISP, cresce quando o preço sobe.`,
      inside: [["Imposto sobre imposto", `${cents(a.vat_on_taxes)} de cada litro são IVA cobrado sobre o ISP e a taxa de carbono.`]],
      who: "A Assembleia da República, no Código do IVA. A taxa normal no continente é 23 % e raramente muda.",
      moves: ["Qualquer subida ou descida das outras partes, multiplicada por 1,23"],
    },
  ];
}

function choice(options, get, set) {
  const buttons = options.map(([id, name]) => h("button", { type: "button", class: "chip", "data-id": String(id), onclick: () => set(id) }, name));
  return { el: h("div", { class: "chips" }, buttons), mark() { buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.id === String(get())))); } };
}

/** A horizontal bar split into the parts of the price. */
function bar(parts, total, { selected, onpick, label, labels = true } = {}) {
  return h("div", { class: `hbar${labels ? "" : " thin"}`, role: "img", "aria-label": label },
    parts.map((p) => h(onpick ? "button" : "span", {
      ...(onpick && { type: "button", tabindex: "-1", onclick: () => onpick(p.id) }), "aria-hidden": "true",
      class: `seg${selected === p.id ? " on" : ""}${selected && selected !== p.id ? " off" : ""}`,
      style: `flex-grow: ${p.value / total}; --c: ${p.colour}`,
    }, labels && h("span", {}, p.short))));
}

/** A numbered part of the page. The number is set once all parts are on the page. */
const SHORT = { litro: "As quatro partes", "e-se": "E se…?", semana: "Porquê à segunda", postos: "Postos mais baratos", fontes: "Fontes" };
function section(id, title, ...children) {
  return h("section", { class: "block", id: `parte-${id}`, "data-title": SHORT[id] },
    h("p", { class: "part-no" }), h("h2", {}, title), ...children);
}

const smooth = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");

export async function price(root, params, setParams) {
  const kept = Number(params.get("fuel") || store.get("fuel"));
  const state = { fuel: !kept || DIESEL.includes(kept) ? 2101 : 3201, unit: params.get("em") === "deposito" ? "deposito" : "litro", open: "product" };  // diesel first, as on every other screen
  const fuels = choice(FUELS, () => state.fuel, (id) => { state.fuel = id; load(); });
  const units = choice(UNITS, () => state.unit, (id) => { state.unit = id; draw(); });
  const body = h("div", { "aria-live": "polite" });
  root.append(
    h("header", { class: "page-head" }, h("h1", {}, "Para onde vai o dinheiro de cada litro"),
      h("p", {}, "O preço na bomba tem quatro partes: o combustível com o transporte e as margens, dois impostos fixos por litro e o IVA por cima de tudo. Veja quanto pesa cada uma, quem as decide e o que as faz mexer.")),
    h("form", { class: "across price-tools", onsubmit: (e) => e.preventDefault() },
      h("fieldset", {}, h("legend", {}, "Combustível"), fuels.el),
      h("fieldset", {}, h("legend", {}, "Mostrar"), units.el)),
    body);
  let data, turn = 0, watcher = null, toc = null;
  // The index follows the reader down the page.
  const onScroll = () => {
    if (!root.isConnected) return window.removeEventListener("scroll", onScroll);
    if (!toc) return;
    const box = body.getBoundingClientRect();
    const done = Math.min(1, Math.max(0, -box.top / Math.max(1, box.height - innerHeight)));
    toc.querySelector(".toc-progress i").style.width = `${done * 100}%`;
  };
  window.addEventListener("scroll", onScroll, { passive: true });
  load();

  async function load() {
    const mine = ++turn;
    fuels.mark();
    try {
      const d = await api("price-breakdown", { fuel: state.fuel });
      if (mine !== turn) return;
      data = d;
      draw();
    } catch (e) {
      if (mine === turn) body.replaceChildren(errorBox(e));
    }
  }

  function draw() {
    units.mark();
    setParams({ fuel: state.fuel, ...(state.unit === "deposito" && { em: "deposito" }) });
    const d = data, a = d.average;
    const k = state.unit === "deposito" ? TANK : 1;
    const money = (euro) => (k === 1 ? euros(euro) : euros(euro * k, 2));
    const parts = layers(d);
    const pct = shares(parts.map((p) => p.value), a.price);
    const taxes = a.isp + a.co2 + a.vat;
    const taxPct = pct[1] + pct[2] + pct[3];
    const where = state.unit === "deposito" ? `um depósito de ${TANK} litros` : "um litro";

    const sections = [litre(parts, pct, money), whatIf(parts), rhythm(), gap(money), sources()].filter(Boolean);
    sections.forEach((el, i) => { el.querySelector(".part-no").textContent = `Parte ${i + 1} de ${sections.length}`; });
    toc = index(sections);
    body.replaceChildren(
      answer(`Hoje, ${where} de ${state.fuel === 2101 ? "gasóleo" : "gasolina 95"} custa em média ${money(a.price)}`,
        `${money(taxes)} são impostos: ${taxPct > 50 ? "mais de metade" : taxPct > 40 ? "quase metade" : "uma grande parte"} do preço.`,
        [[money(taxes), `impostos (${taxPct} %)`], [money(a.product), `combustível, transporte e margens (${pct[0]} %)`]],
        h("p", { class: "meta" }, `Média simples de ${d.n_stations} postos, com os preços comunicados à DGEG. Fonte: DGEG, recolhidos ${when(d.last_update)}.`)),
      toc.mark, toc, ...sections);
    onScroll();
  }

  /** "Nesta página": every part, the one being read, and how far down the page you are. */
  function index(sections) {
    watcher?.disconnect();
    const buttons = sections.map((el, i) => h("button", { type: "button", "data-for": el.id,
      onclick: () => el.scrollIntoView({ behavior: smooth(), block: "start" }) },
    h("span", { class: "n" }, String(i + 1)), h("span", { class: "t" }, el.dataset.title)));
    const list = h("div", { class: "toc-list" }, buttons);
    watcher = new IntersectionObserver((seen) => {
      for (const e of seen) {
        if (!e.isIntersecting) continue;
        buttons.forEach((b) => (b.dataset.for === e.target.id ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current")));
        const on = buttons.find((b) => b.dataset.for === e.target.id);
        list.scrollTo({ left: on.offsetLeft - 12, behavior: smooth() });
      }
    }, { rootMargin: "-35% 0px -60% 0px" });
    sections.forEach((el) => watcher.observe(el));
    const toc = h("div", { class: "toc", role: "navigation", "aria-label": "Nesta página" },
      h("p", { class: "toc-head" }, h("strong", {}, "Nesta página"), h("span", {}, `${sections.length} partes`)),
      list, h("div", { class: "toc-progress", "aria-hidden": "true" }, h("i")));
    // Once it sticks, a phone keeps it to one slim row: the part numbers, and the name of the one being read.
    const mark = h("div", { class: "toc-mark", "aria-hidden": "true" });
    new IntersectionObserver(([e]) => toc.classList.toggle("stuck", !e.isIntersecting && e.boundingClientRect.top < 0)).observe(mark);
    toc.mark = mark;
    return toc;
  }

  /** The bar, a card for each part, and the chosen part explained below. */
  function litre(parts, pct, money) {
    const a = data.average;
    const strip = h("div", {}), cards = h("div", { class: "part-cards" }), panel = h("div", { class: "part-panel" });
    const pick = (id) => { state.open = id; paint(); };
    function paint() {
      const p = parts.find((x) => x.id === state.open) || parts[0], i = parts.indexOf(p);
      strip.replaceChildren(bar(parts, a.price, { selected: p.id, onpick: pick,
        label: parts.map((x, j) => `${x.label}: ${money(x.value)}, ${pct[j]} %`).join("; ") }));
      cards.replaceChildren(...parts.map((x, j) => h("button", { type: "button", class: "part-card", style: `--c: ${x.colour}`,
        "aria-pressed": String(x.id === p.id), "aria-controls": "part-panel", onclick: () => pick(x.id) },
      h("span", { class: "part-name" }, x.label), h("b", {}, money(x.value)), h("small", {}, `${pct[j]} % do preço`))));
      panel.replaceChildren(
        h("header", { class: "panel-top", style: `--c: ${p.colour}` },
          h("h3", {}, p.name), h("p", {}, h("b", {}, money(p.value)), h("span", {}, `${pct[i]} % do preço`))),
        h("p", { class: "panel-what" }, p.what),
        p.inside.length > 0 && h("div", { class: "panel-inside" }, p.inside.map(([t, text]) => h("div", {}, h("h4", {}, t), h("p", {}, text)))),
        h("div", { class: "panel-cols" },
          h("div", {}, h("h4", {}, "Quem decide"), h("p", {}, p.who)),
          h("div", {}, h("h4", {}, "O que o faz mudar"), h("ul", {}, p.moves.map((m) => h("li", {}, m))))));
    }
    paint();
    panel.id = "part-panel";
    return section("litro", `O que há dentro de ${state.unit === "deposito" ? "um depósito" : "um litro"}`,
      h("p", { class: "meta" }, "Escolha uma parte para saber o que é, quem a decide e o que a faz mudar."),
      h("div", { class: "strip" }, strip, h("div", { class: "strip-scale", "aria-hidden": "true" }, h("span", {}, "0 €"), h("span", {}, money(a.price)))),
      cards, panel);
  }

  /** Sliders: move one cause and watch the price and the column change. */
  function whatIf(parts) {
    const d = data, a = d.average, vat = 1 + d.vat_rate;
    const sim = { oil: 0, margin: 0, relief: false };
    const perBarrel = (dollars) => (dollars / d.litres_per_barrel / d.eurusd.rate) * vat;
    const out = h("div", { class: "sim-out", "aria-live": "polite" });
    const compare = h("div", { class: "compare-bars" });

    function slider(id, label, min, max, step, show, key) {
      const value = h("output", { for: id });
      const input = h("input", { type: "range", id, min, max, step, value: "0",
        oninput: () => { sim[key] = Number(input.value); value.textContent = show(sim[key]); update(); } });
      value.textContent = show(0);
      return { el: h("div", { class: "field" }, h("div", { class: "slider-head" }, h("label", { for: id }, label), value), input), input, value };
    }
    const oil = slider("sim-oil", "Petróleo (barril de Brent)", -30, 30, 1,
      (v) => (v === 0 ? "como hoje" : `${v > 0 ? "+" : "−"}${Math.abs(v)} dólares por barril`), "oil");
    const margin = slider("sim-margin", "Margem e custos do posto", -10, 10, 0.5,
      (v) => (v === 0 ? "como hoje" : `${v > 0 ? "+" : "−"}${number(Math.abs(v), 1)} cênt. por litro`), "margin");
    const relief = h("input", { type: "checkbox", id: "sim-relief", onchange: () => { sim.relief = relief.checked; update(); } });
    const reset = h("button", { type: "button", class: "link", onclick: () => {
      Object.assign(sim, { oil: 0, margin: 0, relief: false });
      for (const s of [oil, margin]) { s.input.value = "0"; s.input.dispatchEvent(new Event("input")); }
      relief.checked = false; update();
    } }, "Voltar ao preço de hoje");

    function update() {
      // Product and margin change before VAT; the end of the discount is given with VAT.
      const product = a.product + perBarrel(sim.oil) / vat + sim.margin / 100;
      const isp = a.isp + (sim.relief ? d.isp.relief / vat : 0);
      const vatPart = (product + isp + a.co2) * d.vat_rate;
      const total = product + isp + a.co2 + vatPart;
      const changed = parts.map((p) => ({ ...p, value: { product, isp, co2: a.co2, vat: vatPart }[p.id] }));
      const taxPct = Math.round(((isp + a.co2 + vatPart) / total) * 100);
      const diff = total - a.price;
      out.replaceChildren(
        h("p", { class: "kicker" }, "O preço médio passaria a"),
        h("b", { class: "sim-price" }, euros(total)),
        h("p", { class: diff > 0.0005 ? "up" : diff < -0.0005 ? "down" : "" }, signed(diff).map((t) => h("span", {}, t))),
        h("p", { class: "meta" }, `Os impostos seriam ${taxPct} % do preço.`));
      const scale = Math.max(total, a.price);
      const row = (label, value, ps) => h("div", { class: "bar-row" },
        h("span", { class: "bar-label" }, label), h("b", {}, euros(value)),
        h("div", { class: "bar-track" }, h("div", { style: `width: ${(value / scale) * 100}%` },
          bar(ps, value, { labels: false, label: `${label}: ${euros(value)}` }))));
      compare.replaceChildren(row("Hoje", a.price, parts), row("E se…", total, changed));
    }
    update();
    const ten = perBarrel(10);
    return section("e-se", "E se…? Mexa e veja o preço mudar",
      h("p", { class: "meta" }, "Os impostos fixos não mudam com o preço; o IVA, sim. Por isso cada cêntimo a mais antes de impostos chega à bomba como 1,23 cêntimos."),
      h("div", { class: "sim sim-grid" },
        h("div", { class: "sim-result" }, out, compare),
        h("div", { class: "sim-controls" },
          oil.el,
          h("p", { class: "hint" }, `Cada 10 dólares a mais por barril somam cerca de ${cents(ten)} por litro, ou ${number(ten * TANK, 2)} € por depósito.`),
          margin.el,
          d.isp.relief > 0 && h("label", { class: "check", for: "sim-relief" }, relief, h("span", {}, "E se o desconto extraordinário no ISP acabasse?")),
          reset)),
      h("p", { class: "aside" }, `Uma conta simples, não uma previsão: supõe que ${state.fuel === 2101 ? "o gasóleo acompanha" : "a gasolina acompanha"} o petróleo cêntimo a cêntimo, com 1 € a valer ${number(d.eurusd.rate, 4)} dólares (Banco Central Europeu, ${date(d.eurusd.date)}). Na prática, as refinarias e a procura fazem os produtos subir ou descer um pouco mais ou menos do que o petróleo, e com alguns dias de atraso.`));
  }

  /** Why prices change on Mondays. */
  function rhythm() {
    const steps = [
      ["Segunda a sexta", "Os mercados internacionais negoceiam gasolina e gasóleo todos os dias. As empresas acompanham a média da semana."],
      ["Sexta-feira", "Saem as estimativas para a semana seguinte e o Governo decide muitas vezes o ISP, que entra em vigor na segunda."],
      ["Segunda-feira", "A maioria dos postos muda os preços, com base na semana anterior. Por isso uma subida do petróleo só chega à bomba uns dias depois."],
    ];
    return section("semana", "Porque é que os preços mudam à segunda-feira?",
      h("ol", { class: "week" }, steps.map(([when_, text], i) => h("li", {}, h("span", { class: "step" }, String(i + 1)), h("div", {}, h("strong", {}, when_), h("p", {}, text))))),
      h("p", { class: "aside" }, h("a", { href: "#/tendencias" }, "Veja no Histórico"), " como o preço médio mudou semana a semana."));
  }

  /** The cheapest and the dearest station pay the same fixed taxes. */
  function gap(money) {
    const d = data, low = d.cheapest, high = d.most_expensive;
    if (!low || !high || high.price - low.price < 0.001) return null;
    const diff = high.price - low.price;
    const parts = (s) => layers({ ...d, average: s }).map((p) => ({ ...p, value: s[p.id] }));
    const row = (s, label) => h("div", { class: "bar-row" },
      h("span", { class: "bar-label" }, h("strong", {}, label), h("small", {}, `${s.brand}, ${s.municipality}`)),
      h("b", {}, money(s.price)),
      h("div", { class: "bar-track" }, h("div", { style: `width: ${(s.price / high.price) * 100}%` },
        bar(parts(s), s.price, { labels: false, label: `${label}: ${euros(s.price)}` }))));
    return section("postos", "Porque há postos mais baratos do que outros?",
      h("p", {}, `Hoje, o posto mais barato e o mais caro do país estão a ${cents(diff)} por litro um do outro. Pagam exatamente o mesmo ISP e a mesma taxa de carbono. A diferença está toda na parte do posto: ${cents(high.product - low.product)} de margem e custos, mais ${cents(high.vat - low.vat)} de IVA sobre essa diferença.`),
      h("div", { class: "compare-bars" }, row(low, "O mais barato"), row(high, "O mais caro")),
      h("ul", { class: "legend key-list" }, layers(d).map((p) => h("li", { style: `--c: ${p.colour}` }, p.short))),
      h("p", { class: "aside" }, "Os postos de autoestrada, as marcas com mais serviços e as zonas com pouca concorrência costumam ter margens maiores. ",
        h("a", { href: "#/mapa" }, "Procure os mais baratos perto de si.")));
  }

  function sources() {
    const d = data;
    const link = (s) => h("a", { href: s.url, rel: "noopener" }, s.name);
    const el = section("fontes", "De onde vêm estes números",
      d.isp.old && h("p", { class: "notice warn" }, `O ISP usado aqui está em vigor desde ${date(d.isp.since)}. O Governo costuma revê-lo todas as semanas, por isso pode já ter mudado.`),
      d.co2.old && h("p", { class: "notice warn" }, "A taxa de carbono usada aqui é a do ano passado. A deste ano ainda não foi acrescentada."),
      h("ul", {},
        h("li", {}, `Preços: média simples dos preços atuais de ${d.n_stations} postos de Portugal continental, comunicados à DGEG, sem os preços suspeitos.`),
        h("li", {}, `ISP desde ${date(d.isp.since)}: `, link(d.isp), d.isp.official ? ". Lemos cada nova portaria no Diário da República uma vez por hora." : ". A portaria com estes valores ainda não foi confirmada por nós no Diário da República."),
        h("li", {}, "Taxa de carbono: ", link(d.co2), ", e o fator de emissão do ", link(d.sources.co2_factor), "."),
        h("li", {}, "IVA: ", link(d.sources.vat), "."),
        h("li", {}, "Câmbio: ", link(d.eurusd), `, ${date(d.eurusd.date)}.`),
        h("li", {}, "A parte do combustível, transporte e margens é o que sobra do preço depois dos impostos. A ENSE publica todos os dias um ",
          h("a", { href: "https://www.ense-epe.pt/precos-de-referencia/", rel: "noopener" }, "preço de referência"), " com parte destes custos.")));
    el.classList.add("sources");
    return el;
  }
}
