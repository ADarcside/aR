/**
 * Namma Space AR: entry for ar.html (AR build spec). Reads the link, loads the small scene files
 * (manifest and places; never the 3D room model), and wires the state machine, the overlay and
 * the WebXR session together.
 *
 * Phase 1 (skeleton): support check, Start AR, floor ring, Exit. After the floor is found the page
 * stops at "align A" and says that two-tap alignment comes in the next update.
 */

import { ArMachine, IN_SESSION, type ArState, type SupportResult } from './ar_state.js';
import { ArHud, type HudView } from './ar_hud.js';
import { ArScene } from './ar_scene.js';
import { ArSession, checkArSupport, type ArFrameInfo } from './ar_session.js';
import { FloorWatch } from './floor.js';
import { arTarget, viewerUrlFromAr } from './links.js';
import { loadLang, phrase, saveLang, type Lang, type PhraseKey } from './phrases.js';
import { fetchAndValidateManifest, fetchAssetWithVerification, parseSceneParam } from '../loader/manifest.js';
import { validatePoiSet } from '../nav/pois.js';
import { resolvePoiRef } from '../nav/share.js';
import type { POI } from '../contracts/types.js';

/** What the page knows about the room once the small scene files are in */
type SceneInfo =
  | { status: 'loading' }
  | { status: 'failed' }
  | { status: 'ok'; name: string; pois: POI[]; target: POI | null };

/** How often the live height line is refreshed in the camera view (ms) */
const DETAIL_EVERY_MS = 250;

const UNSUPPORTED_DETAIL: Record<Exclude<SupportResult, 'ok'>, PhraseKey> = {
  insecure: 'unsupportedInsecure',
  'no-webxr': 'unsupportedNoWebxr',
  'no-ar': 'unsupportedNoAr',
};

