// SPDX-License-Identifier: MIT
// Local MP4 playback with software decoding, no WebGPU and no remote requests.
import assert from 'node:assert/strict';
import {createReadStream} from 'node:fs';
import {mkdir, readFile, stat, writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import {createRequire} from 'node:module';
import {extname} from 'node:path';
import {parseArgs} from 'node:util';

const {chromium} = createRequire(import.meta.url)('playwright');
const {values:opt} = parseArgs({options:{
  file:{type:'string'}, channel:{type:'string', default:'msedge'},
  tag:{type:'string', default:'fallback'}, quick:{type:'boolean'},
}});
assert.match(opt.tag, /^[\w-]+$/);
const web = new URL('../web/', import.meta.url);
const out = new URL('../build/web/', import.meta.url);
const file = opt.file || new URL('assets/film.mp4', web);
const report = {ok:false, quick:!!opt.quick, steps:[], errors:[], requests:0, ranges:0, decoders:{}};
const mime = {'.html':'text/html; charset=utf-8', '.js':'text/javascript', '.css':'text/css',
  '.jpg':'image/jpeg', '.svg':'image/svg+xml', '.ttf':'font/ttf', '.wav':'audio/wav'};
const movie = '/assets/film.mp4';
let browser, page, origin, hdrUrl, fault;

function streamMovie(req, res) {
  report.requests++;
  if (fault === '404') return res.writeHead(404).end();
  if (fault === 'corrupt') return res.writeHead(200, {'Content-Type':'video/mp4'}).end('invalid');
  const bytes = report.bytes;
  const range = req.headers.range;
  let start = 0, end = bytes - 1;
  const headers = {'Content-Type':'video/mp4', 'Accept-Ranges':'bytes', 'Cache-Control':'no-store'};
  if (range) {
    const parts = /^bytes=(\d*)-(\d*)$/.exec(range);
    if (parts) {
      start = parts[1] ? Number(parts[1]) : Math.max(0, bytes - Number(parts[2]));
      if (parts[1] && parts[2]) end = Math.min(end, Number(parts[2]));
    }
    if (!parts || start > end) return res.writeHead(416, {'Content-Range':'bytes */' + bytes}).end();
    headers['Content-Range'] = 'bytes ' + start + '-' + end + '/' + bytes;
    report.ranges++;
  }
  headers['Content-Length'] = end - start + 1;
  res.writeHead(range ? 206 : 200, headers);
  if (req.method === 'HEAD') return res.end();
  const stream = createReadStream(file, {start, end});
  res.on('close', () => stream.destroy());
  stream.on('error', () => res.destroy());
  stream.pipe(res);
}
const server = createServer(async (req,res) => {
  const path = new URL(req.url, 'http://localhost/').pathname;
  if (path === movie) return streamMovie(req, res);
  const name = path === '/' ? 'index.html' : path.slice(1);
  const type = mime[extname(name)];
  if (!type || !/^(?:assets\/(?:(?:fonts|audio)\/)?)?[\w.-]+$/.test(name)) return res.writeHead(404).end();
  try {
    const data = await readFile(new URL(name, web));
    res.writeHead(200, {'Content-Type':type}).end(data);
  } catch { res.writeHead(404).end(); }
});

const loc = id => page.locator('#' + id);
const key = key => page.keyboard.press(key);
const click = id => loc(id).click();
const tap = id => loc(id).tap();
const state = (s, timeout) => page.locator('body[data-state="' + s + '"]').waitFor({timeout});
const time = () => loc('preview').evaluate(v => v.currentTime);
function step(name) { report.steps.push(name); console.log(name); }
function message(error) {
  return String(error.message || error).split('\n')[0].replace(/(?:[a-z]:[\\/]|https?:\/\/)\S+/gi,'[location]');
}

async function open({touch = false, noGPU = false, failure = null, pending = null, locale = 'en-US'} = {}) {
  if (page) await page.close();
  fault = failure;
  const before = report.requests;
  page = await browser.newPage({
    viewport:touch ? {width:390,height:844} : {width:768,height:432},
    hasTouch:touch, isMobile:touch, serviceWorkers:'block', locale,
  });
  page.setDefaultTimeout(12000);
  await page.context().route('**/*', route => {
    if (new URL(route.request().url()).origin === origin) return route.continue();
    report.errors.push('Unexpected off-origin request');
    return route.abort();
  });
  page.on('pageerror', e => report.errors.push(message(e)));
  page.on('response', r => {
    const path = new URL(r.url()).pathname;
    if (r.status() >= 400 && !(failure === '404' && path === movie && r.status() === 404)) {
      report.errors.push(r.status() + ' ' + path);
    }
  });
  page.on('console', msg => {
    if (msg.type() === 'error' && !(failure && msg.location().url === origin + movie)) {
      report.errors.push(message(msg.text()));
    }
  });
  // Chromium's Media domain exposes the decoder actually selected. Retain no URLs.
  const cdp = await page.context().newCDPSession(page);
  cdp.on('Media.playerPropertiesChanged', ({properties}) => {
    for (const {name,value} of properties) {
      if (['kVideoDecoderName','kAudioDecoderName','kIsPlatformVideoDecoder'].includes(name)) {
        report.decoders[name] = value;
      }
    }
  });
  await cdp.send('Media.enable');
  if (noGPU) await page.addInitScript(() => Object.defineProperty(navigator,'gpu',{value:undefined}));
  if (pending) {
    await page.addInitScript(observeStartup);
    if (pending !== 'failure') {
      await page.route(origin + '/gpu.js', route => route.fulfill({
        contentType:'text/javascript', body:mockRenderer,
      }));
    }
    await page.goto(origin + (pending === 'return' ? '/?film=1' : '/'), {waitUntil:'domcontentloaded'});
    await state('loading');
    const wide = page.viewportSize().width >= 650;
    assert.equal(await loc('screening').isVisible(), !!hdrUrl && wide);
    await page.waitForFunction(() => !!window.probe.resolveAdapter);
    assert.ok(await loc('film').isDisabled());
    await page.waitForFunction(() => Number.isFinite(window.probe.delayMs));
    const delay = await page.evaluate(() => window.probe.delayMs);
    assert.ok(delay >= 4475, 'The loading shortcut should wait for the slow-start timer');
    assert.ok(await loc('doors').isDisabled());
    assert.equal(report.requests, before, 'The waiting screen fetched the MP4 without a gesture');
    return Math.round(delay);
  }
  await page.goto(origin + (noGPU ? '/' : '/?fallback'));
  await state('fallback');
  assert.equal(report.requests, before, 'The film loaded before a user gesture');
  if (noGPU) assert.equal(await page.evaluate(() => !!navigator.gpu), false);
  assert.ok(await loc('watch').isVisible());
  assert.ok(await loc('doors').isDisabled());
  assert.equal(await loc('preview').getAttribute('src'), null);
}
async function languageChoice() {
  await open({locale:'ja-JP'});
  const language = () => page.locator('html').getAttribute('lang');
  assert.equal(await language(), 'ja');
  assert.equal(await loc('studies').getAttribute('href'), './studies.html?lang=ja');
  await click('lang');
  assert.equal(await language(), 'en');
  assert.equal(await loc('studies').getAttribute('href'), './studies.html?lang=en');
  const url = new URL(page.url());
  assert.ok(url.searchParams.has('fallback'));
  assert.equal(url.searchParams.get('lang'), 'en');
  await page.reload();
  await state('fallback');
  assert.equal(await language(), 'en');
  step('Japanese browser landing and explicit English override across reload');
}
// Only the adapter and successful renderer are simulated. Keep the shipped
// player, progress timer, Web Audio graph and MP4 running in the real browser.
function observeStartup() {
  const p = window.probe = {requests:0, frames:0, sources:0, rewinds:0, replaced:0, seeks:0};
  Object.defineProperty(navigator, 'gpu', {value:{
    requestAdapter() {
      p.requests++;
      p.requested = performance.now();
      const film = document.querySelector('#film');
      const observer = new MutationObserver(() => {
        if (!film.disabled) {
          p.delayMs = performance.now() - p.requested;
          observer.disconnect();
        }
      });
      observer.observe(film, {attributeFilter:['disabled']});
      return new Promise(resolve => { p.resolveAdapter = resolve; });
    },
  }});
  const start = AudioBufferSourceNode.prototype.start;
  AudioBufferSourceNode.prototype.start = function(...args) {
    p.sources++;
    return start.apply(this, args);
  };
  document.addEventListener('seeking', e => {
    if (p.record && e.target.id === 'preview') p.seeks++;
  }, true);
  function sample() {
    if (p.record) {
      const v = document.querySelector('#preview');
      const progress = document.querySelector('#timeline').value;
      if (v.hidden || document.body.dataset.state !== 'playing') p.replaced++;
      if (v.currentTime + .05 < p.video || progress + .05 < p.progress) p.rewinds++;
      p.video = v.currentTime;
      p.progress = progress;
    }
    requestAnimationFrame(sample);
  }
  requestAnimationFrame(sample);
}
async function createRenderer(canvas, {onProgress, onLost}) {
  const p = window.probe;
  onProgress(.02);
  await navigator.gpu.requestAdapter();
  onProgress(.42);
  await new Promise(resolve => { p.finish = resolve; });
  p.lose = () => onLost(new Error('Simulated device loss'));
  onProgress(1);
  const stats = {completed:0};
  const frame = new Float32Array(64);
  frame[18] = -17;
  frame[27] = -1;
  return {
    stats, dispose() {},
    resize(w,h) { canvas.width = w; canvas.height = h; p.resized = true; },
    render({flags}) {
      if (!p.frames) p.firstFlags = flags;
      stats.completed = ++p.frames;
      return frame;
    },
  };
}
const mockRenderer = 'export ' + createRenderer.toString();

async function slowStart(mode) {
  step('Slow graphics startup / ' + mode);
  const fail = mode === 'failure';
  const delayMs = await open({pending:mode, touch:mode === 'return'});
  if (!fail) {
    // Hold shader compilation after the real audio assets begin preloading.
    await page.evaluate(() => window.probe.resolveAdapter({}));
    await page.waitForFunction(() => !!window.probe.finish);
  }
  const progress = () => page.locator('#loading progress').evaluate(el => el.value);
  const loaded = await progress();
  if (mode === 'return') await tap('film');
  else if (mode === 'paused') await key('f');
  else await click('film');
  await advancing(.35);
  const initial = await time();
  if (mode === 'paused') { await key('p'); await paused(); }
  if (mode === 'return') {
    await tap('return');
    await state('loading');
    assert.equal(await progress(), loaded);
    assert.ok(await loc('film').isEnabled());
    assert.ok(await loc('preview').evaluate(v => v.paused && v.hidden));
  }
  if (mode === 'ended') {
    await key('p');
    await paused();
    await seek(report.media.duration - .8);
    await key('p');
    await state('ended');
  }
  const observing = !['return','ended'].includes(mode);
  const before = await page.evaluate(({fail,observing}) => {
    const p = window.probe;
    p.video = document.querySelector('#preview').currentTime;
    p.progress = document.querySelector('#timeline').value;
    p.record = observing;
    if (fail) p.resolveAdapter(null); // Real createRenderer handles an absent adapter.
    else p.finish();
    return {time:p.video, frames:p.frames, sources:p.sources};
  }, {fail,observing});
  if (!fail) await page.waitForFunction(() => window.probe.resized);
  if (observing) {
    if (mode === 'paused') {
      assert.equal(await paused(), before.time);
      await key('Space');
    }
    await advancing(before.time);
    if (mode === 'lost') {
      const at = await time();
      await page.evaluate(() => window.probe.lose());
      await advancing(at);
    }
    await key('m');
    await key('m');
    await click('info');
    const at = await paused();
    await click('dismiss');
    await advancing(at);
    assert.ok(await time() > initial);
  } else if (mode === 'ended') {
    await state('ended');
    assert.ok(await loc('againFilm').isVisible());
    assert.equal(await page.locator('#ending .hdrlink').isVisible(), !!hdrUrl);
    assert.ok(await loc('screening').isHidden());
  }
  const checks = await page.evaluate(() => {
    const p = window.probe;
    p.record = false;
    const sounds = performance.getEntriesByType('resource').filter(r => r.name.endsWith('.wav'));
    return {requests:p.requests, frames:p.frames, sources:p.sources, rewinds:p.rewinds,
      replaced:p.replaced, seeks:p.seeks, warmups:sounds.length};
  });
  // A valid Back can already have started the station scene by the time
  // resize is observed. Use the pre-completion counters for that branch.
  if (mode === 'return') {
    checks.sources = before.sources;
    checks.frames = before.frames;
  }
  const result = {mode,delayMs, ...checks};
  (report.startup ??= []).push(result);
  assert.equal(checks.requests, 1, 'Returning restarted adapter initialization');
  assert.equal(checks.sources, 0, 'The interactive soundtrack started before returning');
  assert.equal(checks.frames, 0, 'The interactive scene replaced the MP4');
  assert.equal(checks.rewinds + checks.replaced + checks.seeks, 0, 'The film restarted or switched');
  if (observing) await click('return');
  if (fail || mode === 'lost') {
    if (fail) assert.equal(checks.warmups, 0, 'A failed adapter started the interactive soundtrack download');
    await state('fallback');
    assert.ok(await loc('watch').isVisible());
    return;
  }
  if (mode === 'ended') await click('replay');
  await state('ready');
  await page.locator('body.gpu').waitFor();
  assert.ok(await loc('doors').isEnabled());
  assert.ok(await loc('preview').evaluate(v => v.hidden && v.paused));
  assert.equal(await page.evaluate(() => window.probe.firstFlags & 2), 0, 'Film query overrode Back');
  // Positive control for the Web Audio observer above.
  await click('station');
  await page.waitForFunction(() => window.probe.sources > 0);
  result.sourcesAfterReturn = await page.evaluate(() => window.probe.sources);
}

async function links() {
  const anchors = await page.locator('a.hdrlink').evaluateAll(items =>
    items.map(a => ({hidden:a.hidden, url:a.getAttribute('href') || '', target:a.target, rel:a.rel})));
  assert.equal(anchors.length, 4);
  if (hdrUrl) {
    const url = new URL(hdrUrl);
    assert.equal(url.protocol, 'https:');
    const id = url.hostname === 'youtu.be' ? url.pathname.slice(1) :
      /^(www\.)?youtube\.com$/.test(url.hostname) && url.pathname === '/watch' && url.searchParams.get('v');
    assert.match(id || '', /^[\w-]{11}$/);
  }
  for (const a of anchors) {
    assert.equal(a.hidden, !hdrUrl);
    assert.equal(a.url, hdrUrl);
    assert.equal(a.target, '_blank');
    assert.match(a.rel, /noopener/);
  }
  assert.equal(await page.locator('#fallback .hdrlink').isVisible(), !!hdrUrl);
  assert.equal(await loc('screening').isVisible(), false, 'Duplicate film link over fallback');
  await click('info');
  assert.equal(await page.locator('#ticket .hdrlink').isVisible(), !!hdrUrl);
  await click('dismiss');
  await loc('ticket').waitFor({state:'hidden'});
}
async function advancing(t = 0) {
  await state('playing');
  await page.waitForFunction(before => {
    const v = document.querySelector('#preview');
    return !v.hidden && !v.paused && !v.error && v.videoWidth > 0 && v.currentTime > before + .2 &&
      v.getVideoPlaybackQuality().totalVideoFrames > 1 && document.querySelector('#timeline').value > before;
  }, t);
}
async function paused() {
  await page.locator('body.paused[data-state="playing"]').waitFor();
  assert.ok(await loc('preview').evaluate(v => v.paused && !v.error && !v.hidden));
  const at = await time();
  await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
  assert.equal(await time(), at);
  return at;
}
async function seek(t) {
  // The progress bar displays time. Seek through the real video element.
  await loc('preview').evaluate((v, t) => { v.currentTime = t; }, t);
  await page.waitForFunction(t => {
    const v = document.querySelector('#preview');
    return !v.seeking && Math.abs(v.currentTime - t) < .05 && v.readyState >= 2;
  }, t);
}
async function fullscreen() {
  if (!await loc('screen').isVisible()) return 'unavailable';
  await click('screen');
  await page.waitForFunction(() => document.fullscreenElement || document.querySelector('#screen').hidden);
  if (!await page.evaluate(() => !!document.fullscreenElement)) return 'denied';
  await click('screen');
  await page.waitForFunction(() => !document.fullscreenElement);
  return 'entered and exited';
}

async function captionChecks() {
  step('Film captions follow seeks and the selected language while paused');
  assert.equal(await loc('cc').getAttribute('aria-pressed'), 'false');
  assert.ok(await loc('caption').isHidden());
  await key('c');
  assert.equal(await loc('cc').getAttribute('aria-pressed'), 'true');
  await seek(40.5);
  await loc('caption').filter({hasText:'two-note chime returns'}).waitFor();
  assert.equal(await loc('timer').textContent(), '00:40');
  assert.ok(Math.abs(await loc('timeline').evaluate(e => e.value) - 40.5) < .05);
  await click('lang');
  assert.equal(await loc('caption').textContent(),'（同じ二音が響く）');
  await seek(42.1);
  await loc('caption').filter({hasText:'三音目'}).waitFor();
  await click('lang');
  assert.match(await loc('caption').textContent(),/third note/);
  await seek(63);
  await loc('caption').waitFor({state:'hidden'});
  await seek(68.8);
  await loc('caption').filter({hasText:'distant low call'}).waitFor();
  assert.equal(await loc('timer').textContent(), '01:08');
  await seek(12.4);
  await loc('caption').filter({hasText:'departure board'}).waitFor();
  assert.equal(await loc('timer').textContent(), '00:12');
  assert.ok(Math.abs(await loc('timeline').evaluate(e => e.value) - 12.4) < .05);
  await click('cc');
  assert.ok(await loc('caption').isHidden());
  assert.equal(await loc('cc').getAttribute('aria-pressed'), 'false');
  await paused();
}

async function desktop() {
  step('Forced fallback, link policy and keyboard playback');
  await open();
  await links();
  await loc('watch').press('Enter');
  await advancing();
  report.media = await loc('preview').evaluate(v => ({
    duration:v.duration, width:v.videoWidth, height:v.videoHeight, rate:v.playbackRate,
  }));
  assert.ok(Math.abs(report.media.duration - 72) < .25);
  assert.equal(report.media.rate, 1);
  await key('m');
  assert.equal(await loc('preview').evaluate(v => v.muted), true);
  await key('m');
  assert.equal(await loc('preview').evaluate(v => v.muted), false);
  await key('p');
  const stopped = await paused();
  report.fullscreen = await fullscreen();
  await key('Space');
  await advancing(stopped);
  step('Seek to the reunion and the end');
  await key('p');
  await paused();
  await captionChecks();
  await seek(34);
  await key('p');
  await advancing(34);
  await key('p');
  await paused();
  await seek(report.media.duration - 1);
  await key('p');
  await state('ended');
  assert.ok(await loc('preview').evaluate(v => v.ended && v.hidden));
  assert.ok(await loc('againFilm').isHidden());
  await click('replay');
  await advancing();
  assert.ok(await time() < 5);
  if (!opt.quick) {
    step('Complete replay at normal speed');
    await state('ended', 110000);
    assert.ok(await loc('preview').evaluate(v => v.ended && !v.error));
    report.quality = await loc('preview').evaluate(v => {
      const q = v.getVideoPlaybackQuality();
      return {total:q.totalVideoFrames,dropped:q.droppedVideoFrames};
    });
    assert.ok(report.quality.total > report.quality.dropped);
  }
}
async function mobile() {
  step('Absent WebGPU, touch, mute, details and return');
  await open({touch:true, noGPU:true});
  await tap('watch');
  await advancing();
  await tap('pause');
  const at = await paused();
  await tap('cc');
  assert.equal(await loc('cc').getAttribute('aria-pressed'), 'true');
  await tap('cc');
  assert.equal(await loc('cc').getAttribute('aria-pressed'), 'false');
  await tap('sound');
  assert.ok(await loc('preview').evaluate(v => v.muted));
  await tap('pause');
  await advancing(at);
  await tap('info');
  const reading = await paused();
  await tap('dismiss');
  await advancing(reading);
  await tap('return');
  await state('fallback');
  assert.ok(await loc('preview').evaluate(v => v.hidden && v.paused));
  await tap('watch');
  await advancing();
  assert.ok(await loc('preview').evaluate(v => v.muted));
}
async function mediaErrors() {
  for (const failure of ['404','corrupt']) {
    step('Recovery from ' + failure + ' media');
    await open({noGPU:true, failure});
    await click('watch');
    await loc('reason').filter({hasText:'preview could not load'}).waitFor();
    await state('fallback');
    assert.ok(await loc('watch').isHidden());
    assert.ok(await loc('retry').isVisible());
    fault = null;
    await click('retry');
    await loc('watch').waitFor({state:'visible'});
    await click('watch');
    await advancing();
  }
}
async function delayed(action) {
  step('Interrupt before the first response with ' + action);
  await open();
  let unblock;
  const gate = new Promise(resolve => { unblock = resolve; });
  await page.route(origin + movie, async route => {
    await gate;
    await route.continue();
  });
  try {
    const request = page.waitForRequest(origin + movie);
    await click('watch');
    await request;
    if (action === 'details') await click('info');
    else await key(action === 'return' ? 'r' : 'p');
    await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
    if (action === 'return') {
      await state('fallback');
      assert.ok(await loc('watch').isVisible(), 'Return disabled the film after interrupting play()');
    } else {
      assert.equal(await page.locator('body').getAttribute('data-state'), 'playing',
        'Pausing a pending play() was reported as a media failure');
      await paused();
    }
  } finally { unblock(); }
  if (action === 'return') await click('watch');
  else if (action === 'details') await click('dismiss');
  else await key('p');
  await advancing();
}

await mkdir(out, {recursive:true});
try {
  const source = await readFile(new URL('main.js', web), 'utf8');
  const configured = source.match(/\bconst\s+hdrUrl\s*=\s*(['"])(.*?)\1/);
  assert.ok(configured, 'Check how the page configures its YouTube link');
  hdrUrl = configured[2];
  report.hdrConfigured = !!hdrUrl;
  const info = await stat(file).catch(() => null);
  assert.ok(info?.isFile() && info.size > 0, 'Stage web/assets/film.mp4 or use --file=PATH');
  report.bytes = info.size;
  await new Promise((resolve,reject) => {
    server.on('error',reject);
    server.listen(0,'127.0.0.1',resolve);
  });
  origin = 'http://127.0.0.1:' + server.address().port;
  browser = await chromium.launch({channel:opt.channel, headless:true, args:[
    '--disable-sync', '--mute-audio', '--disable-gpu', '--disable-webgpu', '--disable-accelerated-video-decode',
  ]});
  report.browser = browser.version();
  await languageChoice();
  await desktop();
  await mobile();
  await mediaErrors();
  for (const action of ['pause','return','details']) await delayed(action);
  for (const mode of ['playing','paused','return','failure','ended','lost']) await slowStart(mode);
  assert.ok(report.ranges > 0, 'Expected HTTP range playback');
  assert.ok(report.decoders.kAudioDecoderName && report.decoders.kVideoDecoderName);
  assert.equal(String(report.decoders.kIsPlatformVideoDecoder), 'false', 'Expected software decoding');
  assert.deepEqual(report.errors, []);
  report.ok = true;
} catch (error) {
  process.exitCode = 1;
  report.failure = message(error);
  if (page && !page.isClosed()) {
    report.screen = await page.evaluate(() => {
      const v = document.querySelector('#preview');
      return {state:document.body.dataset.state, classes:document.body.className, focus:document.activeElement.id,
        time:v?.currentTime, paused:v?.paused, hidden:v?.hidden, error:v?.error?.code};
    }).catch(() => null);
  }
  console.error(report.failure, report.screen, report.errors);
} finally {
  await browser?.close();
  server.closeAllConnections();
  server.close();
  await writeFile(new URL(opt.tag + '.json',out), JSON.stringify(report,null,2) + '\n');
}
