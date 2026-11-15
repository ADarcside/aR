/**
 * Namma Space: Rearrange panel (move furniture, visitor mode), loaded on demand
 *
 * An enlarged floor plan: drag a piece to move it (green = fits, red = it will snap back), turn it
 * with the two buttons (or Q / E), Undo, Redo, Reset and Done. Works the same with a mouse and a
 * finger, so it does not fight the touch walk controls. A visitor's changes stay on this device
 * only. In tag mode (admin) the same panel edits the layout for everyone: Lock fixes a piece for
 * visitors, Original puts the room back as scanned, and Save for everyone commits it.
 */

import { ensureTokens, icon, THEME } from './tokens.js';
import { movedCorners, LAYOUT_LIMITS, type Move } from '../layout/layout.js';
import type { RearrangeController } from '../layout/rearrange.js';
import type { MovableObject } from '../layout/objects.js';
import RR_CSS from './rearrange_ui.css?raw';

type Pt = { x: number; z: number };

export interface RearrangeUIOptions {
  getPose: () => { x: number; z: number; yaw: number };
  /** Called when the panel opens or closes (stop walking keys, release the mouse) */
  onOpenChange?: (open: boolean) => void;
  /** Admin (tag mode): saves the layout for everyone */
  save?: () => Promise<void>;
}

export class RearrangeUI {
  private readonly _layer: HTMLElement;
  private readonly _canvas: HTMLCanvasElement;
  private readonly _hint: HTMLElement;
  private readonly _toasts: HTMLElement;
  private readonly _note: HTMLElement;
  private readonly _btn: Record<'left' | 'right' | 'undo' | 'redo' | 'reset' | 'done', HTMLButtonElement>;
  private readonly _lockBtn: HTMLButtonElement | null = null;
  private readonly _saveBtn: HTMLButtonElement | null = null;
  private _saving = false;
  private _open = false;
  private _selected: number | null = null;
  private _view = { scale: 1, ox: 0, oz: 0, minX: 0, minZ: 0 };
  private _drag: { id: number; start: Pt; base: Move; moved: boolean } | null = null;
  private _raf = 0;

  constructor(private readonly _rr: RearrangeController, private readonly _opts: RearrangeUIOptions) {
    ensureTokens();
    if (!document.getElementById('rr-styles')) {
      const style = document.createElement('style');
      style.id = 'rr-styles';
      style.textContent = RR_CSS;
      document.head.appendChild(style);
    }
    this._toasts = document.createElement('div');
    this._toasts.className = 'rr-toasts ns-ui';
    this._toasts.setAttribute('role', 'status');
    this._toasts.setAttribute('aria-live', 'polite');
    document.body.appendChild(this._toasts);

    this._layer = document.createElement('div');
    this._layer.className = 'rr-layer ns-ui hidden';
    const panel = document.createElement('div');
    panel.className = 'rr-panel';
    panel.setAttribute('role', 'dialog');
    const admin = _rr.mode === 'admin';
    panel.setAttribute('aria-label', admin ? 'Room layout for everyone' : 'Rearrange furniture');
    panel.innerHTML = `
      <div class="rr-head"><span class="rr-title ns-label">${admin ? 'Layout for everyone' : 'Rearrange'}</span><span class="rr-note"></span></div>
      <canvas class="rr-canvas" aria-label="Floor plan: drag a piece to move it"></canvas>
      <div class="rr-hint"></div>
      <div class="rr-tools"></div>`;
    this._canvas = panel.querySelector('canvas')!;
    this._hint = panel.querySelector('.rr-hint')!;
    this._note = panel.querySelector('.rr-note')!;
    const tools = panel.querySelector('.rr-tools')!;
    const make = (cls: string, iconName: string, label: string, title: string, onClick: () => void) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = `ns-btn ns-press ${cls}`;
      b.title = title;
      b.setAttribute('aria-label', label);
      b.innerHTML = `${icon(iconName, 16)}<span>${label}</span>`;
      b.addEventListener('click', () => { b.blur(); onClick(); });
      tools.appendChild(b);
      return b;
    };
    const step = LAYOUT_LIMITS.turnStepDeg;
    this._btn = {
      left: make('rr-left', 'turnLeft', 'Turn left', `Turn ${step}° left (Q)`, () => this._turn(step)),
      right: make('rr-right', 'turnRight', 'Turn right', `Turn ${step}° right (E)`, () => this._turn(-step)),
      undo: make('rr-undo', 'undo', 'Undo', 'Undo (Ctrl+Z)', () => this._rr.undo()),
      redo: make('rr-redo', 'redo', 'Redo', 'Redo (Ctrl+Y)', () => this._rr.redo()),
      reset: admin
        ? make('rr-reset', 'reset', 'Original', 'Put everything back as scanned (then Save for everyone)', () => this._rr.reset())
        : make('rr-reset', 'reset', 'Reset', _rr.baseMoves.length ? 'Back to the room as the owner set it' : 'Put everything back as scanned', () => this._rr.reset()),
      done: make('rr-done', 'close', 'Done', 'Close Rearrange (Esc)', () => this.close()),
    };
    if (admin) {
      this._lockBtn = make('rr-lock', 'lock', 'Lock', 'Lock or unlock the selected piece for visitors', () => {
        if (this._selected !== null) this._rr.toggleLock(this._selected);
      });
      this._saveBtn = make('rr-save', 'save', 'Save for everyone', 'Save this layout to the live site', () => void this._save());
      tools.insertBefore(this._lockBtn, this._btn.undo);
      tools.insertBefore(this._saveBtn, this._btn.done);
    }
    this._layer.appendChild(panel);
    document.body.appendChild(this._layer);

