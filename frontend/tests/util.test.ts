import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { findStations, findTrains } from '../src/search';
import { decodeSnapshot, type Train } from '../src/types';
import { delayClass, delayMin, esc, filterTrains, fold, sortTrains } from '../src/util';

const train = (nr: number, delay: number, op = 'NS', type = 'IC'): Train => ({
  nr, type, op, lat: 52, lon: 5, bearing: 0, delay, cls: delayClass(delay), gps: true, next: 'UT', from: 'RTD', to: 'UT', partial: 0,
});

describe('vertraging', () => {
  it('gebruikt dezelfde grenzen als de server', () => {
    expect([0, 179, 180, 299, 300, 599, 600].map(delayClass)).toEqual([0, 0, 1, 1, 2, 2, 3]);
  });
  it('rondt minuten naar beneden af en wordt nooit negatief', () => {
    expect([delayMin(-30), delayMin(59), delayMin(60), delayMin(359)]).toEqual([0, 0, 1, 5]);
  });
});

describe('lijst', () => {
  const trains = [train(10, 0), train(20, 700, 'Arriva'), train(30, 200)];
  it('filtert op vervoerder en vertraging', () => {
    expect(filterTrains(trains, 'Arriva', 'all').map((t) => t.nr)).toEqual([20]);
    expect(filterTrains(trains, '', 'delayed').map((t) => t.nr)).toEqual([20, 30]);
    expect(filterTrains(trains, '', 'heavy').map((t) => t.nr)).toEqual([20]);
  });
  it('sorteert zonder de invoer te wijzigen', () => {
    expect(sortTrains(trains, 'delay').map((t) => t.nr)).toEqual([20, 30, 10]);
    expect(trains.map((t) => t.nr)).toEqual([10, 20, 30]);
  });
});

describe('zoeken', () => {
  const stations = [
    { code: 'HT', name: "'s-Hertogenbosch", lat: 0, lon: 0 },
    { code: 'UT', name: 'Utrecht Centraal', lat: 0, lon: 0 },
    { code: 'UTO', name: 'Utrecht Overvecht', lat: 0, lon: 0 },
  ];
  it('vindt stations zonder accenten of apostrof', () => {
    expect(findStations(stations, 's-hert').map((s) => s.code)).toEqual(['HT']);
    expect(findStations(stations, 'ut').map((s) => s.code)).toEqual(['UT', 'UTO']);
    expect(fold('Enschedé')).toBe('enschede');
  });
  it('vindt treinen op nummer en op soort', () => {
    const trains = [train(2835, 0), train(283, 0), train(4000, 0, 'NS', 'SPR')];
    expect(findTrains(trains, '283').map((t) => t.nr)).toEqual([283, 2835]);
    expect(findTrains(trains, 'spr').map((t) => t.nr)).toEqual([4000]);
  });
});

describe('veiligheid en formaat', () => {
  it('ontsnapt HTML', () => {
    expect(esc('<b>"x" & \'y\'')).toBe('&lt;b&gt;&quot;x&quot; &amp; &#39;y&#39;');
  });
  it('zet rijen om naar treinen', () => {
    const snap = decodeSnapshot({
      t: 1, ops: ['NS'], cancelled: [[9, 'IC', 0, 'A', 'B', 5]],
      trains: [[2835, 'IC', 0, 52.1, 5.1, 90, 300, 2, 1, 'UT', 'RTD', 'UT', 0]],
      stats: { total: 1, classes: [0, 0, 1, 0], gps: 1, cancelled: 1 },
    });
    expect(snap.trains[0]).toMatchObject({ nr: 2835, op: 'NS', gps: true, cls: 2 });
    expect(snap.cancelled[0]).toMatchObject({ nr: 9, op: 'NS' });
  });
});

describe('vertragingskleuren', () => {
  // Bewaakt de afspraak uit MASTER.md: één tint, elke stap duidelijk lichter (donker) of donkerder (licht).
  const css = readFileSync(new URL('../styles/tokens.css', import.meta.url), 'utf8');
  const luminance = (hex: string): number => {
    const [r, g, b] = [1, 3, 5].map((i) => {
      const v = parseInt(hex.slice(i, i + 2), 16) / 255;
      return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    }) as [number, number, number];
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ramp = (block: string): number[] =>
    [1, 2, 3].map((i) => luminance(new RegExp(`--delay-${i}: (#[0-9a-f]{6})`).exec(block)?.[1] ?? '#000000'));
  const [dark, light] = css.split(":root[data-theme='light']") as [string, string];
  it('loopt in het donkere thema op in helderheid', () => {
    const [a, b, c] = ramp(dark) as [number, number, number];
    expect(b / a).toBeGreaterThan(1.5);
    expect(c / b).toBeGreaterThan(1.3);
  });
  it('loopt in het lichte thema af in helderheid', () => {
    const [a, b, c] = ramp(light) as [number, number, number];
    expect(a / b).toBeGreaterThan(1.5);
    expect(b / c).toBeGreaterThan(1.5);
  });
});

import { alertFeatures, netFeatures } from '../src/util';

describe('kaartlagen', () => {
  it('tekent een spoorvak in beide richtingen en slaat onbekende over', () => {
    const segments = { 'GD|UT': [[4.7, 52.0], [5.1, 52.1]] as [number, number][] };
    const features = netFeatures([['UT', 'GD', 400, 2], ['GD', 'UT', 0, 1], ['A', 'B', 900, 1]], segments);
    expect(features).toHaveLength(2);
    expect(features[0]?.properties).toMatchObject({ cls: 2, n: 2 });
    expect(features[1]?.properties).toMatchObject({ cls: 0 });
  });

  it('zet één marker per station en laat een ernstige verstoring voorgaan', () => {
    const stations = new Map([['GD', { code: 'GD', name: 'Gouda', lat: 52, lon: 4.7 }]]);
    const base = { title: 't', body: '', series: [] };
    const features = alertFeatures(
      [
        { ...base, id: 'a', severe: false, stations: ['GD', 'XX'] },
        { ...base, id: 'b', severe: true, stations: ['GD'] },
      ],
      stations,
    );
    expect(features).toHaveLength(1);
    expect(features[0]?.properties).toMatchObject({ id: 'b', severe: 1 });
  });
});
