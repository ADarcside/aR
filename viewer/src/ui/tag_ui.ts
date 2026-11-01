/**
 * Namma Space: Tag Mode UI (Round 2)
 *
 * Activated only when ?tag=1 is in the query params.
 * Allows walking/flying around the scene and dropping POI tags (P key),
 * editing them, moving them to current position, deleting, exporting as pois.json,
 * and persisting a local draft in localStorage via PoiDraftStore.
 */

import type { Id, POI } from '../contracts/types.js';
import type { Pose3D } from '../types.js';
import {
  POI_CATEGORIES,
  makePoi,
  PoiDraftStore,
  downloadPoiSet,
} from '../nav/pois.js';
import { ensureTokens, icon } from './tokens.js';

export interface TagUIOptions {
  sceneId: Id;
  container?: HTMLElement;
  getPose: () => Pose3D;
  isWalkable?: (x: number, z: number) => boolean;
  onPoisChange: (pois: POI[]) => void;
  manifestPois?: POI[];
}

export class TagUI {
  private readonly _sceneId: Id;
  private readonly _root: HTMLElement;
  private readonly _getPose: () => Pose3D;
  private readonly _isWalkable?: (x: number, z: number) => boolean;
  private readonly _onPoisChange: (pois: POI[]) => void;
  private readonly _draftStore: PoiDraftStore;

  private _pois: POI[] = [];
  private _manifestPois: POI[] = [];
  private _lastCategory: string = 'furniture';
  private _editingPoi: POI | null = null;
  private _isPanelCollapsed = false;

  // DOM Elements
  private readonly _toastContainer: HTMLElement;
  private readonly _panel: HTMLElement;
  private readonly _countBadge: HTMLElement;
  private readonly _poiListContainer: HTMLElement;
  private readonly _collapseBtn: HTMLButtonElement;
  private readonly _formOverlay: HTMLElement;
  private readonly _formTitle: HTMLElement;
  private readonly _nameInput: HTMLInputElement;
  private readonly _categorySelect: HTMLSelectElement;
  private readonly _aliasesInput: HTMLInputElement;
  private readonly _warningBox: HTMLElement;
  private readonly _saveBtn: HTMLButtonElement;
  private readonly _cancelBtn: HTMLButtonElement;

