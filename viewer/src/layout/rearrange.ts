/**
 * Namma Space: Rearrange controller (move furniture, visitor mode)
 *
 * Holds the private layout (this device only), its undo/redo, and applies it everywhere: the
 * walkable grid for movement, routes and the minimap, the tags that follow their object, and the
 * lifted copies in the 3D scene. The original room is never edited: no moves = the scan as it is.
 * Any error while applying falls back to the original room with a one-line notice.
 */

import type * as THREE from 'three';
import type { SplatMesh } from '@sparkjsdev/spark';
import type { NavGrid, POI } from '../contracts/types.js';
import { buildFloorPlanWithMasks, type FloorPlan } from '../nav/floorplan.js';
import { NavPlanner } from '../nav/astar.js';
import { movableObjects, type MovableObject } from './objects.js';
import { patchGrid } from './regrid.js';
import { LiftedFurniture } from './lift_scene.js';
import {
  LayoutHistory, LAYOUT_LIMITS, normalizeMoves, followers, layoutPois, blockedCellsFor, checkDrop,
  keepClearSpots, loadMoves, saveMoves, type DropContext, type DropVerdict, type Move,
} from './layout.js';

export interface RearrangeHost {
  sceneId: string;
  /** sha256 of grid.json: a layout is tied to the scan it was made on */
  gridHash: string;
  /** The published grid (never edited) */
  grid: NavGrid;
  start: { x: number; z: number };
  scene: THREE.Scene;
  getMesh: () => SplatMesh | null;
  worldFromSplat: ArrayLike<number>;
  getPose: () => { x: number; z: number };
  /** The tags as published */
  getPois: () => POI[];
  /** Puts a grid in use for walking, routes and the minimap (the original or a patched one) */
  applyGrid: (grid: NavGrid) => void;
  /** Puts the tags as they appear with the layout in use */
  applyPois: (pois: POI[]) => void;
  /** Tells the minimap where moved objects are drawn */
  applyPlanMoves: (objects: MovableObject[], moves: Move[], movedPoiIds: Set<string>) => void;
  toast: (msg: string) => void;
  /** ?layout=off: start from the original, never load the saved layout */
  layoutOff?: boolean;
}

const REASON: Record<Exclude<DropVerdict, { ok: true }>['reason'], string> = {
  blocked: 'Not enough space there',
  outside: 'That spot is outside the room',
  start: 'Keep the starting spot clear',
  door: 'Keep the door clear',
  you: 'You are standing there',
  limit: `At most ${LAYOUT_LIMITS.maxMoved} pieces can be moved`,
};

export class RearrangeController {
  readonly objects: MovableObject[];
  readonly plan: FloorPlan;
  private readonly _ctx: DropContext;
  private readonly _history: LayoutHistory;
  private readonly _lift: LiftedFurniture;
  private _follow = new Map<string, number>();
  private _paused = false;
  private _drag: { id: number; blocked: Uint8Array; move: Move; verdict: DropVerdict } | null = null;
  private _listeners: (() => void)[] = [];

  constructor(private readonly _host: RearrangeHost) {
    const built = buildFloorPlanWithMasks(_host.grid);
    if (!built) throw new Error('no floor plan for this grid');
    this.plan = built.plan;
    this.objects = movableObjects(_host.grid, built.plan, built.masks);
    this._ctx = { grid: _host.grid, floor: built.masks.floor, objects: this.objects };
    const saved = _host.layoutOff ? [] : normalizeMoves(loadMoves(_host.sceneId, _host.gridHash), this.objects);
    this._history = new LayoutHistory(saved);
    this._lift = new LiftedFurniture(_host.scene, _host.getMesh, _host.worldFromSplat, this.objects, { grid: _host.grid, floor: built.masks.floor });
    this._follow = followers(this.objects, _host.getPois());
  }

  get moves(): Move[] {
    return this._history.current;
  }

  get canUndo(): boolean {
    return this._history.canUndo;
  }

  get canRedo(): boolean {
    return this._history.canRedo;
  }

  get paused(): boolean {
    return this._paused;
  }

  get dragging(): { id: number; move: Move; ok: boolean } | null {
    return this._drag ? { id: this._drag.id, move: this._drag.move, ok: this._drag.verdict.ok } : null;
  }

  /** Called whenever the layout, the drag or the pause changes (the panel redraws) */
  onChange(cb: () => void): void {
    this._listeners.push(cb);
  }

  /** The published tags changed (loaded later than the grid, or edited) */
  refreshPois(): void {
    this._follow = followers(this.objects, this._host.getPois());
    this._apply(false);
  }

  /** Applies the saved layout once at start */
  start(): void {
    this._apply(false);
  }

  /** Per frame: keeps the lifted copies in step (a Lite / HD swap lifts them again) */
  update(): void {
    if (this._paused) return;
    try {
      this._lift.sync(this.moves, this._drag ? [this._drag.id] : []);
      if (this._drag) this._lift.preview(this._drag.move);
    } catch (err) {
      this._fail(err);
    }
  }

  /** Multiplayer rooms: the private layout is paused (everyone sees the original), not deleted */
  setPaused(on: boolean): void {
    if (on === this._paused) return;
    this._paused = on;
    this._drag = null;
    this._apply(false);
  }

  // --- Moving -----------------------------------------------------------------------------------

