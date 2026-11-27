# GeoFlow and the overlapping map panels

Written 2026-11-27, in response to the catalog review of GeoFlow 1.0.0, which named five plugins as overlapping. Branch `compare/map-plugins` only.

Each plugin was checked two ways: by reading its source at its latest commit, and by drawing the same fixtures side by side in Grafana 13.2.4. To see the panels:

```bash
npm run build
docker compose -f docker-compose.yaml -f docker-compose.compare.yaml up -d --build
# GeoFlow > 15 Comparison (assets and networks), 16 Comparison: 100k points
python3 scripts/compare/build-dashboard.py   # regenerate both dashboards after editing it
node scripts/compare/screenshot.mjs          # one PNG per panel in compare-shots/
node scripts/compare/perf.mjs                # main-thread blocking per panel, 100k points
```

## The plugins

| Plugin | Version tested | Last release | Engine | Notes |
| --- | --- | --- | --- | --- |
| Geomap (built in) | Grafana 13.2.4 | with Grafana | OpenLayers | |
| Orchestra Cities Map | 1.4.4 | Aug 2022 | OpenLayers (fork of Grafana 8's Geomap) | Unmaintained, built with the retired `grafana-toolkit`, uses the removed `field.values.get()` API. Still loads and draws on 13.2.4. |
| Geomap WMS | 2.0.3 | Jun 2026 | OpenLayers (fork of Orchestra Cities) | Maintained. Adds WMS/WMTS basemaps and a spatial filter. Its README says 3.x is needed for Grafana 12.3+, but 3.x isn't in the catalog, and 2.0.3 worked on 13.2.4 here. |
| Mapgl | 2.13.1 | Nov 2026 | deck.gl + MapLibre | Actively developed, with a commercial edition. Mainly a topology panel: node graph and geographic modes, routed multi-hop links. Publishes a [feature boundary](https://github.com/vaduga/mapgl/blob/main/MAPGL_FEATURE_BOUNDARY.md) written for duplicate reviews. |
| ESnet Network Map Panel | 3.1.0 | Dec 2024 | Leaflet | A traffic map for a fixed topology, which is usually JSON pasted into the panel options. An "autodetect" mode builds it from rows instead. |

## Scenario 1: assets from PostGIS

Building polygons, cable lines colored by placement (value mapping), and patch-panel points colored by utilization (thresholds). One query each, with the geometry selected as `ST_AsGeoJSON(geom, 6)`. The fixtures include one MultiPolygon, one MultiLineString and one MultiPoint, as real PostGIS tables do.

| | Draws it | How it went |
| --- | --- | --- |
| GeoFlow | Yes | All three layers, legend correct. |
| Geomap | No | Makes points only from query rows: latitude/longitude, geohash, H3 or a gazetteer lookup. Its GeoJSON and Dynamic GeoJSON layers read a static file URL, and its Spatial transformation also makes only points. Best effort: patch panels as markers, buildings as centroids. Cables can't be drawn from a query. |
| Orchestra Cities | Yes | Draws all three geometry types with the same colors as GeoFlow. Its legend applies the utilization thresholds to `placement` ("< -∞", "80+"). |
| Geomap WMS | Yes | Same as Orchestra Cities, including the legend. |
| Mapgl | Partly | Its Polygons layer throws `@math.gl/web-mercator: assertion failed` on the MultiPolygon row, and its Path layer draws nothing. Splitting Multi* rows with `ST_Dump` in SQL makes both work. Node-style legend lists hex codes (`#FF780A`). |
| ESnet | No | Draws network topologies only. |

**Verdict: drawing PostGIS geometry by value isn't unique to GeoFlow.** Orchestra Cities did it in 2022, and Geomap WMS does it today. Mapgl does it once Multi* rows are split. GeoFlow's differences here are in quality and integration, not capability:

- Grafana's own field config, per query through overrides (value mappings, thresholds, gradients, units, data links), with a correct legend
- a Layers list (name, order, visibility, tooltips off, geometry and id column overrides), and Partition by values for a layer per value
- warnings on the map for skipped rows, out-of-range coordinates and other coordinate systems, and a data summary
- tooltips that follow their feature through refreshes, and refreshes with the same data that cost nothing
- MapLibre vector basemap presets with dark-theme variants
- measured limits ([Sizing](../README.md#sizing)), and the 100k comparison below

## Scenario 2: a network

8 sites and 14 trunks over 6 site pairs. Lines are colored by utilization (thresholds: yellow from 50%, red from 65%) and sized by capacity.

| | Draws it | Parallel edges (several trunks between two sites) | Value of a line |
| --- | --- | --- | --- |
| GeoFlow | Yes, from a node query and an edge query | One line per site pair | Aggregated over its edges: sum, average, min, max or count, or a ratio of sums. Click for the trunks, searchable and sortable, and their totals. |
| Geomap Network layer | Yes. Nodes need lat/lon; columns must be named `id`, `source`, `target`; ids compared with `===`, so integer and text ids must be cast | One line per row, drawn on top of each other | The row drawn last |
| Mapgl | Yes, from one frame of node rows and link rows | With an Edge ID, one link per row. On a map, the open-source edition doesn't offset them (offsets are graph mode only), so they overlap. Without an Edge ID, repeated pairs merge into one link. | The first row's values. Its docs: "Link display properties, metrics, labels, widths, and colors come from the first record that created that edge key." |
| ESnet (autodetect) | Yes, from rows naming both ends with coordinates | Keeps only the first row per `src--dst` (`filterTraffic`) and drops the rest | One value per direction. In my setup the edges stayed grey (traffic coloring didn't apply), which may be my configuration. |

Concrete case: CARY-CORE to APEX has three trunks: 12 of 40 Gb/s, 30 of 40 and 0.9 of 1. Together they carry 42.9 of 81 Gb/s, 53%.

- **GeoFlow** draws one yellow line (53%), as wide as 81 Gb/s. Hovering it shows `utilization: 53%`, `capacity_gbps: sum 81 Gb/s`. Clicking it lists the three trunks.
- **Geomap** and **Mapgl** draw it red. The 1 Gb/s trunk at 90% is the line on top, so the view says the path is congested when it is half full.
- **ESnet** keeps one row per direction and drops the third trunk.

Likewise CARY-CORE to RALEIGH-CORE: four trunks (two 100 G, a 10 G and a 1 G), 142.6 of 211 Gb/s, 68%. GeoFlow draws one red line sized by 211 Gb/s; Geomap and Mapgl stack four lines of different widths.

**Verdict: this is what GeoFlow does that none of the others do.** It draws many records between the same two places as one line, whose color and width come from all of them, with the right arithmetic for ratios: utilization as a sum over a sum, not an average of percentages. It also shows a line's records and their totals. This is the common case in physical networks (fiber bundles, trunk groups, LAGs, parallel circuits), where per-row drawing gives a wrong picture rather than a cluttered one.

Mapgl is the closest. It models richer topology (routed multi-hop links, graph mode, namespaces), but it takes link values from the first row and doesn't aggregate. GeoFlow's network is plain direct links from a node table and an edge table. By Mapgl's own boundary document, that is outside its distinctive feature ("A generic graph panel with direct node-to-node links is not the same feature").

## Scenario 3: 100k points

100,000 service locations colored by tier, one query, on dashboard 16. `scripts/compare/perf.mjs` loads each panel alone and reports the median of 3 runs. *Blocked* is the total of the browser's long tasks (over 50 ms) from page load until 4 s of quiet; *longest* is the longest single freeze. It then pans the map and measures the same.

Measured on the development machine, with the GPU flags from [Sizing](../README.md#sizing). Compare the panels with each other, not with other machines:

| | Load: blocked | Load: longest freeze | Pan: blocked |
| --- | --- | --- | --- |
| GeoFlow | 1.3 s | 0.4 s | 0 |
| Geomap (markers from lat/lon) | 3.6 s | 2.7 s | 0 |
| Orchestra Cities (GeoJSON column) | 73 s | 72 s | 43 s |
| Mapgl (100k nodes) | 150 s | 148 s | 0.3 s |

Two full runs gave the same picture within a few percent. In both, Playwright couldn't take a screenshot of the Orchestra Cities or Mapgl panel within 30 s, even after waiting 15 s to 3 min.

Geomap WMS uses Orchestra Cities' code and wasn't measured separately. Mapgl was given the points as nodes of its topology layer, its only layer for query points with per-row color. That's not its intended use, so its number says more about scale limits of a topology panel than about its point drawing. The pan measurement is a simple scripted drag, and only meaningful at its extremes: Orchestra Cities stays unusable after loading, while the others pan freely.

**Verdict:** at this size, GeoFlow is the only panel among those that read geometry from a query that stays responsive. Geomap is close behind, but only for points.

## Could GeoFlow be a contribution instead?

- **Orchestra Cities:** no. It's been unmaintained since 2022.
- **Geomap WMS:** possible in principle, since it already reads GeoJSON from queries. But it's an OpenLayers fork of an old Geomap, and the network work would be new to it.
- **Mapgl:** its model is one frame, first-row-wins links, Edge IDs and routes, under a maintainer who has published a "copy boundary". Aggregated edges would change its link semantics, not extend them.
- **ESnet:** a different product: fixed topology plus traffic.
- **Geomap (built in)** is the honest candidate for both gaps:
  - a location mode that reads a GeoJSON or WKT column (its matcher already declares a `wkt` field it never uses)
  - aggregation in the Network layer, which today hardcodes column names, matches ids with `===`, and draws one line per row

  Grafana could reasonably prefer that. The arguments against are practical, not technical. It's a core-Grafana contribution on Grafana's review timeline, in OpenLayers rather than MapLibre. GeoFlow's per-query layer model and Grafana-field-config styling would have to fit Geomap's per-layer style editor. And it wouldn't reach users on older Grafana versions.