  constructor(options: TagUIOptions) {
    this._sceneId = options.sceneId;
    this._getPose = options.getPose;
    this._isWalkable = options.isWalkable;
    this._onPoisChange = options.onPoisChange;
    this._draftStore = new PoiDraftStore(this._sceneId);
    this._manifestPois = options.manifestPois ? [...options.manifestPois] : [];

    const parent = options.container ?? document.body;

    this._root = document.createElement('div');
    this._root.id = 'namma-tag-ui-root';
    this._root.className = 'namma-tag-ui-layer ns-ui';

    ensureTokens();
    this._injectStyles();

    // 1. Toast Container
    this._toastContainer = document.createElement('div');
    this._toastContainer.id = 'tag-toast-container';
    this._toastContainer.className = 'tag-toast-container';
    this._toastContainer.setAttribute('role', 'status');
    this._toastContainer.setAttribute('aria-live', 'polite');
    this._root.appendChild(this._toastContainer);

    // 2. Tag Panel (right side)
    this._panel = document.createElement('div');
    this._panel.id = 'tag-panel';
    this._panel.className = 'tag-panel';

    const header = document.createElement('div');
    header.className = 'tag-panel-header';

    const titleWrap = document.createElement('div');
    titleWrap.className = 'tag-panel-title-wrap';

    const title = document.createElement('span');
    title.className = 'tag-panel-title';
    title.textContent = 'Places';

    this._countBadge = document.createElement('span');
    this._countBadge.className = 'tag-count-badge';
    this._countBadge.textContent = '(0)';

    titleWrap.append(title, this._countBadge);

    this._collapseBtn = document.createElement('button');
    this._collapseBtn.className = 'tag-collapse-btn ns-press';
    this._collapseBtn.setAttribute('aria-label', 'Toggle tag panel');
    this._collapseBtn.setAttribute('aria-expanded', 'true');
    this._collapseBtn.title = 'Collapse/Expand panel';
    this._collapseBtn.innerHTML =
      '<svg class="ns-icon tag-chevron" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
    this._collapseBtn.addEventListener('click', () => this.toggleCollapse());

    header.append(titleWrap, this._collapseBtn);
    this._panel.appendChild(header);

    const body = document.createElement('div');
    body.className = 'tag-panel-body';

    this._poiListContainer = document.createElement('div');
    this._poiListContainer.className = 'tag-poi-list';
    body.appendChild(this._poiListContainer);

    const footer = document.createElement('div');
    footer.className = 'tag-panel-footer';

    const exportBtn = document.createElement('button');
    exportBtn.className = 'tag-btn primary ns-press';
    exportBtn.textContent = 'Export pois.json';
    exportBtn.title = 'Download pois.json file';
    exportBtn.addEventListener('click', () => {
      downloadPoiSet(this._sceneId, this._pois);
      this.showToast('Exported pois.json');
    });

    const clearBtn = document.createElement('button');
    clearBtn.className = 'tag-btn danger ns-press';
    clearBtn.textContent = 'Clear draft';
    clearBtn.title = 'Clear browser draft and revert to original places';
    clearBtn.addEventListener('click', () => {
      if (window.confirm('Clear local draft and revert to original places?')) {
        this._draftStore.clear();
        this._pois = this._manifestPois.map(p => ({ ...p }));
        this._draftStore.save(this._pois);
        this._onPoisChange(this._pois);
        this._renderList();
        this.showToast('Draft cleared');
      }
    });

    footer.append(exportBtn, clearBtn);
    body.appendChild(footer);
    this._panel.appendChild(body);
    this._root.appendChild(this._panel);

    // 3. Inline Form Modal (for Add & Edit)
    this._formOverlay = document.createElement('div');
    this._formOverlay.id = 'tag-form-modal';
    this._formOverlay.className = 'tag-form-overlay hidden';

    const card = document.createElement('div');
    card.className = 'tag-form-card';
    card.setAttribute('role', 'dialog');
    card.setAttribute('aria-modal', 'true');
    card.setAttribute('aria-labelledby', 'tag-form-title');

    this._formTitle = document.createElement('h3');
    this._formTitle.className = 'tag-form-title';
    this._formTitle.id = 'tag-form-title';
    this._formTitle.textContent = 'Add Place';
    card.appendChild(this._formTitle);

    const form = document.createElement('form');
    form.className = 'tag-form';
    form.addEventListener('submit', e => {
      e.preventDefault();
      this._submitForm();
    });

    // Name field
    const nameGroup = document.createElement('div');
    nameGroup.className = 'tag-field-group';
    const nameLabel = document.createElement('label');
    nameLabel.textContent = 'Name *';
    nameLabel.htmlFor = 'tag-name-input';
    this._nameInput = document.createElement('input');
    this._nameInput.type = 'text';
    this._nameInput.id = 'tag-name-input';
    this._nameInput.className = 'tag-input';
    this._nameInput.placeholder = 'e.g. Desk…';
    this._nameInput.name = 'poi-name';
    this._nameInput.required = true;
    this._nameInput.autocomplete = 'off';
    nameGroup.append(nameLabel, this._nameInput);
    form.appendChild(nameGroup);

    // Category field
    const catGroup = document.createElement('div');
    catGroup.className = 'tag-field-group';
    const catLabel = document.createElement('label');
    catLabel.textContent = 'Category';
    catLabel.htmlFor = 'tag-cat-select';
    this._categorySelect = document.createElement('select');
    this._categorySelect.id = 'tag-cat-select';
    this._categorySelect.className = 'tag-select';
    for (const cat of POI_CATEGORIES) {
      const opt = document.createElement('option');
      opt.value = cat;
      opt.textContent = cat;
      this._categorySelect.appendChild(opt);
    }
    catGroup.append(catLabel, this._categorySelect);
    form.appendChild(catGroup);

    // Aliases field
    const aliasGroup = document.createElement('div');
    aliasGroup.className = 'tag-field-group';
    const aliasLabel = document.createElement('label');
    aliasLabel.textContent = 'Aliases (comma-separated)';
    aliasLabel.htmlFor = 'tag-aliases-input';
    this._aliasesInput = document.createElement('input');
    this._aliasesInput.type = 'text';
    this._aliasesInput.id = 'tag-aliases-input';
    this._aliasesInput.className = 'tag-input';
    this._aliasesInput.placeholder = 'e.g. table, study…';
    this._aliasesInput.name = 'poi-aliases';
    this._aliasesInput.autocomplete = 'off';
    aliasGroup.append(aliasLabel, this._aliasesInput);
    form.appendChild(aliasGroup);

    // Walkability warning
    this._warningBox = document.createElement('div');
    this._warningBox.id = 'tag-walk-warning';
    this._warningBox.className = 'tag-warning-box hidden';
    this._warningBox.setAttribute('role', 'status');
    this._warningBox.textContent = 'Not on the floor map, a route will end at the nearest floor spot.';
    form.appendChild(this._warningBox);

    // Buttons
    const btnRow = document.createElement('div');
    btnRow.className = 'tag-btn-row';

    this._cancelBtn = document.createElement('button');
    this._cancelBtn.type = 'button';
    this._cancelBtn.className = 'tag-btn ns-press';
    this._cancelBtn.textContent = 'Cancel';
    this._cancelBtn.addEventListener('click', () => this.closeForm());

    this._saveBtn = document.createElement('button');
    this._saveBtn.type = 'submit';
    this._saveBtn.className = 'tag-btn primary ns-press';
    this._saveBtn.textContent = 'Save';

    btnRow.append(this._cancelBtn, this._saveBtn);
    form.appendChild(btnRow);

    card.appendChild(form);
    this._formOverlay.appendChild(card);
    this._root.appendChild(this._formOverlay);

    parent.appendChild(this._root);

    // Global keyboard listener for Esc on modal
    window.addEventListener('keydown', (e: KeyboardEvent) => {
      if (!this._formOverlay.classList.contains('hidden')) {
        if (e.key === 'Escape') {
          e.preventDefault();
          e.stopPropagation();
          this.closeForm();
        }
      }
    });

    // Close on overlay click outside card
    this._formOverlay.addEventListener('click', e => {
      if (e.target === this._formOverlay) {
        this.closeForm();
      }
    });
  }

