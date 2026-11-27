#!/usr/bin/env python3
"""Writes docker/grafana/provisioning/dashboards/15-comparison.json (branch compare/map-plugins).

Two scenarios, each drawn from the same fixtures by GeoFlow and by the map panels Grafana's catalog
review named as overlapping: Geomap (built in), Orchestra Cities Map, Geomap WMS, Mapgl and the
ESnet Network Map Panel. Each panel is configured as well as its plugin allows; its description
says what it can't show. Run from the repo root:  python3 scripts/compare/build-dashboard.py
"""
import json
from pathlib import Path

DS = {"type": "grafana-postgresql-datasource", "uid": "geoflow-postgis"}
OUT = Path("docker/grafana/provisioning/dashboards/15-comparison.json")

ASSET_VIEW = {"lat": 35.7868, "lon": -78.7823, "zoom": 13.2}
NET_VIEW = {"lat": 35.745, "lon": -78.735, "zoom": 10.4}
# OpenLayers panels (Geomap, Orchestra Cities, Geomap WMS) count zoom in 256 px tiles, MapLibre and
# deck.gl in 512 px tiles: the same framing is one zoom level higher.
OL_ASSET_VIEW = {**ASSET_VIEW, "zoom": ASSET_VIEW["zoom"] + 1}
OL_NET_VIEW = {**NET_VIEW, "zoom": NET_VIEW["zoom"] + 1}

UTIL_THRESHOLDS = {
    "mode": "absolute",
    "steps": [{"color": "green", "value": None}, {"color": "orange", "value": 60}, {"color": "red", "value": 80}],
}
TRUNK_THRESHOLDS = {
    "mode": "absolute",
    "steps": [{"color": "green", "value": None}, {"color": "yellow", "value": 0.5}, {"color": "red", "value": 0.65}],
}


def target(ref, sql):
    return {"datasource": DS, "editorMode": "code", "format": "table", "rawQuery": True, "refId": ref, "rawSql": sql}


def geom_sql(col):
    return f"ST_AsGeoJSON(geom, 6) AS {col}"


def asset_queries(col):
    """Buildings (polygons), cables (lines), patch panels (points), with the geometry as `col`."""
    return [
        target("A", f"SELECT id, name, building_type, floors, {geom_sql(col)}\nFROM geoflow.buildings\nORDER BY id"),
        target("B", f"SELECT id, name, placement, fiber_count, {geom_sql(col)}\nFROM geoflow.fiber_cables\nORDER BY id"),
        target("C", f"SELECT id, name, utilization_pct, {geom_sql(col)}\nFROM geoflow.patch_panels\nORDER BY id"),
    ]


PLACEMENT_MAPPINGS = [
    {
        "type": "value",
        "options": {
            "underground": {"color": "blue", "index": 0, "text": "Underground"},
            "aerial": {"color": "yellow", "index": 1, "text": "Aerial"},
            "mixed": {"color": "purple", "index": 2, "text": "Mixed"},
        },
    }
]

util_override = {
    "matcher": {"id": "byName", "options": "utilization_pct"},
    "properties": [
        {"id": "thresholds", "value": UTIL_THRESHOLDS},
        {"id": "color", "value": {"mode": "thresholds"}},
        {"id": "unit", "value": "percent"},
    ],
}
placement_override = {
    "matcher": {"id": "byName", "options": "placement"},
    "properties": [{"id": "mappings", "value": PLACEMENT_MAPPINGS}],
}

panels = []


def panel(ptype, title, desc, x, y, targets, options, field_config=None, w=8, h=12):
    panels.append(
        {
            "datasource": DS,
            "type": ptype,
            "title": title,
            "description": desc,
            "gridPos": {"h": h, "w": w, "x": x, "y": y},
            "id": len(panels) + 1,
            "targets": targets,
            "options": options,
            "fieldConfig": field_config or {"defaults": {}, "overrides": []},
        }
    )


def row(title, y):
    panels.append({"type": "row", "title": title, "collapsed": False, "gridPos": {"h": 1, "w": 24, "x": 0, "y": y}, "id": len(panels) + 1, "panels": []})


# ---------------------------------------------------------------------------------------------
# Scenario 1: assets. Polygons, lines and points from PostGIS, colored by value.
# ---------------------------------------------------------------------------------------------
row("1. Assets: building polygons, cable lines by placement, patch panels by utilization (one query each)", 0)

