// Viewer load/FPS benchmark for the experimental ?lod=1 / ?stream=1 switches (headless Chromium, software GL:
// absolute FPS is far below a real GPU, so compare variants against each other, never against a phone).
// Usage: node tools/stream_bench.mjs <url> <label> [desktop|phone] [out.json] [shots_dir]
// Scripted walk: hold W for 20 s while sweeping the view with the arrow keys; FPS = median of 1 s windows.
import { createRequire } from 'node:module';
import { writeFileSync, mkdirSync } from 'node:fs';
const require = createRequire(process.cwd() + '/viewer/package.json');
const { chromium, devices } = require('playwright');

const [url, label, profile = 'desktop', out, shots] = process.argv.slice(2);
const phone = profile === 'phone';
const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
const ctx = await browser.newContext(phone ? { ...devices['iPhone 13'] } : { viewport: { width: 640, height: 360 } });
const page = await ctx.newPage();
const cdp = await ctx.newCDPSession(page);
await cdp.send('Network.enable');
if (phone) await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });

let bytes = 0, lastData = 0, firstFrameBytes = null;
cdp.on('Network.dataReceived', e => { bytes += e.encodedDataLength; lastData = Date.now(); });
const logs = [];
page.on('console', m => { if (['error', 'warning'].includes(m.type()) || m.text().includes('[Viewer]')) logs.push(`${m.type()}: ${m.text().slice(0, 200)}`); });
page.on('pageerror', e => logs.push('pageerror: ' + String(e).slice(0, 200)));

const t0 = Date.now();
await page.goto(url, { waitUntil: 'commit' });
// First usable frame = the loading overlay has faded out
await page.waitForFunction(() => { const el = document.querySelector('.ld-gate'); const c = el?.closest('[class*=hidden]') || (el && getComputedStyle(el).visibility === 'hidden'); return !!document.querySelector('#viewer-canvas') && (document.querySelector('.hidden .ld-gate') !== null || c); }, null, { timeout: 600000, polling: 100 });
const overlayMs = Date.now() - t0;
// First splats on screen: a flat clear colour compresses to a tiny PNG, a scene does not
const clip = phone ? { x: 40, y: 250, width: 300, height: 300 } : { x: 100, y: 130, width: 440, height: 200 };
let firstFrame = null;
// Pixel spread of the clip, measured in the page: the clear colour is flat, a scene is not
const spread = async png => page2.evaluate(async b64 => {
  const img = new Image(); img.src = 'data:image/png;base64,' + b64; await img.decode();
  const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0);
  const d = g.getImageData(0, 0, c.width, c.height).data; let m = 0, q = 0, n = d.length / 4;
  for (let i = 0; i < d.length; i += 4) { const v = d[i] + d[i + 1] + d[i + 2]; m += v; q += v * v; }
  m /= n; return Math.sqrt(q / n - m * m);
}, png.toString('base64'));
const page2 = await ctx.newPage(); await page2.goto('about:blank');
while (Date.now() - t0 < 600000) {
  let png = null;
  try { png = await page.screenshot({ clip, timeout: 120000 }); } catch { break; }
  if (await spread(png) > 12) { firstFrame = Date.now() - t0; firstFrameBytes = bytes; break; }
  await new Promise(r => setTimeout(r, 200));
}
if (firstFrame === null) { console.log(JSON.stringify({ label, profile, url, overlayHiddenMs: overlayMs, firstFrameMs: null, note: 'no splats on screen within 10 min or page stopped responding', mbTotal: +(bytes / 1e6).toFixed(1), logs: logs.slice(0, 8) })); await browser.close(); process.exit(0); }
// Full quality = no splat bytes arriving for 3 s (lite->full swap done, or all near pages in)
while (Date.now() - lastData < 3000 && Date.now() - t0 < 600000) await new Promise(r => setTimeout(r, 250));
const fullQuality = lastData - t0;

await page.evaluate(() => { window.__fr = []; let last = performance.now(); const tick = t => { window.__fr.push(t - last); last = t; requestAnimationFrame(tick); }; requestAnimationFrame(tick); });
const shot = async n => { if (shots) { mkdirSync(shots, { recursive: true }); try { await page.screenshot({ path: `${shots}/${label}-${profile}-${n}.png`, timeout: 240000 }); } catch { logs.push("screenshot " + n + " timed out"); } } };
await shot('start');
await page.keyboard.down('KeyW');
for (let i = 0; i < 20; i++) {
  await page.keyboard.down(i % 8 < 4 ? 'ArrowRight' : 'ArrowLeft');
  await page.waitForTimeout(1000);
  await page.keyboard.up(i % 8 < 4 ? 'ArrowRight' : 'ArrowLeft');
  if (i === 9) await shot('mid');
}
await page.keyboard.up('KeyW');
await shot('end');
const frames = await page.evaluate(() => window.__fr.slice(1));
// 1 s windows of frame times -> fps
const fps = []; let acc = 0, n = 0;
for (const d of frames) { acc += d; n++; if (acc >= 1000) { fps.push((n * 1000) / acc); acc = 0; n = 0; } }
fps.sort((a, b) => a - b);
const median = fps.length ? fps[Math.floor(fps.length / 2)] : frames.length / 20;
const result = { label, profile, url, overlayHiddenMs: overlayMs, firstFrameMs: firstFrame, fullQualityMs: fullQuality, mbBeforeFirstFrame: +(firstFrameBytes / 1e6).toFixed(1), mbTotal: +(bytes / 1e6).toFixed(1), medianFps: +median.toFixed(2), frames: frames.length, logs: logs.slice(0, 12) };
console.log(JSON.stringify(result));
if (out) writeFileSync(out, JSON.stringify(result, null, 2));
await browser.close();
