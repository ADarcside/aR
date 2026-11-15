/**
 * Namma Space AR: the three.js side of the camera view. Phase 1 draws only the floor ring used
 * to find the floor and aim at the tape crosses. The background stays transparent, so the real
 * room from the camera shows behind everything.
 */

import * as THREE from 'three';
import { THEME } from '../ui/tokens.js';

export class ArScene {
  readonly renderer: THREE.WebGLRenderer;
  readonly scene = new THREE.Scene();
  readonly camera: THREE.PerspectiveCamera;
  private readonly ring: THREE.Mesh<THREE.RingGeometry, THREE.MeshBasicMaterial>;
  private readonly dot: THREE.Mesh<THREE.CircleGeometry, THREE.MeshBasicMaterial>;
  private readonly searchColor = new THREE.Color(THEME.white);
  private readonly foundColor = new THREE.Color(THEME.gold);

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
    this.scene.add(this.ring);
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

  render(): void {
    this.renderer.render(this.scene, this.camera);
  }

  dispose(): void {
    this.renderer.setAnimationLoop(null);
    this.ring.geometry.dispose();
    this.dot.geometry.dispose();
    this.ring.material.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
