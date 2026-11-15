// Start van de kaart-app: verbindt de stream, de kaart, de lijst, het zoeken en het detailpaneel.
import { initSheet, initTheme } from './chrome';
import { createList } from './list';
import { createMap, type MapApi } from './map';
import { createPanel } from './panel';
import { createSearch } from './search';
import {
  decodeSnapshot,
  type Config,
  type DelayFilter,
  type RawSnapshot,
  type RouteData,
  type Selection,
  type Snapshot,
  type SortOrder,
  type Station,
} from './types';
import {
  alertFeatures,
  filterCancelled,
  filterTrains,
  hm,
  netFeatures,
  setTexts,
  sortTrains,
  T,
  type Segments,
} from './util';

const $ = <E extends HTMLElement>(id: string): E => {
  const el = document.getElementById(id);
  if (!el) throw new Error(`element #${id} ontbreekt`);
  return el as E;
};

const config = JSON.parse($('sr-config').textContent ?? '{}') as Config;
setTexts(config.texts);

const stations = new Map<string, Station>();
let snapshot: Snapshot | null = config.initial ? decodeSnapshot(config.initial) : null;
let operator = '';
let mode: DelayFilter = 'all';
let order: SortOrder = 'delay';
let selection: Selection = null;
let mapApi: MapApi | null = null;
let lastSnapshotAt = performance.now();
let intervalMs = 10_000;
let lastAnnounce = 0;
let liveSnapshot: Snapshot | null = snapshot;
let segments: Segments | null = null;
let networkOn = false;
// Terugkijken: de gekozen dag en het aantal minuten na middernacht; null betekent live.
let replay: { date: string; m: number } | null = null;
let replayRequest = 0;
let playTimer = 0;
const PLAY_MS = 700; // tussen twee stappen bij afspelen
const PLAY_STEP = 2; // minuten per stap

function timeQuery(): string {
  return replay ? `&date=${replay.date}&m=${replay.m}` : '';
}

const sheet = initSheet($('lijst'), $('sheet-handle'));
const list = createList(
  $<HTMLUListElement>('train-list'),
  $<HTMLButtonElement>('more'),
  stations,
  (nr) => select({ kind: 'train', nr }),
  config.names ?? {},
);
const panel = createPanel($('panel'), $('panel-body'), config.lang, (next) => select(next), timeQuery);
const theme = initTheme($<HTMLButtonElement>('theme-btn'), (next) => mapApi?.setTheme(next));

createSearch($<HTMLInputElement>('q'), $<HTMLUListElement>('q-results'), () => snapshot?.trains ?? [], stations, (next) =>
  select(next),
);

function selectedNr(): number | null {
  return selection?.kind === 'train' ? selection.nr : null;
}

function renderOperators(): void {
  const el = $<HTMLSelectElement>('op-select');
  const ops = [...(snapshot?.ops ?? [])].sort((a, b) => a.localeCompare(b, 'nl'));
  if (operator && !ops.includes(operator)) ops.push(operator);
  const wanted = ['', ...ops];
  const current = [...el.options].map((o) => o.value);
  if (wanted.length === current.length && wanted.every((value, index) => value === current[index])) return;
  el.replaceChildren(
    ...wanted.map((value) => {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = value || `${T('filter.operator')}: ${T('filter.all').toLowerCase()}`;
      return option;
    }),
  );
  el.value = operator;
}

function renderStats(): void {
  if (!snapshot) return;
  const { total, classes, cancelled } = snapshot.stats;
  const delayed = total - (classes[0] ?? 0);
  const share = total > 0 ? Math.round((100 * delayed) / total) : 0;
  $('stat-total').textContent = String(total);
  $('stat-delayed').textContent = `${share}%`;
  $('stat-cancelled').textContent = String(cancelled);
  $('live-time').textContent = hm(snapshot.t);
  // Schermlezers krijgen hooguit één keer per minuut een samenvatting, niet elke momentopname.
  if (performance.now() - lastAnnounce > 60_000) {
    lastAnnounce = performance.now();
    $('stats-sr').textContent = T('stats.status', { n: total, p: share, c: cancelled });
  }
}

function update(newData: boolean): void {
  if (!snapshot) return;
  const trains = filterTrains(snapshot.trains, operator, mode);
  if (newData) mapApi?.setTrains(trains, intervalMs);
  else mapApi?.setTrains(trains, 1);
  mapApi?.setNetwork(networkOn && segments ? netFeatures(snapshot.net, segments) : []);
  mapApi?.setAlerts(replay ? [] : alertFeatures(snapshot.dis, stations));
  const cancelled = mode === 'cancelled' ? filterCancelled(snapshot.cancelled, operator) : null;
  list.render(sortTrains(trains, order), cancelled, selectedNr());
  renderOperators();
  renderStats();
}

