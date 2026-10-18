/// <reference types="vite/client" />

/**
 * Ambient type declarations for three and @sparkjsdev/spark
 * (satisfies Hard Rule 2 by avoiding unapproved/unpinned dependencies)
 */

declare module 'three' {
  export class Vector3 {
    x: number;
    y: number;
    z: number;
    constructor(x?: number, y?: number, z?: number);
    set(x: number, y: number, z: number): this;
    copy(v: Vector3): this;
  }

  export class Euler {
    x: number;
    y: number;
    z: number;
    order: string;
    constructor(x?: number, y?: number, z?: number, order?: string);
    set(x: number, y: number, z: number, order?: string): this;
  }

  export class Quaternion {
    x: number;
    y: number;
    z: number;
    w: number;
    constructor(x?: number, y?: number, z?: number, w?: number);
    setFromEuler(euler: Euler): this;
    copy(q: Quaternion): this;
  }

  export class Matrix4 {
    elements: number[];
    constructor();
    fromArray(array: number[] | ArrayLike<number>, offset?: number): this;
    decompose(position: Vector3, quaternion: Quaternion, scale: Vector3): this;
  }

  export class Object3D {
    position: Vector3;
    rotation: Euler;
    quaternion: Quaternion;
    scale: Vector3;
    matrixAutoUpdate: boolean;
    matrix: Matrix4;
    matrixWorld: Matrix4;
    add(...objects: Object3D[]): this;
    remove(...objects: Object3D[]): this;
    applyMatrix4(m: Matrix4): this;
    traverse(callback: (object: Object3D) => void): void;
    dispose?(): void;
  }

  export class Scene extends Object3D {}

  export class PerspectiveCamera extends Object3D {
    aspect: number;
    fov: number;
    near: number;
    far: number;
    constructor(fov?: number, aspect?: number, near?: number, far?: number);
    updateProjectionMatrix(): void;
  }

  export interface WebGLRendererParameters {
    canvas?: HTMLCanvasElement;
    antialias?: boolean;
    alpha?: boolean;
    powerPreference?: string;
  }

  export class WebGLRenderer {
    domElement: HTMLCanvasElement;
    constructor(parameters?: WebGLRendererParameters);
    setSize(width: number, height: number, updateStyle?: boolean): void;
    setPixelRatio(value: number): void;
    render(scene: Scene, camera: PerspectiveCamera): void;
    dispose(): void;
    getContext(): WebGLRenderingContext | WebGL2RenderingContext;
  }
}

declare module '@sparkjsdev/spark' {
  import type { Object3D, WebGLRenderer } from 'three';

  export interface SparkRendererOptions {
    renderer: WebGLRenderer;
    [key: string]: unknown;
  }

  export class SparkRenderer extends Object3D {
    constructor(options: SparkRendererOptions);
    dispose(): void;
  }

  export interface SplatMeshOptions {
    url?: string;
    fileBytes?: Uint8Array | ArrayBuffer;
    onProgress?: (event: ProgressEvent) => void;
    [key: string]: unknown;
  }

  export class SplatMesh extends Object3D {
    constructor(options?: SplatMeshOptions);
    dispose(): void;
  }
}
