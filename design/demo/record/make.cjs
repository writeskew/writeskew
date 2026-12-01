// Render the README recording frame by frame (S5-E-01).
// usage: node make.cjs <frames dir> [fps] [scale]   then: gif.py (scale 1, 800 x 450) or mp4.swift
//        (scale 2.4, 1920 x 1080)
// Inputs, all in this folder or the repo: casts/scan.cast and casts/verify.cast (record.py),
// stills/*.png (stills.cjs), the real app/checkout.py of the planted bookshop, and the fonts block
// of design/report-mock/index.html.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const { buildStage } = require('./stage.cjs');
const [out, fpsArg, scaleArg] = process.argv.slice(2);
const FPS = +(fpsArg || 8), SCALE = +(scaleArg || 1), LENGTH = 30;

const { scan, verify, page } = buildStage();
fs.mkdirSync(out, { recursive: true });
const stage = path.join(out, 'stage.html');
fs.writeFileSync(stage, page);

(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROME });
  const p = await b.newPage({ viewport: { width: 800, height: 450 }, deviceScaleFactor: SCALE });
  await p.goto('file://' + stage); await p.evaluate(() => document.fonts.ready);
  const el = p.locator('#stage');
  const n = LENGTH * FPS;
  for (let i = 0; i < n; i++) {
    await p.evaluate((t) => window.render(t), i / FPS);
    await el.screenshot({ path: path.join(out, `f${String(i).padStart(4, '0')}.png`) });
  }
  await b.close();
  console.log(`${n} frames at ${FPS} fps in ${out}; at once: ${scan.atOnce}; verify: ${verify.ok}`);
})();
