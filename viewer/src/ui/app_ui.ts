/**
 * Namma Space: No-Framework Vanilla DOM UI
 * Follows SPEC.md Section 7:
 * - Progress bar (streaming downloads with percentage fill)
 * - Help overlay (toggleable via H key or button)
 * - Reset button (or R key)
 * - Real FPS counter
 * - Mode indicator (always shows Ghost or Grid)
 * - Error panel mapping codes (E_MANIFEST, E_ASSET, E_WEBGL, E_SPZ) with lite retry
 * - Permanent "DEV SYNTHETIC SCENE" banner when running dev synthetic scene
 *
 * The loading screen is the one Techfest-styled surface (deep navy, sky blue, condensed type,
 * angled panels); everything else uses the shared dark-glass tokens from tokens.ts.
 */

import type { AppUI, ViewerErrorCode } from '../types.js';
import { ensureTokens, icon } from './tokens.js';

/**
 * Returns true when the event target is an interactive text input element or contentEditable.
 * Used to avoid game shortcuts (WASD, F, M, Space, H, etc.) triggering while the user is typing in a search box.
 */
export function isTypingTarget(e: KeyboardEvent): boolean {
  const el = e.target as HTMLElement | null;
  if (!el) return false;
  const tag = el.tagName ? el.tagName.toLowerCase() : '';
  if (tag === 'input' || tag === 'textarea' || tag === 'select') return true;
  if (el.isContentEditable) return true;
  return false;
}

/** Display name and kind for a scene id on the loading screen. Unknown scenes show their id. */
export function roomLabel(sceneId: string): { name: string; kind: string } {
  const known: Record<string, { name: string; kind: string }> = {
    scn_hostelroomac: { name: 'K-720', kind: 'Hostel room' },
  };
  if (known[sceneId]) return known[sceneId];
  if (sceneId === 'dev' || sceneId.startsWith('scn_dev')) return { name: 'Dev room', kind: 'Synthetic test scene' };
  return { name: sceneId.replace(/^scn_/, ''), kind: 'Scene' };
}

/** Loading stage for a progress value, matching the steps main.ts reports. */
export function loadingStage(p: number): string {
  if (p < 0.25) return 'Reading the scene manifest…';
  if (p < 0.9) return 'Downloading the room…';
  if (p < 1) return 'Building the 3D scene…';
  return 'Ready';
}

const DESKTOP_TIPS = ['Press / to search', 'N opens the map', 'Click a label to navigate'];
const TOUCH_TIPS = ['Tap the search bar to find a place', 'Map opens the floor plan', 'Tap a label to navigate'];
const TIP_INTERVAL_MS = 4000;

export interface AppUIOptions {
  container?: HTMLElement;
  isDevScene?: boolean;
  isTagMode?: boolean;
  /** Scene id from ?scene=, shown as the room name on the loading screen */
  sceneId?: string;
  initialMode?: 'Ghost' | 'Grid';
  onReset?: () => void;
  onModeToggle?: () => void;
  /** Walk / Free roam switch (F) */
  onMoveToggle?: () => void;
  initialMoveLabel?: string;
  /** Footstep volume slider (Walk mode): value 0..1 while dragging, and on release */
  initialVolume?: number;
  onVolumeChange?: (v: number) => void;
  onVolumeCommit?: () => void;
  /** Floor-plan minimap toggle (N) */
  onMinimapToggle?: () => void;
}

export class VanillaAppUI implements AppUI {
  private readonly _root: HTMLElement;
  private readonly _progressContainer: HTMLElement;
  private readonly _progressBar: HTMLElement;
  private readonly _progressTrack: HTMLElement;
  private readonly _progressPct: HTMLElement;
  private readonly _progressStage: HTMLElement;
  private readonly _roomName: HTMLElement;
  private readonly _roomKind: HTMLElement;
  private readonly _tipText: HTMLElement;
  private readonly _errorPanel: HTMLElement;
  private readonly _errorCode: HTMLElement;
  private readonly _errorMessage: HTMLElement;
  private readonly _errorActions: HTMLElement;
  private readonly _helpOverlay: HTMLElement;
  private readonly _helpBtn: HTMLButtonElement;
  private readonly _fpsValue: HTMLElement;
  private readonly _modeValue: HTMLElement;
  private readonly _moveValue: HTMLElement;
  private readonly _resetButton: HTMLElement;
  private readonly _moveButton: HTMLElement;
  private readonly _volumeBox: HTMLElement;
  private readonly _volumeIcon: HTMLElement;
  private readonly _volumeSlider: HTMLInputElement;

