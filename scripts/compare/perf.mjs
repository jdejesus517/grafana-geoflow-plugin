// Loads each panel of a comparison dashboard alone and reports how long the browser's main thread
// was blocked (sum of long tasks, i.e. tasks over 50 ms) and the longest single task, from page
// load until 4 s with no long task. Then pans the map and reports the same for the pan.
//   node scripts/compare/perf.mjs [dashboard-uid] [runs]
// Uses the GPU flags from the README's Sizing section. Numbers depend on the machine; compare
// panels against each other, not against other machines.
import { chromium } from '@playwright/test';
import { readFileSync, readdirSync } from 'node:fs';

const uid = process.argv[2] ?? 'geoflow-16-comparison-100k';
const runs = Number(process.argv[3] ?? 3);
const dir = 'docker/grafana/provisioning/dashboards';
const dash = readdirSync(dir)
  .filter((f) => f.endsWith('.json'))
  .map((f) => JSON.parse(readFileSync(`${dir}/${f}`, 'utf8')))
  .find((d) => d.uid === uid);
const browser = await chromium.launch({ args: ['--enable-gpu', '--ignore-gpu-blocklist', '--use-angle=gl'] });

async function settle(page, quietMs = 4000, maxMs = 60000) {
  const start = Date.now();
  for (;;) {
    const last = await page.evaluate(() => window.__lt.at(-1)?.end ?? 0);
    const now = await page.evaluate(() => performance.now());
    if (now - last > quietMs || Date.now() - start > maxMs) return;
    await page.waitForTimeout(500);
  }
}
const stats = (tasks) => ({
  blocked: Math.round(tasks.reduce((s, t) => s + t.duration, 0)),
  longest: Math.round(Math.max(0, ...tasks.map((t) => t.duration))),
});

for (const p of dash.panels.filter((p) => p.type !== 'row')) {
  const results = [];
  for (let i = 0; i < runs; i++) {
    const page = await browser.newPage({ viewport: { width: 1100, height: 800 } });
    await page.addInitScript(() => {
      window.__lt = [];
      new PerformanceObserver((l) => l.getEntries().forEach((e) => window.__lt.push({ duration: e.duration, end: e.startTime + e.duration }))).observe({ type: 'longtask', buffered: true });
    });
    await page.goto(`http://localhost:3000/d/${uid}/x?viewPanel=panel-${p.id}&kiosk`, { waitUntil: 'networkidle' });
    await settle(page);
    const load = stats(await page.evaluate(() => window.__lt));
    await page.evaluate(() => (window.__lt = []));
    const box = await page.locator('[data-viz-panel-key], section').first().boundingBox();
    const cx = box.x + box.width / 2;
    const cy = box.y + box.height / 2;
    await page.mouse.move(cx, cy);
    await page.mouse.down();
    for (let s = 1; s <= 20; s++) await page.mouse.move(cx + s * 10, cy + s * 5);
    await page.mouse.up();
    await settle(page, 2000, 20000);
    const pan = stats(await page.evaluate(() => window.__lt));
    results.push({ load, pan });
    await page.close();
  }
  const med = (f) => results.map(f).sort((a, b) => a - b)[Math.floor(results.length / 2)];
  console.log(
    `${p.title.padEnd(30)} load: blocked ${String(med((r) => r.load.blocked)).padStart(6)} ms, longest ${String(med((r) => r.load.longest)).padStart(5)} ms | pan: blocked ${String(med((r) => r.pan.blocked)).padStart(5)} ms, longest ${String(med((r) => r.pan.longest)).padStart(4)} ms`
  );
}
await browser.close();
