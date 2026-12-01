#!/usr/bin/env node
// Build a writeskew slide deck as HTML, PPTX and PDF from one content file (tasks S5-E-05, S5-E-04).
//
//   node design/deck/build.cjs course/presentation/deck.cjs [--preview <dir>]
//
// One layout function places every element on a 1280 x 720 px slide. The HTML renderer and the PPTX
// renderer both draw that list, so the two decks match (96 px = 1 inch, 1 px = 0.75 pt).
// Needs Node 18+, `playwright` (Chromium) and `pptxgenjs` on NODE_PATH, and macOS `sips` for
// figure crops. Details: design/deck/README.md.

"use strict";
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const ROOT = path.resolve(__dirname, "..", "..");
const W = 1280;
const H = 720;
const M = 64; // side margin
const CT = 196; // content top
const CB = 636; // content bottom
const GAP = 32;

// Light theme of design/tokens.css (the report's paper). Plain hex, no "#", for pptxgenjs.
const C = {
  paper: "F7F4EE", raised: "FDFBF7", sunken: "EEEAE2", rule: "DDD7CC", ruleStrong: "80786B",
  ink: "1A1D21", muted: "57524A", subtle: "6B655B",
  a: "C2259E", b: "D4670A", failure: "D93D57", pass: "08716B",
};
const SANS = `"Atkinson Hyperlegible Next", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Arial, sans-serif`;
const MONO = `"Atkinson Hyperlegible Mono", ui-monospace, "SF Mono", Menlo, Consolas, monospace`;
const PPT_SANS = "Arial"; // installed everywhere; the brand font is not (README)
const PPT_MONO = "Courier New";

// ------------------------------------------------------------------ helpers

function pngSize(file) {
  const b = fs.readFileSync(file);
  if (b.toString("ascii", 1, 4) !== "PNG") throw new Error(`not a PNG: ${file}`);
  return { w: b.readUInt32BE(16), h: b.readUInt32BE(20) };
}

function contain(box, size) {
  const s = Math.min(box.w / size.w, box.h / size.h);
  const w = size.w * s;
  const h = size.h * s;
  return { x: box.x + (box.w - w) / 2, y: box.y + (box.h - h) / 2, w, h };
}