  get isFormOpen(): boolean {
    return !this._formOverlay.classList.contains('hidden');
  }

  setManifestPois(pois: POI[]): void {
    this._manifestPois = pois.map(p => ({ ...p }));
  }

  setPois(pois: POI[]): void {
    this._pois = pois;
    this._renderList();
  }

  toggleCollapse(): void {
    this._isPanelCollapsed = !this._isPanelCollapsed;
    this._panel.classList.toggle('collapsed', this._isPanelCollapsed);
    this._collapseBtn.setAttribute('aria-expanded', String(!this._isPanelCollapsed));
  }

  showToast(msg: string, durationMs = 3000): void {
    const toast = document.createElement('div');
    toast.className = 'tag-toast';
    toast.textContent = msg;
    this._toastContainer.appendChild(toast);

    setTimeout(() => {
      toast.classList.add('fade-out');
      setTimeout(() => toast.remove(), 300);
    }, durationMs);
  }

  openAdd(): void {
    document.exitPointerLock?.();
    this._editingPoi = null;
    this._formTitle.textContent = 'Add Place';
    this._nameInput.value = '';
    this._categorySelect.value = this._lastCategory;
    this._aliasesInput.value = '';

    const pose = this._getPose();
    const walkable = this._isWalkable ? this._isWalkable(pose.x, pose.z) : true;
    this._warningBox.classList.toggle('hidden', walkable);

    this._formOverlay.classList.remove('hidden');
    setTimeout(() => this._nameInput.focus(), 60);
  }

