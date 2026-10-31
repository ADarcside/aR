/**
 * Namma Space: Navigation UI (Round 2)
 * Search box (top-left) with fuzzy search over tagged POIs, and route card (bottom-center)
 * with distance to destination and arrival notice.
 */

import type { POI } from '../contracts/types.js';
import { searchPois, type SearchHit } from '../nav/search.js';
import { isTypingTarget } from './app_ui.js';

export interface NavUIOptions {
  container?: HTMLElement;
}

function escapeHtml(text: string): string {
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

export class NavUI {
  private readonly _root: HTMLElement;
  private readonly _searchContainer: HTMLElement;
  private readonly _searchBar: HTMLElement;
  private readonly _searchBtn: HTMLButtonElement;
  private readonly _input: HTMLInputElement;
  private readonly _resultsList: HTMLElement;

  private readonly _routeCard: HTMLElement;
  private readonly _routeContent: HTMLElement;
  private readonly _routeClearBtn: HTMLButtonElement;

  private _pois: POI[] = [];
  private _currentHits: SearchHit[] = [];
  private _selectedIndex = -1;
  private _arrivedTimer: number | null = null;

  private readonly _pickCallbacks: ((poi: POI) => void)[] = [];
  private readonly _clearCallbacks: (() => void)[] = [];

  constructor(options: NavUIOptions = {}) {
    const parent = options.container ?? document.body;

    this._root = document.createElement('div');
    this._root.id = 'namma-nav-ui-root';
    this._root.className = 'namma-nav-ui-layer';

    // 1. Search Box (top-left)
    this._searchContainer = document.createElement('div');
    this._searchContainer.className = 'nav-search-container';

    this._searchBar = document.createElement('div');
    this._searchBar.className = 'nav-search-bar';

    this._searchBtn = document.createElement('button');
    this._searchBtn.className = 'nav-search-btn';
    this._searchBtn.setAttribute('aria-label', 'Search places (/)');
    this._searchBtn.title = 'Search places (/)';
    this._searchBtn.innerHTML = `
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="11" cy="11" r="8"></circle>
        <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
      </svg>
    `;

    this._input = document.createElement('input');
    this._input.type = 'text';
    this._input.className = 'nav-search-input';
    this._input.placeholder = 'Search places (/)';
    this._input.autocomplete = 'off';
    this._input.spellcheck = false;
    this._input.setAttribute('aria-label', 'Search places');

    this._searchBar.append(this._searchBtn, this._input);

    this._resultsList = document.createElement('div');
    this._resultsList.className = 'nav-results-list hidden';
    this._resultsList.setAttribute('role', 'listbox');

    this._searchContainer.append(this._searchBar, this._resultsList);
    this._root.appendChild(this._searchContainer);

    // 2. Route Card (bottom-center)
    this._routeCard = document.createElement('div');
    this._routeCard.className = 'nav-route-card hidden';
    this._routeCard.setAttribute('role', 'region');
    this._routeCard.setAttribute('aria-label', 'Route navigation');

    this._routeContent = document.createElement('div');
    this._routeContent.className = 'nav-route-content';

    this._routeClearBtn = document.createElement('button');
    this._routeClearBtn.className = 'nav-route-clear-btn';
    this._routeClearBtn.setAttribute('aria-label', 'Clear route');
    this._routeClearBtn.title = 'Clear route';
    this._routeClearBtn.textContent = '✕';

    this._routeCard.append(this._routeContent, this._routeClearBtn);
    this._root.appendChild(this._routeCard);

    this._injectStyles();
    parent.appendChild(this._root);

    this._setupEvents();
  }

  setPois(pois: POI[]): void {
    this._pois = pois;
    if (!this._resultsList.classList.contains('hidden')) {
      this._updateResults();
    }
  }

  onPick(cb: (poi: POI) => void): void {
    this._pickCallbacks.push(cb);
  }

  onClear(cb: () => void): void {
    this._clearCallbacks.push(cb);
  }

  setRoute(name: string, metres: number | null, suffix = ''): void {
    if (this._arrivedTimer !== null) {
      window.clearTimeout(this._arrivedTimer);
      this._arrivedTimer = null;
    }

    if (metres !== null) {
      this._routeContent.innerHTML = `To <strong>${escapeHtml(name)}</strong> · ${metres.toFixed(1)} m${escapeHtml(suffix)}`;
    } else {
      this._routeContent.innerHTML = `No walkable path to <strong>${escapeHtml(name)}</strong>`;
    }
    this._routeCard.classList.remove('hidden');
  }

  showArrived(name: string): void {
    if (this._arrivedTimer !== null) {
      window.clearTimeout(this._arrivedTimer);
    }
    this._routeContent.innerHTML = `You've arrived at <strong>${escapeHtml(name)}</strong>`;
    this._routeCard.classList.remove('hidden');

    this._arrivedTimer = window.setTimeout(() => {
      this.clearRoute();
    }, 3000);
  }

  clearRoute(): void {
    if (this._arrivedTimer !== null) {
      window.clearTimeout(this._arrivedTimer);
      this._arrivedTimer = null;
    }
    this._routeCard.classList.add('hidden');
    this._input.value = '';
  }

  focusSearch(): void {
    document.exitPointerLock?.();
    this._input.focus();
    this._input.select();
    this._updateResults();
    this._showResults();
  }

  dispose(): void {
    if (this._arrivedTimer !== null) {
      window.clearTimeout(this._arrivedTimer);
    }
    this._root.remove();
  }

  private _setupEvents(): void {
    // Release pointer lock whenever clicking search controls
    const exitLock = () => {
      document.exitPointerLock?.();
    };

    this._searchBar.addEventListener('click', exitLock);
    this._searchBtn.addEventListener('click', () => {
      exitLock();
      this.focusSearch();
    });

    // Input events
    this._input.addEventListener('focus', () => {
      exitLock();
      this._updateResults();
      this._showResults();
    });

    this._input.addEventListener('input', () => {
      this._updateResults();
      this._showResults();
    });

    this._input.addEventListener('keydown', (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        this._input.value = '';
        this._input.blur();
        this._hideResults();
        return;
      }

      if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (this._resultsList.classList.contains('hidden')) {
          this._showResults();
          return;
        }
        if (this._currentHits.length > 0) {
          this._selectedIndex = (this._selectedIndex + 1) % this._currentHits.length;
          this._renderResults();
        }
        return;
      }

      if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (this._resultsList.classList.contains('hidden')) {
          this._showResults();
          return;
        }
        if (this._currentHits.length > 0) {
          this._selectedIndex =
            this._selectedIndex <= 0 ? this._currentHits.length - 1 : this._selectedIndex - 1;
          this._renderResults();
        }
        return;
      }

      if (e.key === 'Enter') {
        e.preventDefault();
        if (this._selectedIndex >= 0 && this._selectedIndex < this._currentHits.length) {
          this._selectHit(this._currentHits[this._selectedIndex]);
        } else if (this._currentHits.length > 0) {
          this._selectHit(this._currentHits[0]);
        }
      }
    });

    // Close results when clicking outside
    document.addEventListener('pointerdown', (e: PointerEvent) => {
      if (!this._searchContainer.contains(e.target as Node)) {
        this._hideResults();
      }
    });

    // Global / shortcut
    window.addEventListener('keydown', (e: KeyboardEvent) => {
      if (isTypingTarget(e)) return;
      if (e.key === '/' || e.code === 'Slash') {
        if (!e.ctrlKey && !e.altKey && !e.metaKey) {
          e.preventDefault();
          this.focusSearch();
        }
      }
    });

    // Clear route button
    this._routeClearBtn.addEventListener('click', () => {
      this.clearRoute();
      this._clearCallbacks.forEach(cb => cb());
    });
  }

  private _showResults(): void {
    this._resultsList.classList.remove('hidden');
  }

  private _hideResults(): void {
    this._resultsList.classList.add('hidden');
  }

  private _updateResults(): void {
    if (this._pois.length === 0) {
      this._currentHits = [];
      this._selectedIndex = -1;
      this._resultsList.innerHTML = `<div class="nav-result-empty">No places tagged in this scene yet</div>`;
      return;
    }

    const query = this._input.value.trim();
    this._currentHits = searchPois(this._pois, query, 8);
    this._selectedIndex = this._currentHits.length > 0 ? 0 : -1;
    this._renderResults();
  }

  private _renderResults(): void {
    if (this._currentHits.length === 0) {
      this._resultsList.innerHTML = `<div class="nav-result-empty">No matching places</div>`;
      return;
    }

    this._resultsList.innerHTML = '';
    this._currentHits.forEach((hit, index) => {
      const row = document.createElement('div');
      row.className = `nav-result-row${index === this._selectedIndex ? ' selected' : ''}`;
      row.setAttribute('role', 'option');
      row.setAttribute('aria-selected', index === this._selectedIndex ? 'true' : 'false');
      row.innerHTML = `
        <span class="nav-result-name">${escapeHtml(hit.poi.name)}</span>
        <span class="nav-result-cat">${escapeHtml(hit.poi.category || 'other')}</span>
      `;

      // Prevent input from blurring prematurely on mousedown
      row.addEventListener('pointerdown', (e: PointerEvent) => {
        e.preventDefault();
      });

      row.addEventListener('click', () => {
        this._selectHit(hit);
      });

      row.addEventListener('pointerenter', () => {
        this._selectedIndex = index;
        const rows = this._resultsList.querySelectorAll('.nav-result-row');
        rows.forEach((r, idx) => {
          r.classList.toggle('selected', idx === index);
          r.setAttribute('aria-selected', idx === index ? 'true' : 'false');
        });
      });

      this._resultsList.appendChild(row);
    });
  }

  private _selectHit(hit: SearchHit): void {
    this._input.value = hit.poi.name;
    this._hideResults();
    this._input.blur();
    this._pickCallbacks.forEach(cb => cb(hit.poi));
  }

  private _injectStyles(): void {
    if (document.getElementById('namma-nav-ui-style')) return;
    const style = document.createElement('style');
    style.id = 'namma-nav-ui-style';
    style.textContent = `
      .namma-nav-ui-layer {
        position: absolute;
        top: 0;
        left: 0;
        width: 100%;
        height: 100%;
        pointer-events: none;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        color: #f1f5f9;
        overflow: hidden;
      }
      .nav-search-container {
        position: absolute;
        top: 40px;
        left: 16px;
        z-index: 95;
        width: 280px;
        pointer-events: auto;
      }
      .nav-search-bar {
        display: flex;
        align-items: center;
        background: rgba(15, 23, 42, 0.85);
        backdrop-filter: blur(8px);
        border: 1px solid rgba(255, 255, 255, 0.2);
        border-radius: 8px;
        padding: 5px 10px;
        gap: 8px;
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
        transition: border-color 0.15s, box-shadow 0.15s;
      }
      .nav-search-bar:focus-within {
        border-color: #38bdf8;
        box-shadow: 0 4px 20px rgba(56, 189, 248, 0.25);
      }
      .nav-search-btn {
        background: transparent;
        border: none;
        padding: 0;
        color: #38bdf8;
        display: flex;
        align-items: center;
        cursor: pointer;
      }
      .nav-search-input {
        background: transparent;
        border: none;
        outline: none;
        color: #f8fafc;
        font-size: 13px;
        font-weight: 500;
        width: 100%;
      }
      .nav-search-input::placeholder {
        color: #94a3b8;
      }
      .nav-results-list {
        margin-top: 6px;
        background: rgba(15, 23, 42, 0.94);
        backdrop-filter: blur(12px);
        border: 1px solid rgba(255, 255, 255, 0.15);
        border-radius: 8px;
        overflow: hidden;
        box-shadow: 0 8px 24px rgba(0, 0, 0, 0.5);
        max-height: 380px;
        overflow-y: auto;
      }
      .nav-result-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 8px 12px;
        cursor: pointer;
        border-bottom: 1px solid rgba(255, 255, 255, 0.05);
        transition: background 0.1s;
      }
      .nav-result-row:last-child {
        border-bottom: none;
      }
      .nav-result-row:hover, .nav-result-row.selected {
        background: rgba(30, 41, 59, 0.85);
      }
      .nav-result-name {
        font-size: 13px;
        font-weight: 600;
        color: #f1f5f9;
      }
      .nav-result-row.selected .nav-result-name {
        color: #38bdf8;
      }
      .nav-result-cat {
        font-size: 11px;
        font-weight: 500;
        color: #64748b;
        text-transform: lowercase;
      }
      .nav-result-empty {
        padding: 12px 14px;
        font-size: 12px;
        color: #94a3b8;
        text-align: center;
        font-style: italic;
      }
      .nav-route-card {
        position: absolute;
        bottom: 28px;
        left: 50%;
        transform: translateX(-50%);
        z-index: 90;
        display: flex;
        align-items: center;
        gap: 12px;
        background: rgba(15, 23, 42, 0.92);
        backdrop-filter: blur(10px);
        border: 1px solid rgba(34, 211, 238, 0.5);
        border-radius: 20px;
        padding: 8px 18px;
        color: #f1f5f9;
        font-size: 13px;
        box-shadow: 0 4px 20px rgba(0, 0, 0, 0.4), 0 0 14px rgba(34, 211, 238, 0.25);
        pointer-events: auto;
        white-space: nowrap;
      }
      .nav-route-content strong {
        color: #22d3ee;
      }
      .nav-route-clear-btn {
        background: transparent;
        border: none;
        color: #94a3b8;
        font-size: 14px;
        cursor: pointer;
        padding: 2px 6px;
        border-radius: 50%;
        line-height: 1;
        transition: color 0.15s, background 0.15s;
      }
      .nav-route-clear-btn:hover {
        color: #f8fafc;
        background: rgba(255, 255, 255, 0.15);
      }
      @media (pointer: coarse) {
        .nav-search-container {
          top: 40px;
          left: 12px;
          right: 12px;
          width: auto;
        }
        .nav-result-row {
          min-height: 44px;
          padding: 10px 14px;
          font-size: 14px;
        }
        .nav-result-name {
          font-size: 14px;
        }
        .nav-route-card {
          bottom: 20px;
          max-width: 90%;
          font-size: 12px;
        }
      }
    `;
    document.head.appendChild(style);
  }
}
