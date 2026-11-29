// Capture the report stills for the recording from a real report (S5-E-01).
// usage: node stills.cjs <writeskew-report.html> <out dir>
const { chromium } = require('playwright');
const [report, out] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROME });
  const p = await b.newPage({ viewport: { width: 980, height: 900 }, deviceScaleFactor: 1 });
  await p.goto('file://' + report); await p.evaluate(() => document.fonts.ready);
  const fig = p.locator('figure.timeline').first();
  await fig.scrollIntoViewIfNeeded();
  await fig.screenshot({ path: out + '/timeline.png' });
  await p.locator('button.ev-text').nth(1).hover();   // buyer B's read: shows its code line
  await fig.screenshot({ path: out + '/timeline-hover.png' });
  await b.close();
})();