  openEdit(poi: POI): void {
    document.exitPointerLock?.();
    this._editingPoi = poi;
    this._formTitle.textContent = 'Edit Place';
    this._nameInput.value = poi.name;
    this._categorySelect.value = poi.category || 'other';
    this._aliasesInput.value = poi.aliases ? poi.aliases.join(', ') : '';

    const walkable = this._isWalkable ? this._isWalkable(poi.position.x, poi.position.z) : true;
    this._warningBox.classList.toggle('hidden', walkable);

    this._formOverlay.classList.remove('hidden');
    setTimeout(() => {
      this._nameInput.focus();
      this._nameInput.select();
    }, 60);
  }

  closeForm(): void {
    this._formOverlay.classList.add('hidden');
    this._editingPoi = null;
    this._nameInput.blur();
    this._aliasesInput.blur();
    this._categorySelect.blur();
  }

  private _submitForm(): void {
    const name = this._nameInput.value.trim();
    if (!name) {
      this._nameInput.focus();
      return;
    }

    const category = (this._categorySelect.value as POI['category']) || 'other';
    this._lastCategory = category;

    const aliasesRaw = this._aliasesInput.value;
    const aliases = aliasesRaw
      .split(',')
      .map(s => s.trim())
      .filter(Boolean);

    if (this._editingPoi) {
      // Editing existing POI
      const poi = this._editingPoi;
      poi.name = name;
      poi.category = category;
      poi.aliases = aliases.length ? aliases : undefined;

      this._draftStore.save(this._pois);
      this._onPoisChange(this._pois);
      this._renderList();
      this.closeForm();
      this.showToast(`Updated ${name}`);
    } else {
      // Adding new POI at current pose
      const pose = this._getPose();
      const yawDeg = Math.round((pose.yaw * 180) / Math.PI);
      const newPoi = makePoi(this._sceneId, name, pose.x, pose.z, {
        category,
        aliases: aliases.length ? aliases : undefined,
        yaw_deg: yawDeg,
      });

      this._pois.push(newPoi);
      this._draftStore.save(this._pois);
      this._onPoisChange(this._pois);
      this._renderList();
      this.closeForm();
      this.showToast(`Added ${name}`);
    }
  }