    this._canvas.addEventListener('pointerdown', e => this._onDown(e));
    this._canvas.addEventListener('pointermove', e => this._onMove(e));
    this._canvas.addEventListener('pointerup', e => this._onUp(e));
    this._canvas.addEventListener('pointercancel', () => { if (this._drag) { this._drag = null; this._rr.cancelDrag(); } });
    // Keys while open: the panel's own, and nothing reaches the walk controls
    window.addEventListener('keydown', e => this._onKey(e), true);
    window.addEventListener('keyup', e => { if (this._open) e.stopImmediatePropagation(); }, true);
    window.addEventListener('resize', () => this._draw());
    _rr.onChange(() => this._sync());
    this._sync();
  }

  get isOpen(): boolean {
    return this._open;
  }

  toggle(): void {
    if (this._open) this.close();
    else this.open();
  }

  open(): void {
    if (this._rr.paused) {
      this.toast('Rearrange is off while you are in a room with friends');
      return;
    }
    this._open = true;
    this._layer.classList.remove('hidden');
    if (document.pointerLockElement) document.exitPointerLock();
    this._opts.onOpenChange?.(true);
    this._sync();
    const tick = () => {
      if (!this._open) return;
      this._draw();
      this._raf = requestAnimationFrame(tick);
    };
    this._raf = requestAnimationFrame(tick);
  }

  close(): void {
    if (!this._open) return;
    if (this._drag) { this._drag = null; this._rr.cancelDrag(); }
    this._open = false;
    this._layer.classList.add('hidden');
    cancelAnimationFrame(this._raf);
    this._opts.onOpenChange?.(false);
  }

  toast(msg: string): void {
    const t = document.createElement('div');
    t.className = 'rr-toast';
    t.textContent = msg;
    this._toasts.appendChild(t);
    while (this._toasts.children.length > 3) this._toasts.firstElementChild?.remove();
    setTimeout(() => { t.classList.add('fade-out'); setTimeout(() => t.remove(), 300); }, 3200);
  }

  // --- State ------------------------------------------------------------------------------------

  private _sync(): void {
    const sel = this._selected !== null;
    this._btn.left.disabled = !sel;
    this._btn.right.disabled = !sel;
    this._btn.undo.disabled = !this._rr.canUndo;
    this._btn.redo.disabled = !this._rr.canRedo;
    const admin = this._rr.mode === 'admin';
    const target = admin ? [] : this._rr.baseMoves;
    this._btn.reset.disabled = JSON.stringify(this._rr.moves) === JSON.stringify(target);
    if (this._lockBtn) {
      this._lockBtn.disabled = !sel;
      const locked = sel && this._rr.isLocked(this._selected!);
      this._lockBtn.querySelector('span')!.textContent = locked ? 'Unlock' : 'Lock';
    }
    if (this._saveBtn) {
      this._saveBtn.disabled = this._saving || !this._rr.dirty;
      this._saveBtn.querySelector('span')!.textContent = this._saving ? 'Saving…' : 'Save for everyone';
    }
    this._note.textContent = admin
      ? (this._rr.dirty ? 'Not saved yet' : 'Saved, everyone sees this')
      : 'Only you see these changes';
    const d = this._rr.dragging;
    this._hint.textContent = d
      ? (d.ok ? 'Fits here. Let go to place it.' : 'No room here. Let go and it moves back.')
      : sel && !admin && this._rr.isLocked(this._selected!)
        ? 'This piece stays where it is.'
        : sel
        ? (admin && this._rr.isLocked(this._selected!) ? 'Locked: visitors can\'t move it. You still can.' : 'Drag it to move, or turn it with the buttons.')
        : 'Tap or click a piece of furniture, then drag it.';
    if (this._open) this._draw();
  }

  private async _save(): Promise<void> {
    if (!this._opts.save || this._saving) return;
    this._saving = true;
    this._sync();
    try {
      await this._opts.save();
    } finally {
      this._saving = false;
      this._sync();
    }
  }

  private _turn(stepDeg: number): void {
    if (this._selected === null) return;
    this._rr.turn(this._selected, stepDeg);
  }

  // --- Plan view --------------------------------------------------------------------------------

  private _fit(): void {
    const ring = this._rr.plan.outline[0] ?? [];
    let minX = Infinity, maxX = -Infinity, minZ = Infinity, maxZ = -Infinity;
    for (const p of ring) {
      minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x);
      minZ = Math.min(minZ, p.z); maxZ = Math.max(maxZ, p.z);
    }
    if (!Number.isFinite(minX)) return;
    const w = this._canvas.clientWidth, h = this._canvas.clientHeight, pad = 12;
    const scale = Math.min((w - 2 * pad) / (maxX - minX), (h - 2 * pad) / (maxZ - minZ));
    this._view = {
      scale,
      ox: (w - (maxX - minX) * scale) / 2,
      oz: (h - (maxZ - minZ) * scale) / 2,
      minX,
      minZ,
    };
  }

  private _toPx(p: Pt): { px: number; py: number } {
    const v = this._view;
    return { px: v.ox + (p.x - v.minX) * v.scale, py: v.oz + (p.z - v.minZ) * v.scale };
  }

  private _toWorld(px: number, py: number): Pt {
    const v = this._view;
    return { x: v.minX + (px - v.ox) / v.scale, z: v.minZ + (py - v.oz) / v.scale };
  }

  private _moveOf(id: number): Move | undefined {
    const d = this._rr.dragging;
    if (d && d.id === id) return d.move;
    return this._rr.moves.find(m => m.id === id);
  }

  private _hit(p: Pt): MovableObject | null {
    // Smallest piece under the point first (a table next to a bunk)
    const under = this._rr.objects.filter(o => inside(movedCorners(o, this._moveOf(o.id)), p));
    under.sort((a, b) => area(a) - area(b));
    return under[0] ?? null;
  }

  private _draw(): void {
    const c = this._canvas;
    const dpr = window.devicePixelRatio || 1;
    const w = c.clientWidth, h = c.clientHeight;
    if (!w || !h) return;
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) {
      c.width = Math.round(w * dpr);
      c.height = Math.round(h * dpr);
    }
    this._fit();
    const ctx = c.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const poly = (pts: Pt[]) => {
      ctx.beginPath();
      pts.forEach((p, i) => { const q = this._toPx(p); if (i) ctx.lineTo(q.px, q.py); else ctx.moveTo(q.px, q.py); });
      ctx.closePath();
    };
    // Floor
    ctx.beginPath();
    for (const ring of this._rr.plan.outline) {
      ring.forEach((p, i) => { const q = this._toPx(p); if (i) ctx.lineTo(q.px, q.py); else ctx.moveTo(q.px, q.py); });
      ctx.closePath();
    }
    ctx.fillStyle = THEME.planFloor;
    ctx.fill('evenodd');
    ctx.strokeStyle = THEME.gold;
    ctx.lineWidth = 2;
    ctx.stroke();
    // Fixed pieces (tall or large): muted
    const movable = new Set(this._rr.objects.map(o => o.id));
    for (const b of this._rr.plan.boxes) {
      if (movable.has(b.id)) continue;
      poly([{ x: b.minX, z: b.minZ }, { x: b.maxX, z: b.minZ }, { x: b.maxX, z: b.maxZ }, { x: b.minX, z: b.maxZ }]);
      ctx.fillStyle = '#232a3d';
      ctx.fill();
    }
    // Movable pieces where they stand now; a moved piece keeps a faint outline of its old spot
    const drag = this._rr.dragging;
    for (const o of this._rr.objects) {
      const m = this._moveOf(o.id);
      if (m) {
        poly(movedCorners(o, undefined));
        ctx.setLineDash([3, 3]);
        ctx.strokeStyle = 'rgba(255,255,255,0.25)';
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.setLineDash([]);
      }
      const corners = movedCorners(o, m);
      poly(corners);
      const isDrag = drag?.id === o.id;
      const locked = this._rr.isLocked(o.id);
      ctx.fillStyle = isDrag ? (drag!.ok ? 'rgba(46, 204, 113, 0.55)' : 'rgba(231, 76, 60, 0.6)') : locked ? '#232a3d' : THEME.planBox;
      ctx.fill();
      if (locked && !isDrag) {
        // Small padlock in the middle of a locked piece
        const c = this._toPx({ x: corners.reduce((s, p) => s + p.x, 0) / corners.length, z: corners.reduce((s, p) => s + p.z, 0) / corners.length });
        ctx.strokeStyle = THEME.planBoxLine;
        ctx.lineWidth = 1.5;
        ctx.strokeRect(c.px - 4, c.py - 1, 8, 6);
        ctx.beginPath();
        ctx.arc(c.px, c.py - 1, 3, Math.PI, 0);
        ctx.stroke();
        poly(corners);
      }
      ctx.lineWidth = this._selected === o.id ? 2.5 : 1;
      ctx.strokeStyle = this._selected === o.id ? THEME.gold : THEME.planBoxLine;
      ctx.stroke();
    }
    // You
    const pose = this._opts.getPose();
    const q = this._toPx(pose);
    ctx.fillStyle = THEME.sky;
    ctx.beginPath();
    ctx.arc(q.px, q.py, 5, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = THEME.sky;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(q.px, q.py);
    ctx.lineTo(q.px - Math.sin(pose.yaw) * 12, q.py - Math.cos(pose.yaw) * 12);
    ctx.stroke();
  }

  // --- Input ------------------------------------------------------------------------------------

  private _eventWorld(e: PointerEvent): Pt {
    const r = this._canvas.getBoundingClientRect();
    return this._toWorld(e.clientX - r.left, e.clientY - r.top);
  }

  private _onDown(e: PointerEvent): void {
    if (e.button !== 0 && e.pointerType === 'mouse') return;
    this._fit();
    const p = this._eventWorld(e);
    const o = this._hit(p);
    this._selected = o?.id ?? null;
    if (o && this._rr.beginDrag(o.id)) {
      const base = this._rr.moves.find(m => m.id === o.id) ?? { id: o.id, dx: 0, dz: 0, turnDeg: 0 };
      this._drag = { id: o.id, start: p, base, moved: false };
      this._canvas.setPointerCapture(e.pointerId);
      this._canvas.classList.add('dragging');
    }
    this._sync();
  }

  private _onMove(e: PointerEvent): void {
    if (!this._drag) return;
    const p = this._eventWorld(e);
    const dx = p.x - this._drag.start.x, dz = p.z - this._drag.start.z;
    if (!this._drag.moved && Math.hypot(dx, dz) < 0.03) return;
    this._drag.moved = true;
    const b = this._drag.base;
    this._rr.dragTo({ id: b.id, dx: b.dx + dx, dz: b.dz + dz, turnDeg: b.turnDeg });
  }

  private _onUp(e: PointerEvent): void {
    if (!this._drag) return;
    this._canvas.releasePointerCapture?.(e.pointerId);
    this._canvas.classList.remove('dragging');
    const moved = this._drag.moved;
    this._drag = null;
    if (moved) this._rr.endDrag();
    else this._rr.cancelDrag();
  }

  private _onKey(e: KeyboardEvent): void {
    if (!this._open) return;
    const t = e.target as HTMLElement | null;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA')) return;
    const mod = e.ctrlKey || e.metaKey;
    const k = e.key.toLowerCase();
    let handled = true;
    if (k === 'escape') this.close();
    else if (mod && k === 'z' && !e.shiftKey) this._rr.undo();
    else if (mod && (k === 'y' || (k === 'z' && e.shiftKey))) this._rr.redo();
    else if (!mod && k === 'q') this._turn(LAYOUT_LIMITS.turnStepDeg);
    else if (!mod && k === 'e') this._turn(-LAYOUT_LIMITS.turnStepDeg);
    else handled = !mod; // other plain keys are swallowed so you don't walk while arranging
    if (handled) {
      e.preventDefault();
      e.stopImmediatePropagation();
    }
  }
}

function inside(poly: Pt[], p: Pt): boolean {
  let hit = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[i], b = poly[j];
    if ((a.z > p.z) !== (b.z > p.z) && p.x < ((b.x - a.x) * (p.z - a.z)) / (b.z - a.z) + a.x) hit = !hit;
  }
  return hit;
}

const area = (o: MovableObject): number => (o.lift.maxX - o.lift.minX) * (o.lift.maxZ - o.lift.minZ);
