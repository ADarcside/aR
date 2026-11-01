/**
 * Namma Space: shared UI tokens
 * One spacing, radius, colour, type and motion scale for every overlay (HUD, search, cards,
 * minimap, tag panel, POI labels). Each UI module calls ensureTokens() before injecting its own
 * styles; the sheet is added once.
 *
 * Contrast: text tokens are checked against --ns-surface over a bright scene (>= 4.5:1).
 * Motion: every transition uses the --ns-dur-* tokens, which drop to 0 under prefers-reduced-motion.
 */

export const TOKENS_STYLE_ID = 'namma-ui-tokens';

export const TOKENS_CSS = `
  :root {
    /* Type */
    --ns-font: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    --ns-font-display: "Bahnschrift", "Avenir Next Condensed", "Roboto Condensed", "sans-serif-condensed", "Arial Narrow", system-ui, sans-serif;
    --ns-fs-xs: 11px;
    --ns-fs-sm: 12px;
    --ns-fs-md: 13px;
    --ns-fs-lg: 15px;
    --ns-fs-xl: 18px;

    /* Spacing (4 px grid) */
    --ns-space-1: 4px;
    --ns-space-2: 8px;
    --ns-space-3: 12px;
    --ns-space-4: 16px;
    --ns-space-5: 24px;

    /* Radius */
    --ns-radius-sm: 6px;
    --ns-radius-md: 10px;
    --ns-radius-lg: 14px;
    --ns-radius-pill: 999px;

    /* Colour: dark glass over the 3D scene */
    --ns-surface: rgba(10, 17, 32, 0.84);
    --ns-surface-strong: rgba(10, 17, 32, 0.94);
    --ns-surface-raised: rgba(37, 50, 72, 0.92);
    --ns-surface-hover: rgba(255, 255, 255, 0.1);
    --ns-border: rgba(255, 255, 255, 0.14);
    --ns-border-strong: rgba(255, 255, 255, 0.26);
    --ns-text: #f1f5f9;
    --ns-text-strong: #ffffff;
    --ns-on-fill: #ffffff;
    --ns-text-muted: #b4c0d0;
    --ns-text-subtle: #94a3b8;
    --ns-accent: #38bdf8;
    --ns-accent-soft: rgba(56, 189, 248, 0.16);
    --ns-primary: #0369a1;
    --ns-primary-hover: #075985;
    --ns-route: #22d3ee;
    --ns-route-soft: rgba(34, 211, 238, 0.45);
    --ns-danger: #dc2626;
    --ns-danger-hover: #b91c1c;
    --ns-danger-text: #fca5a5;
    --ns-danger-soft: rgba(239, 68, 68, 0.16);
    --ns-danger-soft-hover: rgba(239, 68, 68, 0.3);
    --ns-danger-border: rgba(239, 68, 68, 0.5);
    --ns-warn: #c2410c;
    --ns-warn-soft: rgba(234, 88, 12, 0.16);
    --ns-warn-border: #ea580c;
    --ns-warn-text: #fdba74;
    --ns-row: rgba(37, 50, 72, 0.5);
    --ns-row-hover: rgba(37, 50, 72, 0.85);
    --ns-row-border: rgba(255, 255, 255, 0.08);
    --ns-surface-hover-strong: rgba(255, 255, 255, 0.16);
    --ns-input: rgba(2, 6, 23, 0.6);
    --ns-input-solid: #0f172a;
    --ns-accent-ring: rgba(56, 189, 248, 0.25);
    --ns-scrim: rgba(2, 6, 23, 0.72);
    --ns-focus: #7dd3fc;
    --ns-shadow-sm: 0 2px 8px rgba(0, 0, 0, 0.35);
    --ns-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
    --ns-blur: blur(10px);

    /* Motion */
    --ns-ease-out: cubic-bezier(0.23, 1, 0.32, 1);
    --ns-dur-press: 120ms;
    --ns-dur-fast: 150ms;
    --ns-dur: 200ms;
    --ns-dur-slow: 250ms;

    /* Layout */
    --ns-target: 32px;
    --ns-edge: 16px;
    --ns-hud-top: max(var(--ns-edge), env(safe-area-inset-top));
    --ns-hud-bottom: max(var(--ns-edge), env(safe-area-inset-bottom));
    --ns-hud-left: max(var(--ns-edge), env(safe-area-inset-left));
    --ns-hud-right: max(var(--ns-edge), env(safe-area-inset-right));
  }
  @media (pointer: coarse) {
    :root { --ns-target: 44px; }
  }
  @media (max-width: 640px) {
    :root { --ns-edge: 12px; }
  }
  @media (prefers-reduced-motion: reduce) {
    :root {
      --ns-dur-press: 0ms;
      --ns-dur-fast: 0ms;
      --ns-dur: 0ms;
      --ns-dur-slow: 0ms;
    }
  }

  /* Shared primitives */
  .ns-ui button, .ns-ui input, .ns-ui select { font-family: inherit; touch-action: manipulation; }
  .ns-ui button { -webkit-tap-highlight-color: transparent; }
  .ns-ui :focus-visible {
    outline: 2px solid var(--ns-focus);
    outline-offset: 2px;
  }
  .ns-ui ::selection { background: rgba(56, 189, 248, 0.35); }
  .ns-press {
    transition: transform var(--ns-dur-press) var(--ns-ease-out), background-color var(--ns-dur-fast) ease,
      border-color var(--ns-dur-fast) ease, color var(--ns-dur-fast) ease;
  }
  .ns-press:active { transform: scale(0.97); }
  .ns-num { font-variant-numeric: tabular-nums; }
  .ns-icon { display: block; flex: none; }
  .ns-kbd {
    display: inline-block;
    min-width: 18px;
    padding: 1px 5px;
    border: 1px solid var(--ns-border-strong);
    border-bottom-width: 2px;
    border-radius: 4px;
    font: 600 10px/1.4 var(--ns-font);
    color: var(--ns-text-muted);
    text-align: center;
  }
  @media (pointer: coarse) {
    .ns-kbd { display: none; }
  }

  /* Buttons (help, error, tag mode) */
  .ns-btn {
    min-height: var(--ns-target);
    padding: 0 var(--ns-space-4);
    border-radius: var(--ns-radius-sm);
    border: 1px solid var(--ns-border-strong);
    background: var(--ns-surface-hover);
    color: var(--ns-text);
    font-size: var(--ns-fs-md);
    font-weight: 600;
    cursor: pointer;
  }
  .ns-btn-primary { background: var(--ns-primary); border-color: transparent; color: var(--ns-on-fill); }
  .ns-btn-danger { background: var(--ns-danger); border-color: transparent; color: var(--ns-on-fill); }
  .ns-btn-danger-soft { background: var(--ns-danger-soft); border-color: var(--ns-danger-border); color: var(--ns-danger-text); }
  @media (hover: hover) and (pointer: fine) {
    .ns-btn:hover { background: var(--ns-surface-hover-strong); }
    .ns-btn-primary:hover { background: var(--ns-primary-hover); }
    .ns-btn-danger:hover { background: var(--ns-danger-hover); }
    .ns-btn-danger-soft:hover { background: var(--ns-danger-soft-hover); }
  }

  /* Text inputs and selects: same focus treatment as the search box */
  .ns-input {
    min-height: var(--ns-target);
    width: 100%;
    background: var(--ns-input);
    border: 1px solid var(--ns-border-strong);
    color: var(--ns-text-strong);
    padding: 0 10px;
    border-radius: var(--ns-radius-sm);
    font-size: var(--ns-fs-md);
    outline: none;
    transition: border-color var(--ns-dur-fast) ease, box-shadow var(--ns-dur-fast) ease;
  }
  .ns-input::placeholder { color: var(--ns-text-subtle); }
  .ns-input option { background: var(--ns-input-solid); color: var(--ns-text-strong); }
  .ns-ui .ns-input:focus-visible {
    outline: none;
    border-color: var(--ns-accent);
    box-shadow: 0 0 0 3px var(--ns-accent-ring);
  }
  /* 16 px stops iOS Safari zooming into a focused field */
  @media (max-width: 760px), (pointer: coarse) {
    .ns-input { font-size: 16px; }
  }

  /* Modal dialogs (help, tag form, tag confirm) */
  .ns-scrim {
    position: fixed;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: var(--ns-edge);
    background: var(--ns-scrim);
    pointer-events: auto;
    overscroll-behavior: contain;
    transition: opacity var(--ns-dur) var(--ns-ease-out), display var(--ns-dur) allow-discrete;
    @starting-style { opacity: 0; }
  }
  .ns-scrim.hidden { opacity: 0; transition-duration: var(--ns-dur-fast); }
  .ns-dialog {
    width: 100%;
    max-width: 400px;
    max-height: 100%;
    overflow-y: auto;
    background: var(--ns-surface-strong);
    border: 1px solid var(--ns-border);
    border-radius: var(--ns-radius-lg);
    padding: var(--ns-space-5);
    box-shadow: var(--ns-shadow);
    transition: scale var(--ns-dur) var(--ns-ease-out);
    @starting-style { scale: 0.97; }
  }
  .ns-dialog-title {
    margin: 0 0 var(--ns-space-4);
    font-size: var(--ns-fs-xl);
    font-weight: 700;
    color: var(--ns-text-strong);
    text-wrap: balance;
    overflow-wrap: anywhere;
  }
  .ns-dialog-text {
    margin: calc(-1 * var(--ns-space-2)) 0 var(--ns-space-4);
    font-size: var(--ns-fs-md);
    line-height: 1.45;
    color: var(--ns-text-muted);
  }
  .ns-dialog-actions {
    display: flex;
    gap: var(--ns-space-2);
    margin-top: var(--ns-space-2);
  }
  .ns-dialog-actions .ns-btn { flex: 1; }
`;

