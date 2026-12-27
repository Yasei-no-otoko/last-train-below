// SPDX-License-Identifier: MIT
// Exercises the shipping app, including its WASM and shaders. See docs/WEB.md.
import assert from 'node:assert/strict';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import {createServer} from 'node:http';
import {createRequire} from 'node:module';
import {extname} from 'node:path';
import {parseArgs} from 'node:util';

const {chromium} = createRequire(import.meta.url)('playwright');
const {values:options} = parseArgs({options:{
  channel:{type:'string', default:'msedge'}, tag:{type:'string', default:'journey'},
  film:{type:'boolean'}, 'fallback-only':{type:'boolean'},
}});
const fallbackOnly = !!options['fallback-only'];
assert.ok(!fallbackOnly || !options.film, 'Choose --film or --fallback-only');
assert.match(options.tag, /^[a-zA-Z0-9_-]+$/);
const root = new URL('../web/', import.meta.url);
const output = new URL('../build/web/', import.meta.url);
const report = {channel:options.channel, fallbackOnly, film:!!options.film, ok:false,
  steps:[], errors:[], missingFilm:0};
const mime = {'.html':'text/html; charset=utf-8', '.css':'text/css', '.js':'text/javascript',
  '.svg':'image/svg+xml', '.jpg':'image/jpeg', '.ttf':'font/ttf', '.wav':'audio/wav',
  '.wasm':'application/wasm', '.json':'application/json', '.wgsl':'text/plain', '.bin':'application/octet-stream'};
const server = createServer(async (req, res) => {
  const path = new URL(req.url, 'http://localhost/').pathname;
  const name = path === '/' ? 'index.html' : path.slice(1);
  // Keep the missing-film branch reproducible even after an MP4 is staged.
  if (path === '/assets/film.mp4') report.missingFilm++;
  const type = mime[extname(name)];
  if (!type || !/^(?:assets\/(?:audio\/|fonts\/)?|shaders\/)?[\w.-]+$/.test(name)) {
    return res.writeHead(404).end();
  }
  try {
    const bytes = await readFile(new URL(name, root));
    res.writeHead(200, {'Content-Type':type, 'Cache-Control':'no-store'}).end(bytes);
  } catch { res.writeHead(404).end(); }
});

let browser, page, origin;
const loc = selector => page.locator(selector);
const click = id => loc('#' + id).click();
const visible = id => loc('#' + id).waitFor({state:'visible'});
const hidden = id => loc('#' + id).waitFor({state:'hidden'});
const state = (name, timeout) => loc('body[data-state="' + name + '"]').waitFor({timeout});
const press = key => page.keyboard.press(key);
const timeline = () => loc('#timeline').evaluate(el => el.value);
function step(label) {
  report.steps.push(label);
  console.log(label);
}
function reason(error) {
  const lines = String(error.message || error).split('\n');
  return [lines[0], lines.find(line => line.includes('waiting for locator('))]
    .filter(Boolean).join(' ').replace(/(?:[a-z]:[\\/]|https?:\/\/)\S+/gi,'[location]');
}
async function open(portrait, query) {
  if (page) await page.close();
  page = await browser.newPage({
    viewport:portrait ? {width:390,height:844} : {width:768,height:432},
    locale:portrait ? 'ja-JP' : 'en-US',
    isMobile:portrait, hasTouch:portrait, deviceScaleFactor:1, serviceWorkers:'block',
  });
  page.setDefaultTimeout(12000);
  await page.context().route('**/*', route => {
    if (new URL(route.request().url()).origin === origin) return route.continue();
    report.errors.push('Request outside the loopback origin');
    return route.abort();
  });
  page.on('pageerror', e => report.errors.push(reason(e)));
  page.on('response', response => {
    const path = new URL(response.url()).pathname;
    if (response.status() >= 400 && !(path === '/assets/film.mp4' && response.status() === 404)) {
      report.errors.push(response.status() + ' ' + path);
    }
  });
  page.on('console', msg => {
    if (msg.type() !== 'error' || msg.location().url === origin + '/assets/film.mp4') return;
    report.errors.push(reason(msg.text()));
  });
  await page.goto(origin + '/?' + query, {waitUntil:'domcontentloaded'});
}
async function ready() {
  await loc('body.gpu[data-state="ready"], body[data-state="fallback"]').waitFor({timeout:65000});
  assert.equal(await loc('body').getAttribute('data-state'), 'ready', 'Hardware WebGPU did not start');
  await visible('doors');
  assert.ok(await loc('#doors').isEnabled());
  await page.evaluate(() => document.fonts.ready.then(() => true));
}
async function board(open) {
  await loc('#station[aria-pressed="' + open + '"]').waitFor();
  if (open) await hidden('doors');
  else await visible('doors');
}
async function advance(value) {
  await page.waitForFunction(before => document.querySelector('#timeline').value > before + .1, value);
}
async function freeze() {
  await loc('body.paused').waitFor();
  const t = await timeline();
  await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
  assert.equal(await timeline(), t, 'Playback advanced while paused');
  return t;
}

