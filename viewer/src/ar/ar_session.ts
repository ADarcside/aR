/**
 * Namma Space AR: the WebXR camera session (AR build spec, "Browser AR calls").
 *
 * Follows the three.js "ar / hit test" example and the WebXR pages on MDN:
 *   - support: navigator.xr.isSessionSupported('immersive-ar')
 *   - session: requestSession('immersive-ar') with hit-test and dom-overlay required, anchors optional;
 *     the HUD element is the overlay root, so the normal page buttons stay usable in AR
 *   - drawing: renderer.xr with the 'local' reference space and renderer.setAnimationLoop
 *   - floor: a hit test source from the 'viewer' space gives the surface at the screen centre
 *
 * Only the oldest, most widely shipped WebXR calls are used. Nothing here allocates per frame.
 */

import type { ArScene } from './ar_scene.js';
import { classifySupport, type SupportResult } from './ar_state.js';
import { isFloorFacing, upDot } from './floor.js';

/** What the session reports each camera frame */
export interface ArFrameInfo {
  /** Time stamp from the frame loop (ms) */
  time: number;
  /** True while the phone knows where it is (a viewer pose exists) */
  tracking: boolean;
  /** Pose of the floor point at the screen centre (column-major 4x4), or null when there is none */
  floorMatrix: Float32Array | null;
  /** Height of the phone above that floor point (m), or null */
  heightAboveFloorM: number | null;
  /** Pose of the nearest surface of any kind at the screen centre, or null (aiming feedback) */
  anyMatrix: Float32Array | null;
  /** Debug: hit test results this frame, and the tilt of the nearest one from facing up (degrees) */
  hitCount: number;
  firstTiltDeg: number | null;
}

export async function checkArSupport(): Promise<SupportResult> {
  const xr = (navigator as Navigator & { xr?: XRSystem }).xr;
  let arSupported = false;
  if (xr) {
    try {
      arSupported = await xr.isSessionSupported('immersive-ar');
    } catch {
      // Blocked by a permissions policy or a browser bug: treat as not supported
      arSupported = false;
    }
  }
  return classifySupport({ secure: window.isSecureContext, hasXr: Boolean(xr), arSupported });
}

export class ArSession {
  private session: XRSession | null = null;
  private hitSource: XRHitTestSource | null = null;
  private refSpace: XRReferenceSpace | null = null;
  private readonly info: ArFrameInfo = {
    time: 0,
    tracking: false,
    floorMatrix: null,
    heightAboveFloorM: null,
    anyMatrix: null,
    hitCount: 0,
    firstTiltDeg: null,
  };
  private readonly floorMatrix = new Float32Array(16);
  private readonly anyMatrix = new Float32Array(16);

  constructor(
    private readonly view: ArScene,
    private readonly onFrame: (info: ArFrameInfo) => void,
    private readonly onEnd: () => void
  ) {}

  get running(): boolean {
    return this.session !== null;
  }

  /** True when the phone granted WebXR anchors (used from phase 2 to keep the alignment locked) */
  get hasAnchors(): boolean {
    return Boolean(this.session?.enabledFeatures?.includes('anchors'));
  }

  /**
   * Opens the camera view. Must be called straight from a tap (the browser needs the user's
   * gesture), before any other await. Throws the browser's error when the session cannot start.
   */
  async start(overlayRoot: HTMLElement): Promise<void> {
    if (this.session) return;
    const xr = (navigator as Navigator & { xr?: XRSystem }).xr;
    if (!xr) throw new Error('WebXR is not available');
    const session = await xr.requestSession('immersive-ar', {
      requiredFeatures: ['hit-test', 'dom-overlay'],
      optionalFeatures: ['anchors'],
      domOverlay: { root: overlayRoot },
    });
    this.session = session;
    session.addEventListener('end', this.handleEnd);
    try {
      const renderer = this.view.renderer;
      renderer.xr.setReferenceSpaceType('local');
      // Set the loop before the session: three.js stops its page-rate loop on 'sessionstart', but
      // setAnimationLoop() after it would start a second loop that runs without an XR frame
      renderer.setAnimationLoop(this.frame);
      await renderer.xr.setSession(session);
      this.refSpace = renderer.xr.getReferenceSpace();
      const viewerSpace = await session.requestReferenceSpace('viewer');
      this.hitSource = (await session.requestHitTestSource?.({ space: viewerSpace })) ?? null;
      if (!this.hitSource) throw new Error('This phone did not give a floor hit test');
    } catch (err) {
      // Half-started: close it so the page goes back to Ready cleanly
      void session.end().catch(() => undefined);
      throw err;
    }
  }

  /** Closes the camera view; resolves once the browser has ended the session. */
  async end(): Promise<void> {
    const s = this.session;
    if (!s) return;
    try {
      await s.end();
    } catch {
      // Already ending
    }
  }

  private readonly frame = (time: number, frame?: XRFrame): void => {
    // Only camera frames count; a page-rate call (no XRFrame) would report "no tracking"
    if (!frame) return;
    const info = this.info;
    info.time = time;
    info.floorMatrix = null;
    info.heightAboveFloorM = null;
    info.tracking = false;
    info.anyMatrix = null;
    info.hitCount = 0;
    info.firstTiltDeg = null;
    if (this.refSpace) {
      const viewerPose = frame.getViewerPose(this.refSpace);
      info.tracking = Boolean(viewerPose);
      const hits = this.hitSource ? frame.getHitTestResults(this.hitSource) : [];
      info.hitCount = hits.length;
      for (const hit of hits) {
        const pose = hit.getPose(this.refSpace);
        if (!pose) continue;
        const o = pose.transform.orientation;
        if (!info.anyMatrix) {
          this.anyMatrix.set(pose.transform.matrix);
          info.anyMatrix = this.anyMatrix;
          info.firstTiltDeg = (Math.acos(Math.max(-1, Math.min(1, upDot(o.x, o.y, o.z, o.w)))) * 180) / Math.PI;
        }
        // Only surfaces facing up count (floor, not walls); the first such hit is the nearest
        if (!isFloorFacing(o.x, o.y, o.z, o.w)) continue;
        this.floorMatrix.set(pose.transform.matrix);
        info.floorMatrix = this.floorMatrix;
        if (viewerPose) info.heightAboveFloorM = viewerPose.transform.position.y - pose.transform.position.y;
        break;
      }
    }
    this.onFrame(info);
    this.view.render();
  };

  private readonly handleEnd = (): void => {
    const s = this.session;
    s?.removeEventListener('end', this.handleEnd);
    this.view.renderer.setAnimationLoop(null);
    try {
      this.hitSource?.cancel();
    } catch {
      // The source ends with the session anyway
    }
    this.hitSource = null;
    this.refSpace = null;
    this.session = null;
    this.onEnd();
  };
}
