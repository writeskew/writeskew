#!/usr/bin/env node
// Build the launch images (task S5-E-03): one hero image per platform size, and a poster (A3 and
// square) with a QR code to the site. Every number comes from the real scan and report of
// 30 November 2026 (design/launch/src/, design/demo/record/casts/scan.cast in #215).
//
//   node design/launch/build.cjs [--url https://writeskew.github.io/writeskew/]
//
// Needs Playwright (Chromium) and the npm package `qrcode` on NODE_PATH. Run stills.cjs first if the
// report changes.
"use strict";
const fs = require("fs");
const path = require("path");
const os = require("os");

const HERE = __dirname;
const ROOT = path.resolve(HERE, "..", "..");
const URL_ARG = process.argv.indexOf("--url");
const SITE = URL_ARG > 0 ? process.argv[URL_ARG + 1] : "https://writeskew.github.io/writeskew/";

// The facts on the images, each from the 30 Nov run (see README.md, Sources).
const FACT = {
  orders: "12 orders",
  from: "from 1 copy in stock.",
  burst: "One burst of 20 requests, on our benchmark bookshop.",
  why: "Two of the buyers read stock = 1 before either one saved.",
  line: "app/checkout.py:23",
  tagline: ["Your tests send one request at a time.", "writeskew sends them together."],
  stack: "Open source · FastAPI, SQLAlchemy 2, PostgreSQL",
  repo: "github.com/writeskew/writeskew",
};

const FORMATS = [
  { name: "x-1600x900", w: 1600, h: 900, layout: "wide", use: "X (Twitter) post" },
  { name: "linkedin-1200x627", w: 1200, h: 627, layout: "wide", use: "LinkedIn link post" },
  { name: "reddit-1200x900", w: 1200, h: 900, layout: "stack", tight: true, use: "Reddit image post" },
  { name: "devto-1000x420", w: 1000, h: 420, layout: "banner", use: "dev.to cover image" },
  { name: "square-1080x1080", w: 1080, h: 1080, layout: "stack", use: "LinkedIn, Instagram and WhatsApp communities" },
  { name: "poster-square-1080x1080", w: 1080, h: 1080, layout: "poster-square", use: "Community groups, with the QR code" },
  { name: "poster-a3", w: 1123, h: 1587, layout: "poster", use: "A3 print (PDF), IEEE CIS and college notice boards", a3: true },
];

const b64 = (f) => fs.readFileSync(f).toString("base64");
const FONTS = [["Next", 400], ["Next", 700], ["Next", 800], ["Mono", 400], ["Mono", 700]]
  .map(([fam, wt]) => `@font-face{font-family:"Atkinson Hyperlegible ${fam}";font-weight:${wt};src:url(data:font/woff2;base64,${b64(path.join(ROOT, "site/fonts", `${fam.toLowerCase()}-${wt}.woff2`))}) format("woff2")}`)
  .join("\n");
const TOKENS = fs.readFileSync(path.join(ROOT, "design/tokens.css"), "utf8");
const LOCKUP = fs.readFileSync(path.join(ROOT, "design/brand/lockup.svg"), "utf8").replace(/<title>.*?<\/title>/, "");
const TIMELINE = `data:image/png;base64,${b64(path.join(HERE, "src/timeline.png"))}`;

function qrSvg(text) {
  const QR = require("qrcode");
  return new Promise((ok, no) => QR.toString(text, { type: "svg", margin: 0, errorCorrectionLevel: "M", color: { dark: "#1A1D21", light: "#0000" } }, (e, s) => (e ? no(e) : ok(s))));
}