  private _renderList(): void {
    this._countBadge.textContent = `(${this._pois.length})`;
    this._poiListContainer.innerHTML = '';

    if (this._pois.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'tag-empty-notice';
      empty.textContent = 'No places tagged yet. Press P to add one.';
      this._poiListContainer.appendChild(empty);
      return;
    }

    this._pois.forEach(poi => {
      const row = document.createElement('div');
      row.className = 'tag-poi-row';

      const info = document.createElement('div');
      info.className = 'tag-poi-info';

      const nameEl = document.createElement('div');
      nameEl.className = 'tag-poi-name';
      nameEl.textContent = poi.name;

      const metaEl = document.createElement('div');
      metaEl.className = 'tag-poi-meta';

      const catBadge = document.createElement('span');
      catBadge.className = 'tag-poi-category';
      catBadge.textContent = poi.category || 'other';

      const posSpan = document.createElement('span');
      posSpan.className = 'tag-poi-pos ns-num';
      posSpan.textContent = `${poi.position.x.toFixed(2)}, ${poi.position.z.toFixed(2)}`;

      metaEl.append(catBadge, posSpan);
      info.append(nameEl, metaEl);

      const actions = document.createElement('div');
      actions.className = 'tag-poi-actions';

      // ✎ Edit button
      const editBtn = document.createElement('button');
      editBtn.className = 'tag-action-btn ns-press';
      editBtn.title = 'Edit place';
      editBtn.setAttribute('aria-label', `Edit ${poi.name}`);
      editBtn.innerHTML = icon('edit', 15);
      editBtn.addEventListener('click', () => {
        this.openEdit(poi);
      });

      // ⌖ Move here button
      const moveBtn = document.createElement('button');
      moveBtn.className = 'tag-action-btn ns-press';
      moveBtn.title = 'Move here (current position)';
      moveBtn.setAttribute('aria-label', `Move ${poi.name} here`);
      moveBtn.innerHTML = icon('target', 15);
      moveBtn.addEventListener('click', () => {
        const pose = this._getPose();
        poi.position.x = Math.round(pose.x * 1000) / 1000;
        poi.position.z = Math.round(pose.z * 1000) / 1000;
        poi.yaw_deg = Math.round((pose.yaw * 180) / Math.PI);

        const walkable = this._isWalkable ? this._isWalkable(pose.x, pose.z) : true;
        this._draftStore.save(this._pois);
        this._onPoisChange(this._pois);
        this._renderList();

        if (!walkable) {
          this.showToast(`Moved ${poi.name} (not on floor map)`);
        } else {
          this.showToast(`Moved ${poi.name}`);
        }
      });

      // 🗑 Delete button
      const delBtn = document.createElement('button');
      delBtn.className = 'tag-action-btn delete ns-press';
      delBtn.title = 'Delete place';
      delBtn.setAttribute('aria-label', `Delete ${poi.name}`);
      delBtn.innerHTML = icon('trash', 15);
      delBtn.addEventListener('click', () => {
        if (window.confirm(`Delete "${poi.name}"?`)) {
          this._pois = this._pois.filter(p => p.poi_id !== poi.poi_id);
          this._draftStore.save(this._pois);
          this._onPoisChange(this._pois);
          this._renderList();
          this.showToast(`Deleted ${poi.name}`);
        }
      });

      actions.append(editBtn, moveBtn, delBtn);
      row.append(info, actions);
      this._poiListContainer.appendChild(row);
    });
  }

