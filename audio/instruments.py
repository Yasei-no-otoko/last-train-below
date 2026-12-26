"""Original struck, bowed, and breath-driven voices for Last Train Below.

SPDX-License-Identifier: MIT
"""
from functools import lru_cache

import numpy as np

from acoustics import TAU, clock, drift, phase, rms, smooth, window


def hz(note):
    """A4 = 440. Fractional note numbers are useful for portamento."""
    return 440 * 2 ** ((note - 69) / 12)


def bell(desk, at, note, gain, pan, *, distance=0., small=False):
    """A bronze rail bell. The two edges ring at slightly different rates."""
    f = hz(note)
    scale = (.48 if small else 1) * (440 / f) ** .18
    t = clock(5.8 * scale)
    s = np.zeros_like(t)
    # Ratio to strike tone, strength, time to lose 1 neper, modal split (Hz).
    for ratio, amp, sustain, split in (
        (.5006, .29, .97, .56), (1, 1, 1.27, .74), (2.003, .46, .76, 1.13),
        (2.978, .18, .57, 1.72), (4.127, .119, .40, 1.91),
        (5.404, .073, .27, 3.3), (6.73, .078, .14, 4.1),
        (8.87, .069, .081, 6.5), (11.01, .063, .037, 9.6)
    ):
        if ratio * f > 10300:
            break
        angle = TAU * ratio * f * t + desk.rng.uniform(-.18, .18)
        tone = .73 * np.sin(angle) + .27 * np.sin(angle + TAU * split * t)
        color = 1 / (1 + (distance * ratio / 2.25)**2)
        s += amp * color * tone * np.exp(-t / (scale * sustain))
    s *= window(t, .0042 + .009 * distance, .26)
    tap = clock(.054)
    s[:len(tap)] += (.088 - .055 * distance) * desk.band(tap, 650, 7100) * (
        np.exp(-tap / .005) * window(tap, .0008, .008))
    desk.add(at, s, gain, pan, .23 + .08 * distance, .30 + .25 * distance)


def felt(desk, at, note, gain, pan=None, length=3.8, *, pedal=.78, reverse=False):
    """A felted struck string. Dispersion, paired strings and a soft soundboard."""
    f = hz(note)
    t = clock(length)
    stretch = .00011 + .00016 * (f / 550)**1.3
    beat = desk.rng.uniform(.0009, .0022)
    s = np.zeros_like(t)
    for h in range(1, 15):
        p = f * h * np.sqrt(1 + stretch * (h*h - 1))
        if p >= 9200:
            break
        # The hammer is roughly one seventh of the length down the string.
        level = np.sin(np.pi * h / 7.2) * 2.35 * h**-1.44 * np.exp(-p / 3600)
        angle = TAU * p * t
        pair = .59 * np.sin(angle) + .41 * np.sin(angle * (1 + beat) + .18)
        decay = (f / 330)**.24 * (.51 + .158 * h) / pedal
        s += level * pair * np.exp(-t * decay)
    s *= window(t, .0055, min(.58, length * .38))
    tap = clock(min(length, .18))
    knock = desk.band(tap, 65, 445) + .34 * desk.band(tap, 720, 4250)
    s[:len(tap)] += knock * np.exp(-tap/.019) * .104 * window(tap, .0018, .032)
    if pan is None:
        pan = np.clip((note - 59) * .021, -.55, .58) + desk.rng.uniform(-.11, .11)
    desk.add(at, s[::-1] if reverse else s, gain, pan, .27, .38 * pedal)