/** Keeps Tab and Shift+Tab inside an open dialog. Call from the dialog's keydown handler. */
export function trapTab(container: HTMLElement, e: KeyboardEvent): void {
  if (e.key !== 'Tab') return;
  const focusables = Array.from(
    container.querySelectorAll<HTMLElement>('button, input, select, textarea, [tabindex]:not([tabindex="-1"])')
  ).filter(el => !el.hasAttribute('disabled') && el.offsetParent !== null);
  if (focusables.length === 0) return;
  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
}

/** Injects the shared token sheet once. Safe to call from every UI constructor. */
export function ensureTokens(): void {
  if (typeof document === 'undefined') return;
  if (document.getElementById(TOKENS_STYLE_ID)) return;
  const style = document.createElement('style');
  style.id = TOKENS_STYLE_ID;
  style.textContent = TOKENS_CSS;
  document.head.appendChild(style);
}

/** Inline SVG icons, one 24-unit grid and 2 px stroke, so no emoji or font glyphs stand in for icons. */
const ICON_PATHS: Record<string, string> = {
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
  close: '<path d="M6 6l12 12M18 6 6 18"/>',
  map: '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2z"/><path d="M9 4v14M15 6v14"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6"/><path d="M12 17h.01"/>',
  reset: '<path d="M4 12a8 8 0 1 0 2.3-5.7"/><path d="M4 4v4h4"/>',
  volume: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7"/>',
  mute: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="m17 9 4 6M21 9l-4 6"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="m13 7 4 4"/>',
  target: '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
  walk: '<path d="M5 12h12M13 6l6 6-6 6"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
};

export function icon(name: keyof typeof ICON_PATHS | string, size = 16): string {
  const paths = ICON_PATHS[name] ?? '';
  return `<svg class="ns-icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${paths}</svg>`;
}