panel(
    "jdejesusio-geoflow-panel",
    "GeoFlow",
    "Three queries, three layers. Cables colored by a value mapping on placement, patch panels by utilization thresholds.",
    0, 1,
    asset_queries("geometry"),
    {
        "basemap": {"kind": "osm"},
        "view": {"mode": "fixed", **ASSET_VIEW},
        "tooltip": "hover",
        "legend": {"show": True},
        "layers": [{"id": "A", "name": "Buildings"}, {"id": "B", "name": "Cables"}, {"id": "C", "name": "Patch panels"}],
    },
    {
        "defaults": {"custom": {"pointSize": 12, "lineWidth": 3}},
        "overrides": [
            {"matcher": {"id": "byFrameRefID", "options": "B"}, "properties": [{"id": "custom.colorBy", "value": "placement"}]},
            {"matcher": {"id": "byFrameRefID", "options": "C"}, "properties": [{"id": "custom.colorBy", "value": "utilization_pct"}]},
            placement_override,
            util_override,
        ],
    },
)

# Geomap can't read a geometry column: only points, from lat/lon (or geohash, or a gazetteer).
# Best effort: building centroids and patch panels as markers. Cables can't be drawn.
panel(
    "geomap",
    "Geomap (built in)",
    "Geomap makes points only from query rows (lat/lon, geohash, gazetteer lookup); its GeoJSON layers read a static file URL, not a query. Best effort: building centroids and patch panels as markers. Cables can't be drawn from the query.",
    8, 1,
    [
        target("A", "SELECT id, name, building_type, floors,\n  ST_Y(ST_Centroid(geom)) AS latitude, ST_X(ST_Centroid(geom)) AS longitude\nFROM geoflow.buildings\nORDER BY id"),
        target("C", "SELECT id, name, utilization_pct,\n  ST_Y(ST_Centroid(geom)) AS latitude, ST_X(ST_Centroid(geom)) AS longitude\nFROM geoflow.patch_panels\nORDER BY id"),
    ],
    {
        "basemap": {"type": "osm-standard", "name": "Basemap", "config": {}},
        "view": {"id": "coords", **OL_ASSET_VIEW},
        "controls": {"showZoom": True, "mouseWheelZoom": True, "showAttribution": True},
        "tooltip": {"mode": "details"},
        "layers": [
            {
                "type": "markers",
                "name": "Buildings (centroids)",
                "filterData": {"id": "byRefId", "options": "A"},
                "location": {"mode": "coords", "latitude": "latitude", "longitude": "longitude"},
                "config": {"style": {"color": {"fixed": "#8f8f8f"}, "size": {"fixed": 8}, "symbol": {"mode": "fixed", "fixed": "img/icons/marker/square.svg"}, "opacity": 0.7}, "showLegend": True},
                "tooltip": True,
            },
            {
                "type": "markers",
                "name": "Patch panels",
                "filterData": {"id": "byRefId", "options": "C"},
                "location": {"mode": "coords", "latitude": "latitude", "longitude": "longitude"},
                "config": {"style": {"color": {"field": "utilization_pct", "fixed": "dark-green"}, "size": {"fixed": 7}, "opacity": 0.9}, "showLegend": True},
                "tooltip": True,
            },
        ],
    },
    {"defaults": {}, "overrides": [util_override]},
)


def oc_layer(name, ref, color, query_shape):
    return {
        "type": "markers",
        "name": name,
        "query": query_shape(ref),
        "location": {"mode": "geojson", "geojson": "geojson"},
        "displayProperties": [],
        "titleField": "name",
        "config": {
            "cluster": False,
            "clusterDistance": 20,
            "clusterMinDistance": 0,
            "clusterValue": "size",
            "color": color,
            "enableGradient": False,
            "enableShadow": False,
            "fillOpacity": 0.4,
            "geoJsonStrokeSize": {"fixed": 3, "max": 10, "min": 1},
            "iconSize": 9,
            "pinShape": "marker",
            "shape": "circle",
            "showLegend": True,
            "showPin": False,
            "size": {"fixed": 6, "max": 15, "min": 2},
        },
    }