@lru_cache(maxsize=192)
def wave_table(pitch, timbre):
    """Band-limited harmonic tables with several broad body resonances."""
    n = 4096
    f = hz(pitch)
    h = np.arange(1, min(76, int(9500 / f) + 1))
    p = f * h

    def body(center, width):
        return np.exp(-0.5 * (np.log2(p / center) / width)**2)

    if timbre == 'wood':
        # A round, hollow voice with weak even partials.
        a = (.76 - .24 * np.cos(np.pi * h)) * np.exp(-.17 * (h - 1)) / (h**1.42)
        a *= .87 + .41 * body(880, .25) + .55 * body(1650, .24)
    elif timbre == 'reed':
        a = np.exp(-p / 2900) / (h**1.04)
        a *= .54 + .72 * body(450, .42) + .32 * body(1220, .28) + .14 * body(2780, .21)
        a *= 1 - .26 * np.cos(h * .89)
    else:
        a = np.exp(-p / (3100 if timbre == 'bow' else 1220)) / h**1.04
        a *= .66 + .63 * body(265, .32) + .78 * body(540, .30) + .42 * body(1380, .26)
        a *= .89 + .11 * np.sin(h * 3.9 + .8)
    spectrum = np.zeros(n // 2 + 1, dtype=complex)
    spectrum[h] = a * np.exp(1j * (.33 * h + .9 * np.sin(h * .82) - np.pi * .5))
    y = np.fft.irfft(spectrum, n=n)
    return np.r_[y, y[0]] / rms(y)


def osc(table, phi):
    size = len(table) - 1
    read = phi * (size / TAU)
    frac = read - np.floor(read)
    i = np.floor(read).astype(np.int64) & (size - 1)
    return table[i] * (1-frac) + table[i+1] * frac


def bow(desk, at, length, note, gain, pan, attack=1.1, release=1.4, *, warmth=.5, players=3):
    """Individual players breathe and vary pitch independently within a section."""
    t = clock(length)
    rng = desk.rng
    expression = window(t, attack, release)
    expression *= 1 + .23 * drift(rng, t, .83) + .08 * drift(rng, t, 3.2)
    for i in range(players):
        member = (i + .5) / players * 2 - 1
        cents = member * 7.1 + 2.4 * drift(rng, t, .76) + 1.1 * drift(rng, t, 9.15)
        speed = rng.uniform(4.2, 5.55)
        cents += rng.uniform(2., 5.2) * np.sin(TAU * speed * t + drift(rng, t, 2.1) * 2.3)
        phi = phase(hz(note + cents / 100)) + rng.uniform(0, TAU)
        s = osc(wave_table(note, 'bow'), phi)
        dark = osc(wave_table(note, 'dark'), phi)
        bow_pressure = np.clip(warmth + .23 * drift(rng, t, .9) + .25 * (1-expression), 0, 1)
        s += (dark - s) * bow_pressure
        s += .028 * desk.band(t, 710, 3650) + .018 * desk.band(t, 2100, 5980)
        s *= expression * (1 + .17 * drift(rng, t, 3.1))
        place = np.clip(pan + .31 * member, -.87, .87)
        desk.add(at + rng.uniform(-.019, .019), s, gain / np.sqrt(players), place, .28, .28)


def harmony(desk, at, length, notes, gain, *, rise=1., fall=1.25, warmth=.6):
    """Voicings are written bottom-up. Keep the low desk near the center."""
    seats = (-.04, .31, -.46, .53, -.27, .15)
    weights = (1., .70, .63, .56, .43, .34)
    for i, note in enumerate(notes):
        bow(desk, at + i*.027, length - .03*i, note,
            weights[i] * gain, seats[i], rise + i*.07, fall, warmth=warmth)


def solo(desk, at, phrase, gain, pan, *, timbre='wood'):
    """One breath. Each note gives elapsed onset, pitch, expression."""
    rng = desk.rng
    length = phrase[-1][0]
    t = clock(length)
    midi = np.full_like(t, float(phrase[0][1]))
    times, _, levels = zip(*phrase)
    energy = np.interp(t, times, levels)
    for previous, (onset, note, weight) in zip(phrase, phrase[1:]):
        slide = min(.092, (onset - previous[0]) * .33)
        midi += (note - previous[1]) * smooth((t - onset + slide * .77) / slide)
        energy *= 1 - .16 * np.exp(-((t - onset) / .049)**2)
    breath = window(t, .175, .47)
    energy *= (1 + .085 * drift(rng, t, 3.4)) * breath
    vibrato = np.sin(TAU * 4.85 * t + drift(rng, t, 1.4) * 2.2)
    midi += .073 * vibrato * breath + .037 * drift(rng, t, 1.9)
    midi += .018 * drift(rng, t, 28) - .26 * np.exp(-t / .10)
    phi = phase(hz(midi))
    table = wave_table(int(np.ceil(max(row[1] for row in phrase))), timbre)
    s = osc(table, phi)
    air = desk.band(t, 1110, 4700) + .48 * desk.band(t, 4100, 7100)
    s += (.036 + .078 * np.exp(-t / .22)) * air
    desk.add(at, s * energy, gain, pan, .30, .42)


def pulse(desk, at, note, gain, length=.82, pan=0):
    """Rounded low pizzicato, with a very short pitch fall at the onset."""
    t = clock(length)
    a = phase(hz(note) * (1 + .046 * np.exp(-t / .024)))
    y = np.sin(a) + .42 * np.sin(a * 2.002) + .18 * np.sin(a * 3.005)
    y += .16 * desk.band(t, 135, 970) * np.exp(-t/.031)
    y *= np.exp(-t * 3.4 / length) * window(t, .012, .17)
    desk.add(at, y, gain, pan, .24, .09)
