// Zoeken op treinnummer of stationsnaam, met het toetsenbord te bedienen (combobox-patroon).
import type { Selection, Station, Train } from './types';
import { esc, fold, T } from './util';

const MAX = 6;

interface Option {
  selection: NonNullable<Selection>;
  html: string;
}

export function findStations(stations: Iterable<Station>, query: string, max = MAX): Station[] {
  const q = fold(query);
  if (!q) return [];
  const starts: Station[] = [];
  const contains: Station[] = [];
  for (const s of stations) {
    const name = fold(s.name);
    if (name.startsWith(q) || s.code.toLowerCase() === q) starts.push(s);
    else if (name.includes(q)) contains.push(s);
  }
  return [...starts, ...contains].slice(0, max);
}

export function findTrains(trains: Train[], query: string, max = MAX): Train[] {
  const q = fold(query).replace(/\s+/g, ' ');
  if (!q) return [];
  const digits = /^\d+$/.test(q);
  return trains
    .filter((t) => (digits ? String(t.nr).startsWith(q) : fold(`${t.type} ${t.nr}`).includes(q)))
    .sort((a, b) => a.nr - b.nr)
    .slice(0, max);
}

export function createSearch(
  input: HTMLInputElement,
  results: HTMLUListElement,
  getTrains: () => Train[],
  stations: Map<string, Station>,
  onPick: (selection: Selection) => void,
): void {
  let options: Option[] = [];
  let active = -1;

  function close(): void {
    results.hidden = true;
    results.innerHTML = '';
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
    options = [];
    active = -1;
  }

  function highlight(): void {
    results.querySelectorAll('[role="option"]').forEach((el, index) => {
      el.setAttribute('aria-selected', String(index === active));
      if (index === active) {
        input.setAttribute('aria-activedescendant', el.id);
        el.scrollIntoView({ block: 'nearest' });
      }
    });
  }

  function render(): void {
    const query = input.value;
    const trains = findTrains(getTrains(), query);
    const found = findStations(stations.values(), query);
    options = [];
    let html = '';
    if (trains.length > 0) {
      html += `<li class="group" role="presentation">${esc(T('search.trains'))}</li>`;
      for (const t of trains) {
        const label = `${esc(stations.get(t.from)?.name ?? t.from)} → ${esc(stations.get(t.to)?.name ?? t.to)}`;
        options.push({
          selection: { kind: 'train', nr: t.nr },
          html: `${t.type ? `<span class="badge">${esc(t.type)}</span>` : ''}<span class="num">${t.nr}</span><span class="sub">${label}</span>`,
        });
      }
      html += options.map((o, i) => `<li role="option" id="q-opt-${i}" aria-selected="false">${o.html}</li>`).join('');
    }
    if (found.length > 0) {
      html += `<li class="group" role="presentation">${esc(T('search.stations'))}</li>`;
      for (const s of found) {
        const index = options.length;
        options.push({ selection: { kind: 'station', code: s.code }, html: '' });
        html += `<li role="option" id="q-opt-${index}" aria-selected="false">${esc(s.name)}<span class="sub num">${esc(s.code)}</span></li>`;
      }
    }
    if (options.length === 0) {
      close();
      return;
    }
    results.innerHTML = html;
    results.hidden = false;
    input.setAttribute('aria-expanded', 'true');
    active = 0;
    highlight();
  }

  function pick(index: number): void {
    const option = options[index];
    if (!option) return;
    input.value = '';
    close();
    input.blur();
    onPick(option.selection);
  }

  input.addEventListener('input', render);
  input.addEventListener('focus', () => {
    if (input.value) render();
  });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      if (options.length === 0) return;
      event.preventDefault();
      active = (active + (event.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length;
      highlight();
    } else if (event.key === 'Enter') {
      if (active >= 0) {
        event.preventDefault();
        pick(active);
      }
    } else if (event.key === 'Escape') {
      input.value = '';
      close();
    }
  });
  input.addEventListener('blur', () => window.setTimeout(close, 120));
  results.addEventListener('mousedown', (event) => event.preventDefault());
  results.addEventListener('click', (event) => {
    const option = (event.target as HTMLElement).closest<HTMLElement>('[role="option"]');
    if (option) pick(Number(option.id.replace('q-opt-', '')));
  });

  document.addEventListener('keydown', (event) => {
    const target = event.target as HTMLElement;
    const typing = target instanceof HTMLInputElement || target instanceof HTMLSelectElement || target instanceof HTMLTextAreaElement;
    if (event.key === '/' && !typing && !event.metaKey && !event.ctrlKey) {
      event.preventDefault();
      input.focus();
    }
  });
}
