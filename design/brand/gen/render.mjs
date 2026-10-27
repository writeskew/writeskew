// Render brand sheets and assets with the Playwright Chromium that is already installed.
//
//   node design/brand/gen/render.mjs page <in.html> <out.png> <width> [height]
//       Full-page screenshot (or a fixed-size one when height is given). Waits until the
//       page sets document.body.dataset.ready = "1".
//   node design/brand/gen/render.mjs raster <in.svg> <WxH> [ink]
//       Rasterise an SVG to W x H pixels and print the RGBA pixels as JSON (for CLI banners).
//   node design/brand/gen/render.mjs frames <in.svg> <out-prefix> <WxH> <t1,t2,...> [bg] [motion]
//       Pause an animated SVG (SMIL or CSS) at each time (seconds) and save one PNG per frame.
//       motion "reduce" renders as a browser with prefers-reduced-motion would.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');

async function page(input, output, width, height) {
  const browser = await chromium.launch();
  const p = await browser.newPage({ viewport: { width: +width, height: +(height || 120) } });
  p.on('pageerror', (e) => console.error('pageerror:', e.message));
  await p.goto('file://' + resolve(input));
  await p.waitForFunction(() => document.body.dataset.ready === '1', null, { timeout: 30000 });
  await p.screenshot({ path: output, fullPage: !height });
  await browser.close();
}

async function raster(input, size, ink = '#1A1D21') {
  const svg = readFileSync(input, 'utf8').replaceAll('currentColor', ink);
  const browser = await chromium.launch();
  const p = await browser.newPage();
  const [w, h] = size.split('x').map(Number);
  const pixels = await p.evaluate(async ([src, ww, hh]) => {
    const img = new Image();
    img.src = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(src)));
    await img.decode();
    const c = document.createElement('canvas');
    c.width = ww; c.height = hh;
    const ctx = c.getContext('2d');
    ctx.drawImage(img, 0, 0, ww, hh);
    return Array.from(ctx.getImageData(0, 0, ww, hh).data);
  }, [svg, w, h]);
  console.log(JSON.stringify({ w, h, rgba: pixels }));
  await browser.close();
}

async function frames(input, prefix, size, times, bg = '#FFFFFF', motion = 'no-preference') {
  const svg = readFileSync(input, 'utf8');
  const browser = await chromium.launch();
  const [w, h] = size.split('x').map(Number);
  const p = await browser.newPage({ viewport: { width: w, height: h }, reducedMotion: motion });
  await p.setContent(`<body style="margin:0;background:${bg}">` +
    svg.replace('<svg ', `<svg id="m" width="${w}" height="${h}" `) + '</body>');
  for (const [i, t] of times.split(',').entries()) {
    await p.evaluate((tt) => {
      const m = document.getElementById('m');
      m.pauseAnimations(); // SMIL
      m.setCurrentTime(tt);
      for (const a of document.getAnimations()) { // CSS animations
        a.pause();
        a.currentTime = tt * 1000;
      }
    }, +t);
    await p.waitForTimeout(50);
    await p.screenshot({ path: `${prefix}-${i}.png`, clip: { x: 0, y: 0, width: w, height: h } });
  }
  await browser.close();
}

const [mode, ...args] = process.argv.slice(2);
const modes = { page, raster, frames };
if (!modes[mode]) {
  console.error('usage: render.mjs page|raster|frames ...');
  process.exit(2);
}
await modes[mode](...args);