const CSS = `
${TOKENS}
:root{color-scheme:light}
*{box-sizing:border-box;margin:0}
html,body{width:var(--w);height:var(--h);background:var(--paper);color:var(--ink);font-family:var(--font-sans);-webkit-font-smoothing:antialiased}
.page{position:relative;width:var(--w);height:var(--h);overflow:hidden;padding:calc(var(--u)*5.2);display:grid;gap:calc(var(--u)*3)}
.kicker{white-space:nowrap;font:700 calc(var(--u)*1.2)/1 var(--font-sans);letter-spacing:.08em;text-transform:uppercase;color:var(--ink)}
.big{font-weight:800;letter-spacing:-.03em;font-variant-numeric:tabular-nums;--hit:7.2;--from:3.1}
.big .hit{display:block;color:var(--failure);font-size:calc(var(--u)*var(--hit));line-height:.95;white-space:nowrap}
.big .from{display:block;font-size:calc(var(--u)*var(--from));line-height:1.1;letter-spacing:-.02em;margin-top:calc(var(--u)*.6);white-space:nowrap}
.sub{font:400 calc(var(--u)*1.85)/1.35 var(--font-sans);color:var(--ink-muted);max-width:32ch}
.card{background:var(--paper-raised);border:1px solid var(--rule);border-radius:calc(var(--u)*1);padding:calc(var(--u)*1.6);display:grid;gap:calc(var(--u)*1)}
.card img{width:100%;height:auto;display:block}
.card p{font:400 calc(var(--u)*1.2)/1.3 var(--font-sans);color:var(--ink-subtle)}
.card code{font:700 1em/1 var(--font-mono);color:var(--ink)}
.foot{display:flex;align-items:center;justify-content:space-between;gap:calc(var(--u)*2)}
.foot svg{height:calc(var(--u)*3.2);width:auto;display:block}
.foot span{font:400 calc(var(--u)*1.3)/1.2 var(--font-mono);color:var(--ink-muted)}
/* layouts */
.wide{grid-template-columns:44fr 56fr;grid-template-rows:1fr auto;align-items:center}
.wide .text{display:grid;gap:calc(var(--u)*2.4)}
.wide .foot{grid-column:1/-1}
.stack{grid-template-rows:auto auto 1fr auto;align-content:start}
.stack .big{--hit:13;--from:5.4}
.tight{padding:calc(var(--u)*4);gap:calc(var(--u)*1.8)}
.tight .big{--hit:8.4;--from:3.8}
.tight .card{width:88%}
.tight .sub.lead{font-size:calc(var(--u)*2.1);margin-top:calc(var(--u)*.9)}
.stack .card{align-self:center}
.sub.lead{max-width:none;font-size:calc(var(--u)*2.5);margin-top:calc(var(--u)*1.4)}
.banner{grid-template-columns:44fr 56fr;align-items:center;padding:calc(var(--u)*4)}
.banner .text{display:grid;gap:calc(var(--u)*1.6)}
.banner .big{--hit:6.6;--from:2.9}
.banner .foot svg{height:calc(var(--u)*3)}
.poster{grid-template-rows:auto auto auto auto auto auto;align-content:space-between;padding:calc(var(--u)*6);gap:calc(var(--u)*2.2)}
.poster .lockup svg{height:calc(var(--u)*5.6);width:auto}
.poster .tag{font:800 calc(var(--u)*5)/1.04 var(--font-sans);letter-spacing:-.025em}
.poster .tag{text-wrap:balance}.poster .tag span{display:block;color:var(--ink-muted)}
.poster .big{--hit:12.6;--from:5.4}
.poster .sub{font-size:calc(var(--u)*2.6);max-width:40ch}
.poster .card p{font-size:calc(var(--u)*1.7)}
.poster .qr .code{width:calc(var(--u)*14.5);height:calc(var(--u)*14.5)}
.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:calc(var(--u)*3);align-self:start}
.steps div{border-top:2px solid var(--ink);padding-top:calc(var(--u)*1.4)}
.steps b{display:block;font:800 calc(var(--u)*2.8)/1.1 var(--font-sans);margin-bottom:calc(var(--u)*.8)}
.steps p{font:400 calc(var(--u)*1.9)/1.35 var(--font-sans);color:var(--ink-muted)}
.qr{display:flex;align-items:center;gap:calc(var(--u)*3)}
.qr .code{width:calc(var(--u)*17);height:calc(var(--u)*17);flex:none;background:var(--paper-raised);padding:calc(var(--u)*1.4);border-radius:calc(var(--u)*1);border:1px solid var(--rule)}
.qr .code svg{width:100%;height:100%;display:block}
.qr b{display:block;font:800 calc(var(--u)*3)/1.1 var(--font-sans);margin-bottom:calc(var(--u)*.8)}
.qr span{display:block;font:400 calc(var(--u)*1.9)/1.35 var(--font-mono);color:var(--ink-muted)}
.qr .stack-line{font-family:var(--font-sans)}
.poster-square{grid-template-rows:auto auto auto 1fr;padding:calc(var(--u)*5.6);gap:calc(var(--u)*3)}
.poster-square .big{--hit:10;--from:4.3}
.poster-square .qr .code{width:calc(var(--u)*17);height:calc(var(--u)*17)}
.poster-square .qr b{font-size:calc(var(--u)*3.4)}
.poster-square .qr span{font-size:calc(var(--u)*1.9)}
.poster-square .foot svg{height:calc(var(--u)*4)}
`;

