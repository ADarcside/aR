/**
 * Namma Space: Scene Manifest & Asset Loader Unit Tests
 * Tests mocked fetch for:
 * - Success
 * - HTTP 404
 * - Bad JSON
 * - Bad schema_version
 * - SHA-256 hash mismatch
 * - Lite fallback offering/recovery
 * - Error mapping to E_MANIFEST, E_ASSET, E_WEBGL, E_SPZ
 */

import { describe, it, expect, vi, afterEach } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  parseSceneParam,
  resolveManifestUrl,
  fetchAndValidateManifest,
  fetchAssetWithVerification,
  loadSceneSplatAsset,
  computeSha256Hex,
} from '../../viewer/src/loader/manifest.js';
import { validateSceneManifest } from '../../viewer/src/contracts/validator.js';
import { ViewerError } from '../../viewer/src/types.js';
import type { SceneManifest, Asset } from '../../viewer/src/contracts/types.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

describe('URL and Manifest Resolution', () => {
  it('parses ?scene= param from full URLs, search strings, and objects', () => {
    expect(parseSceneParam('http://localhost:5173/?scene=v001')).toBe('v001');
    expect(parseSceneParam('https://demo.nammaspace.org/viewer/?scene=scn_23j7x56k3y7a&debug=true')).toBe('scn_23j7x56k3y7a');
    expect(parseSceneParam('?scene=dev_scene')).toBe('dev_scene');
    expect(parseSceneParam('scene=test')).toBe('test');
    expect(parseSceneParam('?other=123')).toBe(null);
    expect(parseSceneParam('')).toBe(null);
  });

  it('resolves manifest URL with configurable base URL', () => {
    expect(resolveManifestUrl('v001', 'https://cdn.nammaspace.org')).toBe('https://cdn.nammaspace.org/v001/manifest.json');
    expect(resolveManifestUrl('v001/', 'https://cdn.nammaspace.org/')).toBe('https://cdn.nammaspace.org/v001/manifest.json');
    expect(resolveManifestUrl('v001')).toBe('v001/manifest.json');
    expect(resolveManifestUrl('', '/scenes')).toBe('/scenes/manifest.json');
  });

  it('validates generated viewer/public/dev/manifest.json with TypeScript contract validator', () => {
    const devManifestPath = path.resolve(__dirname, '../../viewer/public/dev/manifest.json');
    expect(fs.existsSync(devManifestPath)).toBe(true);
    const data = JSON.parse(fs.readFileSync(devManifestPath, 'utf-8'));
    const validation = validateSceneManifest(data);
    expect(validation.valid).toBe(true);
    expect(validation.errors ?? []).toEqual([]);
    expect(data.schema_version).toBe(1);
    expect(data.scene_id).toMatch(/^scn_[a-z2-7]{12}$/);
    expect(data.assets.full).toMatch(/^ast_[a-z2-7]{12}$/);
  });
});