def oc_options(query_shape, extra_controls=None):
    return {
        "basemap": {"type": "osm-standard", "config": {}},
        "view": {"id": "coords", **OL_ASSET_VIEW},
        "controls": {"mouseWheelZoom": True, "showAttribution": True, "showLayercontrol": True, "showZoom": True, **(extra_controls or {})},
        "layers": [
            oc_layer("Buildings", "A", {"fixed": "#8f8f8f"}, query_shape),
            oc_layer("Cables", "B", {"field": "placement", "fixed": "blue"}, query_shape),
            oc_layer("Patch panels", "C", {"field": "utilization_pct", "fixed": "dark-green"}, query_shape),
        ],
    }


panel(
    "orchestracities-map-panel",
    "Orchestra Cities Map 1.4.4",
    "Fork of Grafana 8's Geomap with a GeoJSON location mode: reads a `geojson` column and draws its geometry. Last release Aug 2022.",
    16, 1,
    asset_queries("geojson"),
    oc_options(lambda ref: ref),
    {"defaults": {}, "overrides": [placement_override, util_override]},
)

panel(
    "felixrelleum-geomapwms-panel",
    "Geomap WMS 2.0.3",
    "Fork of Orchestra Cities Map with WMS basemaps and a spatial filter; same GeoJSON location mode.",
    0, 13,
    asset_queries("geojson"),
    oc_options(lambda ref: {"id": "byRefId", "options": ref}, {"showDataExtentZoom": True, "showSpatialFilter": False, "overviewMap": {"enabled": False}}),
    {"defaults": {}, "overrides": [placement_override, util_override]},
)


def mapgl_style(color, size=2, opacity=0.5):
    return {"style": {"color": color, "opacity": opacity, "size": {"fixed": size, "max": 20, "min": 5}, "textConfig": {"fontSize": 12}}}


def mapgl_assets(title, desc, x, y, queries):
  panel(
    "vaduga-mapgl-panel",
    title,
    desc,
    x, y,
    queries,
    {
        "basemap": {"type": "osm-standard", "name": "Layer 0", "config": {}},
        "view": {"id": "coords", **ASSET_VIEW},
        "controls": {},
        "common": {"isShowLegend": True, "isShowSwitcher": True, "hideDiagnostics": False},
        "dataLayers": [
            {"type": "polygons", "name": "Buildings", "query": {"id": "byRefId", "options": "A"}, "location": {"mode": "auto"}, "locField": "name", "isShowTooltip": True, "config": mapgl_style({"fixed": "#8f8f8f"}, 1, 0.5)},
            {"type": "path", "name": "Cables", "query": {"id": "byRefId", "options": "B"}, "location": {"mode": "auto"}, "locField": "name", "isShowTooltip": True, "config": mapgl_style({"field": "placement", "fixed": "blue"}, 3, 1)},
            {
                "type": "markers",
                "name": "Patch panels",
                "query": {"id": "byRefId", "options": "C"},
                "location": {"mode": "auto"},
                "locField": "name",
                "isShowTooltip": True,
                "config": {"style": {"color": {"field": "utilization_pct", "fixed": "dark-green"}, "opacity": 0.9, "size": {"fixed": 6, "max": 20, "min": 5}, "textConfig": {"fontSize": 12}}},
            },
        ],
    },
    {"defaults": {}, "overrides": [placement_override, util_override]},
  )


mapgl_assets(
    "Mapgl 2.13.1",
    "Same queries as the others. Polygons layer and Path layer read GeoJSON from a query; patch panels as nodes in a Markers and links layer.",
    8, 13,
    asset_queries("geojson"),
)
mapgl_assets(
    "Mapgl 2.13.1 (Multi* split with ST_Dump)",
    "The same, with MultiPolygon, MultiLineString and MultiPoint rows split into single parts in SQL, which the Polygons and Path layers may need.",
    16, 13,
    [
        target("A", "SELECT id, name, building_type, floors, ST_AsGeoJSON((ST_Dump(geom)).geom, 6) AS geojson\nFROM geoflow.buildings\nORDER BY id"),
        target("B", "SELECT id, name, placement, fiber_count, ST_AsGeoJSON((ST_Dump(geom)).geom, 6) AS geojson\nFROM geoflow.fiber_cables\nORDER BY id"),
        target("C", "SELECT id, name, utilization_pct, ST_AsGeoJSON((ST_Dump(geom)).geom, 6) AS geojson\nFROM geoflow.patch_panels\nORDER BY id"),
    ],
)

