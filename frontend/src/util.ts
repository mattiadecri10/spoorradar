import type { Cancelled, DelayFilter, Disruption, NetLeg, SortOrder, Station, Train } from './types';

let texts: Record<string, string> = {};

export function setTexts(next: Record<string, string>): void {
  texts = next;
}

/** Vertaalde tekst; `{naam}` wordt vervangen door de meegegeven waarde. */
export function T(key: string, values?: Record<string, string | number>): string {
  let text = texts[key] ?? key;
  if (values) {
    for (const [name, value] of Object.entries(values)) text = text.replaceAll(`{${name}}`, String(value));
  }
  return text;
}

const ESCAPES: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

export function esc(value: string | number): string {
  return String(value).replace(/[&<>"']/g, (ch) => ESCAPES[ch] ?? ch);
}

/** Hele minuten vertraging, naar beneden afgerond en nooit negatief. */
export function delayMin(delaySeconds: number): number {
  return Math.max(0, Math.floor(delaySeconds / 60));
}

/** Grenzen gelijk aan de server: op tijd < 3 min, licht < 5, vertraagd < 10, zwaar. */
export function delayClass(delaySeconds: number): number {
  if (delaySeconds < 180) return 0;
  if (delaySeconds < 300) return 1;
  if (delaySeconds < 600) return 2;
  return 3;
}

export function delayText(delaySeconds: number, cls: number): string {
  return cls === 0 ? T('status.ontime') : `+${delayMin(delaySeconds)} min`;
}

/** Kleine letters zonder accenten, zodat "s-hertogenbosch" en "'s-Hertogenbosch" elkaar vinden. */
export function fold(value: string): string {
  return value
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/['’`]/g, '')
    .toLowerCase()
    .trim();
}

export function filterTrains(trains: Train[], operator: string, mode: DelayFilter): Train[] {
  return trains.filter((t) => {
    if (operator && t.op !== operator) return false;
    if (mode === 'delayed') return t.cls >= 1;
    if (mode === 'heavy') return t.cls === 3;
    return true;
  });
}

export function filterCancelled(rows: Cancelled[], operator: string): Cancelled[] {
  return operator ? rows.filter((r) => r.op === operator) : rows;
}

export function sortTrains(trains: Train[], order: SortOrder): Train[] {
  const out = [...trains];
  if (order === 'delay') out.sort((a, b) => b.delay - a.delay || a.nr - b.nr);
  else out.sort((a, b) => a.nr - b.nr);
  return out;
}

const timeFormat = new Intl.DateTimeFormat('nl-NL', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Amsterdam' });

export function hm(epochSeconds: number): string {
  return timeFormat.format(new Date(epochSeconds * 1000));
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export type Segments = Record<string, [number, number][]>;

/** Lijnen voor het netwerkbeeld: één per spoorvak met treinen, met de vertragingsklasse van het gemiddelde. */
export function netFeatures(net: NetLeg[], segments: Segments): GeoJSON.Feature[] {
  const features: GeoJSON.Feature[] = [];
  for (const [a, b, delay, n] of net) {
    const line = segments[`${a}|${b}`] ?? segments[`${b}|${a}`];
    if (!line || line.length < 2) continue;
    features.push({
      type: 'Feature',
      geometry: { type: 'LineString', coordinates: line },
      properties: { cls: delayClass(delay), delay, n },
    });
  }
  return features;
}

/** Eén marker per station dat door een verstoring wordt geraakt; een ernstige verstoring gaat voor. */
export function alertFeatures(disruptions: Disruption[], stations: Map<string, Station>): GeoJSON.Feature[] {
  const seen = new Map<string, Disruption>();
  for (const item of disruptions) {
    for (const code of item.stations) {
      const current = seen.get(code);
      if (!current || (item.severe && !current.severe)) seen.set(code, item);
    }
  }
  const features: GeoJSON.Feature[] = [];
  for (const [code, item] of seen) {
    const station = stations.get(code);
    if (!station) continue;
    features.push({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [station.lon, station.lat] },
      properties: { id: item.id, severe: item.severe ? 1 : 0, title: item.title },
    });
  }
  return features;
}