function bootstrap(): void {
  const host = document.getElementById('ar-hud');
  if (!host) throw new Error('#ar-hud not found');

  const sceneId = parseSceneParam() || (import.meta.env.VITE_DEFAULT_SCENE as string) || 'dev';
  const baseUrl = (import.meta.env.VITE_PUBLIC_BASE_URL as string) || '';
  const targetRef = arTarget(window.location.href);
  const backUrl = viewerUrlFromAr(window.location.href);

  let lang: Lang = loadLang();
  let support: SupportResult = 'ok';
  let scene: SceneInfo = { status: 'loading' };
  /** Why Start AR failed, kept as a phrase so it follows the language switch */
  let startError: { key: PhraseKey; vars?: Record<string, string | number> } | null = null;
  let closedNote = false;
  let busy = false;
  let view: ArScene | null = null;
  let session: ArSession | null = null;
  const floor = new FloorWatch();
  let lastDetailAt = -Infinity;

  const machine = new ArMachine();
  const t = (key: PhraseKey, vars?: Record<string, string | number>) => phrase(lang, key, vars);
  const langLabel = () => t('langSwitch');

  const hud = new ArHud(host, {
    onStart: () => void startAr(),
    onExit: () => void exitToViewer(),
    onBack: () => window.location.assign(backUrl),
    onLang: () => {
      lang = lang === 'en' ? 'hi' : 'en';
      saveLang(lang);
      render();
    },
  });

  function readyView(): HudView {
    const lines: string[] = [];
    let title = t('readyTitleNone');
    if (scene.status === 'ok') {
      lines.push(t('sceneLoaded', { scene: scene.name, n: scene.pois.length }));
      if (scene.target) title = t('readyTitleTo', { place: scene.target.name });
      else if (targetRef) lines.push(t('placeNotFound'));
      else lines.push(t('readyNoPlace'));
    } else if (scene.status === 'failed') {
      lines.push(t('sceneMissing'));
    }
    if (closedNote && !startError) lines.push(t('arClosed'));
    return {
      kind: 'ready',
      kicker: 'Namma Space AR',
      title,
      lines,
      error: startError ? t(startError.key, startError.vars) : null,
      start: busy ? t('starting') : t('startAr'),
      busy,
      safety: t('safety'),
      back: t('backToRoom'),
      lang: langLabel(),
    };
  }

  function sessionView(state: ArState): HudView {
    const found = state !== 'find-floor';
    return {
      kind: 'session',
      message: found ? t('floorFound') : t('findFloor'),
      detail: '',
      note: found ? t('phase1Note') : '',
      exit: t('exit'),
      lang: langLabel(),
    };
  }

  function render(): void {
    hud.setLangAttr(lang);
    document.documentElement.lang = lang;
    const state = machine.state;
    lastDetailAt = -Infinity;
    if (state === 'check') hud.render({ kind: 'checking', message: t('checking') });
    else if (state === 'unsupported')
      hud.render({
        kind: 'unsupported',
        title: t('unsupportedTitle'),
        detail: t(UNSUPPORTED_DETAIL[support as Exclude<SupportResult, 'ok'>] ?? 'unsupportedNoAr'),
        back: t('backToRoom'),
        lang: langLabel(),
      });
    else if (state === 'ready') hud.render(readyView());
    else hud.render(sessionView(state));
  }

  machine.onChange(() => render());

  const onFrame = (info: ArFrameInfo): void => {
    const state = machine.state;
    if (state === 'find-floor') {
      // White ring on any surface while searching, so aiming shows something; only floor counts
      view?.setRing(info.floorMatrix ?? info.anyMatrix, false);
      if (floor.update(info.time, info.floorMatrix !== null)) machine.send('floor-steady');
    } else if (IN_SESSION.has(state)) {
      view?.setRing(info.floorMatrix, true);
    }
    if (info.time - lastDetailAt >= DETAIL_EVERY_MS) {
      lastDetailAt = info.time;
      const h = info.heightAboveFloorM;
      const height = h !== null && h > 0 ? t('heightAbove', { m: h.toFixed(2) }) : '';
      // Phase 1 test line: tracking, surfaces found, tilt of the nearest one (0 = flat floor)
      const tilt = info.firstTiltDeg === null ? '-' : `${Math.round(info.firstTiltDeg)}°`;
      const debug = `track ${info.tracking ? 'yes' : 'no'} · hits ${info.hitCount} · tilt ${tilt}`;
      hud.setDetail(height ? `${height}\n${debug}` : debug);
    }
  };

  const onEnd = (): void => {
    floor.reset();
    view?.setRing(null, false);
    if (IN_SESSION.has(machine.state)) {
      closedNote = true;
      startError = null;
    }
    if (!machine.send('session-ended')) render();
  };

  async function startAr(): Promise<void> {
    if (busy || machine.state !== 'ready') return;
    view ??= new ArScene();
    session ??= new ArSession(view, onFrame, onEnd);
    busy = true;
    startError = null;
    closedNote = false;
    // No render before start(): the session request must run inside the tap, before any await
    const pending = session.start(hud.root);
    render();
    try {
      await pending;
      busy = false;
      floor.reset();
      machine.send('session-started');
    } catch (err) {
      busy = false;
      const name = err instanceof DOMException ? err.name : '';
      const msg = err instanceof Error ? err.message : String(err);
      startError =
        name === 'NotAllowedError' ? { key: 'cameraDenied' } : { key: 'startFailed', vars: { reason: msg || name || 'unknown' } };
      console.warn('[AR] Session failed to start:', err);
      render();
    }
  }

  async function exitToViewer(): Promise<void> {
    if (session?.running) await session.end();
    window.location.assign(backUrl);
  }

  // Scene files and the support check run side by side; neither blocks the other
  void (async () => {
    try {
      const manifest = await fetchAndValidateManifest(sceneId, baseUrl);
      let pois: POI[] = [];
      const poisId = manifest.assets.pois;
      if (poisId && manifest.asset_table[poisId]) {
        const buf = await fetchAssetWithVerification(manifest.asset_table[poisId]);
        const data = JSON.parse(new TextDecoder().decode(buf)) as unknown;
        const errs = validatePoiSet(data);
        if (errs.length > 0) throw new Error(`Invalid pois.json: ${errs.join('; ')}`);
        pois = (data as { pois: POI[] }).pois;
      }
      scene = { status: 'ok', name: manifest.scene_id, pois, target: resolvePoiRef(pois, targetRef) };
    } catch (err) {
      console.warn('[AR] Room data could not be loaded:', err);
      scene = { status: 'failed' };
    }
    if (machine.state === 'ready') render();
  })();

  render();
  void checkArSupport().then(result => {
    support = result;
    machine.send(result === 'ok' ? 'supported' : 'unsupported');
  });
}

bootstrap();
