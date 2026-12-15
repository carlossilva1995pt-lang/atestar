// Company logos, by the brand name DGEG uses. Sources: brands/SOURCES.md
import { h, icon } from "./util.js";

const LOGOS = {
  "GALP": "galp.svg", "REPSOL": "repsol.svg", "BP": "bp.svg", "PRIO": "prio.svg", "INTERMARCHÉ": "intermarche.svg",
  "ALVES BANDEIRA": "alves-bandeira.png", "CEPSA": "cepsa.svg", "MOEVE": "moeve.svg", "SHELL": "shell.svg",
  "OZ ENERGIA": "oz-energia.png", "PINGO DOCE": "pingo-doce.png", "AUCHAN": "auchan.svg", "GASPE": "gaspe.jpg",
  "GESTROIL ENERGY": "gestroil.svg", "LECLERC": "leclerc.svg", "PLENERGY": "plenergy.png", "REDE ENERGIA": "rede-energia.svg",
  "PETROPRIX": "petroprix.svg", "AUTO JULIO": "auto-julio.png", "TFUEL": "tfuel.png", "G3 - GO GREEN GAS": "g3.jpg", "Q8": "q8.svg",
  "CARLOS BALTAZAR": "carlos-baltazar.png", "TUACAR": "tuacar.png", "RECHEIO": "recheio.svg", "ECOBRENT": "ecobrent.png", "ESSO": "esso.svg",
};
const NONE = ["GENÉRICO", "SEM MARCA"];  // DGEG's words for an independent station

// Decorative: the brand is always in the text or label beside it.
const image = (brand) => {
  const file = LOGOS[(brand || "").toUpperCase()];
  return file && h("img", { src: `brands/${file}`, alt: "", decoding: "async" });
};

/** Logo tile for lists and cards; a pump when we have no logo, so names stay lined up. */
export const logo = (brand) => h("span", { class: "logo-tile", "aria-hidden": "true" }, image(brand) || icon("pump"));

/** Top strip of a station's label on the map: the logo, else the brand's name, else nothing. */
export function pinBrand(brand) {
  const picture = image(brand);
  if (picture) return h("div", { class: "brand" }, picture);
  return brand && !NONE.includes(brand.toUpperCase()) ? h("div", { class: "brand" }, h("span", {}, brand)) : null;
}
