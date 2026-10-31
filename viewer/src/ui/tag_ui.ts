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
    this._root.className = 'namma-tag-ui-layer';

    this._injectStyles();

    // 1. Toast Container
    this._toastContainer = document.createElement('div');
    this._toastContainer.id = 'tag-toast-container';
    this._toastContainer.className = 'tag-toast-container';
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
    this._collapseBtn.className = 'tag-collapse-btn';
    this._collapseBtn.setAttribute('aria-label', 'Toggle tag panel');
    this._collapseBtn.title = 'Collapse/Expand panel';
    this._collapseBtn.textContent = '▾';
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
    exportBtn.className = 'tag-btn primary';
    exportBtn.textContent = 'Export pois.json';
    exportBtn.title = 'Download pois.json file';
    exportBtn.addEventListener('click', () => {
      downloadPoiSet(this._sceneId, this._pois);
      this.showToast('Exported pois.json');
    });

    const clearBtn = document.createElement('button');
    clearBtn.className = 'tag-btn danger';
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

    this._formTitle = document.createElement('h3');
    this._formTitle.className = 'tag-form-title';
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
    this._nameInput.placeholder = 'e.g. Desk';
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
    this._aliasesInput.placeholder = 'e.g. table, study';
    this._aliasesInput.autocomplete = 'off';
    aliasGroup.append(aliasLabel, this._aliasesInput);
    form.appendChild(aliasGroup);

    // Walkability warning
    this._warningBox = document.createElement('div');
    this._warningBox.id = 'tag-walk-warning';
    this._warningBox.className = 'tag-warning-box hidden';
    this._warningBox.textContent = 'Not on the floor map, a route will end at the nearest floor spot.';
    form.appendChild(this._warningBox);

    // Buttons
    const btnRow = document.createElement('div');
    btnRow.className = 'tag-btn-row';

    this._cancelBtn = document.createElement('button');
    this._cancelBtn.type = 'button';
    this._cancelBtn.className = 'tag-btn';
    this._cancelBtn.textContent = 'Cancel';
    this._cancelBtn.addEventListener('click', () => this.closeForm());

    this._saveBtn = document.createElement('button');
    this._saveBtn.type = 'submit';
    this._saveBtn.className = 'tag-btn primary';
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
    this._collapseBtn.textContent = this._isPanelCollapsed ? '▸' : '▾';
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
      posSpan.className = 'tag-poi-pos';
      posSpan.textContent = `${poi.position.x.toFixed(2)}, ${poi.position.z.toFixed(2)}`;

      metaEl.append(catBadge, posSpan);
      info.append(nameEl, metaEl);

      const actions = document.createElement('div');
      actions.className = 'tag-poi-actions';

      // ✎ Edit button
      const editBtn = document.createElement('button');
      editBtn.className = 'tag-action-btn';
      editBtn.title = 'Edit place';
      editBtn.setAttribute('aria-label', `Edit ${poi.name}`);
      editBtn.textContent = '✎';
      editBtn.addEventListener('click', () => {
        this.openEdit(poi);
      });

      // ⌖ Move here button
      const moveBtn = document.createElement('button');
      moveBtn.className = 'tag-action-btn';
      moveBtn.title = 'Move here (current position)';
      moveBtn.setAttribute('aria-label', `Move ${poi.name} here`);
      moveBtn.textContent = '⌖';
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
      delBtn.className = 'tag-action-btn delete';
      delBtn.title = 'Delete place';
      delBtn.setAttribute('aria-label', `Delete ${poi.name}`);
      delBtn.textContent = '🗑';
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
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        color: #f1f5f9;
        pointer-events: none;
      }
      .tag-toast-container {
        position: fixed;
        bottom: 28px;
        left: 50%;
        transform: translateX(-50%);
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 8px;
        z-index: 500;
        pointer-events: none;
      }
      .tag-toast {
        background: rgba(15, 23, 42, 0.95);
        color: #f8fafc;
        border: 1px solid rgba(255, 255, 255, 0.2);
        padding: 8px 16px;
        border-radius: 6px;
        font-size: 13px;
        font-weight: 500;
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
        pointer-events: auto;
        transition: opacity 0.3s ease-out, transform 0.3s ease-out;
      }
      .tag-toast.fade-out {
        opacity: 0;
        transform: translateY(6px);
      }
      .tag-panel {
        position: fixed;
        top: 85px;
        right: 16px;
        width: 300px;
        max-height: calc(100vh - 110px);
        background: rgba(15, 23, 42, 0.92);
        backdrop-filter: blur(10px);
        border: 1px solid rgba(255, 255, 255, 0.15);
        border-radius: 10px;
        box-shadow: 0 8px 28px rgba(0, 0, 0, 0.5);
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
        padding: 10px 14px;
        border-bottom: 1px solid rgba(255, 255, 255, 0.1);
        background: rgba(30, 41, 59, 0.6);
      }
      .tag-panel-title-wrap {
        display: flex;
        align-items: center;
        gap: 6px;
      }
      .tag-panel-title {
        font-weight: 700;
        font-size: 14px;
        color: #f8fafc;
      }
      .tag-count-badge {
        font-size: 13px;
        color: #94a3b8;
      }
      .tag-collapse-btn {
        background: transparent;
        border: none;
        color: #94a3b8;
        font-size: 14px;
        cursor: pointer;
        padding: 2px 6px;
        border-radius: 4px;
      }
      .tag-collapse-btn:hover {
        background: rgba(255, 255, 255, 0.1);
        color: #f8fafc;
      }
      .tag-panel-body {
        display: flex;
        flex-direction: column;
        overflow: hidden;
      }
      .tag-poi-list {
        max-height: calc(100vh - 240px);
        overflow-y: auto;
        padding: 8px;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .tag-empty-notice {
        padding: 18px 10px;
        text-align: center;
        font-size: 12px;
        color: #94a3b8;
        font-style: italic;
      }
      .tag-poi-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        background: rgba(30, 41, 59, 0.5);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 6px;
        padding: 8px 10px;
        gap: 8px;
      }
      .tag-poi-row:hover {
        background: rgba(30, 41, 59, 0.8);
      }
      .tag-poi-info {
        flex: 1;
        min-width: 0;
      }
      .tag-poi-name {
        font-size: 13px;
        font-weight: 600;
        color: #f8fafc;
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
        background: rgba(56, 189, 248, 0.15);
        color: #38bdf8;
        border: 1px solid rgba(56, 189, 248, 0.3);
        padding: 1px 5px;
        border-radius: 3px;
        font-weight: 600;
      }
      .tag-poi-pos {
        font-size: 10px;
        color: #64748b;
        font-family: monospace;
      }
      .tag-poi-actions {
        display: flex;
        align-items: center;
        gap: 4px;
      }
      .tag-action-btn {
        background: rgba(255, 255, 255, 0.08);
        border: 1px solid rgba(255, 255, 255, 0.12);
        color: #e2e8f0;
        border-radius: 4px;
        width: 26px;
        height: 26px;
        display: flex;
        align-items: center;
        justify-content: center;
        cursor: pointer;
        font-size: 13px;
        padding: 0;
        transition: background 0.15s;
      }
      .tag-action-btn:hover {
        background: rgba(255, 255, 255, 0.2);
        color: #ffffff;
      }
      .tag-action-btn.delete:hover {
        background: rgba(239, 68, 68, 0.3);
        border-color: #ef4444;
        color: #fca5a5;
      }
      .tag-panel-footer {
        padding: 10px;
        border-top: 1px solid rgba(255, 255, 255, 0.1);
        display: flex;
        gap: 8px;
        background: rgba(30, 41, 59, 0.4);
      }
      .tag-btn {
        flex: 1;
        background: rgba(255, 255, 255, 0.1);
        border: 1px solid rgba(255, 255, 255, 0.15);
        color: #f8fafc;
        padding: 6px 10px;
        border-radius: 6px;
        font-size: 12px;
        font-weight: 500;
        cursor: pointer;
        transition: background 0.15s;
        text-align: center;
      }
      .tag-btn:hover {
        background: rgba(255, 255, 255, 0.18);
      }
      .tag-btn.primary {
        background: #0284c7;
        border-color: #38bdf8;
      }
      .tag-btn.primary:hover {
        background: #0369a1;
      }
      .tag-btn.danger {
        background: rgba(239, 68, 68, 0.2);
        border-color: rgba(239, 68, 68, 0.4);
        color: #fca5a5;
      }
      .tag-btn.danger:hover {
        background: rgba(239, 68, 68, 0.35);
      }
      .tag-form-overlay {
        position: fixed;
        inset: 0;
        background: rgba(15, 23, 42, 0.65);
        backdrop-filter: blur(4px);
        display: flex;
        align-items: center;
        justify-content: center;
        z-index: 300;
        pointer-events: auto;
      }
      .tag-form-card {
        background: #1e293b;
        border: 1px solid rgba(255, 255, 255, 0.2);
        border-radius: 12px;
        padding: 22px;
        width: 90%;
        max-width: 380px;
        box-shadow: 0 12px 36px rgba(0, 0, 0, 0.6);
      }
      .tag-form-title {
        margin: 0 0 16px 0;
        font-size: 17px;
        font-weight: 700;
        color: #f8fafc;
      }
      .tag-form {
        display: flex;
        flex-direction: column;
        gap: 12px;
      }
      .tag-field-group {
        display: flex;
        flex-direction: column;
        gap: 5px;
      }
      .tag-field-group label {
        font-size: 12px;
        font-weight: 600;
        color: #cbd5e1;
      }
      .tag-input, .tag-select {
        background: rgba(15, 23, 42, 0.8);
        border: 1px solid rgba(255, 255, 255, 0.2);
        color: #ffffff;
        padding: 8px 10px;
        border-radius: 6px;
        font-size: 13px;
        outline: none;
        transition: border-color 0.15s;
      }
      .tag-input:focus, .tag-select:focus {
        border-color: #38bdf8;
      }
      .tag-warning-box {
        background: rgba(234, 88, 12, 0.18);
        border: 1px solid #ea580c;
        color: #fdba74;
        padding: 8px 10px;
        border-radius: 6px;
        font-size: 12px;
        line-height: 1.4;
      }
      .tag-btn-row {
        display: flex;
        gap: 10px;
        margin-top: 6px;
      }
    `;
    document.head.appendChild(style);
  }
}