# ---------------------------------------------------------------------------------------------
# Scenario 2: network. 8 sites, 14 trunks over 6 site pairs (4 between CARY-CORE and RALEIGH-CORE,
# in both directions, of 100 and 10 Gb/s). Lines colored by utilization, sized by capacity.
# ---------------------------------------------------------------------------------------------
row("2. Network: 8 sites, 14 trunks over 6 pairs. Color = utilization, width = capacity", 25)

panel(
    "jdejesusio-geoflow-panel",
    "GeoFlow",
    "Nodes and edges as two queries. One line per site pair: colored by sum(utilization_gbps)/sum(capacity_gbps), as wide as the total capacity. Click a line for its trunks and totals.",
    0, 26,
    [
        target("A", "SELECT site_id AS id, name, kind, ST_AsGeoJSON(geom, 6) AS geometry\nFROM geoflow.sites\nORDER BY site_id"),
        target("B", "SELECT trunk_id, a_site, z_site, medium, capacity_gbps, utilization_gbps,\n  utilization_gbps / capacity_gbps AS utilization\nFROM geoflow.trunks\nORDER BY trunk_id"),
    ],
    {
        "basemap": {"kind": "osm"},
        "view": {"mode": "fixed", **NET_VIEW},
        "tooltip": "hover",
        "legend": {"show": True},
        "layerBinding": {"mode": "perFrame"},
        "layers": [{"id": "A", "name": "Sites", "role": "nodes"}, {"id": "B", "name": "Trunks", "role": "edges"}],
    },
    {
        "defaults": {"custom": {"pointSize": 10, "lineWidth": 3}},
        "overrides": [
            {"matcher": {"id": "byFrameRefID", "options": "B"}, "properties": [{"id": "custom.colorBy", "value": "utilization"}, {"id": "custom.sizeBy", "value": "capacity_gbps"}, {"id": "custom.sizeMin", "value": 2}, {"id": "custom.sizeMax", "value": 10}]},
            {"matcher": {"id": "byName", "options": "capacity_gbps"}, "properties": [{"id": "unit", "value": "Gbits"}, {"id": "custom.edgeAggregates", "value": ["sum", "max"]}]},
            {"matcher": {"id": "byName", "options": "utilization_gbps"}, "properties": [{"id": "unit", "value": "Gbits"}, {"id": "custom.edgeAggregates", "value": ["sum"]}]},
            {
                "matcher": {"id": "byName", "options": "utilization"},
                "properties": [
                    {"id": "unit", "value": "percentunit"},
                    {"id": "decimals", "value": 0},
                    {"id": "custom.ratioNumerator", "value": "utilization_gbps"},
                    {"id": "custom.ratioDenominator", "value": "capacity_gbps"},
                    {"id": "thresholds", "value": TRUNK_THRESHOLDS},
                    {"id": "color", "value": {"mode": "thresholds"}},
                ],
            },
        ],
    },
)

trunk_fc = {
    "defaults": {},
    "overrides": [
        {"matcher": {"id": "byName", "options": "capacity_gbps"}, "properties": [{"id": "unit", "value": "Gbits"}]},
        {"matcher": {"id": "byName", "options": "utilization_gbps"}, "properties": [{"id": "unit", "value": "Gbits"}]},
        {
            "matcher": {"id": "byName", "options": "utilization"},
            "properties": [{"id": "unit", "value": "percentunit"}, {"id": "decimals", "value": 0}, {"id": "thresholds", "value": TRUNK_THRESHOLDS}, {"id": "color", "value": {"mode": "thresholds"}}],
        },
    ],
}

