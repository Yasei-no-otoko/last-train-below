"""A tiny offline stereo mixing desk. All time arguments are in seconds.

SPDX-License-Identifier: MIT
"""
from functools import lru_cache
from pathlib import Path
import wave

import numpy as np
from scipy import signal, ndimage

RATE = 48_000
TAU = 2 * np.pi


def samples(seconds):
    return round(RATE * seconds)


def clock(seconds):
    return np.arange(samples(seconds), dtype=np.float64) / RATE


def smooth(x):
    y = np.clip(x, 0, 1)
    return y * y * (3 - 2 * y)


def window(t, attack, release):
    return smooth(t / attack) * smooth((t[-1] - t) / release)


def rms(x):
    return np.sqrt(np.mean(np.square(x), dtype=np.float64) + 1e-20)


def noise(rng, n, low, high):
    """Unit RMS band-limited turbulence, with a preroll for low bands."""
    sos = signal.butter(3, (low, high), 'bandpass', fs=RATE, output='sos')
    head = min(4800, int(RATE / low))
    out = signal.sosfilt(sos, rng.standard_normal(n + head))[head:]
    return out / rms(out)


def drift(rng, t, speed):
    """Uncorrelated changes in bow pressure, current speed or tuning."""
    knots = np.arange(0, t[-1] + 2 / speed, 1 / speed)
    return np.interp(t, knots, rng.uniform(-1, 1, len(knots)))


def phase(hz):
    return np.cumsum(hz, dtype=np.float64) * (TAU / RATE)


@lru_cache(maxsize=4)
def chamber(far, side):
    """Two imaginary spaces made from dense reflections and a few discrete taps.

    High-frequency energy dies first. The longer tail has port and starboard
    echoes at distinct ranges to keep the chimes legible in the center.
    """
    rng = np.random.default_rng(83713 + 11 * far + side)
    decay, delay = (5.8, 0.062) if far else (1.65, 0.016)
    t = clock(decay + delay)
    u = np.maximum(0, t - delay)
    ir = np.zeros_like(t)
    for lo, hi, level, sustain in ((75, 530, .47, 1.13),
                                   (460, 1800, .86, .82),
                                   (1700, 5200, .61, .48),
                                   (4800, 9000, .24, .26)):
        ir += noise(rng, len(t), lo, hi) * level * np.exp(-6.9 * u / (decay * sustain))
    ir *= smooth(u / (.095 if far else .022))
    ir /= np.sqrt(np.sum(ir * ir))
    # Decorrelate the early reflections on the two rails.
    for when, amp in ((.0, .37), (.011, .22), (.025, -.27), (.053, .20), (.097, .14)):
        at = samples(delay + (3 if far else 1) * when + rng.uniform(0, .004))
        ir[at:at+4] += amp * np.array([.48, 1, .55, .19])
    # Flatten loud individual resonances so a stationary note can't excite
    # one cavern mode far more than its neighbors.
    spectrum = np.fft.rfft(ir)
    spectrum *= np.minimum(1, 2.55 / np.maximum(np.abs(spectrum), 1e-8))
    return np.fft.irfft(spectrum, n=len(ir)).astype('f')


class Desk:
    """Dry bus and two post-pan stereo sends. Looping scores wrap their tails."""
    def __init__(self, duration, seed, loop=False):
        self.duration = duration
        self.length = samples(duration)
        self.loop = loop
        self.rng = np.random.default_rng(seed)
        self.dry, self.near, self.far = np.zeros((3, 2, self.length), dtype='f')

    def band(self, t, low, high):
        return noise(self.rng, len(t), low, high)

    def add(self, at, x, gain, pan=0, near=.20, far=.12):
        """Equal-power pan, optionally a curve. Delays stay small for mono."""
        start = samples(at)
        angle = np.clip(pan, -1, 1) * (np.pi / 4) + np.pi / 4
        for ch, level in enumerate((np.cos(angle), np.sin(angle))):
            delay = 0
            if np.ndim(pan) == 0:
                delay = round(max(0, pan if ch == 0 else -pan) * .00028 * RATE)
            mono = np.asarray(x * (gain * level), dtype='f')
            pos = start + delay
            skip = 0 if self.loop else max(0, -pos)
            while skip < len(mono):
                out = (pos + skip) % self.length if self.loop else pos + skip
                if out >= self.length:
                    break
                n = min(len(mono) - skip, self.length - out)
                src = mono[skip:skip+n]
                self.dry[ch, out:out+n] += src
                if near:
                    self.near[ch, out:out+n] += src * near
                if far:
                    self.far[ch, out:out+n] += src * far
                skip += n

    def mix(self):
        result = self.dry.copy()
        for far, bus in enumerate((self.near, self.far)):
            if not bus.any():
                continue
            for side in (0, 1):
                src = .69 * bus[side] + .31 * bus[1-side]
                wet = signal.oaconvolve(src, chamber(far, side))
                result[side] += wet[:self.length]
                if self.loop:
                    for i in range(self.length, len(wet), self.length):
                        result[side, :len(wet)-i] += wet[i:i+self.length]
        return result.T.copy()


