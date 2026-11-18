// The two interactive figures of the landing page (task S3-E-02), ported from
// design/reference/problem-statement.html with the fixes from design/audit.md.
//
//   Figure 1, the race window: drag buyer B. Buyers are A and B, the window ends at the save,
//   every label is HTML (never below 13 px), and the handle is a range input (mouse, touch, keys).
//   Figure 2, ten buyers and one book: one at a time, then all at once, each panel on its own
//   time scale, buyers lettered A to J. The model is tuned to our real bursts (see SPREAD).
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

/* ---------- Figure 2: ten buyers, one book ---------- */

// The reference spread 10 buyers over 60 ms, which made 7.55 orders per burst on average:
// 76 % of requests got an order. In our real bursts (design/brand/gen/data/race.json, 10 bursts
// of 20 requests, 1 copy) 54 of 200 requests did: 27 %. Over 240 ms the model makes 2.65 orders
// per 10 buyers on average (26.5 %, measured over seeds 1 to 20000), so it does not exaggerate.
const BUYERS = 10;
const SPREAD = 240;
const GAP = 4; // ms between one request's save and the next one's read, one at a time

function rng(seed) {
  return () => {
    seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function burstReads(seed) {
  const r = rng(seed);
  return Array.from({ length: BUYERS }, () => Math.round(r() * SPREAD)).sort((x, y) => x - y);
}

function serialReads() {
  return Array.from({ length: BUYERS }, (_, i) => i * (SAVE_AFTER + GAP));
}

// The first view: the first seed with 3 orders, the model's typical burst (mean 2.65).
function firstSeed() {
  for (let s = 1; s < 1000; s++) if (simulate(burstReads(s)).orders.length === 3) return s;
  return 1;
}

function panel(title, reads, end, step) {
  const s = simulate(reads);
  const firstSave = Math.min(...s.orders.map((o) => o.t));
  const tint = ["a", "b", "a-tint", "b-tint"];
  let bought = 0;
  const rows = s.reqs.map((r, i) => {
    const l = pct(r.read, 0, end);
    const w = pct(r.save, 0, end) - l;
    let cls = "off";
    let word = "sold out";
    if (r.buys) {
      bought += 1;
      cls = bought === 1 ? "ok" : "extra";
      word = bought === 1 ? "order" : "extra order";
    }
    return `<li class="${cls}" style="--l: ${f(l)}; --w: ${f(w)}; --i: ${i}">`
      + `<span class="who"><i class="key ${tint[i % 4]}"></i>${LETTERS[i]}</span>`
      + `<span class="track"><span class="bar"></span></span><span class="word">${word}</span></li>`;
  }).join("");
  const n = s.orders.length;
  const ticks = [];
  const last = Math.floor(end / step) * step;
  for (let t = 0; t <= end; t += step) ticks.push(`<span style="--l: ${f(pct(t, 0, end))}">${t === last ? `${t} ms` : t}</span>`);
  const label = `${title}. ${n === 1 ? "1 order" : `${n} orders from 1 book`}.`;
  return {
    orders: n,
    html: `<div class="crowd-panel${n > 1 ? " broke" : ""}" role="img" aria-label="${label}">`
      + `<p class="crowd-head"><span>${title}</span><b>${n === 1 ? "1 order" : `${n} orders from 1 book`}</b></p>`
      + `<ol class="crowd-rows" style="--save: ${f(pct(firstSave, 0, end))}">${rows}</ol>`
      + `<div class="axis" aria-hidden="true">${ticks.join("")}</div></div>`,
  };
}

function renderCrowd(seed) {
  const serial = panel("One at a time, like a test", serialReads(), BUYERS * (SAVE_AFTER + GAP), 100);
  const burst = panel("All at once, like real users", burstReads(seed), SPREAD + SAVE_AFTER + 20, 100);
  return { html: serial.html + burst.html, orders: burst.orders };
}

function crowdVerdict(orders, tally) {
  const count = tally
    ? `This page has sent ${tally.sent} ${tally.sent === 1 ? "burst" : "bursts"}; ${tally.broke} broke the data.`
    : "";
  if (orders > 1) {
    return `One at a time: <b>1 order</b>. All at once: <b>${orders} orders</b> from 1 book. No one-at-a-time order can make ${orders} orders, so writeskew reports a bug, with the difference as the evidence. ${count}`.trim();
  }
  return `This time the buyers arrived far enough apart, and only 1 order was made. A real scan sends many bursts, because one burst can miss the window. ${count}`.trim();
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

  // Figure 2
  const crowd = document.querySelector("figure.crowd");
  if (crowd) {
    const stage = crowd.querySelector(".crowd-stage");
    const status = crowd.querySelector(".crowd-verdict");
    const tally = { sent: 0, broke: 0 };
    let seed = firstSeed();
    const controls = document.createElement("div");
    controls.className = "crowd-controls";
    controls.innerHTML = `<button type="button" class="resend">Send the 10 requests again</button>`
      + `<button type="button" class="play">Play this burst</button>`;
    stage.after(controls);
    const play = () => {
      stage.classList.remove("playing");
      void stage.offsetWidth; // restart the animation
      stage.classList.add("playing");
    };
    const send = (animate) => {
      const out = renderCrowd(seed);
      stage.innerHTML = out.html;
      tally.sent += 1;
      if (out.orders > 1) tally.broke += 1;
      status.innerHTML = crowdVerdict(out.orders, tally);
      if (animate) play();
    };
    controls.querySelector(".resend").addEventListener("click", () => { seed += 1; send(!reduced.matches); });
    controls.querySelector(".play").addEventListener("click", play);
    // Reduced motion: the end state, with a play button. Otherwise the burst plays once, in view.
    send(false);
    if (!reduced.matches && "IntersectionObserver" in window) {
      const seen = new IntersectionObserver((entries) => {
        if (entries.some((e) => e.isIntersecting)) { play(); seen.disconnect(); }
      }, { threshold: 0.4 });
      seen.observe(stage);
    }
  }
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else mount();
} else if (typeof module !== "undefined") {
  module.exports = { simulate, renderRace, raceVerdict, raceLabel, renderCrowd, crowdVerdict, firstSeed, burstReads };
  // node site/sim.js fallback: print the no-JavaScript markup of both figures.
  if (require.main === module && process.argv[2] === "fallback") {
    const seed = firstSeed();
    const out = renderCrowd(seed);
    console.log("<!-- race -->\n" + renderRace(8));
    console.log("<!-- crowd -->\n" + out.html);
    console.log("<!-- crowd verdict -->\n" + crowdVerdict(out.orders, null));
  }
}