function setUrl(): void {
  const url = new URL(location.href);
  url.searchParams.delete('trein');
  url.searchParams.delete('station');
  if (selection?.kind === 'train') url.searchParams.set('trein', String(selection.nr));
  if (selection?.kind === 'station') url.searchParams.set('station', selection.code);
  history.replaceState(null, '', url);
}

async function loadRoute(nr: number): Promise<void> {
  try {
    const response = await fetch(`/api/v1/trains/${nr}?${timeQuery().slice(1)}`);
    if (!response.ok) return;
    const data = (await response.json()) as { route: RouteData };
    if (selectedNr() === nr) mapApi?.setRoute(data.route);
  } catch {
    /* zonder route blijft de marker gewoon zichtbaar */
  }
}

function select(next: Selection): void {
  selection = next;
  panel.show(next);
  mapApi?.setSelected(next);
  mapApi?.setRoute(null);
  setUrl();
  if (next?.kind === 'train') {
    const train = snapshot?.trains.find((t) => t.nr === next.nr);
    if (train) mapApi?.focusOn(train.lat, train.lon, 8.5);
    void loadRoute(next.nr);
  } else if (next?.kind === 'station') {
    const station = stations.get(next.code);
    if (station) mapApi?.focusOn(station.lat, station.lon, 11);
  }
  if (snapshot) list.render(sortTrains(filterTrains(snapshot.trains, operator, mode), order),
    mode === 'cancelled' ? filterCancelled(snapshot.cancelled, operator) : null, selectedNr());
}

// --- bediening ---------------------------------------------------------------

$('panel-close').addEventListener('click', () => select(null));
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && selection && !(event.target instanceof HTMLInputElement)) select(null);
});

$<HTMLSelectElement>('op-select').addEventListener('change', (event) => {
  operator = (event.target as HTMLSelectElement).value;
  list.resetPaging();
  update(false);
});
$<HTMLSelectElement>('sort-select').addEventListener('change', (event) => {
  order = (event.target as HTMLSelectElement).value as SortOrder;
  list.resetPaging();
  update(false);
});
for (const button of document.querySelectorAll<HTMLButtonElement>('[data-filter]')) {
  button.addEventListener('click', () => {
    mode = (button.dataset.filter ?? 'all') as DelayFilter;
    for (const other of document.querySelectorAll<HTMLButtonElement>('[data-filter]')) {
      other.setAttribute('aria-pressed', String(other === button));
    }
    list.resetPaging();
    sheet.set('half');
    update(false);
  });
}
$('zoom-in').addEventListener('click', () => mapApi?.zoomBy(1));
$('zoom-out').addEventListener('click', () => mapApi?.zoomBy(-1));
$('home').addEventListener('click', () => mapApi?.home());
window.addEventListener('resize', () => mapApi?.resize());

// --- live data ---------------------------------------------------------------

function setLive(on: boolean): void {
  if (replay) {
    $('live').dataset.state = 'replay';
    $('live-text').textContent = `${T('replay.title')} ${replay.date}`;
    return;
  }
  $('live').dataset.state = on ? 'on' : 'off';
  $('live-text').textContent = on ? T('live.on') : T('live.off');
}

function connect(): void {
  const stream = new EventSource('/api/v1/stream');
  stream.addEventListener('open', () => setLive(true));
  stream.addEventListener('error', () => setLive(false));
  stream.addEventListener('fleet', (event) => {
    const now = performance.now();
    intervalMs = Math.min(20_000, Math.max(2_000, now - lastSnapshotAt));
    lastSnapshotAt = now;
    liveSnapshot = decodeSnapshot(JSON.parse((event as MessageEvent<string>).data) as RawSnapshot);
    if (replay) return; // tijdens terugkijken blijft de kaart op het gekozen moment staan
    snapshot = liveSnapshot;
    setLive(true);
    update(true);
  });
}

// --- netwerkbeeld en terugkijken ---------------------------------------------

$('net-btn').addEventListener('click', async () => {
  networkOn = !networkOn;
  $('net-btn').setAttribute('aria-pressed', String(networkOn));
  if (networkOn && !segments) {
    try {
      segments = (await (await fetch('/api/v1/segments')).json()) as Segments;
    } catch {
      networkOn = false;
      $('net-btn').setAttribute('aria-pressed', 'false');
    }
  }
  update(false);
});

