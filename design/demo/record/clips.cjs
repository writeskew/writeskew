// Render the 1080p backup clips for the 6 December demo, frame by frame (S5-E-01, storyboard B1-B3).
// usage: node clips.cjs <frames dir> <writeskew-report.html> [fps] [clip,clip,...]
//   then, for each clip: swift mp4.swift <frames dir>/<clip> <fps> design/demo/clips/<clip>.mp4
//
//   b1-race-window  the landing page (site/index.html): buyer B moves into the race window, then
//                   the ten-buyers burst plays. Same page, same code as live.
//   b2-scan         the real scan cast (casts/scan.cast) at real speed, terminal only.
//   b3-report       the real report of that scan: the verdict, where the bug is, the timeline with a
//                   read's line of code, the fix.
//   b2b-verify      the real verify cast at real speed (after the one-line fix).
//
// Every frame is a screenshot taken after setting the state for that time, so a slow machine still
// gives smooth video. CSS animations are paused and moved to the frame's time.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const { buildStage, ROOT } = require('./stage.cjs');

const [out, report, fpsArg, only] = process.argv.slice(2);
const want = (name) => !only || only.split(',').includes(name);
if (!out || !report) {
  console.error('usage: node clips.cjs <frames dir> <writeskew-report.html> [fps]');
  process.exit(2);
}
const FPS = +(fpsArg || 30);
const ease = (u) => (u <= 0 ? 0 : u >= 1 ? 1 : u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2);
const lerp = (a, b, u) => a + (b - a) * ease(u);

async function frames(name, seconds, step, shoot) {
  const dir = path.join(out, name);
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });
  const n = Math.round(seconds * FPS);
  for (let i = 0; i < n; i++) {
    await step(i / FPS);
    await shoot(path.join(dir, `f${String(i).padStart(4, '0')}.png`));
  }
  console.log(`${name}: ${n} frames, ${seconds.toFixed(1)} s`);
}

// Pause every CSS animation on the page and move it to `ms` after it started.
const seekAnimations = (ms) => document.getAnimations().forEach((a) => { a.pause(); a.currentTime = ms; });

async function terminal(browser, name, castName) {
  const { page: html, scan, verify } = buildStage();
  const cast = castName === 'scan' ? scan : verify;
  const file = path.join(out, 'stage.html');
  fs.mkdirSync(out, { recursive: true });
  fs.writeFileSync(file, html);
  const p = await browser.newPage({ viewport: { width: 800, height: 450 }, deviceScaleFactor: 2.4 });
  await p.goto('file://' + file);
  await p.evaluate(() => document.fonts.ready);
  const typing = 2.0;
  const length = typing + 0.4 + cast.duration + 5;
  const el = p.locator('#stage');
  await frames(name, length, (t) => p.evaluate(([c, t, k]) => window.renderLive(c, t, k), [castName, t, typing]), (f) => el.screenshot({ path: f }));
  await p.close();
}

async function raceWindow(browser) {
  const p = await browser.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1.5 });
  await p.goto('file://' + path.join(ROOT, 'site/index.html'));
  await p.evaluate(() => document.fonts.ready);
  const y = (sel) => p.evaluate((s) => { const r = document.querySelector(s).getBoundingClientRect(); return r.top + scrollY; }, sel);
  const raceY = (await y('figure.race')) - 90;
  const crowdY = (await y('figure.crowd')) - 40;
  const setB = (v) => p.evaluate((v) => { const i = document.getElementById('b-arrives'); i.value = String(Math.round(v)); i.dispatchEvent(new Event('input')); }, v);
  let played = null;
  // 0-3 s one at a time (B at +90 ms); 3-7 s B moves into the window (+8 ms); 7-11 s hold;
  // 11-13 s scroll to the ten buyers; 13-21 s the burst plays; 21-24 s hold.
  await frames('b1-race-window', 24, async (t) => {
    if (t < 11) {
      await p.evaluate((v) => scrollTo(0, v), raceY);
      await setB(t < 3 ? 90 : lerp(90, 8, (t - 3) / 4));
    } else {
      await p.evaluate((v) => scrollTo(0, v), lerp(raceY, crowdY, (t - 11) / 2));
      if (t >= 13 && played === null) {
        // The Play button is only shown with reduced motion; the page's own handler restarts the burst.
        await p.evaluate(() => document.querySelector('figure.crowd .play').click());
        played = t;
      }
      await p.evaluate(seekAnimations, played === null ? 0 : (t - played) * 1000);
    }
  }, (f) => p.screenshot({ path: f }));
  await p.close();
}

async function reportWalk(browser) {
  const p = await browser.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1.5 });
  await p.goto('file://' + path.resolve(report));
  await p.evaluate(() => document.fonts.ready);
  const top = (sel) => p.evaluate((s) => { const e = document.querySelector(s); return e ? e.getBoundingClientRect().top + scrollY : null; }, sel);
  const whereY = (await top('.where-head')) - 32;
  const tlY = (await top('figure.timeline')) - 60;
  const fixY = (await top('[id$="-fix"]')) - 60;
  const reads = p.locator('figure.timeline button.ev-text');
  const stops = [[0, 0], [4, 0], [6, whereY], [10, whereY], [12, tlY], [22, tlY], [24, fixY], [29, fixY]];
  const at = (t) => {
    for (let k = 1; k < stops.length; k++) if (t < stops[k][0]) return lerp(stops[k - 1][1], stops[k][1], (t - stops[k - 1][0]) / (stops[k][0] - stops[k - 1][0]));
    return stops.at(-1)[1];
  };
  let hovered = -1;
  await frames('b3-report', 29, async (t) => {
    await p.evaluate((v) => scrollTo(0, v), at(t));
    const want = t >= 14 && t < 18 ? 1 : t >= 18 && t < 22 ? 2 : -1; // buyer B's read, then buyer A's write
    if (want !== hovered) {
      if (want < 0) await p.mouse.move(5, 5);
      else await reads.nth(want).hover();
      hovered = want;
    }
  }, (f) => p.screenshot({ path: f }));
  await p.close();
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME });
  if (want('b1-race-window')) await raceWindow(browser);
  if (want('b2-scan')) await terminal(browser, 'b2-scan', 'scan');
  if (want('b3-report')) await reportWalk(browser);
  if (want('b2b-verify')) await terminal(browser, 'b2b-verify', 'verify');
  await browser.close();
})();
