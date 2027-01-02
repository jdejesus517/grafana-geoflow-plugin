// Project test entry point: @grafana/plugin-e2e's test, plus tile stubbing for every test.
// Every GeoFlow panel shows a basemap, and OpenStreetMap's tile policy forbids automated
// traffic, so all tile requests are answered with a local PNG and never reach the network.
// The basemap presets' providers (Phase 12) are stubbed the same way: no test needs a key, and
// none counts against a provider's quota.
import { PanelEditPage, test as base, expect } from '@grafana/plugin-e2e';
import type { Locator } from '@playwright/test';
import { join } from 'node:path';
import { INSPECT_EVENT, RENDERED_FEATURES_ATTRIBUTE } from '../../src/panel/testHook';

/** Host for custom-tile tests; it doesn't exist, so a request that escapes the stub fails. */
export const STUB_TILE_HOST = 'tiles.geoflow.test';

const TILE = join(__dirname, 'tile.png');
const TILE_URLS = [
  'https://tile.openstreetmap.org/**',
  `https://${STUB_TILE_HOST}/**`,
  'https://tile.thunderforest.com/**',
];

/** Hosts of the presets' vector styles: each answers with stubStyle, and its tiles, fonts and sprite. */
export const STYLE_HOSTS = ['tiles.openfreemap.org', 'tiles.stadiamaps.com', 'api.maptiler.com'];

/**
 * A small style in place of a provider's: the stub tile, and a label so the map also asks for
 * fonts and a sprite, all on the provider's host, as the real styles are (docs/phase_12.md, step
 * 12.1). Tests check the requests, not how the stub looks.
 */
function stubStyle(host: string) {
  return {
    version: 8,
    sprite: `https://${host}/stub/sprite`,
    glyphs: `https://${host}/stub/fonts/{fontstack}/{range}.pbf`,
    sources: {
      tiles: { type: 'raster', tiles: [`https://${host}/stub/tiles/{z}/{x}/{y}.png`], tileSize: 256 },
      label: { type: 'geojson', data: { type: 'Point', coordinates: [-78.7823, 35.7868] } },
    },
    layers: [
      { id: 'tiles', type: 'raster', source: 'tiles' },
      { id: 'label', type: 'symbol', source: 'label', layout: { 'text-field': 'GeoFlow', 'text-font': ['Stub'] } },
    ],
  };
}

export const test = base.extend<{ tileRequests: string[] }>({
  /** URLs of the tile, style, font and sprite requests the stubs answered, in order. */
  tileRequests: [
    async ({ context }, use) => {
      const requests: string[] = [];
      for (const url of TILE_URLS) {
        await context.route(url, (route) => {
          requests.push(route.request().url());
          return route.fulfill({ path: TILE, contentType: 'image/png' });
        });
      }
      for (const host of STYLE_HOSTS) {
        await context.route(`https://${host}/**`, (route) => {
          const url = new URL(route.request().url());
          requests.push(url.toString());
          if (url.pathname.endsWith('.svg')) {
            // MapTiler's logo.
            return route.fulfill({
              body: '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="20"/>',
              contentType: 'image/svg+xml',
            });
          }
          if (url.pathname.startsWith('/stub/fonts/')) {
            // An empty glyph set is a valid one.
            return route.fulfill({ body: Buffer.alloc(0), contentType: 'application/x-protobuf' });
          }
          if (url.pathname.endsWith('.json') && url.pathname.startsWith('/stub/')) {
            return route.fulfill({ json: {} });
          }
          if (url.pathname.startsWith('/stub/')) {
            return route.fulfill({ path: TILE, contentType: 'image/png' });
          }
          return route.fulfill({ json: stubStyle(host) });
        });
      }
      await use(requests);
    },
    { auto: true },
  ],
});

/**
 * The panel open in the panel editor. `PanelEditPage.panel` matches every panel header on the
 * page, and Grafana nightly can show the whole dashboard for a moment before the editor opens,
 * so using it straight away may find all the dashboard's panels. This waits for the editor's
 * options pane, then for the one panel it edits.
 */
