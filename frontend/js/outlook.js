// The strip under the header: will prices go up or down next Monday, from the news. Direction only.
import { api, h, icon, when } from "./util.js";

const NAME = { gasoleo: "gasóleo", gasolina: "gasolina" };
const THE = { gasoleo: "o gasóleo", gasolina: "a gasolina" };
const VERB = { up: "subir", down: "descer", same: "manter-se" };
const ADVICE = {
  up: "Se precisa de abastecer, faça-o antes de segunda-feira.",
  down: "Se puder, espere por segunda-feira para abastecer.",
  same: "Não há vantagem em adiantar ou adiar.",
};
const cap = (text) => text[0].toUpperCase() + text.slice(1);

/** -> [headline, advice] for what the news says. */
export function message(o) {
  const f = o.fuels;
  if (o.state === "waiting") {
    return ["Ainda sem notícias sobre os preços da próxima semana",
      "As previsões costumam sair à quinta e à sexta-feira. Voltamos a ver a cada duas horas."];
  }
  if (o.state === "mixed") {
    return ["As notícias não concordam sobre a próxima semana", "Sem recomendação: abasteça quando precisar."];
  }
  if (o.state === "same") return ["Os preços devem manter-se na próxima semana", ADVICE.same];
  if (o.state in VERB) return [`Os preços devem ${VERB[o.state]} na segunda-feira`, ADVICE[o.state]];
  // Each fuel its own way, or one of them without a clear answer.
  const clear = Object.entries(f).filter(([, d]) => d in VERB);
  const head = cap(clear.map(([fuel, d]) => `${THE[fuel]} deve ${VERB[d]}`).join(" e "));
  const unclear = Object.entries(f).filter(([, d]) => !(d in VERB)).map(([fuel]) => NAME[fuel]);
  return [clear.every(([, d]) => d === "same") ? `${head} na próxima semana` : `${head} na segunda-feira`,
    [...clear.map(([fuel, d]) => `${cap(NAME[fuel])}: ${ADVICE[d].charAt(0).toLowerCase()}${ADVICE[d].slice(1)}`),
      ...unclear.map((fuel) => `${cap(fuel)}: as notícias não concordam.`)].join(" ")];
}

export async function outlookStrip(el) {
  let o;
  try {
    o = await api("outlook");
  } catch {
    return; // Not worth an error box: the prices still work.
  }
  const [head, advice] = message(o);
  const tone = o.state in VERB ? o.state : o.state === "split" ? "split" : "none";
  const n = o.publishers.length;
  el.className = `outlook ${tone}`;
  el.replaceChildren(h("details", {},
    h("summary", {},
      h("span", { class: "outlook-mark", "aria-hidden": "true" }, { up: "↑", down: "↓", same: "→", split: "↕" }[tone] || "·"),
      h("span", { class: "outlook-text" }, h("strong", {}, head), h("span", {}, advice)),
      h("span", { class: "outlook-more" }, "Porquê", icon("next"))),
    h("div", { class: "outlook-body" },
      n ? h("p", {}, `Com base no que ${n === 1 ? "uma publicação escreveu" : `${n} publicações escreveram`} sobre os preços de segunda-feira, ${date(o.week)}. Lemos as notícias de quinta a domingo, a cada duas horas${o.updated_at ? `; última mudança ${when(o.updated_at)}` : ""}.`)
        : h("p", {}, "Lemos as notícias de quinta a domingo, a cada duas horas, e mostramos aqui se os preços devem subir ou descer na segunda-feira seguinte."),
      h("p", {}, "É só uma indicação, não uma previsão exata: mostramos apenas a direção, e mudanças muito pequenas podem não acontecer."),
      n > 0 && h("ul", {}, o.sources.map((s) => h("li", {}, `${s.publisher}: `, h("a", { href: s.url, rel: "noopener" }, s.title)))))));
  el.hidden = false;
}

const date = (iso) => iso.split("-").reverse().join("/");
