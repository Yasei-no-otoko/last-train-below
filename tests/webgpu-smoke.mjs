// SPDX-License-Identifier: MIT
// From the repository root, with Playwright installed or on NODE_PATH:
// node tests/webgpu-smoke.mjs --time=34.5 --width=1280 --height=720 --timestamps
// Other runs: --compile, --controls or --replay, with optional --light.
// Use --tag=NAME to separate their records in build/web/.
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import path from 'node:path';

const {chromium} = createRequire(import.meta.url)('playwright');
const root = fileURLToPath(new URL('../web/', import.meta.url));
const out = fileURLToPath(new URL('../build/web/', import.meta.url));
const args = new Map(process.argv.slice(2).map(arg => arg.replace(/^--/, '').split('=')));
const option = (name, fallback) => Number(args.get(name) ?? fallback);
const times = (args.get('time') || '0,13,34,52,70').split(',').map(Number);
const width = option('width', 960), height = option('height', 540);
const frames = option('frames', 2);
const tag = args.get('tag') || 'smoke';
assert.match(tag, /^[a-zA-Z0-9_-]+$/);
assert.ok(times.every(Number.isFinite) && [width, height, frames].every(n => Number.isInteger(n) && n > 0));
const compileOnly = args.has('compile');
const options = {light: args.has('light'), timestamps: args.has('timestamps'), uhd:args.has('uhd')};
const errors = [];
const report = {width, height, frames, ...options, shots: [], errors};
const mime = {'.js':'text/javascript', '.json':'application/json', '.wgsl':'text/plain',
  '.wasm':'application/wasm', '.bin':'application/octet-stream'};

const server = createServer(async (req, res) => {
  const url = new URL(req.url, 'http://localhost/');
  if (url.pathname === '/') {
    res.writeHead(200, {'Content-Type':'text/html'});
    res.end('<!doctype html><meta charset=utf-8><link rel=icon href=data:,><style>body{margin:0}canvas{display:block}</style><canvas></canvas>');
    return;
  }
  const name = url.pathname.slice(1);
  if (!/^(?:assets\/|shaders\/)?[a-zA-Z0-9_.-]+$/.test(name) || !mime[path.extname(name)]) {
    res.writeHead(404).end();
    return;
  }
  try {
    const bytes = await readFile(path.join(root, name));
    res.writeHead(200, {'Content-Type':mime[path.extname(name)], 'Cache-Control':'no-store'});
    res.end(bytes);
  } catch {
    res.writeHead(404).end();
  }
});

let browser;
await mkdir(out, {recursive:true});
try {
  await new Promise((resolve, reject) => {
    server.on('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  const origin = 'http://127.0.0.1:' + server.address().port;
  browser = await chromium.launch({channel:args.get('channel') || 'msedge',
    headless:!args.has('headed'), args:['--enable-gpu', '--disable-sync']});
  report.browser = browser.version();
  const page = await browser.newPage({viewport:{width, height}, deviceScaleFactor:1});
  page.setDefaultTimeout(90000);
  page.on('pageerror', err => errors.push(String(err)));
  page.on('console', msg => {
    if (msg.type() === 'error') errors.push(msg.text());
    if (['log', 'error', 'warning'].includes(msg.type())) console.log(msg.text());
  });
  await page.goto(origin);
  if (args.has('controls')) {
    const {exerciseControls} = await import('./webgpu-controls.mjs');
    report.controls = await exerciseControls(page, options);
  } else if (args.has('replay')) {
    const {exerciseReplay} = await import('./webgpu-replay.mjs');
    report.integrity = await exerciseReplay(browser, origin, options.light);
  } else if (compileOnly) {
    report.programs = await page.evaluate(async () => {
      const {createPipelines} = await import('/gpu-pipelines.js');
      const adapter = await navigator.gpu?.requestAdapter({powerPreference:'high-performance'});
      if (!adapter || adapter.info?.isFallbackAdapter) throw Error('No hardware GPU');
      const device = await adapter.requestDevice();
      device.pushErrorScope('validation');
      try {
        const result = await createPipelines(device, navigator.gpu.getPreferredCanvasFormat(), () => {});
        const issue = await device.popErrorScope();
        if (issue) throw Error(issue.message);
        return Object.keys(result.programs).sort();
      } finally { device.destroy(); }
    });
    console.log(report.programs);
  } else {
    report.boot = await page.evaluate(async ({width, height, options}) => {
      const {createRenderer} = await import('/gpu.js');
      const canvas = document.querySelector('canvas');
      canvas.width = width;
      canvas.height = height;
      const renderer = window.renderer = await createRenderer(canvas, {...options,
        onLost:e => console.error(String(e)),
        onProgress:(fraction, label) => console.log(Math.round(fraction * 100) + '% ' + label)});
      renderer.resize(width, height);
      return renderer.stats;
    }, {width, height, options});
    for (const time of times) {
      const shot = await page.evaluate(async ({time, frames, light}) => {
        const r = window.renderer;
        const wait = async () => {
          const start = performance.now();
          while (r.stats.queueDepth) {
            if (performance.now() - start > 60000 || r.stats.errors) throw Error(JSON.stringify(r.stats));
            await new Promise(resolve => setTimeout(resolve, 5));
          }
        };
        let value;
        for (let i = 0; i < frames; i++) {
          const flags = 2 | (i === 0 ? 4 : 0) | (light ? 16 : 0);
          const data = r.render({time, dt:1/60, flags, x:0, y:0, jx:0, jy:0});
          if (!data || data.length !== 64 || !data.every(Number.isFinite)) throw Error('Missing Frame');
          if (Math.abs(data[15] - time) > .001 || data[31] !== flags) throw Error('Unexpected Frame ABI');
          value = [...data];
          await wait();
        }
        await r.device.queue.onSubmittedWorkDone();
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        return {time, frame:value, stats:r.stats};
      }, {time, frames, light:options.light});
      const file = tag + '-' + time + '.png';
      await page.locator('canvas').screenshot({path:path.join(out, file)});
      report.shots.push({...shot, file});
      if(options.uhd && !options.light && width===3840 && height===2160) {
        assert.deepEqual([shot.stats.width,shot.stats.height],[3840,2160]);
      }
      assert.equal(shot.stats.frames, shot.stats.completed);
      assert.equal(shot.stats.drops, 0);
      assert.equal(shot.stats.oitCapacity, 8388608);
      if (shot.stats.timestamps) {
        assert.ok(shot.stats.timingComplete);
        assert.ok(Number.isFinite(shot.stats.gpuMs) && Number.isFinite(shot.stats.gpuSpanMs));
        assert.ok(Object.hasOwn(shot.stats.timings, 'scatter'));
      }
      console.log(file, JSON.stringify(shot.stats));
      assert.equal(shot.stats.errors, 0);
      assert.equal(shot.stats.queueDepth, 0);
    }
    await page.evaluate(() => window.renderer.dispose());
  }
  assert.deepEqual(errors, []);
  report.ok = true;
} catch (error) {
  report.failure = String(error);
  throw error;
} finally {
  await browser?.close();
  server.closeAllConnections();
  server.close();
  await writeFile(path.join(out, tag + '.json'), JSON.stringify(report, null, 2) + '\n');
}