async function portrait() {
  step('Portrait / missing MP4 and translated recovery');
  await open(true, 'fallback&light&lang=ja');
  await state('fallback');
  assert.equal(await loc('html').getAttribute('lang'), 'ja');
  assert.match(await loc('#reason').innerText(), /WebGPU/);
  assert.ok(await loc('#doors').isDisabled());
  assert.equal(report.missingFilm, 0, 'Video requested before opt-in');
  await loc('#lang').tap();
  assert.equal(await loc('html').getAttribute('lang'), 'en');
  await loc('#watch').tap();
  await loc('#reason').filter({hasText:'preview could not load'}).waitFor();
  await state('fallback');
  await hidden('watch');
  await visible('retry');
  assert.ok(report.missingFilm > 0, 'Expected a request for the unstaged film');
  if (fallbackOnly) return;

  step('Portrait / retry, touch layout and single-tap boarding');
  await loc('#retry').tap();
  await page.waitForURL(url => !url.searchParams.has('fallback'));
  await ready();
  for (const id of ['station','lang','info','sound','doors','film']) {
    const hit = await loc('#' + id).evaluate(el => {
      const r = el.getBoundingClientRect();
      return r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight &&
        el.contains(document.elementFromPoint(r.x + r.width/2, r.y + r.height/2));
    });
    assert.ok(hit, id + ' is clipped or covered');
  }
  await loc('#info').tap();
  await loc('#ticket[open]').waitFor();
  await visible('platformKeys');
  await hidden('onboardKeys');
  await hidden('filmKeys');
  await loc('#accessible').tap();
  await hidden('ticket');
  await state('playing');
  await advance(0);
}

