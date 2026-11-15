// De kaart: MapLibre, de treinmarkers en hun beweging tussen twee momentopnames.
import type * as ML from 'maplibre-gl';
import { buildStyle, NL_BOUNDS, type MapData } from './mapstyle';
import type { RouteData, Selection, Station, Theme, Train } from './types';
import { delayMin } from './util';

const TICK_MS = 200;
const HIT_PX = 10; // klikgebied rond een marker; groter dan de marker zelf
const SNAP_DEG = 0.06; // grotere sprong dan dit (ruim 4 km): niet animeren maar verplaatsen

interface Point {
  lon: number;
  lat: number;
}

export interface MapApi {
  setTrains(trains: Train[], intervalMs: number): void;
  setStations(stations: Station[]): void;
  setSelected(selection: Selection): void;
  setRoute(route: RouteData | null): void;
  setNetwork(lines: GeoJSON.Feature[]): void;
  setAlerts(points: GeoJSON.Feature[]): void;
  setTheme(theme: Theme): void;
  focusOn(lat: number, lon: number, minZoom: number): void;
  home(): void;
  zoomBy(delta: number): void;
  resize(): void;
}

export async function createMap(
  moduleUrl: string,
  container: HTMLElement,
  theme: Theme,
  onSelect: (selection: Selection) => void,
): Promise<MapApi> {
  const ml = (await import(moduleUrl)) as typeof ML;
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

  let trains: Train[] = [];
  let selectedNr: number | null = null;
  let stationData: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] };
  let routeData: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] };
  let netData: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] };
  let alertData: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] };
  const shown = new Map<number, Point>(); // waar elke marker nu staat
  const from = new Map<number, Point>();
  let animStart = 0;
  let animMs = 10_000;

  const map = new ml.Map({
    container,
    style: buildStyle(theme),
    bounds: NL_BOUNDS,
    fitBoundsOptions: { padding: 24 },
    attributionControl: false,
    dragRotate: false,
    pitchWithRotate: false,
    touchPitch: false,
    minZoom: 5,
    maxZoom: 16,
    maxBounds: [
      [-3, 47.5],
      [14, 57],
    ],
  });
  map.on('error', (event) => console.error('kaart:', event.error?.message ?? event));
  map.touchZoomRotate.disableRotation();
  map.keyboard.disableRotation();
  // De bronvermelding staat vast in de pagina (map.html): zo is hij er direct en hoeft hij niet op de kaart te wachten.

  function collection(progress: number): GeoJSON.FeatureCollection {
    const features: GeoJSON.Feature[] = [];
    for (const t of trains) {
      const start = from.get(t.nr);
      const lon = start ? start.lon + (t.lon - start.lon) * progress : t.lon;
      const lat = start ? start.lat + (t.lat - start.lat) * progress : t.lat;
      shown.set(t.nr, { lon, lat });
      features.push({
        type: 'Feature',
        id: t.nr,
        geometry: { type: 'Point', coordinates: [lon, lat] },
        properties: {
          nr: t.nr,
          cls: t.cls,
          label: `${t.type} ${t.nr}`.trim(),
          dl: t.cls > 0 ? `+${delayMin(t.delay)}` : '',
          sel: t.nr === selectedNr ? 1 : 0,
        },
      });
    }
    return { type: 'FeatureCollection', features };
  }

  function source(id: string): ML.GeoJSONSource | undefined {
    return map.getSource(id) as ML.GeoJSONSource | undefined;
  }

  function draw(progress: number): void {
    source('trains')?.setData(collection(progress));
  }

  function progressNow(): number {
    if (reducedMotion.matches) return 1;
    return Math.min(1, (performance.now() - animStart) / animMs);
  }

  let lastProgress = -1;
  window.setInterval(() => {
    if (document.hidden || !map.isStyleLoaded()) return;
    const progress = progressNow();
    if (progress === lastProgress) return;
    lastProgress = progress;
    draw(progress);
  }, TICK_MS);

  function currentData(): MapData {
    return { trains: collection(progressNow()), stations: stationData, route: routeData, net: netData, alerts: alertData };
  }

  map.on('load', () => draw(progressNow()));

  map.on('click', (event) => {
    const { x, y } = event.point;
    const box: [ML.PointLike, ML.PointLike] = [
      [x - HIT_PX, y - HIT_PX],
      [x + HIT_PX, y + HIT_PX],
    ];
    // Alleen een klik op het uitroepteken zelf opent de verstoring; het station ernaast blijft aanklikbaar.
    const alert = map.queryRenderedFeatures(event.point, { layers: ['alert'] })[0];
    if (alert?.properties?.id) {
      onSelect({ kind: 'alert', id: String(alert.properties.id) });
      return;
    }
    const hit = map.queryRenderedFeatures(box, { layers: ['train'] });
    if (hit.length > 0) {
      // De zwaarst vertraagde trein ligt bovenop; die kiezen we bij overlap.
      hit.sort((a, b) => Number(b.properties?.cls ?? 0) - Number(a.properties?.cls ?? 0));
      onSelect({ kind: 'train', nr: Number(hit[0]?.properties?.nr) });
      return;
    }
    const station = map.queryRenderedFeatures(box, { layers: ['station-dot', 'route-stop'] })[0];
    if (station?.properties?.code) onSelect({ kind: 'station', code: String(station.properties.code) });
  });

  map.on('mousemove', (event) => {
    const { x, y } = event.point;
    const hit = map.queryRenderedFeatures(
      [
        [x - 4, y - 4],
        [x + 4, y + 4],
      ],
      { layers: ['train', 'station-dot', 'route-stop', 'alert'] },
    );
    map.getCanvas().style.cursor = hit.length > 0 ? 'pointer' : '';
  });

  return {
    setTrains(next, intervalMs) {
      from.clear();
      const alive = new Set<number>();
      for (const t of next) {
        alive.add(t.nr);
        const at = shown.get(t.nr);
        if (at && Math.abs(at.lon - t.lon) < SNAP_DEG && Math.abs(at.lat - t.lat) < SNAP_DEG) from.set(t.nr, at);
      }
      for (const nr of shown.keys()) if (!alive.has(nr)) shown.delete(nr);
      trains = next;
      animStart = performance.now();
      animMs = Math.max(1000, intervalMs);
      lastProgress = -1;
      if (map.isStyleLoaded()) draw(progressNow());
    },
    setStations(stations) {
      stationData = {
        type: 'FeatureCollection',
        features: stations.map((s) => ({
          type: 'Feature',
          geometry: { type: 'Point', coordinates: [s.lon, s.lat] },
          properties: { code: s.code, name: s.name },
        })),
      };
      source('stations')?.setData(stationData);
    },
    setSelected(selection) {
      selectedNr = selection?.kind === 'train' ? selection.nr : null;
      lastProgress = -1;
      if (map.isStyleLoaded()) draw(progressNow());
    },
    setRoute(route) {
      const features: GeoJSON.Feature[] = [];
      if (route && route.line.length >= 2) {
        features.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: route.line }, properties: {} });
        for (const stop of route.stops) {
          features.push({
            type: 'Feature',
            geometry: { type: 'Point', coordinates: [stop.lon, stop.lat] },
            properties: { code: stop.code, name: stop.name },
          });
        }
      }
      routeData = { type: 'FeatureCollection', features };
      source('route')?.setData(routeData);
    },
    setNetwork(lines) {
      netData = { type: 'FeatureCollection', features: lines };
      source('net')?.setData(netData);
    },
    setAlerts(points) {
      alertData = { type: 'FeatureCollection', features: points };
      source('alerts')?.setData(alertData);
    },
    setTheme(next) {
      map.setStyle(buildStyle(next, currentData()));
    },
    focusOn(lat, lon, minZoom) {
      const zoom = Math.max(map.getZoom(), minZoom);
      // Op een smal scherm ligt het paneel over de onderste helft: zet het punt in het zichtbare bovenste deel.
      const narrow = window.matchMedia('(max-width: 1023px)').matches;
      const height = container.clientHeight;
      const at = map.project([lon, lat]);
      const visible = narrow ? at.y > 70 && at.y < height * 0.4 && at.x > 20 && at.x < container.clientWidth - 20
        : map.getBounds().contains([lon, lat]);
      if (visible && zoom === map.getZoom()) return;
      map.easeTo({
        center: [lon, lat],
        zoom,
        offset: narrow ? [0, -height * 0.25] : [0, 0],
        duration: reducedMotion.matches ? 0 : 600,
      });
    },
    home() {
      map.fitBounds(NL_BOUNDS, { padding: 24, duration: reducedMotion.matches ? 0 : 600 });
    },
    zoomBy(delta) {
      map.easeTo({ zoom: map.getZoom() + delta, duration: reducedMotion.matches ? 0 : 250 });
    },
    resize() {
      map.resize();
    },
  };
}