  private _isHelpVisible = false;
  private _helpReturnFocus: HTMLElement | null = null;
  private _mode: 'Ghost' | 'Grid' = 'Ghost';
  private readonly _onReset?: () => void;
  private readonly _onModeToggle?: () => void;

  private readonly _tips: string[];
  private _tipIndex = 0;
  private _tipTimer: number | null = null;
  private _hideTimer: number | null = null;

  constructor(options: AppUIOptions = {}) {
    this._onReset = options.onReset;
    this._onModeToggle = options.onModeToggle;
    this._mode = options.initialMode ?? 'Ghost';

    const parent = options.container ?? document.body;
    const isTouch = window.matchMedia?.('(pointer: coarse)').matches ?? false;
    this._tips = isTouch ? TOUCH_TIPS : DESKTOP_TIPS;

    this._root = document.createElement('div');
    this._root.id = 'namma-ui-root';
    this._root.className = 'namma-ui-layer ns-ui';

    ensureTokens();
    this._injectStyles();

    // 1. Permanent DEV banner if dev synthetic scene
    if (options.isDevScene) {
      const devBanner = document.createElement('div');
      devBanner.id = 'dev-synthetic-banner';
      devBanner.className = 'dev-banner';
      devBanner.textContent = 'DEV SYNTHETIC SCENE (Synthetic test scene — not a real room reconstruction)';
      this._root.appendChild(devBanner);
      document.documentElement.style.setProperty('--ns-hud-top', 'calc(40px + env(safe-area-inset-top))');
    }

    // 2. Top-Right HUD: status group (FPS, Mode, Move, volume) and action group (Reset, Map, Help)
    const topHud = document.createElement('div');
    topHud.className = 'hud-top-right';

    if (options.isTagMode) {
      const tagBadge = document.createElement('div');
      tagBadge.id = 'tag-mode-badge';
      tagBadge.className = 'hud-tag-badge';
      tagBadge.textContent = 'Tag mode';
      topHud.appendChild(tagBadge);
    }

    const statusGroup = document.createElement('div');
    statusGroup.className = 'hud-group';

    const fpsBadge = document.createElement('div');
    fpsBadge.id = 'fps-counter';
    fpsBadge.className = 'hud-chip fps-badge';
    fpsBadge.innerHTML = '<span class="hud-chip-k">FPS</span><span class="hud-chip-v ns-num">--</span>';
    this._fpsValue = fpsBadge.querySelector('.hud-chip-v') as HTMLElement;
    statusGroup.appendChild(fpsBadge);

    const modeBadge = document.createElement('button');
    modeBadge.id = 'mode-indicator';
    modeBadge.className = 'hud-chip hud-chip-btn ns-press';
    modeBadge.title = 'Click to toggle collision mode (Ghost / Grid)';
    modeBadge.innerHTML = '<span class="hud-chip-k">Mode</span><span class="hud-chip-v"></span>';
    this._modeValue = modeBadge.querySelector('.hud-chip-v') as HTMLElement;
    this._modeValue.textContent = this._mode;
    modeBadge.addEventListener('click', () => {
      this._onModeToggle?.();
    });
    statusGroup.appendChild(modeBadge);

    this._moveButton = document.createElement('button');
    this._moveButton.id = 'move-mode-btn';
    this._moveButton.className = 'hud-chip hud-chip-btn ns-press';
    this._moveButton.title = 'Switch between Walk (fixed height) and Free roam (fly) (F)';
    this._moveButton.innerHTML = '<span class="hud-chip-k">Move</span><span class="hud-chip-v"></span>';
    this._moveValue = this._moveButton.querySelector('.hud-chip-v') as HTMLElement;
    this._moveValue.textContent = options.initialMoveLabel ?? 'Free roam';
    this._moveButton.addEventListener('click', () => {
      this._moveButton.blur(); // Space (jump) must not press it again
      options.onMoveToggle?.();
    });
    statusGroup.appendChild(this._moveButton);

    // Footstep volume (shown in Walk mode only). Keys and clicks on it stay out of the game.
    this._volumeBox = document.createElement('label');
    this._volumeBox.id = 'footstep-volume';
    this._volumeBox.className = 'hud-chip volume-box hidden';
    this._volumeBox.title = 'Footstep volume (M mutes)';
    this._volumeIcon = document.createElement('span');
    this._volumeIcon.className = 'volume-icon';
    this._volumeSlider = document.createElement('input');
    this._volumeSlider.type = 'range';
    this._volumeSlider.min = '0';
    this._volumeSlider.max = '100';
    this._volumeSlider.setAttribute('aria-label', 'Footstep volume');
    this._volumeBox.append(this._volumeIcon, this._volumeSlider);
    for (const type of ['pointerdown', 'keydown', 'keyup'] as const) {
      this._volumeSlider.addEventListener(type, e => e.stopPropagation());
    }
    this._volumeSlider.addEventListener('input', () => {
      const v = Number(this._volumeSlider.value) / 100;
      this._showVolume(v, false);
      options.onVolumeChange?.(v);
    });
    this._volumeSlider.addEventListener('change', () => {
      this._volumeSlider.blur(); // WASD go back to the game
      options.onVolumeCommit?.();
    });
    this._showVolume(options.initialVolume ?? 0.6, false);
    statusGroup.appendChild(this._volumeBox);
    topHud.appendChild(statusGroup);

    const actionGroup = document.createElement('div');
    actionGroup.className = 'hud-group';

    const makeAction = (id: string, iconName: string, label: string, key: string, title: string) => {
      const btn = document.createElement('button');
      btn.id = id;
      btn.className = 'hud-button ns-press';
      btn.title = title;
      btn.setAttribute('aria-label', `${label} (${key})`);
      btn.innerHTML = `${icon(iconName, 16)}<span class="hud-label">${label}</span><kbd class="ns-kbd" aria-hidden="true">${key}</kbd>`;
      actionGroup.appendChild(btn);
      return btn;
    };

    this._resetButton = makeAction('reset-btn', 'reset', 'Reset', 'R', 'Reset camera pose (R)');
    this._resetButton.addEventListener('click', () => {
      this._onReset?.();
    });

    const mapBtn = makeAction('minimap-toggle-btn', 'map', 'Map', 'N', 'Toggle Minimap (N)');
    mapBtn.addEventListener('click', () => {
      mapBtn.blur();
      options.onMinimapToggle?.();
    });

    this._helpBtn = makeAction('help-toggle-btn', 'help', 'Help', 'H', 'Toggle Controls Help (H)');
    this._helpBtn.setAttribute('aria-controls', 'help-overlay');
    this._helpBtn.setAttribute('aria-expanded', 'false');
    this._helpBtn.addEventListener('click', () => this.toggleHelp());

    topHud.appendChild(actionGroup);
    this._root.appendChild(topHud);

    // 3. Loading screen (real download progress, room name, one rotating tip)
    const room = roomLabel(options.sceneId ?? '');
    this._progressContainer = document.createElement('div');
    this._progressContainer.id = 'loading-overlay';
    this._progressContainer.className = 'loading-overlay';
    this._progressContainer.innerHTML = `
      <div class="ld-shapes" aria-hidden="true">
        <span class="ld-slab ld-slab-a"></span>
        <span class="ld-slab ld-slab-b"></span>
        <span class="ld-slab ld-slab-c"></span>
        <svg class="ld-plan" viewBox="0 0 240 240" fill="none">
          <path d="M20 20h200v200H20z" stroke="currentColor" stroke-width="3"/>
          <path d="M20 120h70M150 20v60M150 160v60M90 170h60" stroke="currentColor" stroke-width="3"/>
          <path class="ld-plan-route" d="M52 196 L52 146 L118 146 L118 96 L188 96 L188 52" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
          <circle cx="188" cy="52" r="9" class="ld-plan-goal"/>
          <circle cx="52" cy="196" r="6" class="ld-plan-start"/>
        </svg>
      </div>
      <div class="ld-panel">
        <h1 class="ld-room" translate="no"></h1>
        <p class="ld-kind"></p>
        <div class="ld-progress">
          <div class="ld-readout">
            <span class="ld-pct ns-num">0</span><span class="ld-pct-unit">%</span>
            <span class="ld-stage" aria-live="polite"></span>
          </div>
          <div class="ld-track" role="progressbar" aria-label="Scene download progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
            <div id="progress-bar" class="ld-fill"></div>
          </div>
        </div>
        <p class="ld-tip"><span class="ld-tip-tag">Tip</span><span class="ld-tip-text"></span></p>
      </div>
      <p class="ld-credit">Namma Space · Team NoGrass · Techfest IIT Bombay 2026, Round 2</p>
    `;
    const q = (sel: string) => this._progressContainer.querySelector(sel) as HTMLElement;
    this._roomName = q('.ld-room');
    this._roomKind = q('.ld-kind');
    this._progressBar = q('.ld-fill');
    this._progressTrack = q('.ld-track');
    this._progressPct = q('.ld-pct');
    this._progressStage = q('.ld-stage');
    this._tipText = q('.ld-tip-text');
    this.setRoomName(room.name, room.kind);
    this._progressStage.textContent = loadingStage(0);
    this._tipText.textContent = this._tips[0];
    this._root.appendChild(this._progressContainer);
    this._startTips();

    // 4. Error Panel (E_MANIFEST, E_ASSET, E_WEBGL, E_SPZ)
    this._errorPanel = document.createElement('div');
    this._errorPanel.id = 'error-panel';
    this._errorPanel.className = 'error-panel hidden';
    this._errorPanel.setAttribute('role', 'alert');

    this._errorCode = document.createElement('div');
    this._errorCode.className = 'error-code';
    this._errorPanel.appendChild(this._errorCode);

    this._errorMessage = document.createElement('div');
    this._errorMessage.className = 'error-message';
    this._errorPanel.appendChild(this._errorMessage);

    this._errorActions = document.createElement('div');
    this._errorActions.className = 'error-actions';
    this._errorPanel.appendChild(this._errorActions);

    this._root.appendChild(this._errorPanel);

    // 5. Help Overlay
    this._helpOverlay = document.createElement('div');
    this._helpOverlay.id = 'help-overlay';
    this._helpOverlay.className = 'help-overlay hidden';
    const tagRow = options.isTagMode ? '<div><kbd>P</kbd></div><div>Tag mode: add place here</div>' : '';
    this._helpOverlay.innerHTML = `
      <div class="help-card" role="dialog" aria-modal="true" aria-labelledby="help-title">
        <h2 id="help-title">Controls & navigation</h2>
        <div class="help-grid">
          <div><kbd>W</kbd> <kbd>A</kbd> <kbd>S</kbd> <kbd>D</kbd></div><div>Walk (Forward, Left, Back, Right)</div>
          <div><kbd>Shift</kbd></div><div>Fast Walk (2.5 m/s)</div>
          <div><kbd>F</kbd></div><div>Switch Walk (person height, game feel) / Free roam</div>
          <div><kbd>E</kbd> / <kbd>Q</kbd></div><div>Free roam: fly up / down (over or between furniture; R walks again)</div>
          <div><kbd>Space</kbd></div><div>Walk: jump</div>
          <div><kbd>M</kbd></div><div>Walk: footstep sound on / off (slider sets the volume)</div>
          <div><kbd>/</kbd></div><div>Search places</div>
          <div><kbd>Esc</kbd></div><div>Close search / release mouse</div>
          <div><kbd>N</kbd></div><div>Toggle minimap</div>
          ${tagRow}
          <div><kbd>Mouse</kbd></div><div>Look around (Yaw & Pitch +/-85&deg;)</div>
          <div><kbd>Click</kbd></div><div>Lock mouse cursor to look</div>
          <div><kbd>Esc</kbd></div><div>Release mouse cursor</div>
          <div><kbd>R</kbd></div><div>Reset to start pose</div>
          <div><kbd>H</kbd></div><div>Toggle this help overlay</div>
        </div>
        <button id="close-help-btn" class="ns-btn ns-btn-primary ns-press">Got it</button>
      </div>
    `;

    const closeBtn = this._helpOverlay.querySelector('#close-help-btn');
    if (closeBtn) {
      closeBtn.addEventListener('click', () => this.toggleHelp());
    }
    // Click on the dimmed backdrop closes help
    this._helpOverlay.addEventListener('click', e => {
      if (e.target === this._helpOverlay && this._isHelpVisible) this.toggleHelp();
    });

    this._root.appendChild(this._helpOverlay);

    // 6. Global keyboard listeners for H, N, and Esc (closes help)
    window.addEventListener('keydown', (e: KeyboardEvent) => {
      if (isTypingTarget(e)) return;
      if (e.code === 'KeyH' && !e.ctrlKey && !e.altKey && !e.metaKey) {
        this.toggleHelp();
      }
      if (e.code === 'KeyN' && !e.ctrlKey && !e.altKey && !e.metaKey) {
        options.onMinimapToggle?.();
      }
      if (e.key === 'Escape' && this._isHelpVisible) {
        this.toggleHelp();
      }
    });

    parent.appendChild(this._root);
  }

