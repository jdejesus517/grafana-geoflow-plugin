// Screenshots each panel of the 15 Comparison dashboard into compare-shots/ (git-ignored), and
// prints each panel's console errors. Needs the comparison stack running:
//   docker compose -f docker-compose.yaml -f docker-compose.compare.yaml up --build
//   node scripts/compare/screenshot.mjs [panelId ...]
import { chromium } from '@playwright/test';
import { mkdirSync, readFileSync } from 'node:fs';

const base = process.env.GRAFANA_URL ?? 'http://localhost:3000';
const dash = JSON.parse(readFileSync(process.env.DASH ?? 'docker/grafana/provisioning/dashboards/15-comparison.json', 'utf8'));
const wanted = process.argv.slice(2).map(Number);
const panels = dash.panels.filter((p) => p.type !== 'row' && (!wanted.length || wanted.includes(p.id)));
const theme = process.env.THEME ?? 'light';

mkdirSync('compare-shots', { recursive: true });
const browser = await chromium.launch({ args: ['--enable-gpu', '--ignore-gpu-blocklist', '--use-angle=gl'] });
const page = await browser.newPage({ viewport: { width: 1100, height: 800 } });
let errors = [];
page.on('console', (m) => m.type() === 'error' && !/OFREP|assistant|401|ERR_CONNECTION_REFUSED/.test(m.text()) && errors.push(m.text().slice(0, 300)));
page.on('pageerror', (e) => errors.push('pageerror: ' + String(e).slice(0, 300)));

for (const p of panels) {
  errors = [];
  await page.goto(`${base}/d/${dash.uid}/x?viewPanel=panel-${p.id}&theme=${theme}&kiosk`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(Number(process.env.WAIT ?? 6000));
  const file = `compare-shots/${String(p.id).padStart(2, '0')}-${p.title.replace(/[^a-z0-9]+/gi, '-').toLowerCase()}.png`;
  await page.screenshot({ path: file });
  console.log(`${file}${errors.length ? '\n  ' + [...new Set(errors)].slice(0, 6).join('\n  ') : ''}`);
}
await browser.close();
