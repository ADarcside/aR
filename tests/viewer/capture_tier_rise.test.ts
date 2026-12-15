import { describe, it, expect } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { validateCapture } from '../../viewer/src/contracts/validator';

const dir = path.dirname(fileURLToPath(import.meta.url));
const base = JSON.parse(fs.readFileSync(path.join(dir, '../fixtures/capture_valid.json'), 'utf8'));

describe('capture room_dims_m.tier_rise_m (optional)', () => {
  it('old captures without it stay valid', () => {
    expect(validateCapture({ ...base, room_dims_m: { width: 9.72, length: 16.05, height: 2.78 } }).valid).toBe(true);
  });
  it('accepts a number >= 0', () => {
    expect(validateCapture({ ...base, room_dims_m: { width: 9.72, length: 16.05, height: 2.78, tier_rise_m: 3.9 } }).valid).toBe(true);
  });
  it('rejects a negative or non-number value', () => {
    expect(validateCapture({ ...base, room_dims_m: { width: 9.72, length: 16.05, height: 2.78, tier_rise_m: -1 } }).valid).toBe(false);
    expect(validateCapture({ ...base, room_dims_m: { width: 9.72, length: 16.05, height: 2.78, tier_rise_m: 'x' } }).valid).toBe(false);
  });
});
