// The strip under the header: will prices go up or down next Monday, from the news. Direction only.
import { api, h, icon, when } from "./util.js";
import { fuelName } from "./parts.js";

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

const SAYS = { up: "prevê subida", down: "prevê descida", same: "prevê preços iguais", mixed: "sem direção clara" };

let asked;
/** The outlook, asked once per visit; null when it cannot be had (not worth an error box: the prices still work). */
export const outlookData = () => (asked ??= api("outlook").catch(() => null));

/** The outlook for one fuel, as a line for that screen's answer; nothing when the news gives no clear direction. */
export function nextWeek(o, fuel) {
  const name = fuelName(fuel).toLowerCase();
  const key = name.startsWith("gasóleo") ? "gasoleo" : name.startsWith("gasolina") ? "gasolina" : null;
  const d = key && o?.fuels?.[key];
  if (d !== "up" && d !== "down") return null;
  return h("p", { class: `next-week ${d}` }, h("span", { class: "outlook-mark", "aria-hidden": "true" }, d === "up" ? "↑" : "↓"),
    h("span", {}, h("strong", {}, `${cap(name)}: deve ${VERB[d]} na segunda-feira. `),
      d === "down" ? "Se o depósito aguenta até lá, compensa esperar." : "Se precisa de abastecer, faça-o antes."));
}

export async function outlookStrip(el) {
  const o = await outlookData();
  if (!o) return;
  const [head, advice] = message(o);
  const tone = o.state in VERB ? o.state : o.state === "split" ? "split" : "none";
  const n = o.publishers.length;
  el.className = `outlook ${tone}`;
  const details = h("details", {},
    h("summary", {},
      h("span", { class: "outlook-mark", "aria-hidden": "true" }, { up: "↑", down: "↓", same: "→", split: "↕" }[tone] || "·"),
      h("span", { class: "outlook-text" }, h("strong", {}, head), h("span", {}, advice)),
      h("span", { class: "outlook-more" }, "Porquê", icon("next"))),
    h("div", { class: "outlook-body" },
      h("p", { class: "outlook-advice" }, advice),
      n ? h("p", {}, `Com base no que ${n === 1 ? "uma publicação escreveu" : `${n} publicações escreveram`} sobre os preços de segunda-feira, ${date(o.week)}. Lemos as notícias de quinta a domingo, a cada duas horas${o.updated_at ? `; última mudança ${when(o.updated_at)}` : ""}.`)
        : h("p", {}, "Lemos as notícias de quinta a domingo, a cada duas horas, e mostramos aqui se os preços devem subir ou descer na segunda-feira seguinte."),
      h("p", {}, "É só uma indicação, não uma previsão exata: mostramos apenas a direção, e mudanças muito pequenas podem não acontecer."),
      n > 0 && h("ul", {}, o.sources.map((s) => {
        // Headlines can stop short of the point; what each one says next Monday brings, in our words.
        const says = SAYS[s.direction ?? (o.state in VERB ? o.state : "")];
        return h("li", {}, h("b", {}, s.publisher), says && ` (${says})`, ": ", h("a", { href: s.url, rel: "noopener" }, s.title));
      }))));
  el.replaceChildren(details);
  el.hidden = false;
  // Opened on one screen, it should not cover the next one.
  window.addEventListener("hashchange", () => { details.open = false; });
}

const date = (iso) => iso.split("-").reverse().join("/");
