// Entry point: loads the basics, then shows the screen named in the address (#/perto?...).
import { api, h, store, when } from "./util.js";
import { context, errorBox } from "./parts.js";
import { nearby } from "./nearby.js";
import { route } from "./route.js";
import { region } from "./region.js";

const SCREENS = {
  perto: ["Perto de mim", nearby],
  trajeto: ["Trajeto", route],
  regiao: ["Preços por região", region],
  "como-funciona": ["Como funciona", about],
};
const main = document.getElementById("main");

function about(root) {
  root.append(document.getElementById("about").content.cloneNode(true));
  const button = root.querySelector("#forget");
  button.addEventListener("click", () => { store.clear(); button.textContent = "Apagada"; button.disabled = true; });
}

let first = true;
function show() {
  if (location.hash === "#main") return;
  const [path, query] = location.hash.replace(/^#\/?/, "").split(/\?(.*)/s);
  const name = path in SCREENS ? path : "perto";
  const [title, screen] = SCREENS[name];
  document.title = `${title} · Atestar`;
  document.querySelectorAll("nav a").forEach((a) => (a.hash === `#/${name}` ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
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
show();
