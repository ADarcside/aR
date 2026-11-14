/**
 * Namma Space AR: the three.js side of the camera view. The background stays transparent, so the
 * real room from the camera shows behind everything.
 *
 * - The floor ring (aiming) and the tap dots live in AR space.
 * - Everything placed from the scan (mark crosses, preview pins) lives in `sceneRoot`, written in
 *   plain scene coordinates. Alignment only sets sceneRoot's turn and shift (spec, "Apply").
 */

import * as THREE from 'three';
import { THEME } from '../ui/tokens.js';
import type { Alignment, FloorPoint, Vec3 } from './align.js';

/** Height of a preview pin's ball above the floor (m) */
const PIN_TOP_M = 1.1;

export interface PinSpec {
  name: string;
  x: number;
  z: number;
}

export class ArScene {
  readonly renderer: THREE.WebGLRenderer;
  readonly scene = new THREE.Scene();
  readonly camera: THREE.PerspectiveCamera;
  /** Scene-coordinate content; hidden until aligned */
  readonly sceneRoot = new THREE.Group();
  private readonly ring: THREE.Mesh<THREE.RingGeometry, THREE.MeshBasicMaterial>;
  private readonly dot: THREE.Mesh<THREE.CircleGeometry, THREE.MeshBasicMaterial>;
  private readonly searchColor = new THREE.Color(THEME.white);
  private readonly foundColor = new THREE.Color(THEME.gold);
  private readonly tapGroup = new THREE.Group();
  private readonly marksGroup = new THREE.Group();
  private readonly pinsGroup = new THREE.Group();
  private readonly gold = new THREE.MeshBasicMaterial({ color: THEME.gold });
  private readonly white = new THREE.MeshBasicMaterial({ color: THEME.white });
  private readonly tapGeo = new THREE.CircleGeometry(0.03, 20).rotateX(-Math.PI / 2);
  private readonly poleGeo = new THREE.CylinderGeometry(0.008, 0.008, PIN_TOP_M, 8).translate(0, PIN_TOP_M / 2, 0);
  private readonly ballGeo = new THREE.SphereGeometry(0.045, 16, 12);
  private readonly barGeo = new THREE.BoxGeometry(0.34, 0.006, 0.03);

  constructor() {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(window.devicePixelRatio);
    this.renderer.setSize(window.innerWidth, window.innerHeight);
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.xr.enabled = true;
    // Kept in the page like the three.js AR example; it is transparent and sits under the overlay
    Object.assign(this.renderer.domElement.style, { position: 'fixed', inset: '0', zIndex: '0' });
    document.body.appendChild(this.renderer.domElement);

    this.camera = new THREE.PerspectiveCamera(70, window.innerWidth / window.innerHeight, 0.01, 60);

    // Flat ring lying on the floor; its pose comes straight from the hit test each frame
    const geometry = new THREE.RingGeometry(0.11, 0.15, 48).rotateX(-Math.PI / 2);
    const material = new THREE.MeshBasicMaterial({ color: this.searchColor, transparent: true, opacity: 0.9 });
    this.ring = new THREE.Mesh(geometry, material);
    this.ring.matrixAutoUpdate = false;
    this.ring.visible = false;
    // Centre dot, so aiming at the middle of a tape cross is easy
    this.dot = new THREE.Mesh(new THREE.CircleGeometry(0.012, 16).rotateX(-Math.PI / 2), material);
    this.ring.add(this.dot);
    this.scene.add(this.ring, this.tapGroup, this.sceneRoot);
    this.sceneRoot.add(this.marksGroup, this.pinsGroup);
    this.sceneRoot.visible = false;
  }

  /** Puts the ring at a hit pose (column-major 4x4 from WebXR), or hides it when `matrix` is null. */
  setRing(matrix: Float32Array | null, found: boolean): void {
    if (!matrix) {
      this.ring.visible = false;
      return;
    }
    this.ring.matrix.fromArray(matrix);
    this.ring.visible = true;
    this.ring.material.color.copy(found ? this.foundColor : this.searchColor);
  }

