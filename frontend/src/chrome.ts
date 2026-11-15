// Thema en het uitschuifbare paneel op mobiel.
import type { Theme } from './types';
import { T } from './util';

type Preference = 'system' | 'light' | 'dark';
const ORDER: Preference[] = ['system', 'light', 'dark'];
const KEY = 'sr-theme';

function stored(): Preference {
  try {
    const value = localStorage.getItem(KEY);
    return value === 'light' || value === 'dark' ? value : 'system';
  } catch {
    return 'system';
  }
}

export function initTheme(button: HTMLButtonElement, onChange: (theme: Theme) => void): Theme {
  const media = window.matchMedia('(prefers-color-scheme: light)');
  let preference = stored();

  const resolve = (): Theme => (preference === 'system' ? (media.matches ? 'light' : 'dark') : preference);

  function apply(notify: boolean): void {
    const theme = resolve();
    document.documentElement.dataset.theme = theme;
    button.setAttribute('aria-label', `${T('theme.label')}: ${T(`theme.${preference}`)}`);
    button.title = `${T('theme.label')}: ${T(`theme.${preference}`)}`;
    if (notify) onChange(theme);
  }

  button.addEventListener('click', () => {
    preference = ORDER[(ORDER.indexOf(preference) + 1) % ORDER.length] ?? 'system';
    try {
      if (preference === 'system') localStorage.removeItem(KEY);
      else localStorage.setItem(KEY, preference);
    } catch {
      /* zonder opslag geldt de keuze alleen voor deze pagina */
    }
    apply(true);
  });
  media.addEventListener('change', () => {
    if (preference === 'system') apply(true);
  });
  apply(false);
  return resolve();
}

type SheetState = 'peek' | 'half' | 'full';
const STATES: SheetState[] = ['peek', 'half', 'full'];

/** Paneel onderin op mobiel: tikken wisselt de stand, slepen kiest de dichtstbijzijnde stand. */
export function initSheet(sheet: HTMLElement, handle: HTMLElement): { set(state: SheetState): void } {
  let state: SheetState = 'peek';
  let dragStart: { y: number; height: number } | null = null;
  let moved = false;

  function set(next: SheetState): void {
    state = next;
    sheet.dataset.sheet = next;
    sheet.style.removeProperty('height');
    sheet.style.removeProperty('transition');
  }

  handle.addEventListener('pointerdown', (event) => {
    dragStart = { y: event.clientY, height: sheet.getBoundingClientRect().height };
    moved = false;
    handle.setPointerCapture(event.pointerId);
  });
  handle.addEventListener('pointermove', (event) => {
    if (!dragStart) return;
    const delta = dragStart.y - event.clientY;
    if (Math.abs(delta) < 6 && !moved) return;
    moved = true;
    const parent = sheet.parentElement?.getBoundingClientRect().height ?? window.innerHeight;
    sheet.style.transition = 'none';
    sheet.style.height = `${Math.min(parent - 8, Math.max(120, dragStart.height + delta))}px`;
  });
  handle.addEventListener('pointerup', () => {
    if (!dragStart) return;
    dragStart = null;
    if (!moved) return;
    const parent = sheet.parentElement?.getBoundingClientRect().height ?? window.innerHeight;
    const ratio = sheet.getBoundingClientRect().height / parent;
    set(ratio < 0.36 ? 'peek' : ratio < 0.78 ? 'half' : 'full');
  });
  handle.addEventListener('click', () => {
    if (moved) {
      moved = false;
      return;
    }
    set(STATES[(STATES.indexOf(state) + 1) % STATES.length] ?? 'peek');
  });
  set('peek');
  return { set };
}
