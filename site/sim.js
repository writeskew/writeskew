// The two interactive figures of the landing page (task S3-E-02), ported from
// design/reference/problem-statement.html with the fixes from design/audit.md.
//
//   Figure 1, the race window: drag buyer B. Buyers are A and B, the window ends at the save,
//   every label is HTML (never below 13 px), and the handle is a range input (mouse, touch, keys).
//
// The render functions return HTML strings and touch no DOM, so the page's no-JavaScript
// fallback is made from the same code (node site/sim.js fallback).

"use strict";

/* ---------- The model shared by both figures ---------- */

const SAVE_AFTER = 40; // ms from a request's read to its save

// Buyers read and save. At equal times a save lands before a read sees the row.
function simulate(reads) {
  const reqs = reads.map((read, i) => ({ id: i, read, save: read + SAVE_AFTER }));
  const events = reqs.flatMap((r) => [{ t: r.read, kind: "read", r }, { t: r.save, kind: "save", r }]);
  events.sort((a, b) => a.t - b.t || (a.kind === "save" ? -1 : 1));
  let stock = 1;
  const changes = [{ t: -Infinity, value: 1 }];
  const orders = [];
  for (const e of events) {
    if (e.kind === "read") {
      e.r.seen = stock;
      e.r.buys = stock >= 1;
    } else if (e.r.buys) {
      stock = e.r.seen - 1;
      changes.push({ t: e.t, value: stock });
      orders.push({ t: e.t, by: e.r.id });
    }
  }
  return { reqs, changes, orders };
}

const pct = (t, t0, t1) => ((t - t0) / (t1 - t0)) * 100;
const f = (x) => x.toFixed(2);
const LETTERS = "ABCDEFGHIJ";

/* ---------- Figure 1: two buyers ---------- */

const T0 = -60;
const T1 = 160;

function describe(offset) {
  if (offset === 0) return "at the same moment as A";
  return offset > 0 ? `${offset} ms after A` : `${-offset} ms before A`;
}

function raceState(offset) {
  const s = simulate([0, offset]);
  const [a, b] = s.reqs;
  const from = Math.max(a.read, b.read);
  const to = Math.min(a.save, b.save);
  return { ...s, race: from < to, from, to };
}

function lane(r, name, cls) {
  const l = pct(r.read, T0, T1);
  const w = pct(r.save, T0, T1) - l;
  const bar = r.buys ? cls : "off";
  const end = r.buys ? "saves 0" : "sold out";
  return `<div class="row"><span class="who"><i class="key ${cls}"></i>${name}</span><div class="track">`
    + `<span class="bar ${bar}" style="--l: ${f(l)}; --w: ${f(w)}"></span>`
    + `<span class="ev r" style="--l: ${f(l)}">reads ${r.seen}</span>`
    + `<span class="ev s" style="--l: ${f(l + w)}">${end}</span></div></div>`;
}

function renderRace(offset) {
  const s = raceState(offset);
  const [a, b] = s.reqs;
  let html = "";
  if (s.race) {
    const l = pct(s.from, T0, T1);
    html += `<div class="race-window" style="--l: ${f(l)}; --w: ${f(pct(s.to, T0, T1) - l)}"><span>race window</span></div>`;
  }
  html += lane(a, "Buyer A", "a") + lane(b, "Buyer B", "b");
  const steps = s.changes.slice(1);
  const labels = [{ t: T0, value: 1 }, ...steps].map((c, i, all) => {
    const start = Math.max(c.t, T0);
    const stop = i + 1 < all.length ? all[i + 1].t : T1;
    return { at: (pct(start, T0, T1) + pct(stop, T0, T1)) / 2, value: c.value, room: stop - start };
  }).filter((x) => x.room >= 24);
  html += `<div class="row outcome"><span class="who">Stock</span><div class="track"><span class="stock-line">`
    + labels.map((x) => `<b style="--l: ${f(x.at)}">${x.value}</b>`).join("")
    + steps.map((c) => `<i class="tick" style="--l: ${f(pct(c.t, T0, T1))}"></i>`).join("")
    + `</span></div></div>`;
  html += `<div class="row outcome"><span class="who">Orders</span><div class="track">`
    + s.orders.map((o, k) => `<span class="order${k ? " extra" : ""}${k ? "" : " first"}" style="--l: ${f(pct(o.t, T0, T1))}">${k + 1}</span>`).join("")
    + `</div></div>`;
  html += `<div class="axis" aria-hidden="true">`
    + [-40, 0, 40, 80, 120].map((t) => `<span style="--l: ${f(pct(t, T0, T1))}">${t === 0 ? "0 ms" : t}</span>`).join("")
    + `</div>`;
  return html;
}