  /** A small white dot where a tap landed (AR space), so the person sees what was recorded. */
  addTapDot(p: Vec3): void {
    const m = new THREE.Mesh(this.tapGeo, this.white);
    m.position.set(p.x, p.y + 0.003, p.z);
    this.tapGroup.add(m);
  }

  clearTapDots(): void {
    this.tapGroup.clear();
  }

  /** Applies an alignment: scene coordinates inside sceneRoot land on the real room. */
  setAlignment(al: Alignment | null): void {
    if (!al) {
      this.sceneRoot.visible = false;
      return;
    }
    this.sceneRoot.rotation.set(0, al.theta, 0);
    this.sceneRoot.position.set(al.t.x, al.t.y, al.t.z);
    this.sceneRoot.visible = true;
  }

  /** Gold crosses on the floor where the scan says the tape crosses are, with their labels. */
  setMarks(a: FloorPoint, b: FloorPoint, labelA: string, labelB: string): void {
    this.clearGroup(this.marksGroup);
    for (const [p, label] of [
      [a, labelA],
      [b, labelB],
    ] as const) {
      const cross = new THREE.Group();
      const bar1 = new THREE.Mesh(this.barGeo, this.gold);
      const bar2 = new THREE.Mesh(this.barGeo, this.gold);
      bar1.rotation.y = Math.PI / 4;
      bar2.rotation.y = -Math.PI / 4;
      cross.add(bar1, bar2);
      cross.position.set(p.x, 0.004, p.z);
      const tag = this.label(label, 0.12);
      tag.position.set(0, 0.2, 0);
      cross.add(tag);
      this.marksGroup.add(cross);
    }
  }

  /** Preview pins standing on places from the tag data, with their names. */
  setPins(pins: PinSpec[]): void {
    this.clearGroup(this.pinsGroup);
    for (const p of pins) {
      const pin = new THREE.Group();
      pin.add(new THREE.Mesh(this.poleGeo, this.gold));
      const ball = new THREE.Mesh(this.ballGeo, this.gold);
      ball.position.y = PIN_TOP_M;
      pin.add(ball);
      const tag = this.label(p.name, 0.15);
      tag.position.y = PIN_TOP_M + 0.14;
      pin.add(tag);
      pin.position.set(p.x, 0, p.z);
      this.pinsGroup.add(pin);
    }
  }

  render(): void {
    this.renderer.render(this.scene, this.camera);
  }

  dispose(): void {
    this.renderer.setAnimationLoop(null);
    this.clearGroup(this.marksGroup);
    this.clearGroup(this.pinsGroup);
    this.clearTapDots();
    for (const g of [this.ring.geometry, this.dot.geometry, this.tapGeo, this.poleGeo, this.ballGeo, this.barGeo]) g.dispose();
    for (const m of [this.ring.material, this.gold, this.white]) m.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }

  /** Text label that always faces the phone; `heightM` is its height in the room. */
  private label(text: string, heightM: number): THREE.Sprite {
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d')!;
    const font = '600 44px "Space Grotesk", system-ui, sans-serif';
    ctx.font = font;
    const w = Math.ceil(ctx.measureText(text).width) + 40;
    canvas.width = w;
    canvas.height = 72;
    ctx.font = font;
    ctx.fillStyle = 'rgba(10, 15, 30, 0.82)';
    ctx.beginPath();
    ctx.roundRect(0, 0, w, 72, 16);
    ctx.fill();
    ctx.fillStyle = THEME.white;
    ctx.textBaseline = 'middle';
    ctx.fillText(text, 20, 38);
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true }));
    sprite.scale.set((heightM * w) / 72, heightM, 1);
    sprite.renderOrder = 2;
    return sprite;
  }

  /** Removes a group's children and frees their label textures (shared geometry stays). */
  private clearGroup(g: THREE.Group): void {
    g.traverse(o => {
      if (o instanceof THREE.Sprite) {
        o.material.map?.dispose();
        o.material.dispose();
      }
    });
    g.clear();
  }
}
