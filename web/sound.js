// SPDX-License-Identifier: MIT
// The user sets the length of the wait. After reunion, one recording carries
// the door, chime and departure on the same clock all the way to the wink.
const files = ['hold', 'release', 'board', 'open', 'station', 'home'];
const clamp = x => Math.min(1, Math.max(0, x));

export class Sound {
  constructor() {
    this.voices = new Map();
    this.reset();
  }

  async _fetch(name, signal) {
    const url = new URL(`./assets/audio/${name}.wav`, import.meta.url);
    const priority = name === 'station' || name === 'home' ? 'low' : 'auto';
    const response = await fetch(url, {signal, priority});
    if (!response.ok) throw Error(`Unable to load ${name}.wav`);
    return response.arrayBuffer();
  }

  // Optional. Warming the six files while shaders compile lets a slow
  // connection catch the first press. No audio device is opened here.
  async preload() {
    if (this.disposed) return false;
    if (!this.download) {
      const loader = this.loader = new AbortController();
      const signal = loader.signal;
      this.inputs = files.map(name => this._fetch(name, signal));
      this.download = Promise.all(this.inputs).then(() => true)
        .catch(() => {
          loader.abort();
          if (this.loader === loader) this.download = this.inputs = null;
          return false;
        });
    }
    return await this.download && !this.disposed;
  }

  _prelude() {
    if (!this.loadingPrelude) {
      const bank = this.bank, ctx = this.ctx;
      this.loadingPrelude = this._fetch('prelude', this.loader.signal)
        .then(bytes => ctx.decodeAudioData(bytes))
        .then(buffer => { bank.prelude = buffer; })
        .catch(() => { if (bank === this.bank) this.missingPrelude = true; });
    }
    return this.loadingPrelude;
  }

  // Call directly in a pointer/key handler. The scene also works in silence.
  async unlock(film = false) {
    if (this.disposed) return false;
    try {
      if (!this.ctx) {
        const Context = globalThis.AudioContext || globalThis.webkitAudioContext;
        if (!Context) return false;
        // An integer 2:1 conversion keeps 24 kHz loop lengths exact on
        // browsers that otherwise drop a sample decoding at 44.1 kHz.
        try {
          this.ctx = new Context({latencyHint: 'interactive', sampleRate: 48000});
        } catch {
          this.ctx = new Context({latencyHint: 'interactive'});
        }
        this.output = this.ctx.createGain();
        this.output.gain.value = 0;
        this.output.connect(this.ctx.destination);
      }
      const ctx = this.ctx;
      const ready = ctx.state === 'running' ? Promise.resolve() : ctx.resume();
      if (!this.loading) {
        void this.preload();
        const inputs = this.inputs, bank = this.bank = {};
        // The small press and release sounds can play immediately, even
        // while the 38-second departure recording is still in transit.
        this.loading = Promise.all(files.map(async (name, i) => {
          bank[name] = await ctx.decodeAudioData(await inputs[i]);
        })).then(() => { this.inputs = null; }).catch(error => {
          this.loader.abort();
          this._stopVoices();
          this.loading = this.download = this.inputs = this.bank = null;
          this.loadingPrelude = this.missingPrelude = null;
          throw error;
        });
      }
      if (film && this.missingPrelude) {
        this.missingPrelude = false;
        this.loadingPrelude = null;
      }
      await Promise.all([ready, this.loading, film ? this._prelude() : null]);
      return !this.disposed && !!this.bank && ctx.state === 'running';
    } catch {
      return false;
    }
  }

  _fadeOut(voice) {
    const now = this.ctx.currentTime;
    // A future click has no tail. Cancel it immediately on restart.
    if (voice.when > now) {
      voice.node.stop(now);
      return;
    }
    const level = voice.gain.gain;
    level.cancelScheduledValues(now);
    level.setTargetAtTime(0, now, 0.006);
    voice.node.stop(now + 0.04);
  }

  _play(name, volume = 1, loop = false, offset = 0, when = 0) {
    const old = this.voices.get(name);
    if (old) this._fadeOut(old);
    const buffer = this.bank[name];
    if (!loop && offset >= buffer.duration) return;
    const node = this.ctx.createBufferSource();
    const gain = this.ctx.createGain();
    if (!loop && offset > 0.005) {
      const at = Math.max(when, this.ctx.currentTime);
      gain.gain.setValueAtTime(0, at);
      gain.gain.linearRampToValueAtTime(volume, at + .012);
    } else gain.gain.value = volume;
    node.buffer = buffer;
    node.loop = loop;
    node.connect(gain).connect(this.output);
    const voice = {node, gain, when};
    this.voices.set(name, voice);
    node.onended = () => {
      if (this.voices.get(name) === voice) this.voices.delete(name);
      node.disconnect();
      gain.disconnect();
    };
    node.start(when, Math.max(0, offset) % buffer.duration);
  }

  _stopVoices() {
    for (const voice of this.voices.values()) this._fadeOut(voice);
    this.voices.clear();
  }