function clock(minutes: number): string {
  return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`;
}

function setPlaying(on: boolean): void {
  window.clearInterval(playTimer);
  playTimer = 0;
  $('replay-play').setAttribute('aria-label', on ? T('replay.pause') : T('replay.play'));
  $('replay-icon').setAttribute('d', on ? 'M7 5h4v14H7zM14 5h4v14h-4z' : 'M7 5v14l12-7z');
  if (!on) return;
  playTimer = window.setInterval(() => {
    if (!replay || document.hidden) return;
    if (replay.m >= 1439) {
      setPlaying(false);
      return;
    }
    replay.m = Math.min(1439, replay.m + PLAY_STEP);
    void loadReplay(PLAY_MS);
  }, PLAY_MS);
}

async function loadReplay(animateMs: number): Promise<void> {
  if (!replay) return;
  const id = ++replayRequest;
  $<HTMLInputElement>('replay-time').value = String(replay.m);
  $('replay-clock').textContent = clock(replay.m);
  try {
    const response = await fetch(`/api/v1/replay?date=${replay.date}&m=${replay.m}`);
    if (id !== replayRequest || !replay) return; // er is intussen een ander moment gekozen
    if (!response.ok) throw new Error(String(response.status));
    snapshot = decodeSnapshot((await response.json()) as RawSnapshot);
    $('replay-msg').textContent = snapshot.trains.length === 0 && replay.m > 420 ? T('replay.error') : '';
    intervalMs = animateMs;
    setLive(true);
    update(true);
  } catch {
    if (id === replayRequest) $('replay-msg').textContent = T('replay.error');
  }
}

async function startReplay(): Promise<void> {
  const input = $<HTMLInputElement>('replay-date');
  if (!input.min) {
    try {
      const range = (await (await fetch('/api/v1/replay/range')).json()) as {
        min: string | null;
        max: string | null;
        default: string | null;
      };
      if (range.min && range.max) {
        input.min = range.min;
        input.max = range.max;
        input.value = range.default ?? range.max;
      }
    } catch {
      /* zonder bereik kan de datum nog steeds met de hand worden gekozen */
    }
  }
  if (!input.value) return;
  replay = { date: input.value, m: Number($<HTMLInputElement>('replay-time').value) };
  $('replay-bar').hidden = false;
  $('replay-btn').setAttribute('aria-pressed', 'true');
  select(null);
  void loadReplay(1);
}

function stopReplay(): void {
  setPlaying(false);
  replay = null;
  replayRequest++;
  $('replay-bar').hidden = true;
  $('replay-btn').setAttribute('aria-pressed', 'false');
  select(null);
  snapshot = liveSnapshot;
  intervalMs = 1;
  setLive(true);
  update(true);
}

$('replay-btn').addEventListener('click', () => (replay ? stopReplay() : void startReplay()));
$('replay-live').addEventListener('click', stopReplay);
$('replay-bar').addEventListener('submit', (event) => event.preventDefault());
$('replay-play').addEventListener('click', () => setPlaying(playTimer === 0));
$<HTMLInputElement>('replay-date').addEventListener('change', (event) => {
  const value = (event.target as HTMLInputElement).value;
  if (!replay || !value) return;
  replay.date = value;
  select(null);
  void loadReplay(1);
});
$<HTMLInputElement>('replay-time').addEventListener('input', (event) => {
  if (!replay) return;
  replay.m = Number((event.target as HTMLInputElement).value);
  void loadReplay(1);
});

async function loadStations(): Promise<void> {
  const response = await fetch('/api/v1/stations');
  const data = (await response.json()) as { stations: [string, string, number, number][] };
  for (const [code, name, lat, lon] of data.stations) stations.set(code, { code, name, lat, lon });
  mapApi?.setStations([...stations.values()]);
  update(false);
}

async function start(): Promise<void> {
  update(false);
  connect();
  const stationsReady = loadStations().catch(() => undefined);
  mapApi = await createMap(config.maplibre, $('map'), theme, (next) => select(next));
  mapApi.setStations([...stations.values()]);
  update(false);
  await stationsReady;
  const params = new URLSearchParams(location.search);
  const trein = Number(params.get('trein') ?? params.get('train'));
  const station = params.get('station');
  if (Number.isInteger(trein) && trein > 0) select({ kind: 'train', nr: trein });
  else if (station) select({ kind: 'station', code: station.toUpperCase() });
}

void start();
