// SPDX-License-Identifier: MIT
const $ = id => document.getElementById(id);
const stage = $('stage'), compare = $('compare');
const choices = [...document.querySelectorAll('button[data-study]')];
const studies = {
  contact: {
    asset: '01-cortao', gain: 6, doc: 'CORTAO',
    name: ['Contact shadows', '接触部の陰影'],
    a: ['CORTAO off', 'CORTAO なし'], b: ['CORTAO on', 'CORTAO あり'],
    alt: ['Two amber fish in the windows of a train made of silver fish.',
          '銀色の魚でできた列車の窓に、琥珀色の魚が2匹。'],
    tip: ['Drag across the silver fish below the window to see how they shade each other.',
          '窓の下で境界線を動かすと、銀色の魚が重なるところに陰が生まれます。'],
    detail: ['The bright edges show where one fish blocks light from reaching the next.',
             '隣の魚に届く光を遮った部分ほど、明るく浮かびます。']
  },
  transparency: {
    asset: '02-test-mesh', gain: 1, doc: 'TRANSPARENCY',
    name: ['Transparency', '半透明の順序'],
    a: ['Draw order', '描画順'], b: ['Depth order', '奥行き順'],
    alt: ['A test knot of translucent turquoise, gold and orange tubes.',
          '青緑、金、橙の半透明の管が交差する検証用の結び目。'],
    tip: ['Follow the turquoise tube through the knot. Which strand passes in front?',
          '青緑の管を目で追いながら、手前の管の色がどう変わるか見てください。'],
    detail: ['Color marks where sorting by depth changes which tube appears in front.',
             '奥行き順に並べた結果、見え方が変わるところに色が残ります。']
  },
  caustics: {
    asset: '03-caustics', gain: 3, doc: 'CAUSTICS',
    name: ['Caustics', '水底の光'],
    a: ['Curvature estimate', '曲率から推定'], b: ['Snell refraction', 'スネルの法則'],
    alt: ['Pools of light on the tiles of the underwater platform.',
          '海底のホームのタイルに揺らめく光。'],
    tip: ['Drag over the platform tiles. Refracted rays gather into threads of light.',
          'ホームの床で境界線を動かすと、水面で屈折した光が細い筋に集まります。'],
    detail: ['The strongest changes trace the light patterns on the tiled floor.',
             '差が大きい部分が、タイルに映った光の模様を描き出します。']
  }
};
const query = new URLSearchParams(location.search);
const preferJapanese = /^ja(?:-|$)/i.test(navigator.language);
let ja = query.has('lang') ? query.get('lang') === 'ja' : preferJapanese;
let key = Object.hasOwn(studies, query.get('study')) ? query.get('study') : 'contact';
let difference = false, state = 'loading', revision = 0;
const local = pair => pair[Number(ja)];

function seam() {
  const s = studies[key], amount = Number(compare.value);
  stage.style.setProperty('--split', amount + '%');
  compare.setAttribute('aria-valuetext',
    local(s.a) + ' ' + amount + '%, ' + local(s.b) + ' ' + (100 - amount) + '%');
  const space = stage.clientWidth * amount / 100;
  $('left').style.visibility = space < $('left').offsetWidth + 24 ? 'hidden' : 'visible';
  $('right').style.visibility = stage.clientWidth - space < $('right').offsetWidth + 24 ? 'hidden' : 'visible';
}