export async function editedPanel(panelEditPage: PanelEditPage): Promise<Locator> {
  await expect(panelEditPage.ctx.page.getByRole('button', { name: 'Search options' })).toBeVisible({
    timeout: 30_000,
  });
  const panel = panelEditPage.panel.locator;
  await expect(panel).toHaveCount(1, { timeout: 30_000 });
  return panel;
}

/**
 * For tests that count features in the panel editor: room for a map that holds all of them. The
 * editor shares the window's height between the panel and its queries, and how much the panel
 * gets differs between Grafana versions (13.4 gives it less than 13.2).
 */
export const EDITOR_VIEWPORT = { width: 1280, height: 1000 };

/**
 * For expect.poll around renderedFeatures: the first count waits for the map to be created. Also
 * for anything that waits for query results, the map's canvas or its tiles, which take longer
 * while other tests run.
 */
export const DRAWN = { timeout: 30_000 };

/**
 * Features the panel's map has drawn in its current view, per layer id (query refId). Uses the
 * panel's test hook (src/panel/testHook.ts): features are pixels on a WebGL canvas, so the DOM
 * can't show them. Scrolls the panel into view, since the map only exists on screen. The map
 * counts once it has finished drawing; until the map exists, the event goes unanswered and the
 * request is sent again. Wrap in expect.poll(..., DRAWN) to wait for the data.
 */
export async function renderedFeatures(panel: Locator): Promise<Record<string, number>> {
  await panel.scrollIntoViewIfNeeded();
  const map = panel.getByTestId('geoflow-map');
  await expect(async () => {
    await map.evaluate((element, event) => element.dispatchEvent(new Event(event)), INSPECT_EVENT);
    await expect(map).toHaveAttribute(RENDERED_FEATURES_ATTRIBUTE, /.+/, { timeout: 5_000 });
  }).toPass({ timeout: 30_000 });
  return JSON.parse((await map.getAttribute(RENDERED_FEATURES_ATTRIBUTE))!);
}

/**
 * The page area to compare in a screenshot of a panel's map: a fixed size around the map's center.
 * The map is anchored at its center, so the area doesn't change when a Grafana version sizes the
 * panel a few pixels differently. The default size also leaves out the map's controls.
 */
export async function mapClip(panel: Locator, { width, height } = { width: 320, height: 300 }) {
  const box = (await panel.locator('canvas.maplibregl-canvas').boundingBox())!;
  return {
    x: Math.round(box.x + box.width / 2 - width / 2),
    y: Math.round(box.y + box.height / 2 - height / 2),
    width,
    height,
  };
}

export { expect };

/** The center and zoom a panel's map opens at, as in the dashboard JSON (`options.view`). */
export interface PanelView {
  lat: number;
  lon: number;
  zoom: number;
}

/**
 * Where a coordinate is on screen in a panel's map, for pointing at known features. Plain Web
 * Mercator at MapLibre's 512 px tile scale, measured from the canvas center, which is the view's
 * center whatever the panel's size. Scrolls the panel into view first, since the map only exists
 * on screen. Only valid while the map is still at `view` (no panning or zooming).
 */
export async function mapPoint(panel: Locator, [lon, lat]: [number, number], view: PanelView) {
  await panel.scrollIntoViewIfNeeded();
  const box = await panel.locator('canvas.maplibregl-canvas').boundingBox();
  if (!box) {
    throw new Error('The panel has no map canvas');
  }
  const project = (lon: number, lat: number) => {
    const size = 512 * 2 ** view.zoom;
    const sin = Math.sin((lat * Math.PI) / 180);
    return [((lon + 180) / 360) * size, (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * size];
  };
  const [x, y] = project(lon, lat);
  const [cx, cy] = project(view.lon, view.lat);
  return { x: box.x + box.width / 2 + x - cx, y: box.y + box.height / 2 + y - cy };
}
