// Kaartstijl op de vectortegels van OpenFreeMap (OpenMapTiles-schema).
// Bewust kaal: het spoor valt op, wegen en bebouwing treden terug.
// De kleuren horen bij frontend/styles/tokens.css; houd ze gelijk.
import type { StyleSpecification } from 'maplibre-gl';
import type { Theme } from './types';

export interface MapColors {
  land: string;
  built: string;
  water: string;
  road: string;
  rail: string;
  border: string;
  label: string;
  text: string;
  text2: string;
  accent: string;
  station: string;
  delay: [string, string, string, string];
}

export const COLORS: Record<Theme, MapColors> = {
  dark: {
    land: '#0d1117',
    built: '#121a24',
    water: '#0a1a2b',
    road: '#1a2430',
    rail: '#4a5f76',
    border: '#33414f',
    label: '#8696a8',
    text: '#e8eef4',
    text2: '#a9b6c4',
    accent: '#60a5fa',
    station: '#a9b6c4',
    delay: ['#536b85', '#b45c03', '#f68c36', '#fec7a2'],
  },
  light: {
    land: '#f6f7f9',
    built: '#eceff3',
    water: '#cddff0',
    road: '#e2e7ed',
    rail: '#8593a3',
    border: '#b4bfcb',
    label: '#566475',
    text: '#0f172a',
    text2: '#475569',
    accent: '#2563eb',
    station: '#475569',
    delay: ['#7b95b0', '#f99549', '#c16302', '#7e3f02'],
  },
};

export const NL_BOUNDS: [[number, number], [number, number]] = [
  [3.25, 50.72],
  [7.25, 53.58],
];

const EMPTY = { type: 'FeatureCollection' as const, features: [] };

export interface MapData {
  trains?: GeoJSON.FeatureCollection;
  stations?: GeoJSON.FeatureCollection;
  route?: GeoJSON.FeatureCollection;
  net?: GeoJSON.FeatureCollection;
  alerts?: GeoJSON.FeatureCollection;
}

/** Straal van een treinmarker: groter bij meer vertraging en bij verder inzoomen. */
function radius(scale: number): unknown[] {
  return ['match', ['get', 'cls'], 1, 1.2 * scale, 2, 1.4 * scale, 3, 1.65 * scale, scale];
}

