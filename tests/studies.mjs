// SPDX-License-Identifier: MIT
// node tests/studies.mjs [--channel=chrome | --executable=PATH] with Playwright on NODE_PATH.
// Exercise the shipped stills and page in an isolated, software-only browser.
import assert from 'node:assert/strict';
import {readFile, stat} from 'node:fs/promises';
import {createServer} from 'node:http';
import {createRequire} from 'node:module';
import {extname} from 'node:path';
import {parseArgs} from 'node:util';

const {chromium} = createRequire(import.meta.url)('playwright');
const {values:{channel,executable}} = parseArgs({options:{
  channel:{type:'string'}, executable:{type:'string'},
}});
assert.ok(!(channel && executable), 'Choose a browser channel or executable');
const launcher = executable ? {executablePath:executable} : {channel:channel || 'msedge'};
const studies = {
  contact:      {base:'01-cortao',   gain:6, doc:'CORTAO.md'},
  transparency: {base:'02-test-mesh',gain:1, doc:'TRANSPARENCY.md'},
  caustics:     {base:'03-caustics', gain:3, doc:'CAUSTICS.md'},
};
const asset = name => '/assets/studies/' + name + '.png';
const stills = [asset('01-cortao-visibility')];
for (const {base,gain} of Object.values(studies)) {
  stills.push(asset(base+'-before'), asset(base+'-after'));
  if (gain > 1) stills.push(asset(base+'-difference-x'+gain));
}
const entry = '/studies.html';
const web = new URL('../web/', import.meta.url);
const allowed = new Set([entry, '/studies.css', '/studies.js', '/mark.svg', ...stills,
  '/assets/fonts/Barlow-Bold.ttf', '/assets/fonts/BarlowCondensed-SemiBold.ttf']);
const mime = {'.html':'text/html; charset=utf-8', '.js':'text/javascript', '.css':'text/css',
  '.png':'image/png', '.svg':'image/svg+xml', '.ttf':'font/ttf'};
const errors = [];
let origin, browser, page, touch, fault, misses = 0;
const server = createServer(async (req,res) => {
  const url = new URL(req.url, origin);
  const path = url.pathname;
  if (req.method !== 'GET' || url.origin !== origin || !allowed.has(path)) {
    errors.push('Unexpected request to the local server');
    return res.writeHead(404).end();
  }
  if (path === fault) {
    misses++;
    return res.writeHead(404, {'Cache-Control':'no-store'}).end();
  }
  try {
    const body = await readFile(new URL(path.slice(1), web));
    res.writeHead(200, {'Content-Type':mime[extname(path)], 'X-Content-Type-Options':'nosniff',
      'Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'"}).end(body);
  } catch {
    errors.push('Missing static file ' + path);
    res.writeHead(404).end();
  }
});

const loc = selector => page.locator(selector);
const activate = selector => touch ? loc(selector).tap() : loc(selector).click();
const range = () => loc('#compare');
const value = async () => Number(await range().inputValue());

async function open(mobile, query = '', locale = 'en-US') {
  if (page) await page.context().close();
  touch = mobile;
  const context = await browser.newContext({
    viewport:touch ? {width:320,height:568} : {width:1536,height:1024},
    deviceScaleFactor:1, hasTouch:touch, isMobile:touch, serviceWorkers:'block', locale,
  });
  context.setDefaultTimeout(10000);
  await context.route('**/*', route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin === origin && req.method() === 'GET' && allowed.has(url.pathname)) return route.continue();
    errors.push('Blocked ' + req.resourceType() + ' outside the static study files');
    return route.abort();
  });
  await context.routeWebSocket('**/*', socket => {
    errors.push('Unexpected WebSocket');
    return socket.close();
  });
  page = await context.newPage();
  page.on('pageerror', err => errors.push(err.message));
  page.on('response', res => {
    const path = new URL(res.url()).pathname;
    if (res.status() >= 400 && !(res.status() === 404 && path === fault)) {
      errors.push(res.status() + ' ' + path);
    }
  });
  page.on('console', msg => {
    if (msg.type() !== 'error') return;
    if (fault && msg.location().url.startsWith(origin + fault) && msg.text().includes('404')) return;
    errors.push(msg.text());
  });
  await page.goto(origin + entry + query);
}

async function checkAssets() {
  // The visibility diagnostic is shipped separately from the interactive pairs.
  const sizes = await page.evaluate(async files => {
    const sizes = {};
    for (const path of files) {
      const img = new Image();
      img.src = path;
      await img.decode();
      sizes[path] = [img.naturalWidth,img.naturalHeight];
    }
    return sizes;
  }, stills);
  for (const {base,gain,doc} of Object.values(studies)) {
    const expected = sizes[asset(base+'-before')];
    assert.ok(expected.every(n => n > 0));
    assert.deepEqual(sizes[asset(base+'-after')], expected);
    if (gain > 1) assert.deepEqual(sizes[asset(base+'-difference-x'+gain)], expected);
    assert.ok((await stat(new URL('../docs/' + doc, import.meta.url))).isFile());
  }
}