const big = `<p class="big"><span class="hit">${FACT.orders}</span><span class="from">${FACT.from}</span></p>`;
const card = `<figure class="card"><img src="${TIMELINE}" alt=""><p>writeskew's report on our benchmark bookshop, which has this race planted in it. Two of the 20 buyers. Read: <code>${FACT.line}</code>.</p></figure>`;
const foot = `<div class="foot">${LOCKUP}<span>${FACT.repo}</span></div>`;

function body(f, qr) {
  switch (f.layout) {
    case "wide":
      return `<div class="text"><p class="kicker">${FACT.stack}</p>${big}<p class="sub">${FACT.burst} ${FACT.why}</p></div>${card}${foot}`;
    case "stack":
      return `<p class="kicker">${FACT.stack}</p><div>${big}<p class="sub lead">${FACT.burst}</p></div>${card}${foot}`;
    case "banner":
      return `<div class="text">${LOCKUP.replace("<svg", '<svg style="height:calc(var(--u)*3.4);width:auto"')}${big}<p class="sub">${FACT.burst}</p></div>${card}`;
    case "poster":
      return `<div class="lockup">${LOCKUP}</div>
<p class="tag">${FACT.tagline[0]}<span>${FACT.tagline[1]}</span></p>
<div>${big}<p class="sub" style="margin-top:calc(var(--u)*2)">${FACT.burst} ${FACT.why}</p></div>
${card}
<div class="steps">
  <div><b>Find</b><p>It maps your routes and finds code that reads a row, then writes it, with no lock.</p></div>
  <div><b>Prove</b><p>It sends the same requests one at a time, then all at once, against your real database.</p></div>
  <div><b>Keep</b><p>It shows the two lines of code and writes a test that fails until you fix it.</p></div>
</div>
<div class="qr"><div class="code">${qr}</div><div><b>Scan for the site</b><span>${SITE.replace(/^https:\/\//, "")}</span><span class="stack-line">${FACT.stack}. Apache-2.0.</span></div></div>`;
    case "poster-square":
      return `${foot}<div>${big}<p class="sub lead">${FACT.burst}</p></div>${card}<div class="qr"><div class="code">${qr}</div><div><b>Your tests send one request at a time. writeskew sends them together.</b><span>${SITE.replace(/^https:\/\//, "")}</span></div></div>`;
    default:
      throw new Error(f.layout);
  }
}

(async () => {
  const qr = await qrSvg(SITE);
  const { chromium } = require("playwright");
  const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "writeskew-launch-"));
  const out = HERE;
  for (const f of FORMATS) {
    const u = f.w / 100;
    const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>${f.name}</title><style>${FONTS}\n${CSS}\n:root{--w:${f.w}px;--h:${f.h}px;--u:${u}px}</style></head><body><main class="page ${f.layout}${f.tight ? " tight" : ""}">${body(f, qr)}</main></body></html>`;
    const file = path.join(tmp, `${f.name}.html`);
    fs.writeFileSync(file, html);
    const scale = f.a3 ? 1754 / 1123 : 1; // the A3 preview at 150 dpi
    const page = await browser.newPage({ viewport: { width: f.w, height: f.h }, deviceScaleFactor: scale });
    await page.goto(`file://${file}`);
    await page.evaluate(() => document.fonts.ready);
    const overflow = await page.evaluate(() => {
      const m = document.querySelector("main");
      return [...m.children].filter((c) => { const r = c.getBoundingClientRect(); const edge = innerWidth * 0.03; return r.bottom > innerHeight - edge || r.right > innerWidth - edge; }).map((c) => `${c.className || c.tagName} (bottom ${Math.round(c.getBoundingClientRect().bottom)} of ${innerHeight})`);
    });
    if (overflow.length) throw new Error(`${f.name}: content runs off the image: ${overflow.join(", ")}`);
    await page.screenshot({ path: path.join(out, `${f.name}.png`) });
    if (f.a3) await page.pdf({ path: path.join(out, `${f.name}.pdf`), format: "A3", printBackground: true, pageRanges: "1" });
    await page.close();
    console.log(`${f.name}.png${f.a3 ? " and .pdf" : ""}  (${f.use})`);
  }
  await browser.close();
  console.log(`QR code: ${SITE}`);
})().catch((e) => { console.error(e); process.exit(1); });
