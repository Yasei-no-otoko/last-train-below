// SPDX-License-Identifier: MIT
import {createRenderer} from './gpu.js';
import {Sound} from './sound.js';

const $ = id => document.getElementById(id);
const body = document.body, canvas = $('ocean'), movie = $('preview');
const query = new URLSearchParams(location.search);
const sound = new Sound();
const stats = query.has('stats');
const light = query.has('light');
const uhd = !light && query.has('uhd');
const hdrUrl = 'https://youtu.be/X1biohmJlvA';
const posterFilm = 'assets/film.mp4';
const {min, max, exp, floor} = Math;
const clamp = n => min(1, max(-1, n));
const clock = n => [floor(n/60),floor(n%60)].map(v=>String(v).padStart(2,'0')).join(':');
const flags = {hold:1, film:2, reset:4, light:16, inspect:128, sign:256};
const ui = () => body.dataset.state;
const ready = () => ui()==='ready';
const preferJapanese = /^ja(?:-|$)/i.test(navigator.language);
let japanese = query.has('lang') ? query.get('lang')==='ja' : preferJapanese;
const say = (en,ja) => japanese? ja: en;
let engine = null, frame = null, route = false, inspect = false;
let activeFinger = null, space = false, assist = false, film = false;
let joined = false, reset = true, paused = false, muted = true, choseMute = false;
let filmGate = null, soundEpoch = 0;
let x = 0, y = 0, goalX = 0, goalY = 0, retryUntil = 0, routeUntil = 0;
let time = 0, last = 0, pausedForInfo = false, videoWasPlaying = false, videoFailed = false;
let lastMove = 0, firstPaint = true;
let connecting = true, slowStart = false, chosePreview = false;
// The same 72-second score plays in the rendered film and MP4. During
// live boarding the passenger sets the timing, so these cues are film-only.
let showCaptions=query.has('cc');
const filmCues=[
  [130,2850,"[A clunk, then a two-note chime]","（鈍い音のあと二音のチャイム）"],
  [3000,6650,"[Soft piano over the rush of water]","（水のうねりに重なる静かなピアノ）"],
  [11220,13980,"[The departure board clatters]","（発車案内板がパタパタと鳴る）"],
  [16060,18900,"[A low pulse quickens]","（低い鼓動が速まる）"],
  [19550,22550,"[A click, a thud, then rushing water]","（カチッと鳴り　重い水音が響く）"],
  [23400,26800,"[A soft, breathy melody rises]","（息を含んだ柔らかな笛の音）"],
  [32000,33900,"[Another click]","（再びカチッと鳴る）"],
  [34060,37400,"[High chimes ripple out to either side]","（高い鈴の音が左右に広がる）"],
  [40010,41880,"[The two-note chime returns]","（同じ二音が響く）"],
  [42000,45500,"[A third note rings out. Strings swell.]","（三音目が響き　弦の音が広がる）"],
  [50000,53200,"[The clatter of wheels quickens]","（車輪の音が次第に速まる）"],
  [57350,60700,"[The rumble recedes to the left]","（車輪の響きが左へ遠ざかる）"],
  [66000,67680,"[Two quick, high notes]","（高い音が二つ）"],
  [67820,71300,"[A distant low call fades with the music]","（低い鳴き声が音楽に溶けていく）"],
];
function caption() {
  const t=1000*(movie.hidden?time:movie.currentTime);
  const row=showCaptions && film && ui()==='playing' && filmCues.find(([a,b])=>a<=t && t<b);
  const line=row ? row[japanese?3:2] : '';
  if($('caption').textContent!==line){
    $('caption').textContent=line;
    $('caption').hidden=!line;
  }
}
function toggleCaptions() {
  showCaptions=!showCaptions;
  $('cc').setAttribute('aria-pressed',String(showCaptions));
  caption();
}
let sampleClock = 0, sampleFrames = 0, measured = 0;
const down = () => assist || activeFinger!==null || space;
function title(el, text) {
  if (el.title !== text) { el.title = text; el.setAttribute('aria-label',text); }
}
function icon(el, id) { el.querySelector('use').setAttribute('href','#'+id); }
function labels() {
  title($('station'),say('Read the departure board (S)','行先案内を見る（S）'));
  title($('info'),say('Journey details and controls','乗車案内と操作方法'));
  title($('cc'),say('Sound captions (C)','音の字幕（C）'));
  title($('dismiss'),say('Close','閉じる'));
  title($('sound'),muted?say('Turn on sound (M)','音を出す（M）'):say('Mute (M)','消音（M）'));
  icon($('sound'),muted?'quiet':'volume');
  const full = document.fullscreenElement;
  title($('screen'),full?say('Exit full screen','全画面を終了'):say('Full screen','全画面表示'));
  icon($('screen'),full?'exit-fit':'fit');
  title($('pause'),paused?say('Resume (P)','再開（P）'):say('Pause (P)','一時停止（P）'));
  icon($('pause'),paused?'play':'stop');
}
function localize() {
  document.documentElement.lang = japanese ? 'ja':'en';
  for (const el of document.querySelectorAll('[data-en]')) el.textContent=say(el.dataset.en,el.dataset.ja);
  $('lang').textContent=say('日本語','English');
  $('lang').lang=say('ja','en');
  $('studies').href=say(preferJapanese?'./studies.html?lang=en':'./studies.html','./studies.html?lang=ja');
  labels(); refresh();
}
function refresh() {
  const holding = ready() && down();
  body.classList.toggle('pressing',holding);
  body.classList.toggle('looking',ready() && (route || inspect) && !holding);
  $('station').setAttribute('aria-pressed',String(route));
  $('station').disabled = !ready();
  $('doors').disabled = !ready();
  $('film').disabled = !ready() && !(slowStart && ui()==='loading');
  $('ending').hidden = ui()!=='ended';
  $('fallback').hidden = ui()!=='fallback';
  $('accessible').hidden = !ready();
  const onboard = joined && !film && ui()==='playing';
  const movieOnly = (film && ui()==='playing') || (!engine && !connecting);
  $('platformKeys').hidden=$('livePremise').hidden=movieOnly || onboard;
  $('filmKeys').hidden=$('filmPremise').hidden=!movieOnly;
  $('onboardKeys').hidden=$('onboardPremise').hidden=!onboard;
  $('againFilm').hidden = !engine;
  $('cc').hidden = ui()!=='playing' || !film;
  $('cc').setAttribute('aria-pressed',String(showCaptions));
  caption();
  const help = holding ? say('Keep holding…','そのまま、もう少し…')
    : time < retryUntil ? say('Almost. Hold a little longer.','もう少し長く押してみてください。')
    : say('One fish is still outside.','まだ1匹、乗れていない。');
  if ($('subtitle').textContent!==help) $('subtitle').textContent=help;
  $('doorLabel').textContent=holding?say('Opening…','開いています…'):say('Hold to open','長押しで扉を開ける');
  $('reason').textContent=videoFailed ?
    say('The preview could not load. Please try again.','プレビューを読み込めませんでした。もう一度お試しください。'):
    say('Use a PC with hardware WebGPU to open the doors, or watch the short film here.',
        '扉を開ける体験はWebGPU対応のPCでお楽しみください。ここでは短編を上映できます。');
}
function changeState(next) {
  body.dataset.state = next;
  body.classList.remove('idle','clean','paused');
  lastMove=performance.now();
  refresh();
}
function wake() {
  lastMove=performance.now();
  if(body.classList.contains('idle')) body.classList.remove('idle');
}
function setRoute(enabled) {
  route=enabled && ready();
  routeUntil=time+7;
  refresh();
}
function release() {
  const was=down();
  activeFinger=null; space=assist=inspect=false;
  if (was && ready() && !joined) retryUntil=time+2.7;
  refresh();
}
function clearInput() {
  activeFinger=null; space=assist=inspect=route=false;
  x=y=goalX=goalY=0;
}
function silence() {
  if (sound.ctx?.state==='running') void sound.ctx.suspend().catch(()=>{});
}
function startAudio(explicit=false, beginning=false) {
  const request=++soundEpoch;
  if(explicit) { choseMute=true; muted=!muted; }
  else if(!choseMute) muted=false;
  movie.muted=muted;
  if(muted) filmGate=null;
  if (!muted && engine && movie.hidden && !paused && !document.hidden && !$('ticket').open) {
    const gate=beginning ? {until:performance.now()+6000} : null;
    if(gate) filmGate=gate;
    void sound.unlock(film).then(ok=>{
      if(gate && filmGate===gate) {filmGate=null; last=0;}
      if(!ok && request===soundEpoch && !paused && !document.hidden && !$('ticket').open) {
        muted=true; labels();
      }
    });
  }
  labels();
}
function hold(kind,id=null) {
  if (!ready() || paused || $('ticket').open || joined) return;
  startAudio();
  route=inspect=false;
  if(kind==='key') space=true;
  if(kind==='pointer') activeFinger=id;
  if(kind==='single') assist=true;
  refresh();
}
function start(isFilm=false) {
  movie.pause(); movie.hidden=true;
  ++soundEpoch; filmGate=null;
  clearInput(); sound.reset();
  time=0; last=0; film=isFilm; joined=false; paused=false;
  retryUntil=0; reset=true;
  $('doors').style.setProperty('--gap',0);
  $('timer').textContent='00:00'; $('timeline').value=0;
  if (!engine) {changeState(connecting?'loading':'fallback'); labels(); return;}
  // A URL can start a silent film before the first gesture. In that case
  // leave the sound button ready for a single click to enable audio.
  if (isFilm && (navigator.userActivation?.isActive!==false || sound.ctx?.state==='running')) startAudio(false,true);
  else if(!isFilm && !muted) void sound.unlock();
  changeState(isFilm?'playing':'ready'); labels();
}
function pause(on) {
  if(ui()!=='playing')return;
  if(!movie.hidden) {
    if(on) movie.pause();
    else movie.play().catch(onPlayRejected);
  } else if(on) silence();
  else if(!muted) void sound.unlock();
  paused=on; body.classList.toggle('paused',paused); last=0; wake(); labels();
}
function finished() {
  clearInput(); sound.reset();
  movie.hidden=true; paused=false; changeState('ended');
}
function fallback(e) {
  connecting=false;
  if(e && query.has('stats')) console.info('Switching to the film.',e.message);
  if(engine)engine.dispose();
  engine=null; sound.reset(); clearInput();
  body.classList.remove('gpu');
  $('stats').hidden=true;
  // A late adapter failure cannot interrupt a movie already in progress.
  if(!movie.hidden || ui()==='ended'){refresh();return;}
  changeState('fallback');
}
function onPlayRejected(error) {
  // Pause, return and page visibility can interrupt play() before first data.
  if(error?.name==='AbortError' && !movie.error) return;
  failedVideo();
}
function failedVideo() {
  movie.hidden=true; videoFailed=true;
  if(engine){start(true);return;}
  $('watch').hidden=true; fallback();
}
function chooseFilm() {
  if(engine)start(true);
  else if(slowStart && ui()==='loading'){chosePreview=true;watch();}
}
function watch() {
  if(movie.hidden) {
    movie.hidden=false;
    if(!movie.getAttribute('src'))movie.src=posterFilm;
    if(movie.readyState)movie.currentTime=0;
    film=true; paused=false; time=0;
    updatePosition(0);
    changeState('playing'); startAudio(); labels();
    movie.play().catch(onPlayRejected);
  }
}
function showInfo() {
  release(); setRoute(false);
  pausedForInfo=ui()==='playing' && !paused;
  if(pausedForInfo) pause(true);
  else silence();
  $('ticket').showModal(); $('ticket').scrollTop=0;
}
$('ticket').addEventListener('close',()=>{
  if(pausedForInfo)pause(false);
  else if(!paused && !muted && engine && movie.hidden)void sound.unlock();
  pausedForInfo=false; last=0;
});
$('ticket').addEventListener('click',e=>{
  if(e.target!==$('ticket'))return;
  const {left,right,top,bottom}=$('ticket').getBoundingClientRect();
  if (e.clientX<left || e.clientX>right || e.clientY<top || e.clientY>bottom) $('ticket').close();
});
$('accessible').onclick=()=>{ $('ticket').close();hold('single'); };
$('dismiss').onclick=()=>$('ticket').close();
$('lang').onclick=()=>{
  japanese=!japanese;
  localize();
  const url=new URL(location.href);
  url.searchParams.set('lang',say('en','ja'));
  history.replaceState(null,'',url);
};
$('station').onclick=()=>{setRoute(!route);startAudio();};
$('info').onclick=showInfo;
$('sound').onclick=()=>startAudio(true);
$('screen').onclick=async()=>{
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch { $('screen').hidden=true; }
};
$('screen').hidden=!document.fullscreenEnabled;
document.addEventListener('fullscreenchange',labels);
$('film').onclick=$('againFilm').onclick=chooseFilm;
$('return').onclick=()=>start(false);
$('replay').onclick=()=>engine ? start(false) : watch();
$('retry').onclick=()=>{const url=new URL(location);url.searchParams.delete('fallback');location.replace(url);};
$('watch').onclick=watch;
$('cc').onclick=toggleCaptions;
$('pause').onclick=()=>pause(!paused);
movie.addEventListener('error',failedVideo);
function updatePosition(elapsed) {
  const label=clock(elapsed);
  if ($('timer').textContent!==label) $('timer').textContent=label;
  $('timeline').max=film?72:38;
  $('timeline').value=elapsed;
}
function moviePosition() {
  // A seek while paused does not advance the simulation clock.
  if (!movie.hidden && ui()==='playing') updatePosition(movie.currentTime);
}
movie.addEventListener('ended',finished);
movie.addEventListener('timeupdate',moviePosition);
movie.addEventListener('seeked',moviePosition);
for(const a of document.querySelectorAll('.hdrlink')){
  if (hdrUrl) {a.href=hdrUrl; a.hidden=false;}
}