async function layout() {
  const issues = await page.evaluate(async () => {
    await document.fonts.ready;
    const limit = document.documentElement.clientWidth;
    const clipped = [];
    if (document.documentElement.scrollWidth > limit + 1) clipped.push('page');
    for (const el of document.querySelectorAll('h1, button, a, #caption, #stage, #chapters')) {
      const box = el.getBoundingClientRect();
      if (!box.width || !box.height) continue;
      const label = el.id || el.dataset.study || el.localName;
      if (box.left < -1 || box.right > limit + 1) clipped.push(label + ' outside viewport');
      // The grip intentionally extends beyond the photo at Home and End.
      if (el.id !== 'stage' && el.clientWidth && el.scrollWidth > el.clientWidth + 2 &&
          getComputedStyle(el).overflowX !== 'visible') {
        clipped.push(label + ' cuts off text');
      }
    }
    for (const row of ['header', '#chapters', '.actions']) {
      const boxes = [...document.querySelector(row).children].map(el => el.getBoundingClientRect());
      if (boxes.some((box,i) => i && box.left < boxes[i-1].right - 1)) clipped.push(row + ' overlaps');
    }
    const caption = document.querySelector('figcaption').getBoundingClientRect();
    if (caption.bottom + scrollY > document.documentElement.scrollHeight + 1) clipped.push('caption below document');
    return {clipped,width:innerWidth,height:innerHeight};
  });
  assert.deepEqual({width:issues.width,height:issues.height},page.viewportSize(),'Check the viewport metadata');
  assert.deepEqual(issues.clipped, [], 'Clipping at ' + issues.width + '×' + issues.height + ': ' + issues.clipped);
}

async function state(key, lang, split = 50, difference = false) {
  const {base,gain,doc} = studies[key];
  await loc('#stage[aria-busy="false"]').waitFor();
  assert.ok(await loc('#retry').isHidden(), 'Unexpected image failure in ' + key);
  assert.equal(await loc('html').getAttribute('lang'), lang);
  const url = new URL(page.url());
  assert.equal(url.pathname, entry);
  assert.equal(url.searchParams.get('study') ?? 'contact', key);
  assert.equal(url.searchParams.get('lang') ?? 'en', lang);
  const back = new URL(await loc('a#back').getAttribute('href'), url);
  assert.equal(back.origin, origin);
  assert.equal(back.pathname, '/');
  assert.equal(back.searchParams.get('lang') ?? 'en', lang);
  const method = new URL(await loc('a#method').getAttribute('href'), url);
  assert.ok(method.pathname.endsWith('/docs/' + doc), 'Wrong method for ' + key);
  assert.ok(method.origin === origin || method.protocol === 'https:');
  const buttons = await loc('button[data-study]').evaluateAll(els =>
    els.map(el => [el.dataset.study,el.getAttribute('aria-pressed')]));
  assert.deepEqual(buttons,Object.keys(studies).map(k => [k,String(k === key)]));
  assert.equal(await loc('#language').getAttribute('lang'),lang === 'ja' ? 'en' : 'ja');
  for (const id of ['h1','#caption','#difference','#method','#back span','button[aria-pressed=true][data-study]']) {
    assert.match(await loc(id).innerText(), lang === 'ja' ? /[ぁ-んァ-ヶ一-龯]/ : /[a-z]/i, id + ' ' + lang);
  }
  assert.ok(await loc('#difference').isEnabled());
  if (!difference) assert.ok((await loc('#difference').innerText()).endsWith('×' + gain));
  assert.equal(await loc('#stage').getAttribute('data-study'),key);
  assert.equal(await loc('#stage .seam').isHidden(),difference);
  assert.equal(await loc('#difference').getAttribute('aria-pressed'),String(difference));
  assert.equal(await loc('#stage').getAttribute('data-difference'),String(difference));
  assert.equal(await range().isDisabled(),difference);
  assert.equal(await range().isHidden(),difference);
  assert.equal(await value(),split);
  const delta = difference && gain > 1;
  assert.equal(await loc('img#delta').isVisible(),delta);
  for (const side of delta ? ['delta'] : ['before','after']) {
    const img = loc('img#'+side);
    assert.ok(await img.isVisible(),side + ' should be visible');
    const src = await img.evaluate(async el => { await el.decode(); return el.currentSrc; });
    const suffix = side === 'delta' ? 'difference-x'+gain : side;
    assert.equal(new URL(src).pathname,asset(base+'-'+suffix));
  }
  if (delta) {
    assert.ok(await loc('#before').isHidden() && await loc('#after').isHidden());
  } else {
    const blend = await loc('#before').evaluate(el => {
      const css = getComputedStyle(el);
      return {blend:css.mixBlendMode,clip:css.clipPath};
    });
    assert.equal(blend.blend,difference ? 'difference' : 'normal');
    assert.equal(blend.clip === 'none',difference);
  }
  await layout();
  assert.deepEqual(errors,[]);
}