  /** Starts moving one object; its current move (or none) is the starting point */
  beginDrag(id: number): boolean {
    if (this._paused || !this.objects.some(o => o.id === id)) return false;
    const current = this.moves.find(m => m.id === id) ?? { id, dx: 0, dz: 0, turnDeg: 0 };
    this._drag = { id, blocked: blockedCellsFor(this._ctx, this.moves, id), move: current, verdict: { ok: true } };
    this._emit();
    return true;
  }

  /** Live drag: where the object would go (the copy follows; green or red ghost from the verdict) */
  dragTo(move: Move): DropVerdict {
    if (!this._drag) return { ok: false, reason: 'blocked' };
    this._drag.move = { ...move, id: this._drag.id };
    this._drag.verdict = this._check(this._drag.move, this._drag.blocked);
    this._lift.preview(this._drag.move);
    this._emit();
    return this._drag.verdict;
  }

  /** Drops: a good spot becomes one undo step; a bad one snaps the object back */
  endDrag(): DropVerdict {
    const d = this._drag;
    if (!d) return { ok: false, reason: 'blocked' };
    this._drag = null;
    if (d.verdict.ok) this._record(this.moves.filter(m => m.id !== d.id).concat(d.move));
    else this._host.toast(`${REASON[d.verdict.reason]}. Moved back.`);
    this._apply(false);
    return d.verdict;
  }

  cancelDrag(): void {
    if (!this._drag) return;
    this._drag = null;
    this._apply(false);
  }

  /** Turns an object by a step (degrees, + = counter-clockwise seen from above) where it stands */
  turn(id: number, stepDeg: number): DropVerdict {
    if (this._paused) return { ok: false, reason: 'blocked' };
    const current = this.moves.find(m => m.id === id) ?? { id, dx: 0, dz: 0, turnDeg: 0 };
    const next = { ...current, turnDeg: current.turnDeg + stepDeg };
    const verdict = this._check(next, blockedCellsFor(this._ctx, this.moves, id));
    if (!verdict.ok) {
      this._host.toast(`${REASON[verdict.reason]} to turn it`);
      return verdict;
    }
    this._record(this.moves.filter(m => m.id !== id).concat(next));
    this._apply(false);
    return verdict;
  }

  undo(): void {
    if (this._paused || !this._history.undo()) return;
    this._apply(true);
  }

  redo(): void {
    if (this._paused || !this._history.redo()) return;
    this._apply(true);
  }

  /** Back to the room as scanned (one undo step) */
  reset(): void {
    if (this._paused) return;
    if (this._record([])) this._apply(true);
  }

  dispose(): void {
    this._lift.dispose();
    this._listeners = [];
  }

  // --- Internals --------------------------------------------------------------------------------

  private _check(move: Move, blocked: Uint8Array): DropVerdict {
    const moved = new Set(this.moves.map(m => m.id));
    moved.add(move.id);
    const spots = keepClearSpots(this._host.start, this._host.getPois(), this._host.getPose(), this._host.grid.agent_radius_m);
    return checkDrop(this._ctx, blocked, move, spots, moved.size);
  }

  private _record(moves: Move[]): boolean {
    const clean = normalizeMoves(moves, this.objects);
    const changed = this._history.push(clean);
    if (changed) saveMoves(this._host.sceneId, this._host.gridHash, clean);
    return changed;
  }

  /** Puts the current layout (or the original, while paused) in use everywhere */
  private _apply(fromHistory: boolean): void {
    const moves = this._paused ? [] : this.moves;
    if (fromHistory) saveMoves(this._host.sceneId, this._host.gridHash, this.moves);
    try {
      const patched = patchGrid(this._host.grid, this.objects, moves).grid;
      this._host.applyGrid(patched);
      this._host.applyPois(layoutPois(this._host.getPois(), this.objects, moves, this._follow));
      this._host.applyPlanMoves(this.objects, moves, this._movedPoiIds(moves));
      this._lift.sync(moves, this._drag ? [this._drag.id] : []);
      if (moves.length && !fromHistory) this._warnUnreachable(patched, moves);
    } catch (err) {
      this._fail(err);
    }
    this._emit();
  }

  /** After a change: says which tags can no longer be reached from the start (a warning only) */
  private _warnUnreachable(grid: NavGrid, moves: Move[]): void {
    const planner = new NavPlanner(grid);
    const pois = layoutPois(this._host.getPois(), this.objects, moves, this._follow);
    const cut = pois.filter(p => !planner.findPath(this._host.start, p.approach ?? p.position)).map(p => p.name);
    if (cut.length) this._host.toast(`Path blocked: ${cut.slice(0, 3).join(', ')}${cut.length > 3 ? ` and ${cut.length - 3} more` : ''} can't be reached`);
  }

  private _movedPoiIds(moves: Move[]): Set<string> {
    const ids = new Set(moves.map(m => m.id));
    return new Set([...this._follow].filter(([, obj]) => ids.has(obj)).map(([poi]) => poi));
  }

  private _fail(err: unknown): void {
    console.warn('[Rearrange] could not apply the layout, showing the original room', err);
    try {
      this._lift.clear();
      this._host.applyGrid(this._host.grid);
      this._host.applyPois(this._host.getPois());
      this._host.applyPlanMoves(this.objects, [], new Set());
    } catch {
      // Nothing more to undo
    }
    this._paused = true;
    this._host.toast('Rearrange hit a problem, so the original room is back');
  }

  private _emit(): void {
    for (const cb of this._listeners) cb();
  }
}