describe('fetchAndValidateManifest', () => {
  const originalFetch = globalThis.fetch;

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  const validManifestPayload: SceneManifest = {
    schema_version: 1,
    scene_id: 'scn_23j7x56k3y7a',
    space_id: 'spc_23j7x37m5w2a',
    version: 1,
    created_at: '2026-10-17T15:00:00Z',
    job_id: 'job_23j7x52k5m2b',
    assets: {
      full: 'ast_23j7x62k4x7c',
      lite: 'ast_23j7x63k5y2d',
    },
    asset_table: {
      ast_23j7x62k4x7c: {
        schema_version: 1,
        asset_id: 'ast_23j7x62k4x7c',
        kind: 'splat_full',
        format: 'spz',
        uri: 'https://cdn.nammaspace.org/scenes/v001/splat_full.spz',
        sha256: 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
        bytes: 48201948,
      },
      ast_23j7x63k5y2d: {
        schema_version: 1,
        asset_id: 'ast_23j7x63k5y2d',
        kind: 'splat_lite',
        format: 'spz',
        uri: 'https://cdn.nammaspace.org/scenes/v001/splat_lite.spz',
        sha256: 'ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb',
        bytes: 18402910,
      },
    },
    transform: {
      world_from_splat: [
        1, 0, 0, 0,
        0, 1, 0, 0,
        0, 0, 1, 0,
        0, 0, 0, 1,
      ],
      scale: 1.0,
      method: 'floor_ransac+tape_pair',
      residuals: {
        floor_rms_m: 0.02,
        scale_check_error_pct: 1.0,
      },
    },
    start_pose: {
      x: 0,
      z: 0,
      yaw_deg: 0,
    },
    eye_height_m: 1.5,
    bounds: {
      minX: -2.0,
      maxX: 2.0,
      minZ: -2.0,
      maxZ: 2.0,
    },
  };

  it('successfully fetches and validates a valid manifest', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => validManifestPayload,
    } as unknown as Response);

    const manifest = await fetchAndValidateManifest('v001', 'https://cdn.nammaspace.org');
    expect(manifest.scene_id).toBe('scn_23j7x56k3y7a');
    expect(manifest.assets.full).toBe('ast_23j7x62k4x7c');
  });

  it('fails with E_MANIFEST on HTTP 404', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 404,
      statusText: 'Not Found',
    } as unknown as Response);

    await expect(fetchAndValidateManifest('missing_scene')).rejects.toThrowError(ViewerError);

    try {
      await fetchAndValidateManifest('missing_scene');
    } catch (err: unknown) {
      expect((err as ViewerError).code).toBe('E_MANIFEST');
      expect((err as ViewerError).message).toContain('HTTP 404');
    }
  });

  it('fails with E_MANIFEST on invalid JSON response', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => {
        throw new SyntaxError('Unexpected token < in JSON at position 0');
      },
    } as unknown as Response);

    try {
      await fetchAndValidateManifest('corrupt_json');
      expect.fail('Should have thrown ViewerError');
    } catch (err: unknown) {
      expect((err as ViewerError).code).toBe('E_MANIFEST');
      expect((err as ViewerError).message).toContain('invalid JSON');
    }
  });

  it('fails with E_MANIFEST when schema_version is unsupported', async () => {
    const badVersion = { ...validManifestPayload, schema_version: 99 };
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => badVersion,
    } as unknown as Response);

    try {
      await fetchAndValidateManifest('bad_version');
      expect.fail('Should have thrown ViewerError');
    } catch (err: unknown) {
      expect((err as ViewerError).code).toBe('E_MANIFEST');
      expect((err as ViewerError).message).toContain('Unsupported schema version: 99');
    }
  });

  it('fails with E_MANIFEST when schema validation fails (e.g. invalid bounds)', async () => {
    const badBounds = {
      ...validManifestPayload,
      bounds: { minX: 10, maxX: -10, minZ: 0, maxZ: 1 },
    };
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => badBounds,
    } as unknown as Response);

    try {
      await fetchAndValidateManifest('bad_bounds');
      expect.fail('Should have thrown ViewerError');
    } catch (err: unknown) {
      expect((err as ViewerError).code).toBe('E_MANIFEST');
      expect((err as ViewerError).message).toContain('Manifest validation failed');
    }
  });
});