# Geomap's Network layer: node frame needs `id` and a location; edge frame is found by a `source`
# column and needs `source` and `target`, matched to node ids with ===, so both are cast to text.
panel(
    "geomap",
    "Geomap (built in): Network layer",
    "Nodes need lat/lon; edges need columns named exactly id/source/target (ids compared strictly, so cast to text). One line per edge row: the 4 CARY-CORE/RALEIGH-CORE trunks are drawn on top of each other, the last one visible.",
    8, 26,
    [
        target("A", "SELECT site_id::text AS id, name, kind, ST_Y(geom) AS latitude, ST_X(geom) AS longitude\nFROM geoflow.sites\nORDER BY site_id"),
        target("B", "SELECT trunk_id AS id, a_site AS source, z_site AS target, medium, capacity_gbps, utilization_gbps,\n  utilization_gbps / capacity_gbps AS utilization\nFROM geoflow.trunks\nORDER BY trunk_id"),
    ],
    {
        "basemap": {"type": "osm-standard", "name": "Basemap", "config": {}},
        "view": {"id": "coords", **OL_NET_VIEW},
        "controls": {"showZoom": True, "mouseWheelZoom": True, "showAttribution": True},
        "tooltip": {"mode": "details"},
        "layers": [
            {
                "type": "network",
                "name": "Trunks",
                "location": {"mode": "coords", "latitude": "latitude", "longitude": "longitude"},
                "config": {
                    "arrow": 0,
                    "style": {"color": {"fixed": "dark-blue"}, "size": {"fixed": 6}, "opacity": 1},
                    "edgeStyle": {"color": {"field": "utilization", "fixed": "dark-green"}, "size": {"field": "capacity_gbps", "fixed": 3, "min": 2, "max": 10}, "opacity": 1},
                    "showLegend": True,
                },
                "tooltip": True,
            }
        ],
    },
    trunk_fc,
)

# Mapgl: one frame of nodes and links. Node rows first (Vertex A with coordinates), then a row per
# trunk (Vertex A = a end, Vertex B = z end, Edge ID = trunk id so parallel trunks stay separate).
panel(
    "vaduga-mapgl-panel",
    "Mapgl 2.13.1",
    "One frame of node rows and link rows. Edge ID keeps the 4 CARY-CORE/RALEIGH-CORE trunks as separate links; on a map the open-source panel doesn't offset them, and each link's values come from its own row (no totals across a pair).",
    16, 26,
    [
        target(
            "A",
            "SELECT * FROM (\n"
            "  SELECT site_id::text AS vertex_a, NULL::text AS vertex_b, NULL::text AS edge_id, name, kind,\n"
            "    ST_Y(geom) AS latitude, ST_X(geom) AS longitude,\n"
            "    NULL::numeric AS capacity_gbps, NULL::numeric AS utilization_gbps, NULL::numeric AS utilization, 0 AS ord\n"
            "  FROM geoflow.sites\n"
            "  UNION ALL\n"
            "  SELECT t.a_site, t.z_site, t.trunk_id, s.name, s.kind, ST_Y(s.geom), ST_X(s.geom),\n"
            "    t.capacity_gbps, t.utilization_gbps, t.utilization_gbps / t.capacity_gbps, 1\n"
            "  FROM geoflow.trunks t JOIN geoflow.sites s ON s.site_id::text = t.a_site\n"
            ") rows\nORDER BY ord, vertex_a, edge_id",
        )
    ],
    {
        "basemap": {"type": "osm-standard", "name": "Layer 0", "config": {}},
        "view": {"id": "coords", **NET_VIEW},
        "controls": {},
        "common": {"isShowLegend": True, "isShowEdgeLegend": True, "isShowSwitcher": True, "hideDiagnostics": False},
        "dataLayers": [
            {
                "type": "markers",
                "name": "Sites and trunks",
                "query": {"id": "byRefId", "options": "A"},
                "location": {"mode": "coords", "latitude": "latitude", "longitude": "longitude"},
                "locField": "vertex_a",
                "parField": "vertex_b",
                "edgeIdField": "edge_id",
                "isShowTooltip": True,
                "config": {
                    "style": {"color": {"fixed": "dark-blue"}, "opacity": 0.9, "size": {"fixed": 6, "max": 20, "min": 5}, "text": {"field": "name", "fixed": "", "mode": "field"}, "textConfig": {"fontSize": 11}},
                    "edgeStyle": {"arrow": 0, "color": {"field": "utilization", "fixed": "dark-green"}, "opacity": 1, "size": {"field": "capacity_gbps", "fixed": 3, "min": 2, "max": 10}, "textConfig": {"fontSize": 11}},
                },
            }
        ],
    },
    trunk_fc,
)