async function desktop() {
  step('Desktop / localization and keyboard navigation');
  await open(false, 'light');
  await ready();
  assert.equal(await loc('html').getAttribute('lang'), 'en');
  await press('Tab');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'station');
  await press('Space');
  await board(true);
  await hidden('screening');
  await press('Escape');
  await board(false);
  if (await loc('#screening').getAttribute('href')) {
    await visible('screening');
    await press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'screening');
    await press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'lang');
  }
  await click('lang');
  assert.equal(await loc('html').getAttribute('lang'), 'ja');
  assert.match(await loc('#doors').innerText(), /長押し/);
  assert.match(await loc('#info').getAttribute('aria-label'), /操作方法/);
  await click('lang');
  await page.keyboard.down('Shift');
  await loc('body.looking').waitFor();
  await page.mouse.move(310, 148);
  await page.keyboard.up('Shift');
  await visible('doors');
  await page.keyboard.down('s');
  await board(true);
  await page.keyboard.up('s');
  await board(false);
  await press('h');
  await hidden('doors');
  await press('h');
  await visible('doors');

  step('Desktop / dismiss board, then hold the scene with the pointer');
  await click('station');
  await board(true);
  await page.mouse.click(384, 216);
  await board(false);
  assert.equal(await loc('body.pressing').count(), 0);
  await page.mouse.down();
  await loc('body.pressing').waitFor();
  await state('playing');
  await page.mouse.up();
  await advance(0);
  assert.equal(await loc('#timeline').evaluate(el => el.max), 38);
  await press('r');
  await state('ready');

  step('Desktop / short Space after station click, then full hold');
  await click('station');
  await board(true);
  await click('station');
  await board(false);
  const gap = threshold => page.waitForFunction(min => {
    const value = Number(document.querySelector('#doors').style.getPropertyValue('--gap'));
    return min ? value > min : value === 0;
  }, threshold);
  await page.keyboard.down('Space');
  await gap(.07);
  await page.keyboard.up('Space');
  await loc('#subtitle').filter({hasText:'Hold a little longer'}).waitFor();
  await gap(0);
  await state('ready');
  await page.keyboard.down('Space');
  await state('playing');
  await page.keyboard.up('Space');
  await advance(0);

  step('Desktop / pause, resume and modal pause');
  await press('p');
  const paused = await freeze();
  await click('info');
  await loc('#ticket[open]').waitFor();
  await visible('onboardKeys');
  await visible('onboardPremise');
  await hidden('platformKeys');
  await hidden('filmKeys');
  await hidden('accessible');
  await click('dismiss');
  await hidden('ticket');
  assert.equal(await freeze(), paused, 'Closing details over a paused film resumed it');
  await click('pause');
  await advance(paused);
  await click('info');
  await loc('#ticket[open]').waitFor();
  const reading = await freeze();
  await press('Escape');
  await hidden('ticket');
  await advance(reading);
  await click('return');
  await state('ready');

  step('Desktop / film controls hide on idle and wake on motion');
  await click('film');
  await state('playing');
  await advance(0);
  assert.equal(await loc('#timeline').evaluate(el => el.max), 72);
  await click('info');
  await loc('#ticket[open]').waitFor();
  await visible('filmKeys');
  await visible('filmPremise');
  await hidden('platformKeys');
  await hidden('onboardKeys');
  await hidden('accessible');
  await click('dismiss');
  await hidden('ticket');
  await loc('body.idle').waitFor();
  await hidden('pause');
  await page.mouse.move(233, 174);
  await visible('pause');
  await click('pause');
  const stopped = await freeze();
  await press('Space');
  await advance(stopped);
  if (options.film) {
    step('Desktop / finish the 72-second film and play again');
    await state('ended', 140000);
    await click('replay');
  } else await press('r');
  await state('ready');
  await visible('doors');
}

await mkdir(output, {recursive:true});
try {
  await new Promise((resolve,reject) => {
    server.on('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  origin = 'http://127.0.0.1:' + server.address().port;
  browser = await chromium.launch({channel:options.channel, headless:true,
    args:['--disable-sync', '--mute-audio', fallbackOnly ? '--disable-gpu' : '--enable-gpu']});
  report.browser = browser.version();
  await portrait();
  if (!fallbackOnly) await desktop();
  assert.deepEqual(report.errors, []);
  report.ok = true;
} catch (error) {
  process.exitCode = 1;
  report.failure = reason(error);
  console.error(report.failure, report.errors);
  if (page && !page.isClosed()) {
    report.screen = await page.evaluate(() => ({
      state:document.body.dataset.state, classes:document.body.className, focus:document.activeElement.id,
      lang:document.documentElement.lang, time:document.querySelector('#timer')?.textContent,
    })).catch(() => null);
    const png = options.tag + '-failure.png';
    const shot = await page.screenshot({timeout:5000}).catch(() => null);
    if (shot) { await writeFile(new URL(png, output), shot); report.screenshot = png; }
  }
} finally {
  await browser?.close();
  server.closeAllConnections();
  server.close();
  await writeFile(new URL(options.tag + '.json', output), JSON.stringify(report, null, 2) + '\n');
}
