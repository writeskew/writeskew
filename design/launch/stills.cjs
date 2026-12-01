// Capture the real report's timeline for the launch images (S5-E-03), large enough for an A3 poster.
// usage: node design/launch/stills.cjs [report.html]   (default: design/launch/src/report-bookshop-2026-11-30.html)
const { chromium } = require("playwright");
const path = require("path");
const HERE = __dirname;
const report = path.resolve(process.argv[2] || path.join(HERE, "src/report-bookshop-2026-11-30.html"));
(async () => {
  const b = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});
  const p = await b.newPage({ viewport: { width: 980, height: 900 }, deviceScaleFactor: 4, colorScheme: "light" });
  await p.goto("file://" + report);
  await p.evaluate(() => document.fonts.ready);
  const fig = p.locator("figure.timeline").first();
  await fig.scrollIntoViewIfNeeded();
  await p.locator("figure.timeline button.ev-text").nth(1).hover(); // buyer B's read shows its line of code
  await fig.screenshot({ path: path.join(HERE, "src/timeline.png") });
  await b.close();
})();