# ESnet: autodetect builds the topology from rows naming both ends with coordinates; values color
# each direction of an edge. Each row becomes its own edge on the same curve.
esnet_layer = {
    "visible": True,
    "name": "Trunks",
    "color": "grey",
    "edgeWidth": 3,
    "nodeWidth": 5,
    "pathOffset": 1.5,
    "endpointId": "names",
    "legend": True,
    "nodeHighlight": "dark-blue",
    "srcField": "a_name",
    "dstField": "z_name",
    "inboundValueField": "utilization",
    "outboundValueField": "utilization",
    "srcFieldLabel": "From:",
    "dstFieldLabel": "To:",
    "dataFieldLabel": "Utilization:",
    "autodetect": {
        "srcNameColumn": "a_name",
        "srcLatitudeColumn": "a_lat",
        "srcLongitudeColumn": "a_lon",
        "dstNameColumn": "z_name",
        "dstLatitudeColumn": "z_lat",
        "dstLongitudeColumn": "z_lon",
    },
}
panel(
    "esnet-networkmap-panel",
    "ESnet Network Map Panel 3.1.0",
    "Topology autodetected from rows naming both ends with coordinates (its usual mode is topology JSON pasted into the options). Colors by a value per direction; one curve per row, so parallel trunks overlap.",
    0, 38,
    [
        target(
            "A",
            "SELECT t.trunk_id, a.name AS a_name, ST_Y(a.geom) AS a_lat, ST_X(a.geom) AS a_lon,\n"
            "  z.name AS z_name, ST_Y(z.geom) AS z_lat, ST_X(z.geom) AS z_lon,\n"
            "  t.capacity_gbps, t.utilization_gbps, t.utilization_gbps / t.capacity_gbps AS utilization\n"
            "FROM geoflow.trunks t\n"
            "JOIN geoflow.sites a ON a.site_id::text = t.a_site\n"
            "JOIN geoflow.sites z ON z.site_id::text = t.z_site\n"
            "ORDER BY t.trunk_id",
        )
    ],
    {
        "topologySource": "autodetect",
        "layerLimit": 1,
        # The panel reads three layer slots whatever layerLimit says.
        "layers": [esnet_layer, {**esnet_layer, "visible": False, "name": "Layer 2", "autodetect": {}}, {**esnet_layer, "visible": False, "name": "Layer 3", "autodetect": {}}],
        "background": "#EDEDED",
        "tileset": {"geographic": "arcgis"},
        "initialViewStrategy": "static",
        "viewport": {"center": {"lat": NET_VIEW["lat"], "lng": NET_VIEW["lon"]}, "zoom": NET_VIEW["zoom"]},
        "showViewControls": True,
        "enableScrolling": True,
        "enableEditing": False,
        "enableNodeAnimation": False,
        "enableEdgeAnimation": False,
        "showLegend": True,
        "legendPosition": "bottomleft",
        "legendColumnLength": 3,
        "legendDefaultBehavior": "visible",
        "showSidebar": False,
        "zIndexBase": 200,
        "thresholds": [{"color": "green", "value": None}, {"color": "yellow", "value": 0.5}, {"color": "red", "value": 0.65}],
    },
    {"defaults": {"color": {"mode": "thresholds"}, "thresholds": TRUNK_THRESHOLDS, "unit": "percentunit"}, "overrides": []},
)

dashboard = {
    "uid": "geoflow-15-comparison",
    "title": "15 Comparison",
    "description": "GeoFlow beside the map panels named in the catalog review, on the same fixtures. Branch compare/map-plugins only.",
    "tags": ["geoflow", "comparison"],
    "editable": True,
    "schemaVersion": 41,
    "time": {"from": "now-6h", "to": "now"},
    "panels": panels,
}
OUT.write_text(json.dumps(dashboard, indent=2) + "\n")
print(f"wrote {OUT} ({len(panels)} panels)")

# ---------------------------------------------------------------------------------------------
# Scenario 3, its own dashboard so it doesn't slow the others: 100k points, colored by tier.
# scripts/compare/perf.mjs measures each panel alone.
# ---------------------------------------------------------------------------------------------
panels = []
BIG_VIEW = {"lat": 35.77, "lon": -78.82, "zoom": 11}
OL_BIG_VIEW = {**BIG_VIEW, "zoom": BIG_VIEW["zoom"] + 1}
tier_override = {
    "matcher": {"id": "byName", "options": "service_tier"},
    "properties": [
        {
            "id": "mappings",
            "value": [{"type": "value", "options": {"300M": {"color": "blue", "index": 0}, "1G": {"color": "green", "index": 1}, "2G": {"color": "orange", "index": 2}, "5G": {"color": "red", "index": 3}}}],
        }
    ],
}
big_sql = "SELECT id, service_tier, status, {}\nFROM geoflow.service_locations_large\nORDER BY id"
big_latlon = "ST_Y(geom) AS latitude, ST_X(geom) AS longitude"