  setMode(mode: 'Ghost' | 'Grid'): void {
    this._mode = mode;
    this._modeValue.textContent = this._mode;
  }

  setMoveMode(label: string): void {
    this._moveValue.textContent = label;
  }

  /** Room name and kind on the loading screen (e.g. "K-720", "Hostel room") */
  setRoomName(name: string, kind = ''): void {
    this._roomName.textContent = name;
    this._roomName.classList.toggle('is-long', name.length > 8);
    this._roomKind.textContent = kind;
    this._roomKind.classList.toggle('hidden', !kind);
  }

  /** Show or hide the footstep volume slider (Walk mode only) */
  setVolumeVisible(visible: boolean): void {
    this._volumeBox.classList.toggle('hidden', !visible);
  }

  /** Update the slider from code; muted shows 0 and the muted icon */
  setVolume(v: number, muted: boolean): void {
    this._showVolume(v, muted);
  }

  private _showVolume(v: number, muted: boolean): void {
    const shown = muted ? 0 : v;
    this._volumeSlider.value = String(Math.round(shown * 100));
    this._volumeIcon.innerHTML = icon(shown <= 0 ? 'mute' : 'volume', 15);
  }

  showProgress(p: number): void {
    const clamped = Math.max(0, Math.min(1.0, p));
    const percent = Math.round(clamped * 100);
    this._progressBar.style.transform = `scaleX(${clamped})`;
    this._progressPct.textContent = String(percent);
    this._progressTrack.setAttribute('aria-valuenow', String(percent));
    const stage = loadingStage(clamped);
    if (this._progressStage.textContent !== stage) this._progressStage.textContent = stage;

    if (this._hideTimer !== null) {
      window.clearTimeout(this._hideTimer);
      this._hideTimer = null;
    }

    if (clamped >= 1.0) {
      // Short beat at 100%, then fade out (the fade is 0 ms under reduced motion)
      this._hideTimer = window.setTimeout(() => {
        this._progressContainer.classList.add('hidden');
        this._stopTips();
        this._hideTimer = null;
      }, 200);
    } else {
      this._progressContainer.classList.remove('hidden');
      this._startTips();
    }
  }

