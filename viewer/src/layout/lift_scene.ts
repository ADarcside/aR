/**
 * Namma Space: lifted furniture in the 3D scene (Rearrange)
 *
 * Keeps the scan's hide edit and the lifted copies in step with a layout. Only moved objects (and
 * the one being dragged) are lifted; one pass over the scan lifts all of them. The hide is a
 * hard-edged box edit attached to the scan only (mesh.edits), so it never touches the copies or a
 * fill. Copies carry the angle-dependent colour (the user's pick, method B). When the scan is
 * swapped (Lite and HD), sync() notices and lifts again from the new scan.
 */

import * as THREE from 'three';
import { PackedSplats, SplatEdit, SplatEditSdf, SplatEditSdfType, SplatEditRgbaBlendMode, SplatMesh } from '@sparkjsdev/spark';
import type { MovableObject } from './objects.js';
import { selectSplats, buildCopy, type PackedSource } from './lift.js';
import type { Move } from './regrid.js';

interface Lifted {
  obj: MovableObject;
  pivot: THREE.Group;
  mesh: SplatMesh;
}

export class LiftedFurniture {
  private _lifted = new Map<number, Lifted>();
  private _edit: SplatEdit | null = null;
  private _from: SplatMesh | null = null;
  private _key = '';

  constructor(
    private readonly _scene: THREE.Scene,
    private readonly _getMesh: () => SplatMesh | null,
    private readonly _worldFromSplat: ArrayLike<number>,
    private readonly _objects: MovableObject[]
  ) {}

  /**
   * Shows the layout: lifts the objects in `ids` (moved plus the one being dragged), places each
   * at its move. Cheap when the lifted set and the scan are unchanged (only the pivots move).
   */
  sync(moves: Move[], extraIds: number[] = []): void {
    const mesh = this._getMesh();
    const ids = [...new Set([...moves.map(m => m.id), ...extraIds])].sort((a, b) => a - b);
    const key = ids.join(',');
    if (mesh !== this._from || key !== this._key) this._relift(mesh, ids);
    const byId = new Map(moves.map(m => [m.id, m]));
    for (const l of this._lifted.values()) this._place(l, byId.get(l.obj.id));
  }

  /** Moves one lifted copy without touching the layout (live drag preview) */
  preview(move: Move): void {
    const l = this._lifted.get(move.id);
    if (l) this._place(l, move);
  }

  get liftedIds(): number[] {
    return [...this._lifted.keys()];
  }

  /** Puts everything back: the scan as scanned, no copies */
  clear(): void {
    if (this._from && this._edit) this._from.edits = (this._from.edits ?? []).filter(e => e !== this._edit);
    for (const l of this._lifted.values()) {
      this._scene.remove(l.pivot);
      l.mesh.dispose();
    }
    this._lifted.clear();
    this._edit = null;
    this._from = null;
    this._key = '';
  }

  dispose(): void {
    this.clear();
  }

  private _relift(mesh: SplatMesh | null, ids: number[]): void {
    this.clear();
    const packed = mesh?.packedSplats;
    if (!mesh || !packed?.packedArray || !ids.length) {
      this._from = mesh;
      this._key = ids.join(',');
      return;
    }
    const chosen = this._objects.filter(o => ids.includes(o.id));
    const src: PackedSource = {
      packedArray: packed.packedArray,
      numSplats: packed.numSplats,
      extra: packed.extra,
      splatEncoding: packed.splatEncoding,
    };
    const sel = selectSplats(src, this._worldFromSplat, chosen.map(o => ({ ...o.lift, y0: o.y0, y1: o.y1 })));
    const edit = new SplatEdit({ rgbaBlendMode: SplatEditRgbaBlendMode.MULTIPLY, softEdge: 0, sdfSmooth: 0 });
    const sdfs: SplatEditSdf[] = [];
    mesh.updateMatrixWorld();
    const meshMatrix = mesh.matrixWorld.clone();
    chosen.forEach((o, b) => {
      const sdf = new SplatEditSdf({ type: SplatEditSdfType.BOX, opacity: 0, color: new THREE.Color(1, 1, 1) });
      sdf.position.set((o.lift.minX + o.lift.maxX) / 2, (o.y0 + o.y1) / 2, (o.lift.minZ + o.lift.maxZ) / 2);
      sdf.scale.set((o.lift.maxX - o.lift.minX) / 2, (o.y1 - o.y0) / 2, (o.lift.maxZ - o.lift.minZ) / 2);
      sdf.updateMatrixWorld();
      sdfs.push(sdf);

      const data = buildCopy(src, sel.copied[b], true);
      const copy = new SplatMesh({
        packedSplats: new PackedSplats({
          packedArray: data.packedArray,
          numSplats: data.numSplats,
          extra: data.extra,
          splatEncoding: data.splatEncoding,
        }),
        editable: false,
      });
      const inner = new THREE.Group();
      inner.position.set(-(o.lift.minX + o.lift.maxX) / 2, 0, -(o.lift.minZ + o.lift.maxZ) / 2);
      meshMatrix.decompose(copy.position, copy.quaternion, copy.scale);
      inner.add(copy);
      const pivot = new THREE.Group();
      pivot.add(inner);
      this._scene.add(pivot);
      this._lifted.set(o.id, { obj: o, pivot, mesh: copy });
    });
    edit.sdfs = sdfs;
    mesh.edits = [...(mesh.edits ?? []), edit];
    this._edit = edit;
    this._from = mesh;
    this._key = ids.join(',');
  }

  private _place(l: Lifted, m: Move | undefined): void {
    const cx = (l.obj.lift.minX + l.obj.lift.maxX) / 2;
    const cz = (l.obj.lift.minZ + l.obj.lift.maxZ) / 2;
    l.pivot.position.set(cx + (m?.dx ?? 0), 0, cz + (m?.dz ?? 0));
    l.pivot.rotation.set(0, ((m?.turnDeg ?? 0) * Math.PI) / 180, 0);
    l.pivot.updateMatrixWorld(true);
  }
}