const stage=$('stage');
// A pointer click on the sign or volume must not steal the Space shortcut.
// A Tab-selected button keeps native keyboard activation.
document.addEventListener('click',e=>{
  if(e.detail && document.activeElement===e.target.closest('button,a')) document.activeElement.blur();
});
function clearPointerFocus() {
  if(document.activeElement?.matches('#stage button, #stage a'))document.activeElement.blur();
}
stage.addEventListener('pointerdown',e=>{
  wake();
  if(e.button!==0 || !e.isPrimary || !ready())return;
  if (e.target.closest('button,a') && !e.target.closest('#doors')) return;
  if (route) {setRoute(false);return;}
  if (inspect) return;
  e.preventDefault(); clearPointerFocus(); stage.setPointerCapture(e.pointerId); hold('pointer',e.pointerId);
});
for(const event of ['pointerup','pointercancel','lostpointercapture']){
  stage.addEventListener(event,e=>{
    if(e.pointerId!==activeFinger)return;
    if(!space && !assist)release();
    else activeFinger=null;
  });
}
$('doors').addEventListener('click',e=>{if(e.detail===0 && !space)hold('single');});
stage.addEventListener('pointermove',e=>{
  wake();
  if(e.pointerType==='touch')return;
  goalX=clamp(2*e.clientX/window.innerWidth-1);
  goalY=clamp(1-2*e.clientY/window.innerHeight);
},{passive:true});
stage.addEventListener('pointerleave',()=>{goalX=goalY=0;});
addEventListener('keydown',e=>{
  if(e.ctrlKey || e.metaKey || e.altKey || $('ticket').open)return;
  wake();
  if(e.code==='Space') {
    if(e.target.closest?.('button,a') && e.target!==$('doors') && e.target.matches(':focus-visible'))return;
    e.preventDefault();
  }
  if(e.repeat)return;
  switch(e.code){
    case 'Space': if(ready())hold('key');else if(ui()==='playing')pause(!paused); break;
    case 'KeyM':startAudio(true);break;
    case 'KeyF':if(!movie.hidden)start();else if(engine)start(!film);else chooseFilm();break;
    case 'KeyP':pause(!paused);break;
    case 'KeyC':if(film && ui()==='playing')toggleCaptions();break;
    case 'KeyR':case 'Escape':if(route)setRoute(false);else if(engine||!movie.hidden)start();break;
    case 'ShiftLeft':case 'ShiftRight':if(ready()&&!down()){inspect=true;setRoute(false);}break;
    case 'KeyS':if(ready()&&!down()) {setRoute(true);routeUntil=Infinity;startAudio();}break;
    case 'KeyH':if(engine && (ready() || ui()==='playing')) body.classList.toggle('clean');break;
  }
});
addEventListener('keyup',e=>{
  if(e.code==='Space' && space){e.preventDefault();space=false;if(activeFinger===null&&!assist){retryUntil=time+2.7;refresh();}}
  if(e.code==='KeyS' && routeUntil===Infinity)setRoute(false);
  if(e.key==='Shift'){inspect=false;refresh();}
});
addEventListener('blur',()=>{release();setRoute(false);});
document.addEventListener('visibilitychange',()=>{
  last=0;
  if(document.hidden){
    release();silence();
    videoWasPlaying=!movie.hidden&&!movie.paused;
    if(videoWasPlaying)movie.pause();
  } else if(videoWasPlaying) {
    videoWasPlaying=false;
    if(!paused)movie.play().catch(onPlayRejected);
  } else if(engine && movie.hidden && !paused && !muted && !$('ticket').open)void sound.unlock();
});
addEventListener('pagehide',e=>{if(!e.persisted){engine?.dispose();sound.dispose();}});