  showError(code: ViewerErrorCode, msg: string, onRetryLite?: () => void): void {
    this._progressContainer.classList.add('hidden');
    this._stopTips();
    this._errorCode.textContent = `Error [${code}]`;
    this._errorMessage.textContent = msg;

    this._errorActions.innerHTML = '';
    if (onRetryLite) {
      const retryBtn = document.createElement('button');
      retryBtn.className = 'ns-btn ns-btn-primary ns-press';
      retryBtn.textContent = 'Retry with lite scene';
      retryBtn.addEventListener('click', () => {
        this._errorPanel.classList.add('hidden');
        onRetryLite();
      });
      this._errorActions.appendChild(retryBtn);
    }

    const dismissBtn = document.createElement('button');
    dismissBtn.className = 'ns-btn ns-press';
    dismissBtn.textContent = 'Dismiss';
    dismissBtn.addEventListener('click', () => {
      this._errorPanel.classList.add('hidden');
    });
    this._errorActions.appendChild(dismissBtn);

    this._errorPanel.classList.remove('hidden');
  }

  toggleHelp(): void {
    this._isHelpVisible = !this._isHelpVisible;
    this._helpBtn.setAttribute('aria-expanded', String(this._isHelpVisible));
    if (this._isHelpVisible) {
      this._helpReturnFocus = document.activeElement as HTMLElement | null;
      document.exitPointerLock?.();
      this._helpOverlay.classList.remove('hidden');
      (this._helpOverlay.querySelector('#close-help-btn') as HTMLElement | null)?.focus();
    } else {
      this._helpOverlay.classList.add('hidden');
      // Return focus to where it was (not to the canvas, which would grab pointer lock)
      if (this._helpReturnFocus && this._helpReturnFocus !== document.body && this._helpReturnFocus.tagName !== 'CANVAS') {
        this._helpReturnFocus.focus();
      } else {
        (document.activeElement as HTMLElement | null)?.blur();
      }
      this._helpReturnFocus = null;
    }
  }