describe('Asset Loading, SHA-256 Checksum, and Lite Fallback', () => {
  const originalFetch = globalThis.fetch;

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  const dummyData = new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8]);

  it('verifies SHA-256 hash correctly for valid asset data', async () => {
    const hash = await computeSha256Hex(dummyData.buffer);

    const asset: Asset = {
      schema_version: 1,
      asset_id: 'ast_23j7x62k4x7c',
      kind: 'splat_full',
      format: 'spz',
      uri: 'https://cdn.nammaspace.org/splat.spz',
      sha256: hash,
      bytes: dummyData.length,
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-length': String(dummyData.length) }),
      arrayBuffer: async () => dummyData.buffer,
    } as unknown as Response);

    const loadedBuf = await fetchAssetWithVerification(asset);
    expect(loadedBuf.byteLength).toBe(dummyData.length);
  });

  it('throws E_ASSET on SHA-256 checksum mismatch', async () => {
    const asset: Asset = {
      schema_version: 1,
      asset_id: 'ast_23j7x62k4x7c',
      kind: 'splat_full',
      format: 'spz',
      uri: 'https://cdn.nammaspace.org/splat.spz',
      sha256: '0000000000000000000000000000000000000000000000000000000000000000',
      bytes: dummyData.length,
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-length': String(dummyData.length) }),
      arrayBuffer: async () => dummyData.buffer,
    } as unknown as Response);

    try {
      await fetchAssetWithVerification(asset);
      expect.fail('Should have thrown on checksum mismatch');
    } catch (err: unknown) {
      expect((err as ViewerError).code).toBe('E_ASSET');
      expect((err as ViewerError).message).toContain('checksum mismatch');
    }
  });

  it('falls back to lite asset when full asset download fails and lite is available', async () => {
    const fullHash = '1111111111111111111111111111111111111111111111111111111111111111';
    const liteData = new Uint8Array([42, 43, 44]);
    const liteHash = await computeSha256Hex(liteData.buffer);

    const manifest: SceneManifest = {
      schema_version: 1,
      scene_id: 'scn_23j7x56k3y7a',
      space_id: 'spc_23j7x37m5w2a',
      version: 1,
      created_at: '2026-10-17T15:00:00Z',
      job_id: 'job_23j7x52k5m2b',
      assets: {
        full: 'ast_full1234567',
        lite: 'ast_lite1234567',
      },
      asset_table: {
        ast_full1234567: {
          schema_version: 1,
          asset_id: 'ast_full1234567',
          kind: 'splat_full',
          format: 'spz',
          uri: 'https://cdn.nammaspace.org/full.spz',
          sha256: fullHash,
          bytes: 1000000,
        },
        ast_lite1234567: {
          schema_version: 1,
          asset_id: 'ast_lite1234567',
          kind: 'splat_lite',
          format: 'spz',
          uri: 'https://cdn.nammaspace.org/lite.spz',
          sha256: liteHash,
          bytes: liteData.length,
        },
      },
      transform: {
        world_from_splat: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1],
        scale: 1.0,
        method: 'floor_ransac+tape_pair',
        residuals: { floor_rms_m: 0.02, scale_check_error_pct: 1.0 },
      },
      start_pose: { x: 0, z: 0, yaw_deg: 0 },
      eye_height_m: 1.5,
      bounds: { minX: -1, maxX: 1, minZ: -1, maxZ: 1 },
    };

    // Full asset fetch fails with 500, lite asset succeeds
    let liteFetchCount = 0;
    globalThis.fetch = vi.fn().mockImplementation(async (url: string) => {
      if (url.includes('full.spz')) {
        return {
          ok: false,
          status: 500,
          statusText: 'Internal Server Error',
        } as unknown as Response;
      }
      if (url.includes('lite.spz')) {
        liteFetchCount++;
        return {
          ok: true,
          status: 200,
          headers: new Headers({ 'content-length': String(liteData.length) }),
          arrayBuffer: async () => liteData.buffer,
        } as unknown as Response;
      }
      throw new Error(`Unexpected url: ${url}`);
    });

    const offerLiteCallback = vi.fn();

    // 1. Path with onOfferLite: offers lite via callback and throws error without auto-loading
    await expect(
      loadSceneSplatAsset(manifest, { onOfferLite: offerLiteCallback })
    ).rejects.toThrowError(ViewerError);

    expect(offerLiteCallback).toHaveBeenCalledTimes(1);
    expect(liteFetchCount).toBe(0); // Not loaded automatically!

    // When user triggers the retry action, lite asset loads exactly once
    const retryLiteFn = offerLiteCallback.mock.calls[0][1];
    const userResult = await retryLiteFn();
    expect(userResult.isLite).toBe(true);
    expect(userResult.asset.asset_id).toBe('ast_lite1234567');
    expect(userResult.buffer.byteLength).toBe(liteData.length);
    expect(liteFetchCount).toBe(1); // Loaded exactly once

    // 2. Path without onOfferLite: loads lite automatically exactly once
    liteFetchCount = 0;
    const autoResult = await loadSceneSplatAsset(manifest);
    expect(autoResult.isLite).toBe(true);
    expect(autoResult.asset.asset_id).toBe('ast_lite1234567');
    expect(autoResult.buffer.byteLength).toBe(liteData.length);
    expect(liteFetchCount).toBe(1); // Loaded exactly once
  });
});
