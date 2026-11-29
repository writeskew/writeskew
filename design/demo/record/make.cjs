// Render the README recording frame by frame (S5-E-01).
// usage: node make.cjs <frames dir> [fps]      then: uv run --with pillow python gif.py <frames dir>
// Inputs, all in this folder or the repo: casts/scan.cast and casts/verify.cast (record.py),
// stills/*.png (stills.cjs), the real app/checkout.py of the planted bookshop, and the fonts block
// of design/report-mock/index.html.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const HERE = __dirname;
const ROOT = path.resolve(HERE, '../../..');
const [out, fpsArg] = process.argv.slice(2);
const FPS = +(fpsArg || 8), LENGTH = 30;

function cast(name) {
  const lines = fs.readFileSync(path.join(HERE, 'casts', name + '.cast'), 'utf8').trim().split('\n');
  const head = JSON.parse(lines[0]);
  const text = lines.slice(1).map((l) => JSON.parse(l)[2]).join('');
  return { typed: head.writeskew.typed, duration: head.writeskew.duration_s, exit: head.writeskew.exit_code, text };
}
const scan = cast('scan'), verify = cast('verify');
const hl = scan.text.match(/One at a time: .*?At once: (\d+) rows?\./);
if (!hl) throw new Error('the scan cast has no "One at a time ... At once" line');
scan.highlight = hl[0]; scan.atOnce = hl[1];
const ok = verify.text.match(/Fix verified \d+ of \d+ bursts/);
if (!ok) throw new Error('the verify cast does not say Fix verified');
verify.ok = ok[0];

const src = fs.readFileSync(path.join(ROOT, 'racebench/apps/bookshop/planted/app/checkout.py'), 'utf8').split('\n');
const LINE = 23, FIRST = 18;
const before = src[LINE - 1];
const after = before.replace('db.get(Book, body.book_id)', 'db.get(Book, body.book_id, with_for_update=True)');
if (before === after) throw new Error('line 23 is not the read the fix changes');
const code = { first: FIRST, line: LINE, before, after, lines: src.slice(FIRST - 1, FIRST + 7) };

const png = (f) => 'data:image/png;base64,' + fs.readFileSync(path.join(HERE, 'stills', f)).toString('base64');
const stills = { timeline: png('timeline.png'), hover: png('timeline-hover.png') };

const mock = fs.readFileSync(path.join(ROOT, 'design/report-mock/index.html'), 'utf8');
const fonts = mock.match(/\/\* fonts: begin \*\/[\s\S]*?\/\* fonts: end \*\//)[0];
// The brand mark, used as it is (design/brand.md: never rebuild it).
const mark = fs.readFileSync(path.join(ROOT, 'design/brand/mark-dark.svg'), 'utf8').replace(/<\?xml[^>]*>\s*/, '').replace('<svg', '<svg aria-hidden="true"');
let page = fs.readFileSync(path.join(HERE, 'player.html'), 'utf8').replace('/* FONTS */', fonts).replace('<!-- MARK -->', mark);
page = page.replace('<script>', '<script>const DATA = ' + JSON.stringify({ scan, verify, stills, code }) + ';\n');
fs.mkdirSync(out, { recursive: true });
const stage = path.join(out, 'stage.html');
fs.writeFileSync(stage, page);

(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROME });
  const p = await b.newPage({ viewport: { width: 800, height: 450 }, deviceScaleFactor: 1 });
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
