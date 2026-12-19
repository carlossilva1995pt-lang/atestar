// Entry point: loads the basics, then shows the screen named in the address (#/mapa?...).
import { api, h, icon, store, when } from "./util.js";
import { context, errorBox } from "./parts.js";
import { home } from "./home.js";
import { route } from "./route.js";
import { region } from "./region.js";
import { trends } from "./trends.js";
import { price } from "./price.js";
import { outlookStrip } from "./outlook.js";

const SCREENS = {
  mapa: ["Mapa de preços", home],
  trajeto: ["Planear viagem", route],
  regiao: ["Comparar preços", region],
  tendencias: ["Histórico", trends],
  preco: ["O que compõe o preço", price],
  "como-funciona": ["Como funciona", about],
};
const main = document.getElementById("main");

function about(root) {
  root.append(document.getElementById("about").content.cloneNode(true));
  const button = root.querySelector("#forget");
  button.addEventListener("click", () => { store.clear(); button.textContent = "Apagada"; button.disabled = true; });
}

document.querySelectorAll("nav a, .help-link").forEach((a) => a.prepend(icon(a.dataset.icon)));

let first = true;
function show() {
  if (location.hash === "#main") return;
  const [path, query] = location.hash.replace(/^#\/?/, "").split(/\?(.*)/s);
  const name = path in SCREENS ? path : "mapa"; // old #/perto links land here too
  const [title, screen] = SCREENS[name];
  document.title = `${title} · Atestar`;
  document.body.dataset.screen = name;
  document.querySelectorAll("nav a, .help-link").forEach((a) => (a.hash === `#/${name}` ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  // A fresh container per visit, so late answers from the old screen go nowhere.
  const root = h("div");
  main.replaceChildren(root);
  const setParams = (params) => root.isConnected && history.replaceState(null, "", `#/${name}?${new URLSearchParams(params)}`);
  if (context.meta || name === "como-funciona") screen(root, new URLSearchParams(query), setParams);
  else root.append(errorBox(failure));
  if (!first) { window.scrollTo(0, 0); main.focus({ preventScroll: true }); }
  first = false;
}

let failure;
try {
  [context.meta, context.fuels] = await Promise.all([api("meta"), api("fuels")]);
  document.getElementById("updated").textContent = `Preços recolhidos ${when(context.meta.last_update)}.`;
  if (context.meta.delayed) {
    const box = document.getElementById("delayed");
    box.textContent = `A recolha de preços está atrasada. Os últimos são de ${when(context.meta.last_update).replace(/^em /, "")}.`;
    box.hidden = false;
  }
} catch (e) {
  context.meta = null;
  failure = e;
}
window.addEventListener("hashchange", show);
if (context.meta) outlookStrip(document.getElementById("outlook"));
show();