function display() {
  const s = studies[key], busy = state === 'loading', ready = state === 'ready';
  stage.setAttribute('aria-busy', String(busy));
  stage.classList.toggle('failed', state === 'failed');
  stage.dataset.study = key;
  stage.dataset.difference = String(difference);
  const showDelta = difference && s.gain > 1;
  $('before').hidden = $('after').hidden = showDelta;
  $('delta').hidden = !showDelta;
  compare.disabled = !ready || difference;
  compare.hidden = difference;
  $('difference').disabled = !ready;
  $('difference').setAttribute('aria-pressed', String(difference));
  $('difference').querySelector('span').textContent = difference ?
    local(['Compare', '比較に戻る']) : local(['Difference ×', '差分 ×']) + s.gain;
  $('caption').textContent = local(difference ? s.detail : s.tip);
  const img = stage.querySelector('.frames');
  img.setAttribute('aria-label', local(s.alt) + ' ' + (difference
    ? local(['Absolute difference multiplied by ', '絶対差分の倍率 ']) + s.gain
    : local(s.a) + ' / ' + local(s.b)));
  $('status').hidden = ready;
  $('status').querySelector('span').textContent = busy ? local(['Loading…','読み込み中…'])
    : local(['Could not load both images.','比較画像を読み込めませんでした。']);
  $('retry').hidden = state !== 'failed';
  $('retry').textContent = local(['Try again','再読込']);
  seam();
}

function labels() {
  const s = studies[key];
  document.documentElement.lang = ja ? 'ja' : 'en';
  const title = local(['Rendering studies','レンダリング比較']);
  document.title = title + ' · Last Train Below';
  document.querySelector('h1').textContent = title;
  $('back').querySelector('span').textContent = local(['Back to platform','ホームへ戻る']);
  $('brand').href = $('back').href = ja ? './?lang=ja' : preferJapanese ? './?lang=en' : './';
  $('language').textContent = ja ? 'English' : '日本語';
  $('language').lang = ja ? 'en' : 'ja';
  $('chapters').setAttribute('aria-label', local(['Studies', '比較する項目']));
  for (const button of choices) {
    button.querySelector('span').textContent = local(studies[button.dataset.study].name);
    button.setAttribute('aria-pressed', String(button.dataset.study === key));
  }
  $('left').textContent = local(s.a);
  $('right').textContent = local(s.b);
  compare.setAttribute('aria-label', local([s.name[0] + ' comparison', s.name[1] + 'の境界線']));
  $('method').querySelector('span').textContent = local(['Method', '手法の解説']);
  $('method').href = 'https://github.com/Yasei-no-otoko/last-train-below/blob/main/docs/' + s.doc + '.md';
  display();
}

function image(asset) {
  const img = new Image();
  img.alt = '';
  img.draggable = false;
  img.src = 'assets/studies/' + asset + '.png';
  return img;
}

async function load() {
  const s = studies[key], token = ++revision;
  state = 'loading';
  difference = false;
  compare.value = '50';
  labels();
  const plates = {
    before: image(s.asset + '-before'),
    after: image(s.asset + '-after')
  };
  if (s.gain > 1) plates.delta = image(s.asset + '-difference-x' + s.gain);
  try {
    await Promise.all(Object.values(plates).map(img => img.decode()));
    // Never let an older response install the wrong plate under a new caption.
    if (token !== revision) return;
    if (Object.values(plates).some(img => img.naturalWidth !== plates.after.naturalWidth ||
        img.naturalHeight !== plates.after.naturalHeight)) throw new Error('Plate dimensions differ');
    for (const [id, img] of Object.entries(plates)) {
      img.id = id;
      $(id).replaceWith(img);
    }
    state = 'ready';
  } catch {
    if (token !== revision) return;
    state = 'failed';
  }
  display();
}

function remember() {
  const url = new URL(location.href);
  url.search = '';
  url.searchParams.set('study', key);
  if (ja) url.searchParams.set('lang', 'ja');
  else if (preferJapanese) url.searchParams.set('lang', 'en');
  history.replaceState(null, '', url);
}

for (const button of choices) button.onclick = () => {
  if (button.dataset.study === key) return;
  key = button.dataset.study;
  remember();
  load();
};
$('language').onclick = () => {ja = !ja; remember(); labels();};
$('difference').onclick = () => {difference = !difference; display();};
$('retry').onclick = () => {load(); choices.find(b => b.dataset.study === key).focus();};
compare.oninput = seam;
new ResizeObserver(seam).observe(stage);
document.fonts.ready.then(seam);
load();