  // Only used if the visitor reaches the reunion before home.wav arrives.
  // Reduce score.lift to its six strike tones. Once the recording is ready,
  // switch at the current cue position without restarting the phrase.
  _glints() {
    const rate = 24000;
    const clip = this.ctx.createBuffer(2, 1.5*rate, rate);
    const left = clip.getChannelData(0), right = clip.getChannelData(1);
    [81,88,85,88,93,88].forEach((note, i) => {
      const at = Math.round(rate * (.059 + i*.156));
      const angle = 2*Math.PI * 440 * 2**((note-69)/12) / rate;
      const pan = .06*i*(i%2 ? -1 : 1);
      for (let n = 0; n < .64*rate; n++) {
        const t = n/rate;
        const gain = (.081 - i*.007) * Math.exp(-5.4*t) * clamp(380*t) * clamp(24*(.64-t));
        const x = gain*(Math.sin(n*angle) + .27*Math.sin(n*angle*2.003));
        left[at+n] += x*(1-pan);
        right[at+n] += x*(1+pan);
      }
    });
    return clip;
  }

  update(t, hold, open, joined, depart, muted, film = false, signAt = -1) {
    if (this.disposed || !Number.isFinite(t) || t < 0) return;
    const live = !film;
    joined = !!joined || depart >= 0;
    film = !!film && !this.missingPrelude;
    if (t < this.lastT || film !== this.film || (!joined && this.joinAt != null)) this.reset();
    this.film = film;
    if (joined && this.joinAt == null) this.joinAt = t;
    if (joined && depart >= -16) this.joinAt = t - (16 + depart);
    const elapsed = joined ? Math.max(0, t - this.joinAt) : 0;
    const dt = t - this.lastT;
    this.lastT = t;
    if (!this.bank || !this.ctx || this.ctx.state !== 'running') return;
    if (film) {
      if (t < 34 && !this.bank.prelude) void this._prelude();
      if (!this.bank.home || (t < 34 && !this.bank.prelude)) return;
    }

    // Set a deadline in audio time. A paused render loop or background tab
    // fades to silence even when update() itself is no longer being called.
    const now = this.ctx.currentTime;
    const master = this.output.gain;
    if (dt === 0 && this.lastClock != null) {
      if (now - this.lastClock > 0.10) {
        master.cancelScheduledValues(now);
        master.setTargetAtTime(0, now, 0.02);
        this._stopVoices();
        this.sleeping = true;
      }
      return;
    }
    const seek = this.lastClock == null || this.sleeping || dt > 0.75 ||
      Math.abs((now - this.anchorClock) - (t - this.anchorT)) > 0.28;
    this.lastClock = now;
    this.sleeping = false;
    if (seek) {
      this._stopVoices();
      this.anchorClock = now;
      this.anchorT = t;
      if (film) {
        const start = now + 0.008;
        if (t < 34) this._play('prelude', 1, false, t, start);
        this._play('home', 1, false, Math.max(0, t-34), start + Math.max(0, 34-t));
      }
    }
    master.cancelScheduledValues(now);
    master.setTargetAtTime(muted ? 0 : 0.8, now, 0.018);
    master.setTargetAtTime(0, now + 0.45, 0.048);
    if (film) return;
    // The story supplies the first click as an absolute scene timestamp.
    // Schedule ahead on the audio clock, or catch up if decoding was late.
    if (live && !this.boardStarted && this.bank.board && Number.isFinite(signAt) && signAt >= 0) {
      this.boardStarted = true;
      const age = t - signAt;
      if (age < this.bank.board.duration)
        this._play('board', 1, false, Math.max(0, age), now + Math.max(0, -age));
    }
    if (!joined) {
      for (const name of ['station', 'open'])
        if (this.bank[name] && !this.voices.has(name)) this._play(name, 0, true, t);
    }
    if (joined && this.bank.home && (seek || !this.wasJoined)) {
      const glints = this.voices.get('glints');
      if (glints) this._fadeOut(glints);
      this._play('home', 1, false, elapsed);
      this.anchorClock = now;
      this.anchorT = t;
    } else if (joined && !this.bank.home && !this.voices.has('glints') && elapsed < .86) {
      this.bank.glints ??= this._glints();
      this._play('glints', 1, false, elapsed);
    }
    if (!joined && !!hold !== this.held) {
      if (hold && this.bank.hold && t - this.lastPress > 0.14) {
        this._play('hold');
        this.lastPress = t;
      }
      if (!hold && this.bank.release && t - this.lastRelease > 0.14) {
        this._play('release', 0.58 + 0.42 * this.aperture);
        this.lastRelease = t;
      }
    }
    this.held = !!hold && !!this.bank.hold;
    this.wasJoined = joined && !!this.bank.home;
    const gap = Number.isFinite(open) ? clamp(open) : 0;
    this.aperture += (gap - this.aperture) * (seek ? 1 : 1 - Math.exp(-13 * dt));
    const fade = (this.wasJoined ? clamp(1 - elapsed / 1.4) : 1)
      * (joined ? .27 + .73 * Math.exp(-elapsed / .069) : 1);
    for (const name of ['station', 'open']) {
      const voice = this.voices.get(name);
      if (!voice) continue;
      const mix = name === 'open' ? this.aperture : 1 - 0.26 * this.aperture;
      voice.gain.gain.setTargetAtTime(fade * mix, now, 0.020);
      if (!fade) {
        this._fadeOut(voice);
        this.voices.delete(name);
      }
    }
  }

  reset() {
    this._stopVoices();
    this.lastClock = this.joinAt = null;
    this.held = this.wasJoined = this.sleeping = this.film = this.boardStarted = false;
    this.lastT = this.lastPress = this.lastRelease = -1;
    this.aperture = 0;
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    this.reset();
    this.loader?.abort();
    this.output?.disconnect();
    this.ctx?.close().catch(() => {});
    this.ctx = this.bank = this.loading = this.inputs = this.download = null;
  }
}