def filter_mix(audio, loop):
    """Remove subsonics and slowly center the octave below the bass line."""
    n = len(audio)
    x = np.vstack((audio[-RATE:], audio)) if loop else audio
    x = signal.sosfilt(signal.butter(3, 30, 'high', fs=RATE, output='sos'), x, axis=0)
    side = (x[:, 0] - x[:, 1]) * .5
    sub = signal.sosfilt(signal.butter(1, 102, fs=RATE, output='sos'), side)
    x[:, 0] -= sub * .84
    x[:, 1] += sub * .84
    # Most of the room is dark. Leave some air on the close scales and
    # mallets, particularly when heard through small stereo speakers.
    for corner, amount in ((1610, .37), (3850, .46)):
        sos = signal.butter(1, corner, 'high', fs=RATE, output='sos')
        x += amount * signal.sosfilt(sos, x, axis=0)
    return x[-n:].copy()


# K-weighting at 48 kHz. Gated 400 ms windows with a 100 ms hop.
K_WEIGHT = np.array([
    [1.53512485958697, -2.69169618940638, 1.19839281085285, 1, -1.69065929318241, .73248077421585],
    [1, -2, 1, 1, -1.99004745483398, .99007225036621]
])


def loudness(audio):
    y = signal.sosfilt(K_WEIGHT, audio, axis=0)
    step = RATE // 10
    energy = (y[:len(y)//step*step] ** 2).reshape(-1, step, 2).sum(axis=2).mean(axis=1)
    bins = np.convolve(energy, np.full(4, .25), mode='valid')
    good = bins[bins > 10 ** ((-70 + .691) / 10)]
    if len(good) == 0:
        return -100.
    return -0.691 + 10 * np.log10(np.mean(good[good >= good.mean() * .1]))


def peak(audio):
    """Estimate intersample peak with a four-phase FIR, in chunks."""
    size = 2 * RATE
    top = 0
    for i in range(0, len(audio), size):
        buf = audio[max(0, i-128):i+size+128]
        x = signal.resample_poly(buf, 4, 1, axis=0, window=('kaiser', 8.0))
        a = min(i, 128) * 4
        top = max(top, np.max(np.abs(x[a:a+size*4])))
    return top


def finish(audio, target, *, loop=False, fade_in=.008, fade_out=.1, ceiling=-1.8):
    x = filter_mix(audio, loop)
    if not loop:
        x[:samples(fade_in)] *= smooth(np.linspace(0, 1, samples(fade_in)))[:, None]
        x[-samples(fade_out):] *= smooth(np.linspace(1, 0, samples(fade_out)))[:, None]
    x *= 10 ** ((target - loudness(x)) / 20)
    bound = 10 ** (ceiling / 20)
    if not loop:
        # Stereo-linked 6 ms lookahead. Reflecting the peak into the future
        # avoids reshaping the short rail strikes and felt hammer attacks.
        contour = np.max(np.abs(x), axis=1)
        envelope = ndimage.maximum_filter1d(contour, size=samples(.012))
        gain = np.minimum(1., bound / np.maximum(1e-6, envelope))
        if gain.min() < 1.:
            # Follow each dip quickly, then let the gain recover over 90 ms.
            release = np.exp(-1 / samples(.090))
            dips = 1 - gain
            # Downsample the control path to keep the release loop small.
            p = np.pad(dips, (0, (-len(dips)) % 16)).reshape(-1, 16).max(axis=1)
            for i in range(1, len(p)):
                p[i] = max(p[i], p[i-1] * release**16)
            control = np.interp(np.arange(len(x)) / 16, np.arange(len(p)), p)
            gain = 1 - ndimage.uniform_filter1d(control, samples(.006))
            x *= gain[:, None]
            print(f'  max linked peak reduction {-20*np.log10(gain.min()):.2f} dB')
    tp = peak(x)
    x *= min(1, bound / tp)
    assert np.isfinite(x).all() and np.max(np.abs(x)) < 1
    return x


def write_pcm(path: Path, x, *, web=False):
    if web:
        if len(x) % 2:
            raise ValueError('Web stems must have an even number of frames')
        # A wrapped FIR keeps the loop edges continuous after downsampling.
        wrap = path.stem in ('station', 'open')
        mode = 'wrap' if wrap else 'constant'
        x = signal.resample_poly(x, 1, 2, axis=0, window=('kaiser', 9), padtype=mode)
    print(f'  {path.name:16} {len(x):>8} frames   {np.max(np.abs(x)):.5f} peak', flush=True)
    bits = 16 if web else 24
    scale = 2 ** (bits - 1)
    rng = np.random.default_rng(700 + len(x))
    with wave.open(str(path), 'wb') as wav:
        wav.setparams((2, bits // 8, RATE // (2 if web else 1), len(x), 'NONE', 'PCM'))
        for i in range(0, len(x), RATE):
            block = x[i:i+RATE]
            dither = rng.random(block.shape) - rng.random(block.shape)
            q = np.rint(block * scale + dither)
            q[block == 0] = 0
            if np.any(q >= scale) or np.any(q < -scale):
                raise ValueError('Overs during quantization')
            if bits == 16:
                data = q.astype('<i2').tobytes()
            else:
                data = q.astype('<i4').view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
            wav.writeframesraw(data)
