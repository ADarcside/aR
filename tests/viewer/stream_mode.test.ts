import { describe, it, expect } from 'vitest';
import { parseStreamMode, parseLodScale } from '../../viewer/src/renderer/stream_mode.js';

describe('streaming switches (experimental, off by default)', () => {
  it('is off with no switch', () => {
    expect(parseStreamMode('')).toBe('off');
    expect(parseStreamMode('?scene=x&quality=full')).toBe('off');
  });
  it('?lod=1 and ?stream=1 turn the modes on', () => {
    expect(parseStreamMode('?lod=1')).toBe('lod');
    expect(parseStreamMode('?stream=1')).toBe('stream');
    expect(parseStreamMode('?lod=1&stream=1')).toBe('stream');
  });
  it('VITE_STREAM=1 only changes the default; the URL can turn it off', () => {
    expect(parseStreamMode('', '1')).toBe('stream');
    expect(parseStreamMode('?stream=0', '1')).toBe('off');
    expect(parseStreamMode('', '0')).toBe('off');
  });
  it('lodscale is clamped to 0.5..2', () => {
    expect(parseLodScale('')).toBeNull();
    expect(parseLodScale('?lodscale=abc')).toBeNull();
    expect(parseLodScale('?lodscale=1.5')).toBe(1.5);
    expect(parseLodScale('?lodscale=9')).toBe(2);
    expect(parseLodScale('?lodscale=0.1')).toBe(0.5);
  });
});
