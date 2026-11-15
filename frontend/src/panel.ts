// Het detailpaneel. De inhoud komt als HTML van de server, uit hetzelfde sjabloon als de trein- en stationspagina.
import type { Selection } from './types';
import { esc, T } from './util';

const REFRESH_MS = 15_000;

export interface PanelView {
  show(selection: Selection): void;
}

export function createPanel(
  panel: HTMLElement,
  body: HTMLElement,
  lang: string,
  onNavigate: (selection: Selection) => void,
  extraQuery: () => string = () => '',
): PanelView {
  let current: Selection = null;
  let timer = 0;
  let request = 0;
  let tab = 'dep';

  function url(selection: NonNullable<Selection>): string {
    if (selection.kind === 'alert') return `/partials/disruption/${encodeURIComponent(selection.id)}?lang=${lang}`;
    const path =
      selection.kind === 'train'
        ? `/partials/train/${selection.nr}`
        : `/partials/station/${encodeURIComponent(selection.code)}`;
    return `${path}?lang=${lang}${extraQuery()}`;
  }

  function applyTab(): void {
    for (const button of body.querySelectorAll<HTMLElement>('[data-tab]')) {
      button.setAttribute('aria-pressed', String(button.dataset.tab === tab));
    }
    for (const section of body.querySelectorAll<HTMLElement>('[data-pane]')) {
      section.hidden = section.dataset.pane !== tab;
    }
  }

  async function load(first: boolean): Promise<void> {
    if (!current) return;
    const id = ++request;
    if (first) body.innerHTML = `<p class="muted">${esc(T('panel.loading'))}</p>`;
    try {
      const response = await fetch(url(current), { headers: { Accept: 'text/html' } });
      if (id !== request) return; // er is intussen iets anders gekozen
      if (!response.ok && response.status !== 404) throw new Error(String(response.status));
      const scroll = body.scrollTop;
      body.innerHTML = await response.text();
      applyTab();
      body.scrollTop = first ? 0 : scroll;
    } catch {
      if (id === request && first) body.innerHTML = `<p class="muted">${esc(T('panel.error'))}</p>`;
    }
  }

  body.addEventListener('click', (event) => {
    const target = event.target as HTMLElement;
    const tabButton = target.closest<HTMLElement>('[data-tab]');
    if (tabButton?.dataset.tab) {
      tab = tabButton.dataset.tab;
      applyTab();
      return;
    }
    const train = target.closest<HTMLElement>('[data-train]');
    if (train?.dataset.train) {
      onNavigate({ kind: 'train', nr: Number(train.dataset.train) });
      return;
    }
    const station = target.closest<HTMLElement>('[data-station]');
    if (station?.dataset.station) onNavigate({ kind: 'station', code: station.dataset.station });
  });

  return {
    show(selection) {
      window.clearInterval(timer);
      current = selection;
      request++;
      if (!selection) {
        panel.hidden = true;
        body.innerHTML = '';
        return;
      }
      panel.hidden = false;
      void load(true);
      timer = window.setInterval(() => {
        if (!document.hidden) void load(false);
      }, REFRESH_MS);
    },
  };
}