function esc(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

// Crop and shrink a copy of a figure for the PPTX. The HTML and PDF use the original file in place
// (cropped with CSS), so the repository holds each picture once.
function prepareFigure(fig, deckDir, name) {
  const src = path.resolve(deckDir, fig.src);
  const tmp = path.join(require("os").tmpdir(), "writeskew-deck", name);
  fs.mkdirSync(tmp, { recursive: true });
  const out = path.join(tmp, path.basename(fig.src));
  fs.copyFileSync(src, out);
  if (fig.crop) {
    const [x, y, w, h] = fig.crop;
    execFileSync("sips", ["-c", String(h), String(w), "--cropOffset", String(y), String(x), out], { stdio: "ignore" });
  }
  if (pngSize(out).w > 1800) execFileSync("sips", ["--resampleWidth", "1800", out], { stdio: "ignore" });
  const orig = pngSize(src);
  const crop = fig.crop || [0, 0, orig.w, orig.h];
  return { file: out, rel: path.relative(deckDir, src), orig, crop, size: { w: crop[2], h: crop[3] } };
}

// ------------------------------------------------------------------ layout

// Returns the elements of one slide. Every element has a kind and a box in px.
function layout(slide, i, total, figs) {
  const els = [];
  const num = `${String(i + 1).padStart(2, "0")} / ${String(total).padStart(2, "0")}`;
  const kind = slide.layout || "content";

  if (kind === "title" || kind === "end") return layoutCover(slide, kind, num);

  els.push({ k: "label", x: M, y: 40, w: 760, h: 18, who: slide.who, section: slide.section });
  els.push({ k: "num", x: W - M - 200, y: 40, w: 200, h: 18, text: num });
  els.push({ k: "title", x: M, y: 76, w: W - 2 * M, h: 104, text: slide.title });

  let bottom = CB;
  if (slide.stats && (slide.code || slide.figure || slide.table)) {
    bottom = CB - 150;
    pushStats(els, slide.stats, { x: M, y: bottom + 30, w: W - 2 * M, h: 120 });
  }
  let top = CT;
  if (slide.lead) {
    els.push({ k: "lead", x: M, y: top, w: W - 2 * M, h: 64, text: slide.lead });
    top += 80;
  }

  if (slide.figures) {
    const ptsH = slide.points ? 96 : 0;
    const w = (W - 2 * M - GAP) / 2;
    const h = bottom - top - ptsH - 30;
    slide.figures.forEach((f, n) => {
      const box = { x: M + n * (w + GAP), y: top, w, h };
      pushFigure(els, f, figs[n], box);
    });
    if (slide.points) els.push({ k: "points", x: M, y: bottom - ptsH + 12, w: W - 2 * M, h: ptsH - 12, items: slide.points, size: 18, cols: 2 });
  } else if (slide.figure && kind === "wide") {
    const ptsH = slide.points ? 30 * slide.points.length + 16 : 0;
    const box = { x: M, y: top, w: W - 2 * M, h: bottom - top - ptsH - 34 };
    const placed = pushFigure(els, slide.figure, figs[0], box, true);
    const y = placed.y + placed.h + 34;
    if (slide.points) els.push({ k: "points", x: M, y, w: W - 2 * M, h: bottom - y, items: slide.points, size: 18 });
  } else if (slide.figure) {
    const left = 400;
    els.push({ k: "points", x: M, y: top, w: left, h: bottom - top, items: slide.points || [], size: 19 });
    const box = { x: M + left + 40, y: top, w: W - 2 * M - left - 40, h: bottom - top - 26 };
    pushFigure(els, slide.figure, figs[0], box);
  } else if (slide.code) {
    const term = kind === "terminal";
    const cw = term ? 760 : 640;
    const size = term ? 14 : 17;
    const lines = slide.code.split("\n").length;
    const ch = Math.min(bottom - top - (slide.codeCaption ? 30 : 0), Math.ceil(lines * size * 1.5 + 44));
    els.push({ k: "code", x: M, y: top, w: cw, h: ch, text: slide.code, size });
    if (slide.codeCaption) els.push({ k: "caption", x: M, y: top + ch + 10, w: cw, h: 20, text: slide.codeCaption });
    const px = M + cw + 40;
    els.push({ k: "points", x: px, y: top, w: W - M - px, h: bottom - top, items: slide.points || [], size: 19 });
  } else if (slide.table) {
    const t = slide.table;
    const rowH = 46;
    const th = rowH * (t.rows.length + 1);
    els.push({ k: "table", x: M, y: top, w: W - 2 * M, h: th, ...t, rowH });
    let y = top + th + 28;
    if (slide.points) {
      els.push({ k: "points", x: M, y, w: W - 2 * M, h: 30 * slide.points.length, items: slide.points, size: 18 });
      y += 30 * slide.points.length + 12;
    }
    if (slide.caption) els.push({ k: "caption", x: M, y, w: W - 2 * M, h: 20, text: slide.caption });
  } else if (slide.columns) {
    const n = slide.columns.length;
    const w = (W - 2 * M - GAP * (n - 1)) / n;
    slide.columns.forEach((col, c) => {
      const x = M + c * (w + GAP);
      els.push({ k: "rule", x, y: top, w, h: 0 });
      els.push({ k: "colhead", x, y: top + 18, w, h: 30, text: col.head });
      els.push({ k: "points", x, y: top + 64, w, h: bottom - top - 64, items: col.items, size: 18 });
    });
  } else if (slide.stats) {
    pushStats(els, slide.stats, { x: M, y: top + 8, w: W - 2 * M, h: 150 });
    if (slide.points) els.push({ k: "points", x: M, y: top + 196, w: W - 2 * M, h: bottom - top - 196, items: slide.points, size: 19 });
  }
  return els;
}

function pushStats(els, stats, box) {
  const n = stats.length;
  const w = (box.w - GAP * (n - 1)) / n;
  stats.forEach(([value, label, tone], s) => {
    const x = box.x + s * (w + GAP);
    els.push({ k: "rule", x, y: box.y, w, h: 0 });
    els.push({ k: "stat", x, y: box.y + 12, w, h: 64, text: value, tone });
    els.push({ k: "statlabel", x, y: box.y + 82, w, h: box.h - 82, text: label });
  });
}

function pushFigure(els, fig, prepared, box, top) {
  const capH = 22;
  const inner = { x: box.x, y: box.y, w: box.w, h: box.h - capH };
  let placed = contain(inner, prepared.size);
  if (top) placed = { ...placed, y: inner.y };
  els.push({ k: "image", ...placed, file: prepared.file, rel: prepared.rel, alt: fig.alt, orig: prepared.orig, crop: prepared.crop });
  els.push({ k: "caption", x: placed.x, y: placed.y + placed.h + 8, w: Math.max(placed.w, 300), h: 18, text: fig.caption });
  return placed;
}

function layoutCover(slide, kind, num) {
  const els = [];
  els.push({ k: "mark", x: W - M - 300, y: kind === "title" ? 150 : 170, w: 300, h: 300 });
  if (slide.kicker) els.push({ k: "label", x: M, y: 64, w: 800, h: 18, who: slide.kicker });
  els.push({ k: "num", x: W - M - 200, y: 40, w: 200, h: 18, text: num });
  if (kind === "title") {
    els.push({ k: "lockup", x: M, y: 112, w: 300, h: 45 });
    els.push({ k: "cover", x: M, y: 186, w: 760, h: 172, text: slide.title });
    els.push({ k: "lead", x: M, y: 372, w: 700, h: 64, text: slide.lead });
    const tw = (W - 2 * M - GAP * 3) / 4;
    slide.team.forEach(([name, role, lanes], t) => {
      const x = M + t * (tw + GAP);
      els.push({ k: "rule", x, y: 500, w: tw, h: 0 });
      els.push({ k: "colhead", x, y: 516, w: tw, h: 30, text: name });
      els.push({ k: "statlabel", x, y: 552, w: tw, h: 70, text: `${role}\n${lanes}` });
    });
  } else {
    els.push({ k: "cover", x: M, y: 170, w: 760, h: 110, text: slide.title });
    els.push({ k: "lead", x: M, y: 300, w: 700, h: 64, text: slide.lead });
    const lw = (W - 2 * M - GAP * 2) / 3;
    (slide.links || []).forEach(([k, v], n) => {
      const x = M + n * (lw + GAP);
      els.push({ k: "rule", x, y: 480, w: lw, h: 0 });
      els.push({ k: "statlabel", x, y: 496, w: lw, h: 22, text: k.toUpperCase(), label: true });
      els.push({ k: "mono", x, y: 526, w: lw, h: 60, text: v });
    });
    els.push({ k: "label", x: M, y: 40, w: 800, h: 18, who: slide.who });
  }
  return els;
}

// ------------------------------------------------------------------ HTML

function fontFaces() {
  const dir = path.join(ROOT, "site", "fonts");
  const faces = [
    ["Atkinson Hyperlegible Next", 400, "next-400"], ["Atkinson Hyperlegible Next", 700, "next-700"],
    ["Atkinson Hyperlegible Next", 800, "next-800"], ["Atkinson Hyperlegible Mono", 400, "mono-400"],
    ["Atkinson Hyperlegible Mono", 700, "mono-700"],
  ];
  return faces
    .map(([fam, wt, f]) => {
      const b64 = fs.readFileSync(path.join(dir, `${f}.woff2`)).toString("base64");
      return `@font-face{font-family:"${fam}";font-weight:${wt};font-style:normal;font-display:block;src:url(data:font/woff2;base64,${b64}) format("woff2")}`;
    })
    .join("\n");
}

function svgInline(file) {
  return fs.readFileSync(path.join(ROOT, file), "utf8").replace(/<title>.*?<\/title>/, "").replace(/role="img"[^>]*?aria-label="[^"]*"/, 'aria-hidden="true"');
}

function box(e) {
  return `left:${e.x.toFixed(1)}px;top:${e.y.toFixed(1)}px;width:${e.w.toFixed(1)}px;height:${e.h.toFixed(1)}px`;
}

function htmlEl(e) {
  const s = box(e);
  switch (e.k) {
    case "label":
      return `<p class="e label" style="${s}"><b>${esc(e.who.toUpperCase())}</b>${e.section ? ` <span>· ${esc(e.section)}</span>` : ""}</p>`;
    case "num":
      return `<p class="e num" style="${s}">${esc(e.text)}</p>`;
    case "title":
      return `<h2 class="e title" style="${s}">${esc(e.text)}</h2>`;
    case "cover":
      return `<h1 class="e cover" style="${s}">${esc(e.text)}</h1>`;
    case "lead":
      return `<p class="e lead" style="${s}">${esc(e.text)}</p>`;
    case "points": {
      const cols = e.cols ? ` style="${s};columns:${e.cols};column-gap:${GAP}px"` : ` style="${s}"`;
      return `<ul class="e points s${e.size}"${cols}>${e.items.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>`;
    }
    case "code":
      return `<pre class="e code" style="${s};font-size:${e.size}px"><code>${esc(e.text)}</code></pre>`;
    case "caption":
      return `<p class="e caption" style="${s}">${esc(e.text)}</p>`;
    case "image": {
      const k = e.w / e.crop[2];
      const img = `left:${(-e.crop[0] * k).toFixed(1)}px;top:${(-e.crop[1] * k).toFixed(1)}px;width:${(e.orig.w * k).toFixed(1)}px;height:${(e.orig.h * k).toFixed(1)}px`;
      return `<div class="e figbox" style="${s}"><img class="fig" style="${img}" src="${esc(e.rel)}" alt="${esc(e.alt)}"></div>`;
    }
    case "rule":
      return `<hr class="e rule" style="left:${e.x}px;top:${e.y}px;width:${e.w}px">`;
    case "colhead":
      return `<h3 class="e colhead" style="${s}">${esc(e.text)}</h3>`;
    case "stat":
      return `<p class="e stat${e.tone ? ` ${e.tone}` : ""}" style="${s}">${esc(e.text)}</p>`;
    case "statlabel":
      return `<p class="e statlabel${e.label ? " up" : ""}" style="${s}">${esc(e.text).replace(/\n/g, "<br>")}</p>`;
    case "mono":
      return `<p class="e monotext" style="${s}">${esc(e.text)}</p>`;
    case "mark":
      return `<div class="e mark" style="${s}">${svgInline("design/brand/mark.svg")}</div>`;
    case "lockup":
      return `<div class="e lockup" style="${s}">${svgInline("design/brand/lockup.svg")}</div>`;
    case "table": {
      const cols = e.widths.map((w) => `<col style="width:${w}px">`).join("");
      const head = `<tr>${e.head.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}</tr>`;
      const rows = e.rows
        .map((r, n) => `<tr${e.strongLast && n === e.rows.length - 1 ? ' class="total"' : ""}>${r.map((c, j) => (j === 0 ? `<th scope="row">${esc(c)}</th>` : `<td>${esc(c)}</td>`)).join("")}</tr>`)
        .join("");
      return `<table class="e table" style="left:${e.x}px;top:${e.y}px;width:${e.w}px"><colgroup>${cols}</colgroup><thead>${head}</thead><tbody>${rows}</tbody></table>`;
    }
    default:
      throw new Error(`unknown element ${e.k}`);
  }
}

const CSS = `
:root{--paper:#${C.paper};--raised:#${C.raised};--sunken:#${C.sunken};--rule:#${C.rule};--rule-strong:#${C.ruleStrong};--ink:#${C.ink};--muted:#${C.muted};--subtle:#${C.subtle};--failure:#${C.failure};--pass:#${C.pass}}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--sunken);color:var(--ink);font-family:${SANS}}
.deck{position:fixed;inset:0;display:grid;place-items:center;overflow:hidden}
.slide{position:absolute;width:${W}px;height:${H}px;background:var(--paper);transform-origin:center;display:none;overflow:hidden}
.slide.on{display:block}
.e{position:absolute;margin:0}
.label{font-size:13px;line-height:18px;letter-spacing:.08em;color:var(--ink)}
.label span{letter-spacing:0;color:var(--muted)}
.num{font:400 13px/18px ${MONO};color:var(--subtle);text-align:right;font-variant-numeric:tabular-nums}
.title{font-size:40px;line-height:1.15;font-weight:700;letter-spacing:-.01em;text-wrap:balance}
.cover{font-size:52px;line-height:1.08;font-weight:800;letter-spacing:-.02em;text-wrap:balance}
.lead{font-size:21px;line-height:1.4;color:var(--muted)}
.points{list-style:none;padding:0;line-height:1.4}
.points li{position:relative;padding-left:24px;margin:0 0 12px;break-inside:avoid}
.points li::before{content:"";position:absolute;left:0;top:.5em;width:10px;height:10px;border-radius:2px;background:var(--ink)}
.s17{font-size:17px}.s18{font-size:18px}.s19{font-size:19px}
.code{background:var(--sunken);border-radius:8px;padding:20px 24px;font-family:${MONO};line-height:1.5;white-space:pre;overflow:hidden;color:var(--ink)}
.caption{font-size:13px;line-height:18px;color:var(--subtle)}
.figbox{overflow:hidden;outline:1px solid var(--rule);background:var(--raised)}.figbox .fig{position:absolute;max-width:none}
.rule{height:0;border:0;border-top:1px solid var(--rule-strong)}
.colhead{font-size:21px;line-height:30px;font-weight:700}
.stat{font-size:56px;line-height:64px;font-weight:800;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.stat.failure{color:var(--failure)}.stat.pass{color:var(--pass)}
.statlabel{font-size:16px;line-height:1.35;color:var(--muted)}
.statlabel.up{font-size:13px;font-weight:700;letter-spacing:.08em;color:var(--ink)}
.monotext{font:400 18px/1.4 ${MONO}}
.mark svg,.lockup svg{width:100%;height:100%;display:block}
.table{border-collapse:collapse;table-layout:fixed;font-size:17px;line-height:1.3}
.table th,.table td{text-align:left;font-weight:400;padding:0 12px 0 0;height:46px;border-bottom:1px solid var(--rule);vertical-align:middle;font-variant-numeric:tabular-nums}
.table thead th{font-size:13px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;border-bottom:1px solid var(--rule-strong)}
.table tbody th{font-weight:700}
.table tr.total th,.table tr.total td{font-weight:700;border-bottom:0;border-top:1px solid var(--rule-strong)}
.foot{position:absolute;left:${M}px;top:668px;display:flex;align-items:center;gap:10px;font-size:13px;color:var(--subtle)}
.foot svg{width:20px;height:20px}
.notes{display:none}
body.shownotes .notes.on{display:block;position:fixed;left:0;right:0;bottom:0;max-height:30vh;overflow:auto;background:var(--ink);color:var(--paper);font-size:18px;line-height:1.45;padding:16px 24px;z-index:2}
.help{position:fixed;right:12px;bottom:8px;font-size:12px;color:var(--subtle);animation:fade 1s 4s forwards}
@keyframes fade{to{opacity:0}}
.fig{cursor:zoom-in}
.zoom{position:fixed;inset:0;z-index:3;background:var(--paper);display:none;cursor:zoom-out;padding:2vh 2vw}
.zoom.on{display:block}.zoom img{width:100%;height:100%;object-fit:contain}
@media print{
  @page{size:${W}px ${H}px;margin:0}
  html,body{background:var(--paper)}
  .deck{position:static;display:block}
  .slide{display:block;position:relative;transform:none!important;page-break-after:always;break-after:page}
  .help,.notes{display:none!important}
}`;

const JS = `
(function(){
  var s=[].slice.call(document.querySelectorAll('.slide')), n=[].slice.call(document.querySelectorAll('.notes')), i=0;
  function fit(){var k=Math.min(innerWidth/${W},innerHeight/${H});s.forEach(function(e){e.style.transform='scale('+k+')'})}
  function go(j){i=Math.max(0,Math.min(s.length-1,j));s.forEach(function(e,k){e.classList.toggle('on',k===i);e.setAttribute('aria-hidden',k===i?'false':'true')});n.forEach(function(e,k){e.classList.toggle('on',k===i)});history.replaceState(null,'','#'+(i+1))}
  addEventListener('keydown',function(e){
    if(['ArrowRight','PageDown',' ','Enter'].indexOf(e.key)>=0){go(i+1);e.preventDefault()}
    else if(['ArrowLeft','PageUp','Backspace'].indexOf(e.key)>=0){go(i-1);e.preventDefault()}
    else if(e.key==='Home'){go(0)}else if(e.key==='End'){go(s.length-1)}
    else if(e.key==='n'||e.key==='N'){document.body.classList.toggle('shownotes')}
    else if(e.key==='f'||e.key==='F'){document.documentElement.requestFullscreen&&document.documentElement.requestFullscreen()}
  });
  var z=document.querySelector('.zoom'),zi=z.querySelector('img');
  addEventListener('click',function(e){
    if(z.classList.contains('on')){z.classList.remove('on');return}
    var f=e.target.closest('.fig');if(f){zi.src=f.getAttribute('src');zi.alt=f.alt;z.classList.add('on');return}
    go(e.clientX>innerWidth/3?i+1:i-1)});
  addEventListener('keydown',function(e){if(e.key==='Escape')z.classList.remove('on')});
  addEventListener('resize',fit);fit();go((parseInt(location.hash.slice(1),10)||1)-1);
})();`;

function renderHtml(deck, laid) {
  const mark = svgInline("design/brand/mark.svg");
  const slides = laid
    .map(({ slide, els }, i) => {
      const foot = slide.layout === "title" ? "" : `<div class="foot">${mark}<span>${esc(deck.footer)}</span></div>`;
      return `<section class="slide" role="group" aria-roledescription="slide" aria-label="${i + 1} of ${laid.length}: ${esc(slide.title)}">\n${els.map(htmlEl).join("\n")}\n${foot}\n</section>`;
    })
    .join("\n");
  const notes = laid.map(({ slide }, i) => `<aside class="notes" aria-label="Notes for slide ${i + 1}"><b>${esc((slide.who || "").toUpperCase())}</b>: ${esc(slide.notes || "")}</aside>`).join("\n");
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(deck.title)}</title>
<!-- Built by design/deck/build.cjs from ${esc(deck.source)}. Do not edit by hand. Keys: arrows or space, N notes, F full screen. -->
<style>
${fontFaces()}
${CSS}
</style>
</head>
<body>
<main class="deck">
${slides}
</main>
${notes}
<div class="zoom" role="dialog" aria-label="Figure, full size"><img alt=""></div>
<p class="help">Arrows or space · N notes · F full screen · click a figure to zoom</p>
<script>${JS}</script>
</body>
</html>
`;
}

// ------------------------------------------------------------------ PPTX

const IN = (px) => px / 96;
const PT = (px) => Math.round(px * 0.75 * 10) / 10;

function pptEl(pres, slide, e, assets) {
  const pos = { x: IN(e.x), y: IN(e.y), w: IN(e.w), h: IN(e.h) };
  const text = (t, o) => slide.addText(t, { ...pos, margin: 0, valign: "top", isTextBox: true, fontFace: PPT_SANS, color: C.ink, ...o });
  switch (e.k) {
    case "label": {
      const runs = [{ text: e.who.toUpperCase(), options: { bold: true, charSpacing: 1 } }];
      if (e.section) runs.push({ text: ` · ${e.section}`, options: { color: C.muted } });
      return text(runs, { fontSize: PT(13) });
    }
    case "num":
      return text(e.text, { fontSize: PT(13), fontFace: PPT_MONO, color: C.subtle, align: "right" });
    case "title":
      return slide.addText(e.text, { placeholder: "title", align: "left" });
    case "cover":
      return text(e.text, { fontSize: PT(50), bold: true, lineSpacingMultiple: 0.95 });
    case "lead":
      return text(e.text, { fontSize: PT(21), color: C.muted, lineSpacingMultiple: 1.1 });
    case "points": {
      const items = e.items.map((t, n) => ({
        text: t,
        options: { bullet: { characterCode: "25A0", indent: 18 }, paraSpaceAfter: 9, breakLine: n < e.items.length - 1 },
      }));
      return text(items.length ? items : "", { fontSize: PT(e.size), lineSpacingMultiple: 1.1, ...(e.cols ? { columns: e.cols } : {}) });
    }
    case "code":
      slide.addShape(pres.ShapeType.roundRect, { ...pos, fill: { color: C.sunken }, line: { color: C.sunken }, rectRadius: 0.08 });
      return slide.addText(e.text, { x: pos.x + 0.2, y: pos.y + 0.18, w: pos.w - 0.4, h: pos.h - 0.36, margin: 0, valign: "top", isTextBox: true, fontFace: PPT_MONO, fontSize: PT(e.size) - 0.5, color: C.ink, lineSpacingMultiple: 1.05 });
    case "caption":
      return text(e.text, { fontSize: PT(13), color: C.subtle });
    case "image":
      slide.addShape(pres.ShapeType.rect, { ...pos, fill: { color: C.raised }, line: { color: C.rule, width: 0.75 } });
      return slide.addImage({ path: e.file, ...pos, altText: e.alt });
    case "rule":
      return slide.addShape(pres.ShapeType.line, { x: pos.x, y: pos.y, w: pos.w, h: 0, line: { color: C.ruleStrong, width: 0.75 } });
    case "colhead":
      return text(e.text, { fontSize: PT(21), bold: true });
    case "stat":
      return text(e.text, { fontSize: PT(54), bold: true, color: e.tone === "failure" ? C.failure : e.tone === "pass" ? C.pass : C.ink });
    case "statlabel":
      return e.label ? text(e.text, { fontSize: PT(13), bold: true, charSpacing: 1 }) : text(e.text, { fontSize: PT(16), color: C.muted, lineSpacingMultiple: 1.05 });
    case "mono":
      return text(e.text, { fontSize: PT(18), fontFace: PPT_MONO });
    case "mark":
      return slide.addImage({ path: assets.mark, ...pos, altText: "writeskew mark" });
    case "lockup":
      return slide.addImage({ path: assets.lockup, ...pos, altText: "writeskew" });
    case "table": {
      const cell = (t, o) => ({ text: t, options: { fontFace: PPT_SANS, fontSize: PT(17), color: C.ink, valign: "middle", margin: [0, 8, 0, 0], border: [{ type: "none" }, { type: "none" }, { pt: 0.75, color: C.rule }, { type: "none" }], ...o } });
      const head = e.head.map((h) => cell(h.toUpperCase(), { fontSize: PT(13), bold: true, charSpacing: 1, border: [{ type: "none" }, { type: "none" }, { pt: 0.75, color: C.ruleStrong }, { type: "none" }] }));
      const rows = e.rows.map((r, n) => r.map((c, j) => cell(c, { bold: j === 0 || (e.strongLast && n === e.rows.length - 1) })));
      return slide.addTable([head, ...rows], { x: pos.x, y: pos.y, w: pos.w, colW: e.widths.map(IN), rowH: IN(e.rowH) });
    }
    default:
      throw new Error(`unknown element ${e.k}`);
  }
}

async function renderPptx(deck, laid, assets, outFile) {
  const PptxGenJS = require("pptxgenjs");
  const pres = new PptxGenJS();
  pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in = 1280 x 720 px
  pres.title = deck.title;
  pres.author = "writeskew team";
  pres.theme = { headFontFace: PPT_SANS, bodyFontFace: PPT_SANS };
  pres.defineSlideMaster({
    title: "CONTENT",
    background: { color: C.paper },
    objects: [
      { image: { path: assets.mark, x: IN(M), y: IN(668), w: IN(20), h: IN(20), altText: "" } },
      { text: { text: deck.footer, options: { x: IN(M + 30), y: IN(668), w: 8, h: IN(20), margin: 0, fontFace: PPT_SANS, fontSize: PT(13), color: C.subtle, valign: "middle" } } },
      { placeholder: { options: { name: "title", type: "title", x: IN(M), y: IN(76), w: IN(W - 2 * M), h: IN(104), margin: 0, align: "left", valign: "top", fontFace: PPT_SANS, fontSize: PT(40), bold: true, color: C.ink, lineSpacingMultiple: 0.95 }, text: "" } },
    ],
  });
  pres.defineSlideMaster({ title: "COVER", background: { color: C.paper }, objects: [] });
  let section = null;
  laid.forEach(({ slide, els }) => {
    const name = slide.section || (slide.layout === "title" ? "Opening" : "Close");
    if (name !== section) {
      pres.addSection({ title: name });
      section = name;
    }
    const cover = slide.layout === "title" || slide.layout === "end";
    const s = pres.addSlide({ masterName: cover ? "COVER" : "CONTENT", sectionTitle: name });
    if (cover && slide.layout === "end") {
      s.addImage({ path: assets.mark, x: IN(M), y: IN(668), w: IN(20), h: IN(20), altText: "" });
      s.addText(deck.footer, { x: IN(M + 30), y: IN(668), w: 8, h: IN(20), margin: 0, fontFace: PPT_SANS, fontSize: PT(13), color: C.subtle, valign: "middle", isTextBox: true });
    }
    els.forEach((e) => pptEl(pres, s, e, assets));
    s.addNotes(`${(slide.who || "").toUpperCase()}: ${slide.notes || ""}`);
  });
  await pres.writeFile({ fileName: outFile });
}

// ------------------------------------------------------------------ main

async function main() {
  const args = process.argv.slice(2);
  const deckFile = path.resolve(args[0] || "");
  if (!args[0] || !fs.existsSync(deckFile)) {
    console.error("usage: node design/deck/build.cjs <deck.cjs> [--preview <dir>]");
    process.exit(2);
  }
  const preview = args.includes("--preview") ? path.resolve(args[args.indexOf("--preview") + 1]) : null;
  const deck = require(deckFile);
  const dir = path.dirname(deckFile);
  deck.source = path.relative(ROOT, deckFile);

  const laid = deck.slides.map((slide, i) => {
    const list = slide.figures || (slide.figure ? [slide.figure] : []);
    const figs = list.map((f) => prepareFigure(f, dir, deck.name));
    return { slide, els: layout(slide, i, deck.slides.length, figs) };
  });

  const htmlFile = path.join(dir, `${deck.name}.html`);
  fs.writeFileSync(htmlFile, renderHtml(deck, laid));

  const { chromium } = require("playwright");
  const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});
  const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 2 });

  // The brand SVGs as PNGs for the PPTX (PowerPoint and Keynote differ on SVG).
  const assets = {};
  for (const [key, file, w, h] of [["mark", "design/brand/mark.svg", 512, 512], ["lockup", "design/brand/lockup.svg", 596, 90]]) {
    await page.setContent(`<body style="margin:0;background:transparent">${fs.readFileSync(path.join(ROOT, file), "utf8").replace("<svg ", `<svg width="${w}" height="${h}" `)}</body>`);
    assets[key] = path.join(require("os").tmpdir(), `writeskew-deck-${key}.png`);
    await page.locator("svg").screenshot({ path: assets[key], omitBackground: true });
  }

  await page.goto(`file://${htmlFile}`);
  await page.evaluate(() => document.fonts.ready);
  await page.addStyleTag({ content: ".help{display:none}" });
  if (preview) {
    fs.mkdirSync(preview, { recursive: true });
    for (let i = 0; i < laid.length; i++) {
      await page.evaluate((n) => { location.hash = `#${n}`; dispatchEvent(new KeyboardEvent("keydown", { key: "Home" })); for (let k = 1; k < n; k++) dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" })); }, i + 1);
      await page.screenshot({ path: path.join(preview, `${deck.name}-${String(i + 1).padStart(2, "0")}.png`) });
    }
  }
  await page.emulateMedia({ media: "print" });
  await page.pdf({ path: path.join(dir, `${deck.name}.pdf`), width: `${W}px`, height: `${H}px`, printBackground: true, preferCSSPageSize: true });
  await browser.close();

  await renderPptx(deck, laid, assets, path.join(dir, `${deck.name}.pptx`));
  console.log(`wrote ${deck.name}.html, .pdf and .pptx in ${path.relative(ROOT, dir)}/ (${laid.length} slides)`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