function raceVerdict(offset) {
  const s = raceState(offset);
  const when = describe(offset);
  if (s.race) {
    return `<b>Oversold.</b> Buyer B arrives ${when}, inside the race window. Both read 1 before either one saved. The stock column ends at 0, which looks right, but there are 2 orders for 1 book.`;
  }
  if (offset > 0) {
    return `<b>Correct.</b> Buyer B arrives ${when}, after A has saved. B sees 0 and is told the book is sold out. 1 order. This is how every test runs.`;
  }
  return `<b>Correct.</b> Buyer B arrives ${when} and saves first. A sees 0 and is told the book is sold out. 1 order.`;
}

function raceLabel(offset) {
  const s = raceState(offset);
  return `Buyer B arrives ${describe(offset)}. `
    + (s.race ? "Both read stock 1 before either one saved, so there are 2 orders for 1 book." : "The second buyer reads stock 0 and is told the book is sold out, so there is 1 order.");
}

/* ---------- The page ---------- */

function mount() {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");

  // Figure 1
  const race = document.querySelector("figure.race");
  if (race) {
    const plot = race.querySelector(".race-plot");
    const verdict = race.querySelector(".verdict");
    verdict.setAttribute("role", "status");
    verdict.setAttribute("aria-live", "polite");
    const min = -60;
    const max = 120;
    const control = document.createElement("div");
    control.className = "race-control";
    control.innerHTML = `<label for="b-arrives">When does buyer B arrive?</label>`
      + `<div class="slider"><span class="zone" style="--l: ${f(pct(-SAVE_AFTER, min, max))}; --w: ${f(pct(SAVE_AFTER, min, max) - pct(-SAVE_AFTER, min, max))}"><span>race window</span></span>`
      + `<input type="range" id="b-arrives" min="${min}" max="${max}" step="1" value="8" aria-describedby="race-cap"></div>`
      + `<div class="scale" aria-hidden="true"><span><span class="long">60 ms before A</span><span class="short">−60 ms</span></span>`
      + `<span style="--l: ${f(pct(0, min, max))}"><span class="long">same moment</span><span class="short">0</span></span>`
      + `<span><span class="long">120 ms after A</span><span class="short">+120 ms</span></span></div>`
      + `<div class="presets" role="group" aria-label="Presets"><button type="button" data-o="90">One at a time, like a test</button>`
      + `<button type="button" data-o="8">Almost together, like real users</button></div>`;
    plot.after(control);
    const input = control.querySelector("input");
    const draw = (offset) => {
      plot.innerHTML = renderRace(offset);
      plot.setAttribute("aria-label", raceLabel(offset));
      verdict.innerHTML = raceVerdict(offset);
      verdict.classList.toggle("ok", !raceState(offset).race);
      input.setAttribute("aria-valuetext", `Buyer B arrives ${describe(offset)}`);
      for (const b of control.querySelectorAll("[data-o]")) b.setAttribute("aria-pressed", String(Number(b.dataset.o) === offset));
    };
    input.addEventListener("input", () => draw(Number(input.value)));
    for (const b of control.querySelectorAll("[data-o]")) {
      b.addEventListener("click", () => { input.value = b.dataset.o; draw(Number(b.dataset.o)); });
    }
    draw(Number(input.value));
  }
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else mount();
} else if (typeof module !== "undefined") {
  module.exports = { simulate, renderRace, raceVerdict, raceLabel };
  // node site/sim.js fallback: print the no-JavaScript markup of the figure.
  if (require.main === module && process.argv[2] === "fallback") {
    console.log("<!-- race -->\n" + renderRace(8));
  }
}