  setFps(v: number): void {
    this._fpsValue.textContent = String(Math.round(v));
  }

  private _startTips(): void {
    if (this._tipTimer !== null || this._tips.length < 2) return;
    this._tipTimer = window.setInterval(() => {
      this._tipIndex = (this._tipIndex + 1) % this._tips.length;
      const el = this._tipText;
      el.classList.add('is-swapping');
      // Swap mid-fade (instant when reduced motion sets the duration to 0)
      window.setTimeout(() => {
        el.textContent = this._tips[this._tipIndex];
        el.classList.remove('is-swapping');
      }, 150);
    }, TIP_INTERVAL_MS);
  }

  private _stopTips(): void {
    if (this._tipTimer !== null) {
      window.clearInterval(this._tipTimer);
      this._tipTimer = null;
    }
  }

  private _injectStyles(): void {
    const style = document.createElement('style');
    style.textContent = `
      .namma-ui-layer {
        position: absolute;
        top: 0;
        left: 0;
        width: 100%;
        height: 100%;
        pointer-events: none;
        font-family: var(--ns-font);
        color: var(--ns-text);
        overflow: hidden;
      }
      .hidden { display: none !important; }
      .dev-banner {
        position: absolute;
        top: 0;
        left: 0;
        width: 100%;
        background: var(--ns-danger);
        color: #ffffff;
        font-weight: 700;
        font-size: var(--ns-fs-md);
        letter-spacing: 0.5px;
        text-align: center;
        padding: calc(6px + env(safe-area-inset-top)) 12px 6px;
        z-index: 100;
        box-shadow: var(--ns-shadow-sm);
      }

      /* ---------- HUD ---------- */
      .hud-top-right {
        position: absolute;
        top: var(--ns-hud-top);
        right: var(--ns-hud-right);
        display: flex;
        align-items: center;
        gap: var(--ns-space-2);
        pointer-events: auto;
        z-index: 90;
      }
      .hud-group {
        display: flex;
        align-items: center;
        gap: 2px;
        padding: 3px;
        background: var(--ns-surface);
        backdrop-filter: var(--ns-blur);
        -webkit-backdrop-filter: var(--ns-blur);
        border: 1px solid var(--ns-border);
        border-radius: var(--ns-radius-md);
        box-shadow: var(--ns-shadow-sm);
      }
      .hud-chip, .hud-button {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        min-height: var(--ns-target);
        padding: 0 10px;
        border: 0;
        border-radius: 7px;
        background: transparent;
        color: var(--ns-text);
        font-size: var(--ns-fs-md);
        font-weight: 600;
        white-space: nowrap;
      }
      .hud-chip-k {
        color: var(--ns-text-subtle);
        font-weight: 500;
      }
      .hud-chip-v { color: var(--ns-accent); }
      .fps-badge .hud-chip-v { min-width: 2.5ch; text-align: right; }
      .hud-chip-btn, .hud-button { cursor: pointer; }
      .hud-button { padding: 0 8px 0 10px; }
      .hud-button .ns-kbd { margin-left: 2px; }
      .hud-tag-badge {
        display: inline-flex;
        align-items: center;
        min-height: var(--ns-target);
        padding: 0 12px;
        border-radius: var(--ns-radius-md);
        background: var(--ns-warn);
        color: #ffffff;
        font-size: var(--ns-fs-sm);
        font-weight: 700;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        box-shadow: var(--ns-shadow-sm);
      }
      @media (hover: hover) and (pointer: fine) {
        .hud-chip-btn:hover, .hud-button:hover { background: var(--ns-surface-hover); }
      }
      .volume-box { gap: 6px; cursor: pointer; }
      .volume-icon { display: flex; color: var(--ns-accent); }
      .volume-box input[type='range'] {
        width: 90px;
        margin: 0;
        accent-color: var(--ns-accent);
        cursor: pointer;
      }

      /* Shared buttons (help, error) */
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
      .ns-btn-primary { background: var(--ns-primary); border-color: transparent; color: #ffffff; }
      @media (hover: hover) and (pointer: fine) {
        .ns-btn:hover { background: rgba(255, 255, 255, 0.16); }
        .ns-btn-primary:hover { background: var(--ns-primary-hover); }
      }

      /* Narrow desktop and tablet: action buttons go icon-only so search and HUD fit one row */
      @media (max-width: 1100px) {
        .hud-label { display: none; }
        .hud-button { padding: 0 8px; }
      }

      /* Phone: search takes the first row, the HUD a single scrollable second row */
      @media (max-width: 760px) {
        .hud-top-right {
          top: calc(var(--ns-hud-top) + var(--ns-target) + 16px);
          left: var(--ns-hud-left);
          right: var(--ns-hud-right);
          justify-content: flex-start;
          overflow-x: auto;
          scrollbar-width: none;
          gap: 6px;
        }
        .hud-top-right::-webkit-scrollbar { display: none; }
        .hud-group, .hud-tag-badge { flex: none; }
        .hud-label, .hud-chip-btn .hud-chip-k { display: none; }
        .hud-button { padding: 0; width: var(--ns-target); justify-content: center; }
        .hud-chip { padding: 0 8px; }
        .volume-box input[type='range'] { width: 72px; }
      }

      /* ---------- Loading screen (Techfest-inspired) ---------- */
      .loading-overlay {
        --ld-navy: #0b1f3a;
        --ld-navy-deep: #071428;
        --ld-sky: #8ecdf2;
        --ld-sky-dim: rgba(142, 205, 242, 0.16);
        position: absolute;
        inset: 0;
        z-index: 120;
        display: flex;
        flex-direction: column;
        justify-content: center;
        padding: max(32px, env(safe-area-inset-top)) max(40px, env(safe-area-inset-right))
          max(32px, env(safe-area-inset-bottom)) max(40px, env(safe-area-inset-left));
        overflow: hidden;
        pointer-events: auto;
        color: #ffffff;
        background:
          repeating-linear-gradient(118deg, rgba(142, 205, 242, 0.045) 0 1px, transparent 1px 18px),
          radial-gradient(90% 70% at 18% 100%, #12325c 0%, transparent 70%),
          var(--ld-navy);
        transition: opacity var(--ns-dur-slow) var(--ns-ease-out), display var(--ns-dur-slow) allow-discrete;
      }
      .loading-overlay.hidden { opacity: 0; }
      .ld-shapes { position: absolute; inset: 0; pointer-events: none; }
      .ld-slab { position: absolute; top: 0; bottom: 0; }
      .ld-slab-a {
        right: 0;
        width: 52%;
        background: var(--ld-sky-dim);
        clip-path: polygon(34% 0, 100% 0, 100% 100%, 0 100%);
      }
      .ld-slab-b {
        right: 0;
        width: 30%;
        background: var(--ld-sky);
        clip-path: polygon(52% 0, 100% 0, 100% 100%, 16% 100%);
      }
      .ld-slab-c {
        right: 31%;
        width: 3.2%;
        background: var(--ld-sky);
        clip-path: polygon(64% 0, 100% 0, 36% 100%, 0 100%);
        opacity: 0.55;
      }
      .ld-plan {
        position: absolute;
        right: 3%;
        top: 50%;
        width: min(19vw, 220px);
        height: auto;
        transform: translateY(-50%);
        color: var(--ld-navy);
      }
      .ld-plan-route { stroke: var(--ld-navy); stroke-dasharray: 14 10; }
      .ld-plan-goal { fill: var(--ld-navy); }
      .ld-plan-start { fill: #ffffff; stroke: var(--ld-navy); stroke-width: 3; }
      .ld-panel {
        position: relative;
        max-width: min(560px, 58vw);
        animation: ld-enter var(--ns-dur-slow) var(--ns-ease-out) both;
      }
      @keyframes ld-enter {
        from { opacity: 0; transform: translateX(-16px); }
      }
      .ld-room {
        margin: 0;
        font-family: var(--ns-font-display);
        font-stretch: condensed;
        font-weight: 700;
        font-size: clamp(64px, 11vw, 148px);
        line-height: 0.88;
        letter-spacing: -0.01em;
        text-transform: uppercase;
        color: #ffffff;
        overflow-wrap: anywhere;
        text-wrap: balance;
      }
      .ld-room.is-long { font-size: clamp(40px, 8vw, 96px); }
      .ld-kind {
        margin: 10px 0 0;
        font-family: var(--ns-font-display);
        font-stretch: condensed;
        font-weight: 600;
        font-size: clamp(18px, 2vw, 24px);
        letter-spacing: 0.08em;
        text-transform: uppercase;
        color: var(--ld-sky);
      }
      .ld-progress { margin-top: clamp(28px, 6vh, 56px); }
      .ld-readout {
        display: flex;
        align-items: baseline;
        gap: 2px;
        margin-bottom: 10px;
      }
      .ld-pct {
        font-family: var(--ns-font-display);
        font-stretch: condensed;
        font-weight: 700;
        font-size: 44px;
        line-height: 1;
        min-width: 2ch;
        color: #ffffff;
      }
      .ld-pct-unit {
        font-family: var(--ns-font-display);
        font-weight: 700;
        font-size: 22px;
        color: var(--ld-sky);
      }
      .ld-stage {
        margin-left: var(--ns-space-3);
        font-size: var(--ns-fs-md);
        color: #c9e6f8;
      }
      .ld-track {
        position: relative;
        height: 14px;
        background: rgba(142, 205, 242, 0.18);
        clip-path: polygon(10px 0, 100% 0, calc(100% - 10px) 100%, 0 100%);
        overflow: hidden;
      }
      .ld-fill {
        position: absolute;
        inset: 0;
        background: var(--ld-sky);
        transform: scaleX(0);
        transform-origin: left center;
        transition: transform var(--ns-dur-slow) var(--ns-ease-out);
      }
      .ld-tip {
        display: flex;
        align-items: center;
        gap: var(--ns-space-3);
        margin: var(--ns-space-5) 0 0;
        min-height: 28px;
        font-size: var(--ns-fs-lg);
        color: #ffffff;
      }
      .ld-tip-tag {
        flex: none;
        padding: 4px 14px 4px 10px;
        background: var(--ld-sky);
        color: var(--ld-navy);
        font-family: var(--ns-font-display);
        font-stretch: condensed;
        font-weight: 700;
        font-size: var(--ns-fs-sm);
        letter-spacing: 0.1em;
        text-transform: uppercase;
        clip-path: polygon(0 0, 100% 0, calc(100% - 8px) 100%, 0 100%);
      }
      .ld-tip-text { transition: opacity var(--ns-dur-fast) ease; }
      .ld-tip-text.is-swapping { opacity: 0; }
      .ld-credit {
        position: absolute;
        left: max(40px, env(safe-area-inset-left));
        bottom: max(24px, env(safe-area-inset-bottom));
        margin: 0;
        max-width: 60%;
        font-size: var(--ns-fs-sm);
        font-weight: 600;
        letter-spacing: 0.04em;
        color: rgba(201, 230, 248, 0.86);
      }
      @media (max-width: 760px) {
        .loading-overlay {
          justify-content: flex-end;
          padding: max(24px, env(safe-area-inset-top)) max(20px, env(safe-area-inset-right))
            max(72px, calc(env(safe-area-inset-bottom) + 56px)) max(20px, env(safe-area-inset-left));
        }
        .ld-slab { top: 0; bottom: auto; left: 0; right: 0; width: auto; }
        .ld-slab-a { height: 50%; clip-path: polygon(0 0, 100% 0, 100% 72%, 0 100%); }
        .ld-slab-b { height: 34%; clip-path: polygon(0 0, 100% 0, 100% 58%, 0 100%); }
        .ld-slab-c { top: 35%; height: 8px; right: 0; width: auto; clip-path: polygon(0 100%, 100% 0, 100% 40%, 0 100%); }
        .ld-plan { top: 6%; right: 50%; width: min(42vw, 180px); transform: translateX(50%); }
        .ld-panel { max-width: none; }
        .ld-credit { left: max(20px, env(safe-area-inset-left)); right: max(20px, env(safe-area-inset-right)); max-width: none; }
      }

      /* ---------- Error panel ---------- */
      .error-panel {
        position: absolute;
        top: calc(var(--ns-hud-top) + 64px);
        left: 50%;
        transform: translateX(-50%);
        background: rgba(69, 10, 10, 0.95);
        border: 1px solid #ef4444;
        border-radius: var(--ns-radius-md);
        padding: var(--ns-space-4) 20px;
        width: calc(100% - 2 * var(--ns-edge));
        max-width: 500px;
        pointer-events: auto;
        z-index: 125;
        box-shadow: var(--ns-shadow);
      }
      .error-code {
        font-weight: 700;
        font-size: var(--ns-fs-md);
        color: #fecaca;
        margin-bottom: var(--ns-space-1);
      }
      .error-message {
        font-size: var(--ns-fs-md);
        color: #ffffff;
        margin-bottom: var(--ns-space-3);
        line-height: 1.45;
        overflow-wrap: anywhere;
      }
      .error-actions {
        display: flex;
        gap: var(--ns-space-2);
        justify-content: flex-end;
      }

      /* ---------- Help ---------- */
      .help-overlay {
        position: absolute;
        inset: 0;
        background: rgba(2, 6, 23, 0.72);
        display: flex;
        align-items: center;
        justify-content: center;
        pointer-events: auto;
        z-index: 110;
        overscroll-behavior: contain;
        transition: opacity var(--ns-dur) var(--ns-ease-out), display var(--ns-dur) allow-discrete;
        @starting-style { opacity: 0; }
      }
      .help-overlay.hidden { opacity: 0; }
      .help-card {
        background: var(--ns-surface-strong);
        border: 1px solid var(--ns-border);
        border-radius: var(--ns-radius-lg);
        padding: var(--ns-space-5);
        width: calc(100% - 2 * var(--ns-edge));
        max-width: 460px;
        max-height: calc(100% - 2 * var(--ns-edge));
        overflow-y: auto;
        box-shadow: var(--ns-shadow);
      }
      .help-card h2 {
        margin: 0 0 var(--ns-space-4) 0;
        font-size: var(--ns-fs-xl);
        text-wrap: balance;
      }
      .help-grid {
        display: grid;
        grid-template-columns: 120px 1fr;
        gap: var(--ns-space-2) var(--ns-space-4);
        font-size: var(--ns-fs-md);
        color: var(--ns-text-muted);
        margin-bottom: 20px;
        align-items: center;
      }
      .help-card .ns-btn { width: 100%; }
      kbd {
        background: #334155;
        border: 1px solid rgba(255, 255, 255, 0.2);
        padding: 2px 6px;
        border-radius: 4px;
        font-family: ui-monospace, monospace;
        font-size: var(--ns-fs-xs);
        color: var(--ns-text);
      }
    `;
    document.head.appendChild(style);
  }
}
