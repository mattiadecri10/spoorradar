export interface Train {
  nr: number;
  type: string;
  op: string;
  lat: number;
  lon: number;
  bearing: number;
  delay: number;
  cls: number;
  gps: boolean;
  next: string;
  from: string;
  to: string;
  partial: number;
}

export interface Cancelled {
  nr: number;
  type: string;
  op: string;
  from: string;
  to: string;
  dep: number;
}

export interface Stats {
  total: number;
  classes: number[];
  gps: number;
  cancelled: number;
}

/** Een spoorvak met treinen: de twee stations, de gemiddelde vertraging in seconden en het aantal treinen. */
export type NetLeg = [string, string, number, number];

export interface Disruption {
  id: string;
  title: string;
  body: string;
  severe: boolean;
  stations: string[];
  series: number[];
}

export interface Snapshot {
  t: number;
  ops: string[];
  trains: Train[];
  cancelled: Cancelled[];
  stats: Stats;
  net: NetLeg[];
  dis: Disruption[];
}

/** De momentopname zoals de server hem stuurt: rijen in plaats van objecten, om bytes te sparen. */
export interface RawSnapshot {
  t: number;
  ops: string[];
  trains: unknown[][];
  cancelled: unknown[][];
  stats: Stats;
  net?: NetLeg[];
  dis?: Disruption[];
}

export interface Station {
  code: string;
  name: string;
  lat: number;
  lon: number;
}

export type Selection =
  | { kind: 'train'; nr: number }
  | { kind: 'station'; code: string }
  | { kind: 'alert'; id: string }
  | null;
export type DelayFilter = 'all' | 'delayed' | 'heavy' | 'cancelled';
export type SortOrder = 'delay' | 'nr';
export type Theme = 'light' | 'dark';

export interface RouteData {
  line: [number, number][];
  stops: { code: string; name: string; lat: number; lon: number; cancelled: boolean }[];
}

export interface Config {
  lang: 'nl' | 'en';
  texts: Record<string, string>;
  maplibre: string;
  initial: RawSnapshot | null;
  /** Namen van de stations in de eerste momentopname, voor de eerste weergave van de lijst. */
  names?: Record<string, string>;
}

export function decodeSnapshot(raw: RawSnapshot): Snapshot {
  const ops = raw.ops ?? [];
  return {
    t: raw.t,
    ops,
    stats: raw.stats,
    net: raw.net ?? [],
    dis: raw.dis ?? [],
    trains: (raw.trains ?? []).map((r) => ({
      nr: r[0] as number,
      type: r[1] as string,
      op: ops[r[2] as number] ?? '',
      lat: r[3] as number,
      lon: r[4] as number,
      bearing: r[5] as number,
      delay: r[6] as number,
      cls: r[7] as number,
      gps: r[8] === 1,
      next: r[9] as string,
      from: r[10] as string,
      to: r[11] as string,
      partial: r[12] as number,
    })),
    cancelled: (raw.cancelled ?? []).map((r) => ({
      nr: r[0] as number,
      type: r[1] as string,
      op: ops[r[2] as number] ?? '',
      from: r[3] as string,
      to: r[4] as string,
      dep: r[5] as number,
    })),
  };
}
