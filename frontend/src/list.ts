// De treinlijst: het toegankelijke alternatief voor de kaart, gesorteerd en gefilterd.
import type { Cancelled, Station, Train } from './types';
import { delayText, esc, hm, T } from './util';

const PAGE = 60;

export interface ListView {
  render(trains: Train[], cancelled: Cancelled[] | null, selectedNr: number | null): void;
  resetPaging(): void;
}

export function createList(
  list: HTMLUListElement,
  more: HTMLButtonElement,
  stations: Map<string, Station>,
  onPick: (nr: number) => void,
  firstNames: Record<string, string> = {},
): ListView {
  let limit = PAGE;
  let last: { trains: Train[]; cancelled: Cancelled[] | null; selectedNr: number | null } | null = null;

  const name = (code: string): string => stations.get(code)?.name ?? firstNames[code] ?? code;

  function trainRow(t: Train, selectedNr: number | null): string {
    const next = t.next ? `${T('list.next')}: ${esc(name(t.next))} · ` : '';
    return (
      `<li><button type="button" class="train-item" data-nr="${t.nr}" aria-current="${t.nr === selectedNr}">` +
      (t.type ? `<span class="badge">${esc(t.type)}</span>` : '') +
      `<span class="nr num">${t.nr}</span>` +
      `<span class="chip" data-cls="${t.cls}">${esc(delayText(t.delay, t.cls))}</span>` +
      `<span class="route">${esc(name(t.from))} → ${esc(name(t.to))}</span>` +
      `<span class="next">${next}${esc(t.op)}</span>` +
      `</button></li>`
    );
  }

  function cancelledRow(c: Cancelled, selectedNr: number | null): string {
    return (
      `<li><button type="button" class="train-item is-cancelled" data-nr="${c.nr}" aria-current="${c.nr === selectedNr}">` +
      (c.type ? `<span class="badge">${esc(c.type)}</span>` : '') +
      `<span class="nr num">${c.nr}</span>` +
      `<span class="chip" data-cls="x">${esc(T('status.cancelled'))}</span>` +
      `<span class="route">${esc(name(c.from))} → ${esc(name(c.to))}</span>` +
      `<span class="next">${hm(c.dep)} · ${esc(c.op)}</span>` +
      `</button></li>`
    );
  }

  function paint(): void {
    if (!last) return;
    const focused = document.activeElement instanceof HTMLElement && list.contains(document.activeElement)
      ? document.activeElement.dataset.nr
      : undefined;
    const { trains, cancelled, selectedNr } = last;
    const total = cancelled ? cancelled.length : trains.length;
    let html: string;
    if (total === 0) {
      html = `<li class="list-empty">${esc(T('list.empty'))}</li>`;
    } else if (cancelled) {
      html = cancelled.slice(0, limit).map((c) => cancelledRow(c, selectedNr)).join('');
    } else {
      html = trains.slice(0, limit).map((t) => trainRow(t, selectedNr)).join('');
    }
    list.innerHTML = html;
    more.hidden = total <= limit;
    if (focused) list.querySelector<HTMLElement>(`[data-nr="${focused}"]`)?.focus({ preventScroll: true });
  }

  list.addEventListener('click', (event) => {
    const button = (event.target as HTMLElement).closest<HTMLElement>('[data-nr]');
    if (button?.dataset.nr) onPick(Number(button.dataset.nr));
  });
  more.addEventListener('click', () => {
    limit += PAGE;
    paint();
  });

  return {
    render(trains, cancelled, selectedNr) {
      last = { trains, cancelled, selectedNr };
      paint();
    },
    resetPaging() {
      limit = PAGE;
      list.scrollTop = 0;
    },
  };
}
