// Script voor de inhoudspagina's: thema, tooltips, sorteerbare tabellen, filter en verversen.
// De pagina's werken ook zonder dit script; het voegt alleen gemak toe.

const THEME_KEY = 'sr-theme';
type Preference = 'system' | 'light' | 'dark';
const ORDER: Preference[] = ['system', 'light', 'dark'];

function initTheme(): void {
  const button = document.getElementById('theme-btn');
  if (!button) return;
  const [label = '', ...names] = (button.dataset.labels ?? '').split('|');
  const media = window.matchMedia('(prefers-color-scheme: light)');
  let preference: Preference = 'system';
  try {
    const stored = localStorage.getItem(THEME_KEY);
    if (stored === 'light' || stored === 'dark') preference = stored;
  } catch {
    /* geen opslag: de keuze geldt alleen voor deze pagina */
  }
  const apply = (): void => {
    const theme = preference === 'system' ? (media.matches ? 'light' : 'dark') : preference;
    document.documentElement.dataset.theme = theme;
    const text = `${label}: ${names[ORDER.indexOf(preference)] ?? preference}`;
    button.setAttribute('aria-label', text);
    button.title = text;
  };
  button.addEventListener('click', () => {
    preference = ORDER[(ORDER.indexOf(preference) + 1) % ORDER.length] ?? 'system';
    try {
      if (preference === 'system') localStorage.removeItem(THEME_KEY);
      else localStorage.setItem(THEME_KEY, preference);
    } catch {
      /* zie hierboven */
    }
    apply();
  });
  media.addEventListener('change', apply);
  apply();
}

function initTooltip(): void {
  const tip = document.getElementById('tip');
  if (!tip) return;
  const show = (target: Element, x: number, y: number): void => {
    tip.textContent = target.getAttribute('data-tip');
    tip.hidden = false;
    const box = tip.getBoundingClientRect();
    tip.style.left = `${Math.max(8, Math.min(window.innerWidth - box.width - 8, x + 12))}px`;
    tip.style.top = `${y + box.height + 28 > window.innerHeight ? y - box.height - 12 : y + 16}px`;
  };
  document.addEventListener('pointermove', (event) => {
    const target = (event.target as Element | null)?.closest?.('[data-tip]');
    if (target) show(target, event.clientX, event.clientY);
    else tip.hidden = true;
  });
  document.addEventListener('focusin', (event) => {
    const target = (event.target as Element | null)?.closest?.('[data-tip]');
    if (!target) return;
    const box = target.getBoundingClientRect();
    show(target, box.left, box.bottom);
  });
  document.addEventListener('focusout', () => {
    tip.hidden = true;
  });
  document.addEventListener('scroll', () => (tip.hidden = true), { passive: true });
}

function cellValue(row: HTMLTableRowElement, index: number): string | number {
  const cell = row.cells[index];
  if (!cell) return '';
  const raw = cell.dataset.v;
  if (raw !== undefined && raw !== '' && !Number.isNaN(Number(raw))) return Number(raw);
  return (cell.textContent ?? '').trim().toLowerCase();
}

function initSortable(root: ParentNode = document): void {
  root.querySelectorAll<HTMLTableElement>('table[data-sortable]').forEach((table) => {
    const body = table.tBodies[0];
    const head = table.tHead?.rows[0];
    if (!body || !head) return;
    Array.from(head.cells).forEach((th, index) => {
      if (th.classList.contains('barcol')) return;
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = th.textContent;
      th.textContent = '';
      th.append(button);
      button.addEventListener('click', () => {
        const current = th.getAttribute('aria-sort');
        const descending = current ? current === 'ascending' : index > 0;
        Array.from(head.cells).forEach((other) => other.removeAttribute('aria-sort'));
        th.setAttribute('aria-sort', descending ? 'descending' : 'ascending');
        const rows = Array.from(body.rows);
        rows.sort((a, b) => {
          const x = cellValue(a, index);
          const y = cellValue(b, index);
          const order = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y));
          return descending ? -order : order;
        });
        body.append(...rows);
      });
    });
  });
}

function initFilter(): void {
  const input = document.getElementById('table-filter') as HTMLInputElement | null;
  const table = input ? document.getElementById(input.dataset.target ?? '') : null;
  if (!input || !(table instanceof HTMLTableElement)) return;
  input.addEventListener('input', () => {
    const needle = input.value.trim().toLowerCase();
    Array.from(table.tBodies[0]?.rows ?? []).forEach((row) => {
      row.hidden = needle !== '' && !(row.cells[0]?.textContent ?? '').toLowerCase().includes(needle);
    });
  });
}

/** Ververst live onderdelen: een hele sectie van deze pagina, of een fragment van de server. */
function initRefresh(): void {
  document.querySelectorAll<HTMLElement>('[data-refresh]').forEach((element, index) => {
    const seconds = Number(element.dataset.refresh) || 60;
    window.setInterval(async () => {
      if (document.hidden) return;
      try {
        const response = await fetch(window.location.href, { headers: { Accept: 'text/html' } });
        if (!response.ok) return;
        const fresh = new DOMParser().parseFromString(await response.text(), 'text/html');
        const next = fresh.querySelectorAll<HTMLElement>('[data-refresh]')[index];
        if (!next) return;
        element.innerHTML = next.innerHTML;
        initSortable(element);
      } catch {
        /* volgende ronde opnieuw */
      }
    }, seconds * 1000);
  });
  document.querySelectorAll<HTMLElement>('[data-refresh-src]').forEach((element) => {
    const seconds = Number(element.dataset.every) || 30;
    let tab = 'dep';
    const applyTab = (): void => {
      element.querySelectorAll<HTMLElement>('[data-tab]').forEach((button) => {
        button.setAttribute('aria-pressed', String(button.dataset.tab === tab));
      });
      element.querySelectorAll<HTMLElement>('[data-pane]').forEach((pane) => {
        pane.hidden = pane.dataset.pane !== tab;
      });
    };
    element.addEventListener('click', (event) => {
      const target = event.target as HTMLElement;
      const tabButton = target.closest<HTMLElement>('[data-tab]');
      if (tabButton?.dataset.tab) {
        tab = tabButton.dataset.tab;
        applyTab();
        return;
      }
      const link = target.closest<HTMLElement>('[data-train], [data-station]');
      const key = link?.dataset.train ?? link?.dataset.station;
      if (key && element.dataset.links) window.location.href = `${element.dataset.links}/${encodeURIComponent(key)}`;
    });
    window.setInterval(async () => {
      if (document.hidden) return;
      try {
        const response = await fetch(element.dataset.refreshSrc ?? '');
        if (!response.ok) return;
        element.innerHTML = await response.text();
        applyTab();
      } catch {
        /* volgende ronde opnieuw */
      }
    }, seconds * 1000);
  });
}

initTheme();
initTooltip();
initSortable();
initFilter();
initRefresh();