panel(
    "jdejesusio-geoflow-panel", "GeoFlow", "100k points colored by tier.", 0, 0,
    [target("A", big_sql.format(geom_sql("geometry")))],
    {"basemap": {"kind": "osm"}, "view": {"mode": "fixed", **BIG_VIEW}, "tooltip": "hover", "legend": {"show": True}},
    {"defaults": {"custom": {"pointSize": 4}}, "overrides": [{"matcher": {"id": "byFrameRefID", "options": "A"}, "properties": [{"id": "custom.colorBy", "value": "service_tier"}]}, tier_override]},
    w=12,
)
panel(
    "geomap", "Geomap (built in)", "100k markers from lat/lon colored by tier.", 12, 0,
    [target("A", big_sql.format(big_latlon))],
    {
        "basemap": {"type": "osm-standard", "name": "Basemap", "config": {}},
        "view": {"id": "coords", **OL_BIG_VIEW},
        "controls": {"showZoom": True, "mouseWheelZoom": True},
        "tooltip": {"mode": "details"},
        "layers": [{"type": "markers", "name": "Service locations", "location": {"mode": "coords", "latitude": "latitude", "longitude": "longitude"}, "config": {"style": {"color": {"field": "service_tier", "fixed": "blue"}, "size": {"fixed": 2}, "opacity": 0.8}, "showLegend": True}, "tooltip": True}],
    },
    {"defaults": {}, "overrides": [tier_override]},
    w=12,
)
big_oc = oc_options(lambda ref: ref)
big_oc["view"] = {"id": "coords", **OL_BIG_VIEW}
big_oc["layers"] = [oc_layer("Service locations", "A", {"field": "service_tier", "fixed": "blue"}, lambda ref: ref)]
big_oc["layers"][0]["config"]["size"] = {"fixed": 2, "max": 15, "min": 2}
panel(
    "orchestracities-map-panel", "Orchestra Cities Map 1.4.4", "100k points from a geojson column colored by tier.", 0, 12,
    [target("A", big_sql.format(geom_sql("geojson")))], big_oc, {"defaults": {}, "overrides": [tier_override]}, w=12,
)
panel(
    "vaduga-mapgl-panel", "Mapgl 2.13.1", "100k points as nodes of a Markers and links layer, colored by tier.", 12, 12,
    [target("A", "SELECT id::text AS vertex_a, service_tier, status, " + big_latlon + "\nFROM geoflow.service_locations_large\nORDER BY id")],
    {
        "basemap": {"type": "osm-standard", "name": "Layer 0", "config": {}},
        "view": {"id": "coords", **BIG_VIEW},
        "controls": {},
        "common": {"isShowLegend": True, "isShowSwitcher": True, "hideDiagnostics": False},
        "dataLayers": [
            {
                "type": "markers", "name": "Service locations", "query": {"id": "byRefId", "options": "A"},
                "location": {"mode": "coords", "latitude": "latitude", "longitude": "longitude"}, "locField": "vertex_a", "isShowTooltip": True,
                "config": {"style": {"color": {"field": "service_tier", "fixed": "blue"}, "opacity": 0.8, "size": {"fixed": 2, "max": 20, "min": 2}, "textConfig": {"fontSize": 11}}},
            }
        ],
    },
    {"defaults": {}, "overrides": [tier_override]},
    w=12,
)
big = {**dashboard, "uid": "geoflow-16-comparison-100k", "title": "16 Comparison: 100k points", "description": "100k points in GeoFlow and the panels that can draw them. Branch compare/map-plugins only.", "panels": panels}
OUT16 = OUT.with_name("16-comparison-100k.json")
OUT16.write_text(json.dumps(big, indent=2) + "\n")
print(f"wrote {OUT16} ({len(panels)} panels)")