  private _injectStyles(): void {
    const style = document.createElement('style');
    style.textContent = `
      .namma-tag-ui-layer {
        font-family: var(--ns-font);
        color: var(--ns-text);
        pointer-events: none;
      }
      .tag-toast-container {
        position: fixed;
        top: calc(var(--ns-hud-top) + var(--ns-target) + 16px);
        left: 50%;
        transform: translateX(-50%);
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: var(--ns-space-2);
        z-index: 500;
        pointer-events: none;
      }
      .tag-toast {
        background: var(--ns-surface-strong);
        color: var(--ns-text);
        border: 1px solid var(--ns-border-strong);
        padding: var(--ns-space-2) var(--ns-space-4);
        border-radius: var(--ns-radius-pill);
        font-size: var(--ns-fs-md);
        font-weight: 600;
        box-shadow: var(--ns-shadow);
        pointer-events: auto;
        transition: opacity var(--ns-dur) var(--ns-ease-out), translate var(--ns-dur) var(--ns-ease-out);
        @starting-style { opacity: 0; translate: 0 -6px; }
      }
      .tag-toast.fade-out {
        opacity: 0;
        translate: 0 -6px;
        transition-duration: var(--ns-dur-fast);
      }
      .tag-panel {
        position: fixed;
        top: calc(var(--ns-hud-top) + var(--ns-target) + 16px);
        right: var(--ns-hud-right);
        width: 300px;
        /* Stops above the 360 px tag-mode minimap (plus its padding) in the bottom-right corner */
        max-height: max(180px, calc(100vh - var(--ns-hud-top) - var(--ns-target) - 16px - var(--ns-hud-bottom) - 382px));
        background: var(--ns-surface-strong);
        border: 1px solid var(--ns-border);
        border-radius: var(--ns-radius-lg);
        box-shadow: var(--ns-shadow);
        display: flex;
        flex-direction: column;
        z-index: 90;
        pointer-events: auto;
        overflow: hidden;
      }
      .tag-panel.collapsed .tag-panel-body {
        display: none;
      }
      .tag-panel-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: var(--ns-space-1) var(--ns-space-1) var(--ns-space-1) 14px;
        border-bottom: 1px solid var(--ns-border);
      }
      .tag-panel.collapsed .tag-panel-header { border-bottom: 0; }
      .tag-panel-title-wrap {
        display: flex;
        align-items: center;
        gap: 6px;
      }
      .tag-panel-title {
        font-weight: 700;
        font-size: var(--ns-fs-lg);
        color: #ffffff;
      }
      .tag-count-badge {
        font-size: var(--ns-fs-md);
        color: var(--ns-text-muted);
        font-variant-numeric: tabular-nums;
      }
      .tag-collapse-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: var(--ns-target);
        height: var(--ns-target);
        background: transparent;
        border: none;
        color: var(--ns-text-muted);
        cursor: pointer;
        padding: 0;
        border-radius: var(--ns-radius-sm);
      }
      .tag-chevron { transition: rotate var(--ns-dur) var(--ns-ease-out); }
      .tag-panel.collapsed .tag-chevron { rotate: -90deg; }
      .tag-panel-body {
        display: flex;
        flex-direction: column;
        min-height: 0;
        overflow: hidden;
      }
      .tag-poi-list {
        min-height: 0;
        overflow-y: auto;
        overscroll-behavior: contain;
        padding: var(--ns-space-2);
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .tag-empty-notice {
        padding: 18px 10px;
        text-align: center;
        font-size: var(--ns-fs-sm);
        color: var(--ns-text-muted);
      }
      .tag-poi-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        background: rgba(37, 50, 72, 0.5);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: var(--ns-radius-sm);
        padding: 6px 6px 6px 10px;
        gap: var(--ns-space-2);
      }
      .tag-poi-info {
        flex: 1;
        min-width: 0;
      }
      .tag-poi-name {
        font-size: var(--ns-fs-md);
        font-weight: 600;
        color: #ffffff;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }
      .tag-poi-meta {
        display: flex;
        align-items: center;
        gap: 6px;
        margin-top: 3px;
      }
      .tag-poi-category {
        font-size: 10px;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        background: var(--ns-accent-soft);
        color: var(--ns-accent);
        padding: 1px 6px;
        border-radius: var(--ns-radius-pill);
        font-weight: 700;
      }
      .tag-poi-pos {
        font-size: var(--ns-fs-xs);
        color: var(--ns-text-subtle);
        font-family: ui-monospace, monospace;
      }
      .tag-poi-actions {
        display: flex;
        align-items: center;
        gap: 2px;
      }
      .tag-action-btn {
        background: transparent;
        border: 1px solid transparent;
        color: var(--ns-text-muted);
        border-radius: var(--ns-radius-sm);
        width: var(--ns-target);
        height: var(--ns-target);
        display: flex;
        align-items: center;
        justify-content: center;
        cursor: pointer;
        padding: 0;
      }
      .tag-panel-footer {
        padding: 10px;
        border-top: 1px solid var(--ns-border);
        display: flex;
        gap: var(--ns-space-2);
      }
      .tag-btn {
        flex: 1;
        min-height: var(--ns-target);
        background: var(--ns-surface-hover);
        border: 1px solid var(--ns-border-strong);
        color: var(--ns-text);
        padding: 0 10px;
        border-radius: var(--ns-radius-sm);
        font-size: var(--ns-fs-sm);
        font-weight: 600;
        cursor: pointer;
        text-align: center;
      }
      .tag-btn.primary {
        background: var(--ns-primary);
        border-color: transparent;
        color: #ffffff;
      }
      .tag-btn.danger {
        background: rgba(239, 68, 68, 0.16);
        border-color: rgba(239, 68, 68, 0.45);
        color: var(--ns-danger-text);
      }
      @media (hover: hover) and (pointer: fine) {
        .tag-poi-row:hover { background: rgba(37, 50, 72, 0.85); }
        .tag-collapse-btn:hover, .tag-action-btn:hover { background: var(--ns-surface-hover); color: #ffffff; }
        .tag-action-btn.delete:hover {
          background: rgba(239, 68, 68, 0.22);
          border-color: rgba(239, 68, 68, 0.6);
          color: var(--ns-danger-text);
        }
        .tag-btn:hover { background: rgba(255, 255, 255, 0.16); }
        .tag-btn.primary:hover { background: var(--ns-primary-hover); }
        .tag-btn.danger:hover { background: rgba(239, 68, 68, 0.3); }
      }
      .tag-form-overlay {
        position: fixed;
        inset: 0;
        background: rgba(2, 6, 23, 0.65);
        display: flex;
        align-items: center;
        justify-content: center;
        z-index: 300;
        pointer-events: auto;
        overscroll-behavior: contain;
        transition: opacity var(--ns-dur) var(--ns-ease-out), display var(--ns-dur) allow-discrete;
        @starting-style { opacity: 0; }
      }
      .tag-form-overlay.hidden { opacity: 0; transition-duration: var(--ns-dur-fast); }
      .tag-form-card {
        background: var(--ns-surface-strong);
        border: 1px solid var(--ns-border-strong);
        border-radius: var(--ns-radius-lg);
        padding: 22px;
        width: calc(100% - 2 * var(--ns-edge));
        max-width: 380px;
        box-shadow: var(--ns-shadow);
      }
      .tag-form-title {
        margin: 0 0 var(--ns-space-4) 0;
        font-size: var(--ns-fs-xl);
        font-weight: 700;
        color: #ffffff;
      }
      .tag-form {
        display: flex;
        flex-direction: column;
        gap: var(--ns-space-3);
      }
      .tag-field-group {
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .tag-field-group label {
        font-size: var(--ns-fs-sm);
        font-weight: 600;
        color: var(--ns-text-muted);
      }
      .tag-input, .tag-select {
        min-height: var(--ns-target);
        background: rgba(2, 6, 23, 0.6);
        border: 1px solid var(--ns-border-strong);
        color: #ffffff;
        padding: 0 10px;
        border-radius: var(--ns-radius-sm);
        font-size: var(--ns-fs-md);
        outline: none;
        transition: border-color var(--ns-dur-fast) ease, box-shadow var(--ns-dur-fast) ease;
      }
      .tag-select option { background: #0f172a; color: #ffffff; }
      .tag-input::placeholder { color: var(--ns-text-subtle); }
      .tag-input:focus-visible, .tag-select:focus-visible {
        outline: none;
        border-color: var(--ns-accent);
        box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.25);
      }
      .tag-warning-box {
        background: rgba(234, 88, 12, 0.16);
        border: 1px solid #ea580c;
        color: #fdba74;
        padding: var(--ns-space-2) 10px;
        border-radius: var(--ns-radius-sm);
        font-size: var(--ns-fs-sm);
        line-height: 1.45;
      }
      .tag-btn-row {
        display: flex;
        gap: 10px;
        margin-top: 6px;
      }
      /* Narrow screens: the panel becomes a bottom-right sheet; the minimap is top-right */
      @media (max-width: 900px) {
        .tag-panel {
          top: auto;
          bottom: var(--ns-hud-bottom);
          width: min(300px, calc(100% - 2 * var(--ns-edge)));
          max-height: 42vh;
        }
      }
      @media (max-width: 760px) {
        .tag-toast-container { top: calc(var(--ns-hud-top) + 2 * var(--ns-target) + 40px); }
        .tag-input { font-size: 16px; }
      }
    `;
    document.head.appendChild(style);
  }
}