function resize() {
  if(!engine)return;
  if(uhd){engine.resize(3840,2160);return;}
  const dpr=min(2,devicePixelRatio||1), cap=light?1280:1920;
  // Render a complete 16:9 film gate. On narrow displays the idle look
  // crops to the centre, then returns to the full frame for the sign.
  const w=min(cap, max(512, Math.round(min(innerWidth*1.25,innerHeight*16/9)*dpr/16)*16));
  engine.resize(w,w*9/16);
}
addEventListener('resize',resize);
function draw(now) {
  requestAnimationFrame(draw);
  if(showCaptions && film && ui()==='playing' && !document.hidden)caption();
  if(document.hidden || $('ticket').open || paused || ui()==='ended')return;
  if(ui()==='playing'){
    body.classList.toggle('idle',now-lastMove>2350 && !$('transport').querySelector(':focus-visible') && !document.querySelector('#top :focus-visible') && !paused);
    if (movie.hidden) updatePosition(film?time:max(0,(frame?.[18]??-16)+16));
  }
  if(!engine || !movie.hidden || ui()==='loading' || ui()==='fallback')return;
  // A film selected by the visitor starts on its first frame, including
  // the first chime. Continue silently if the connection takes too long.
  if(filmGate && now>=filmGate.until) {filmGate=null; last=0;}
  if(filmGate && !reset)return;
  const dt=last?max(0,(now-last)*.001):0;
  const delta=min(.10,dt), next=time+min(dt,.5);
  if (film && next>=72) {finished();return;}
  if (route && next>routeUntil)setRoute(false);
  const ease=1-exp(-delta*5.8);
  const gain=1;
  x+=((down()?0:goalX*gain)-x)*ease;
  y+=((down()?0:goalY*gain)-y)*ease;
  const mode=(film?flags.film:0)|(reset?flags.reset:0)|(light?flags.light:0)|
    (!film && !joined && down()?flags.hold:0)|(inspect?flags.inspect:0)|(route?flags.sign:0);
  let result;
  try {result=engine.render({time:next,dt:delta,flags:mode,x,y});}
  catch (err) {fallback(err);return;}
  if(!result)return;
  reset=false; frame=result; time=next; last=now;
  if(firstPaint && engine.stats.completed>=1){
    body.classList.add('gpu'); firstPaint=false;
  }
  if (!film && !joined) {
    $('doors').style.setProperty('--gap',frame[57].toFixed(4));
    if (retryUntil>0 && time>retryUntil){retryUntil=0;refresh();}
    if(frame[18]>=-16){
      joined=true; clearInput(); changeState('playing');
      lastMove=now-2400;
    }
  }
  if(!filmGate) sound.update(time,frame[56]>.5,frame[16],frame[18]>=-16,frame[18],muted,film,frame[27]);
  if(!film && joined && frame[18]>=22)finished();
  if(stats){
    if(!sampleClock)sampleClock=now;
    if(now-sampleClock>=1000){
      const r=engine.stats;
      measured=(r.completed-sampleFrames)*1000/(now-sampleClock);
      sampleFrames=r.completed; sampleClock=now;
      $('stats').textContent=[r.gpu+' · '+r.width+' × '+r.height,
        measured.toFixed(1)+' fps · '+(r.gpuSpanMs?.toFixed(2)??'–')+' ms GPU',
        'Layers '+r.oitMax+' · Replays '+r.retries+' · Drops '+r.drops].join('\n');
    }
  }
}
async function boot(){
  localize();
  if(query.has('fallback') || !navigator.gpu || !window.WebAssembly){fallback();return;}
  // Slow driver setup or shader downloads should not strand the visitor.
  // The existing film control can stream the independent SDR edit while
  // initialization continues. Returning to the platform keeps that progress.
  const delay=setTimeout(()=>{slowStart=true;refresh();},4500);
  const name = 'Last Train Below';
  let warming=false;
  const notify=(progress)=>{
    $('loading').querySelector('progress').value=progress;
    // A failed device request goes straight to the movie without downloading
    // the interactive score. Start warming it as the GPU pipelines compile.
    if(!warming && progress>=.12){warming=true;void sound.preload();}
  };
  try{
    engine=await createRenderer(canvas,{light,uhd,timestamps:stats,onProgress:notify,onLost:fallback});
    if(!engine)throw Error(name);
    connecting=false; resize(); $('stats').hidden=!stats;
    if(!movie.hidden || ui()==='ended'){refresh();return;}
    start(!chosePreview && query.get('film')==='1');
  }catch(error){fallback(error);}
  finally{clearTimeout(delay);}
}
requestAnimationFrame(draw);
void boot();