async function moveSeam() {
  assert.deepEqual(await range().evaluate(el => [el.type,el.min,el.max]),['range','0','100']);
  const wipe = () => loc('#before').evaluate(el => getComputedStyle(el).clipPath);
  const centre = await wipe();
  const seam = () => loc('#stage .seam').evaluate(el => {
    const stage = el.closest('#stage').getBoundingClientRect(), box = el.getBoundingClientRect();
    return (box.x + box.width/2 - stage.x) / stage.width;
  });
  assert.ok(Math.abs(await seam() - .5) < .04, 'The seam should start at the centre');
  if (touch) {
    const box = await range().boundingBox();
    for (const ratio of [.22,.78]) {
      await range().tap({position:{x:box.width*ratio,y:box.height/2}});
      assert.ok(Math.abs((await value())/100 - ratio) < .08, 'Touch did not move the range');
      assert.ok(Math.abs(await seam() - ratio) < .08, 'Touch did not move the seam');
    }
  } else {
    await range().press('ArrowRight');
    assert.ok(await value() > 50);
    await range().press('ArrowLeft');
    assert.equal(await value(),50);
    await range().press('Home');
    assert.equal(await value(),0);
    assert.ok(await seam() < .06);
    await range().press('End');
    assert.equal(await value(),100);
    assert.ok(await seam() > .94);
  }
  assert.notEqual(await wipe(),centre,'The control moved but the comparison image was not clipped');
  return value();
}

async function exercise(mobile) {
  const lang = mobile ? 'ja' : 'en', other = mobile ? 'en' : 'ja';
  const keys = mobile ? ['transparency','contact','caustics'] : Object.keys(studies);
  await open(mobile,mobile ? '?study=transparency&lang=ja' : '');
  for (const [i,key] of keys.entries()) {
    console.log(mobile ? 'Touch' : 'Keyboard', key);
    // Leave the previous study in difference mode at a non-default position.
    if (i) await activate('button[data-study="' + key + '"]');
    await state(key,lang);
    if (!mobile && !i) await checkAssets();
    const position = await moveSeam();
    await activate('#language');
    await state(key,other,position);
    await activate('#difference');
    await state(key,other,position,true);
    await activate('#language');
    await state(key,lang,position,true);
    await activate('#difference');
    await state(key,lang,position);
    await activate('#difference');
    await state(key,lang,position,true);
  }
  await page.reload();
  await state('caustics',lang);
  const sizes = mobile ? [[568,320],[390,844]] : [[1536,908],[1536,909],[1536,910],[1024,768],[781,530]];
  for (const [width,height] of sizes) {
    await page.setViewportSize({width,height});
    await state('caustics',lang);
    await activate('#language');
    await state('caustics',other);
    await activate('#language');
  }
}

async function recovery() {
  console.log('Missing comparison image and retry');
  fault = asset('01-cortao-before');
  await open(false);
  await loc('#retry').waitFor();
  assert.ok(misses > 0);
  assert.ok(await range().isDisabled());
  assert.ok(await loc('#difference').isDisabled());
  fault = null;
  await activate('#retry');
  await state('contact','en');
}

try {
  await new Promise((resolve,reject) => {
    server.on('error',reject);
    server.listen(0,'127.0.0.1',resolve);
  });
  origin = 'http://127.0.0.1:' + server.address().port;
  browser = await chromium.launch({...launcher,headless:true,args:[
    '--disable-gpu','--disable-webgpu','--disable-3d-apis','--disable-accelerated-2d-canvas',
    '--disable-background-networking','--disable-component-update','--disable-sync',
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
  ]});
  await exercise(false);
  await exercise(true);
  await open(false, '', 'ja-JP');
  assert.equal(await loc('html').getAttribute('lang'), 'ja');
  assert.equal(await loc('a#back').getAttribute('href'), './?lang=ja');
  await activate('#language');
  await state('contact', 'en');
  assert.equal(await loc('a#back').getAttribute('href'), './?lang=en');
  await recovery();
  await page.context().close();
  assert.deepEqual(errors,[]);
  console.log('PASS', browser.version(), stills.length, 'stills, three studies, English and Japanese');
} finally {
  await browser?.close();
  server.closeAllConnections();
  server.close();
}
