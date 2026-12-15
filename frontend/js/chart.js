// Line charts (uPlot), loaded only when a chart is about to be shown.
import { euros, h, number } from "./util.js";

// Checked for colour blindness in this order. Lines are also named at their ends.
export const COLOURS = ["#0b8043", "#e07b00", "#2a78d6", "#c2407e", "#7a5cd0"];
const INK = "#16352a", SOFT = "#557066", LINE = "#dcebe2";

let library;
function loadChart() {
  const load = (tag, props) => new Promise((resolve, reject) => { document.head.append(h(tag, { ...props, onload: resolve, onerror: reject })); });
  library ??= Promise.all([load("link", { rel: "stylesheet", href: "vendor/uplot/uPlot.min.css" }),
    load("script", { src: "vendor/uplot/uPlot.iife.min.js" })]).then(() => window.uPlot);
  library.catch(() => { library = null; });  // a lost connection can be tried again
  return library;
}

const DAY = 864e5;
const toX = (iso) => Date.parse(iso) / DAY;
const toIso = (x) => new Date(x * DAY).toISOString().slice(0, 10);
export const shortDate = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
export const longDate = (iso) => `${shortDate(iso)}/${iso.slice(0, 4)}`;

/** A few dates under the chart: years when it is long, else evenly spaced points. */
function ticks(dates, width) {
  const room = Math.max(2, Math.floor(width / 75));
  if (toX(dates.at(-1)) - toX(dates[0]) > 800) {
    const years = [];
    for (let y = Number(dates[0].slice(0, 4)) + 1; `${y}-01-01` <= dates.at(-1); y++) years.push(y);
    const every = Math.ceil(years.length / room);
    return years.filter((_, i) => (years.length - 1 - i) % every === 0).map((y) => [toX(`${y}-01-01`), String(y)]);
  }
  const every = Math.ceil(dates.length / room);
  return dates.filter((_, i) => (dates.length - 1 - i) % every === 0).map((d) => [toX(d), shortDate(d)]);
}

/**
 * Draw lines: [{ name, points: { date: price }, colour, dashed }]. `tip(date)` returns
 * the lines of text for the box that follows the pointer.
 */
export async function lineChart(el, { lines, label, height = 300, tip }) {
  const uPlot = await loadChart();
  await document.fonts?.ready;
  if (!el.isConnected) return;
  const dates = [...new Set(lines.flatMap((l) => Object.keys(l.points)))].sort();
  const data = [dates.map(toX), ...lines.map((l) => dates.map((d) => l.points[d] ?? null))];
  const box = h("div", { class: "chart-tip", hidden: true });
  const font = "13px Overpass, system-ui, sans-serif", named = lines.length > 1;
  const pen = document.createElement("canvas").getContext("2d");
  pen.font = font;
  // Long brand names are cut, so they never squeeze the plot.
  const short = (t) => (t.length > 14 ? `${t.slice(0, 13)}…` : t);
  const side = named ? Math.ceil(Math.max(...lines.map((l) => pen.measureText(short(l.name)).width))) + 16 : 22;
  let at;

  /** Each line's name at its right end, moved apart when they would touch. */
  function names(u) {
    const ratio = devicePixelRatio, ctx = u.ctx, ends = lines.map((l, i) => {
      const last = data[i + 1].findLastIndex((v) => v != null);
      return last < 0 ? null : { text: short(l.name), colour: l.colour, x: u.valToPos(data[0][last], "x", true), y: u.valToPos(data[i + 1][last], "y", true) };
    }).filter(Boolean).sort((a, b) => a.y - b.y);
    ends.forEach((e) => { ctx.beginPath(); ctx.arc(e.x, e.y, 4 * ratio, 0, 7); ctx.fillStyle = e.colour; ctx.strokeStyle = "#fff"; ctx.lineWidth = 2 * ratio; ctx.stroke(); ctx.fill(); });
    if (!named) return;
    const gap = 16 * ratio, bottom = u.bbox.top + u.bbox.height;
    ends.forEach((e, i) => { e.at = Math.max(e.y, i ? ends[i - 1].at + gap : 0); });
    for (let i = ends.length - 1; i >= 0; i--) ends[i].at = Math.min(ends[i].at, i === ends.length - 1 ? bottom : ends[i + 1].at - gap);
    ctx.font = font.replace("13px", `${13 * ratio}px`); ctx.textAlign = "left"; ctx.textBaseline = "middle"; ctx.fillStyle = INK;
    ends.forEach((e) => ctx.fillText(e.text, e.x + 9 * ratio, e.at));
  }

  function follow(u) {
    const i = u.cursor.idx;
    box.hidden = i == null || u.cursor.left < 0;
    if (box.hidden) return;
    if (i !== at) box.replaceChildren(...tip(dates[i]).filter(Boolean).map((t, n) => h(n ? "span" : "b", {}, t)));
    at = i;
    const x = u.over.offsetLeft + u.valToPos(data[0][i], "x");
    // Beside the pointer's line, on the side with room, so it never hides the point.
    const left = x + 12 + box.offsetWidth < el.clientWidth ? x + 12 : x - 12 - box.offsetWidth;
    box.style.left = `${Math.max(0, left)}px`;
  }

  const width = () => Math.max(200, el.clientWidth);
  const axis = { stroke: SOFT, font, ticks: { show: false } };
  const chart = new uPlot({
    width: width(), height, padding: [12, side, 0, 0], legend: { show: false },
    scales: { x: { time: false, range: (u, a, b) => (a === b ? [a - 1, b + 1] : [a, b]) },
      // At least 2 cents tall, so a tiny change never looks like a leap.
      y: { range: (u, a, b) => { const pad = Math.max((b - a) * .12, (.02 - (b - a)) / 2, .002); return [a - pad, b + pad]; } } },
    cursor: { y: false, points: { size: 9 }, drag: { setScale: false, x: false, y: false } },
    axes: [{ ...axis, grid: { show: false }, splits: (u) => ticks(dates, u.width - side - 60).map(([x]) => x), values: (u, xs) => { const all = new Map(ticks(dates, u.width - side - 60)); return xs.map((x) => all.get(x) ?? shortDate(toIso(x))); } },
      { ...axis, size: 58, space: 45, grid: { stroke: LINE, width: 1 }, values: (u, ys) => ys.map((y) => number(y, ys.length > 1 && ys[1] - ys[0] < .0099 ? 3 : 2)) }],
    series: [{}, ...lines.map((l) => ({ stroke: l.colour, width: 2, dash: l.dashed ? [6, 4] : undefined, spanGaps: false,
      points: { show: dates.length <= 20, size: 7, fill: l.colour, stroke: "#fff", width: 1.5 } }))],
    hooks: { draw: [names], setCursor: [follow] },
  }, data, (u, init) => { el.replaceChildren(u.root, box); init(); });
  chart.root.setAttribute("role", "img");
  chart.root.setAttribute("aria-label", label);
  const observer = new ResizeObserver(() => {
    if (!el.isConnected) { observer.disconnect(); chart.destroy(); return; }
    if (width() !== chart.width) { chart.setSize({ width: width(), height }); at = null; }
  });
  observer.observe(el);
}

/** "+1,4 cênt." with a real minus sign; "sem alteração" for zero. */
export const cents = (c) => (c === 0 ? "0,0 cênt." : `${c > 0 ? "+" : "−"}${number(Math.abs(c), 1)} cênt.`);
export const arrow = (c) => (c > 0 ? "▲" : c < 0 ? "▼" : "=");
export const price = (p) => (p == null ? "–" : euros(p));