export function buildStyle(theme: Theme, data: MapData = {}): StyleSpecification {
  const c = COLORS[theme];
  const style = {
    version: 8,
    glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
    sources: {
      base: { type: 'vector', url: 'https://tiles.openfreemap.org/planet' },
      stations: { type: 'geojson', data: data.stations ?? EMPTY },
      net: { type: 'geojson', data: data.net ?? EMPTY },
      alerts: { type: 'geojson', data: data.alerts ?? EMPTY },
      route: { type: 'geojson', data: data.route ?? EMPTY },
      trains: { type: 'geojson', data: data.trains ?? EMPTY },
    },
    layers: [
      { id: 'land', type: 'background', paint: { 'background-color': c.land } },
      {
        id: 'built',
        type: 'fill',
        source: 'base',
        'source-layer': 'landuse',
        filter: ['in', ['get', 'class'], ['literal', ['residential', 'industrial', 'commercial']]],
        paint: { 'fill-color': c.built },
      },
      { id: 'water', type: 'fill', source: 'base', 'source-layer': 'water', paint: { 'fill-color': c.water } },
      {
        id: 'waterway',
        type: 'line',
        source: 'base',
        'source-layer': 'waterway',
        minzoom: 9,
        paint: { 'line-color': c.water, 'line-width': 1 },
      },
      {
        id: 'border',
        type: 'line',
        source: 'base',
        'source-layer': 'boundary',
        filter: ['all', ['==', ['get', 'admin_level'], 2], ['!=', ['get', 'maritime'], 1]],
        paint: { 'line-color': c.border, 'line-width': 1, 'line-dasharray': [3, 2] },
      },
      {
        id: 'road',
        type: 'line',
        source: 'base',
        'source-layer': 'transportation',
        minzoom: 7,
        filter: ['in', ['get', 'class'], ['literal', ['motorway', 'trunk', 'primary']]],
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': c.road, 'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.5, 12, 2, 15, 5] },
      },
      {
        id: 'rail',
        type: 'line',
        source: 'base',
        'source-layer': 'transportation',
        filter: ['all', ['==', ['get', 'class'], 'rail'], ['any', ['>=', ['zoom'], 12], ['!', ['has', 'service']]]],
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': c.rail, 'line-width': ['interpolate', ['linear'], ['zoom'], 5, 0.5, 9, 1.1, 13, 2.2] },
      },
      {
        id: 'place',
        type: 'symbol',
        source: 'base',
        'source-layer': 'place',
        filter: [
          'any',
          ['==', ['get', 'class'], 'city'],
          ['all', ['==', ['get', 'class'], 'town'], ['>=', ['zoom'], 8.5]],
          ['all', ['==', ['get', 'class'], 'village'], ['>=', ['zoom'], 11]],
        ],
        layout: {
          'text-field': ['get', 'name'],
          'text-font': ['Noto Sans Regular'],
          'text-size': ['match', ['get', 'class'], 'city', 12.5, 11],
          'text-max-width': 8,
          'symbol-sort-key': ['coalesce', ['get', 'rank'], 20],
        },
        paint: { 'text-color': c.label, 'text-halo-color': c.land, 'text-halo-width': 1.2 },
      },
      {
        // Netwerkbeeld: elk spoorvak met treinen, gekleurd naar de gemiddelde vertraging; het ergste ligt bovenop.
        id: 'net',
        type: 'line',
        source: 'net',
        layout: { 'line-cap': 'round', 'line-join': 'round', 'line-sort-key': ['get', 'cls'] },
        paint: {
          'line-color': ['match', ['get', 'cls'], 1, c.delay[1], 2, c.delay[2], 3, c.delay[3], c.delay[0]],
          'line-width': [
            'interpolate',
            ['linear'],
            ['zoom'],
            6,
            ['match', ['get', 'cls'], 0, 1.5, 3],
            12,
            ['match', ['get', 'cls'], 0, 3, 6],
          ],
          'line-opacity': ['match', ['get', 'cls'], 0, 0.55, 1],
        },
      },
      {
        id: 'route-line',
        type: 'line',
        source: 'route',
        filter: ['==', ['geometry-type'], 'LineString'],
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': c.accent, 'line-width': ['interpolate', ['linear'], ['zoom'], 6, 2, 12, 4], 'line-opacity': 0.9 },
      },
      {
        id: 'station-dot',
        type: 'circle',
        source: 'stations',
        minzoom: 8.5,
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 8.5, 1.6, 12, 3.2],
          'circle-color': c.land,
          'circle-stroke-color': c.station,
          'circle-stroke-width': 1.2,
        },
      },
      {
        id: 'station-label',
        type: 'symbol',
        source: 'stations',
        minzoom: 10.5,
        layout: {
          'text-field': ['get', 'name'],
          'text-font': ['Noto Sans Regular'],
          'text-size': 10.5,
          'text-anchor': 'left',
          'text-offset': [0.7, 0],
          'text-optional': true,
        },
        paint: { 'text-color': c.text2, 'text-halo-color': c.land, 'text-halo-width': 1.2 },
      },
      {
        // Verstoring: open ring met uitroepteken, dus herkenbaar aan de vorm en niet aan kleur.
        id: 'alert',
        type: 'circle',
        source: 'alerts',
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 6, 5, 11, 9],
          'circle-color': c.land,
          'circle-stroke-color': c.text,
          'circle-stroke-width': ['match', ['get', 'severe'], 1, 2.5, 1.5],
          // Rechtsboven het station, zodat de marker niet samenvalt met een trein die daar stilstaat.
          'circle-translate': [11, -11],
        },
      },
      {
        id: 'alert-mark',
        type: 'symbol',
        source: 'alerts',
        layout: {
          'text-field': '!',
          'text-font': ['Noto Sans Bold'],
          'text-size': ['interpolate', ['linear'], ['zoom'], 6, 8, 11, 12],
          'text-allow-overlap': true,
          'text-ignore-placement': true,
        },
        paint: { 'text-color': c.text, 'text-translate': [11, -11] },
      },
      {
        id: 'route-stop',
        type: 'circle',
        source: 'route',
        filter: ['==', ['geometry-type'], 'Point'],
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 6, 2.5, 12, 4.5],
          'circle-color': c.land,
          'circle-stroke-color': c.accent,
          'circle-stroke-width': 2,
        },
      },
      {
        id: 'train-selected',
        type: 'circle',
        source: 'trains',
        filter: ['==', ['get', 'sel'], 1],
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 5, 8, 9, 12, 13, 16],
          'circle-color': 'rgba(0,0,0,0)',
          'circle-stroke-color': c.accent,
          'circle-stroke-width': 2.5,
        },
      },
      {
        id: 'train',
        type: 'circle',
        source: 'trains',
        layout: { 'circle-sort-key': ['get', 'cls'] },
        paint: {
          'circle-color': ['match', ['get', 'cls'], 1, c.delay[1], 2, c.delay[2], 3, c.delay[3], c.delay[0]],
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 5, radius(2.1), 9, radius(4.4), 13, radius(6.8)],
          'circle-stroke-color': c.land,
          'circle-stroke-width': ['interpolate', ['linear'], ['zoom'], 5, 0.6, 9, 1.5],
        },
      },
      {
        id: 'train-delay',
        type: 'symbol',
        source: 'trains',
        minzoom: 7,
        filter: ['>', ['get', 'cls'], 0],
        layout: {
          'text-field': ['get', 'dl'],
          'text-font': ['Noto Sans Bold'],
          'text-size': 11,
          'text-anchor': 'bottom',
          'text-offset': [0, -0.9],
          'symbol-sort-key': ['-', 0, ['get', 'cls']],
        },
        paint: { 'text-color': c.text, 'text-halo-color': c.land, 'text-halo-width': 1.5 },
      },
      {
        id: 'train-label',
        type: 'symbol',
        source: 'trains',
        minzoom: 9.5,
        layout: {
          'text-field': ['get', 'label'],
          'text-font': ['Noto Sans Regular'],
          'text-size': 10.5,
          'text-anchor': 'top',
          'text-offset': [0, 0.9],
          'text-optional': true,
          'symbol-sort-key': ['-', 0, ['get', 'cls']],
        },
        paint: { 'text-color': c.text2, 'text-halo-color': c.land, 'text-halo-width': 1.2 },
      },
    ],
  };
  return style as unknown as StyleSpecification;
}
