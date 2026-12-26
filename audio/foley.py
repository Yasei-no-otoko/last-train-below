"""Hydrophone bed, ballast, signal board and individual scale movements.

SPDX-License-Identifier: MIT
"""
import numpy as np
from scipy.interpolate import PchipInterpolator

from acoustics import TAU, clock, drift, phase, smooth, window
from instruments import hz


def humpback(desk):
    """A single low moan, from a frayed onset into a narrow ringing tone."""
    t = clock(desk.duration)
    rng = desk.rng
    bend = PchipInterpolator(
        [0, .22, .65, 1.06, 1.48, 1.85, 2.02, 2.12, 2.32, 2.58, 3.06, 3.41, 4.1],
        [72, 75, 106, 101, 132, 151, 153, 138, 119, 115, 83, 78, 72])
    strain = window(t, 1.90, 2.2)
    pressure = window(t, .88, 1.57)
    fray = drift(rng, t, 21) + .44*drift(rng, t, 80)
    pitch = bend(t)*(1 + .008*drift(rng, t, 5.5) + .007*fray)
    q = phase(pitch) + .053*desk.band(t, 8, 51)
    # Uneven closure folds the low register at the ends of the breath.
    rough = .74 - .57*strain
    pulse = np.sin(phase(21 + 11*drift(rng, t, 6.4)))
    low = np.sin(q) + .58*np.sin(2*q + 1.3)
    low += rough*(.47*np.sin(.5*q) + .17*np.sin(1.5*q))
    low *= (1 + rough*(.17*fray + .14*pulse))*(1 - .39*strain)
    # Slip a little above the third harmonic. The tension releases suddenly
    # where the pitch turns, and the two registers melt back together.
    shift = np.exp(-((t-1.81)/.5)**2)
    r = phase(pitch*(2.83 + .48*shift))
    upper = np.sin(r) + .19*np.sin(2*r + .3*fray)
    upper *= window(t, 1.8, 2.18) * (.81 + .15*fray)
    upper += (.24 + .28*strain)*np.sin(3*q + .26*fray)
    air = desk.band(t, 103, 542) + .38*desk.band(t, 547, 2330)
    air *= window(t, .21, .97)*(.037 + .128*rough)*(1 + .26*pulse)
    pan = .39 - .60*smooth(t/3.95)
    desk.add(0, pressure*(low + upper) + air, 1, pan, .11, .53)


def water(desk, levels):
    """Low swells in the middle, foam swirls and small eddies toward the sides."""
    rng = desk.rng
    start = -.60
    t = clock(desk.duration + .6)
    curve = np.interp(t + start, *zip(*levels))
    if desk.loop:
        # Equal-power overlap-add for the nonperiodic turbulence.
        fade = np.sin(np.pi * .5 * np.minimum(t / .6, 1))
        fade *= np.sin(np.pi * .5 * np.minimum((t[-1] - t) / .6, 1))
        curve *= fade
    for pan, lo, hi, amp, speed in [
        (0, 33, 91, .015, .33),
        (-.67, 90, 420, .006, .41), (.65, 137, 608, .005, .39),
        (-.78, 720, 1850, .0017, 1.08), (.92, 420, 3300, .00125, 1.7),
        (-.28, 2660, 6600, .00073, 1.48)
    ]:
        y = desk.band(t, lo, hi)
        y *= (1 + .31 * drift(rng, t, speed) + .075 * drift(rng, t, speed * 5.9))
        desk.add(start, y * curve, amp, pan, 0, 0)
    # Pockets of bubbles breaking free from submerged sleepers.
    for _ in range(round(desk.duration * 1.15)):
        at = rng.uniform(0, desk.duration)
        loc = rng.uniform(-.9, .9)
        for _ in range(rng.integers(2, 7)):
            bead(desk, at, rng.uniform(245, 2750), rng.uniform(.0014, .0068), loc)
            at += rng.uniform(.009, .113)
            loc = np.clip(loc + rng.uniform(-.071, .071), -.95, .95)


def bead(desk, at, frequency, amp, pan):
    # A pressure impulse followed by the upward chirp of a releasing bubble.
    t = clock(.145 * (620 / frequency)**.25)
    a = phase(frequency * (.89 + .22 * (1 - np.exp(-t / .014))))
    x = (np.sin(a) + .18 * np.sin(2.04 * a)) * np.exp(-t / (t[-1] * .135))
    desk.add(at, x * window(t, .0015, .008), amp, pan, .32, .22)


def click(desk, at, amp, pan, color=1):
    t = clock(.12)
    y = .71 * desk.band(t, 780 * color, 3450 * color) * np.exp(-t/.0046)
    y += .73 * np.sin(TAU * (465 * color) * t) * np.exp(-t/.012)
    y += .46 * np.sin(TAU * (1765 * color) * t) * np.exp(-t/.009)
    desk.add(at, y * window(t, .0007, .007), amp, pan, .34, .23)


def silver(desk, at, span, level, outward):
    """Tiny near-field transients as scales brush past the listening point."""
    rng = np.random.default_rng(350 + int(span*410))
    t = clock(.093)
    for i in range(67):
        age = rng.uniform(0, 1)
        distance = age if outward else 1 - age
        p = (-1)**i * (distance * .86 + rng.uniform(-.09, .09))
        f = rng.uniform(1250, 3730) * (1 + .16 * distance)
        q = TAU * f * t
        # Split modes and a dry rubbing sound. Vary each tail independently.
        grain = .62*np.sin(q) + .27*np.sin(1.62*q) + .11*np.sin(2.08*q)
        grain *= np.exp(-t/rng.uniform(.003, .016))
        grit = rng.standard_normal(len(t))
        grain += .21 * np.diff(grit, prepend=0.) * np.exp(-t/.003)
        v = level * np.sin(np.pi*age)**.56 * rng.uniform(.43, 1.)
        desk.add(at + age*span, grain * window(t, .00094, .027), v, p, .27, .22)


def split_flap(desk, at):
    # Several mechanical columns settle one at a time, from left to right.
    rng = desk.rng
    for i in range(5):
        pos = at + i * .049
        pan = (i - 2) * .15
        for j in range(6 + i * 2):
            amp = rng.uniform(.013, .031)
            click(desk, pos, amp, pan, 1.26 - .073 * i)
            click(desk, pos + .016, amp * .64, pan, .66 + i * .041)
            pos += rng.uniform(.072, .087) + .013 * (j % 2)
        click(desk, pos, .083, pan, .59)
        click(desk, pos + .041, .044, pan, .85)
    thunk(desk, at + 1.48, .043, .18, weight=.42)


def thunk(desk, at, amp, pan=0, *, weight=1):
    """A pressure wave and the steel structure it excites."""
    t = clock(1.9)
    q = phase(37 + 26 * np.exp(-t / .22) + 57 * np.exp(-t / .025))
    s = np.sin(q) * np.exp(-t / .31) * weight
    s += desk.band(t, 42, 174) * .49 * np.exp(-t / .24)
    s += desk.band(t, 920, 3200) * .173 * np.exp(-t / .025)
    for f, k, r in ((129, .33, .22), (307, .138, .41), (472, .091, .52), (1106, .049, .28)):
        s += k * np.sin(TAU * f * t) * np.exp(-t / r)
    desk.add(at, s * window(t, .004, .11), amp, pan, .31, .23)


def surge(desk, at, duration, level, start_pan, end_pan, *, crest=.53, scales=24):
    """Sweep a sheet of water across the listener, then hear it separate."""
    t = clock(duration)
    u = t / duration
    pan = start_pan + (end_pan - start_pan) * smooth(u)
    shape = window(t, duration * crest, duration * (1-crest))
    body = desk.band(t, 51, 234) + .42 * desk.band(t, 258, 784)
    body += .185 * shape * desk.band(t, 867, 3590) * (1 + .35 * drift(desk.rng, t, 13))
    body *= 1 + .2 * drift(desk.rng, t, 5.)
    desk.add(at, body * shape, level, pan, .26, .17)
    rng = desk.rng
    for _ in range(scales):
        pos = rng.uniform(.08, .95)
        i = int(pos * len(t))
        loc = pan[i] + rng.uniform(-.16, .16)
        if rng.random() < .44:
            click(desk, at + duration * pos, .21 * level * shape[i], loc, rng.uniform(1.2, 2.1))
        else:
            bead(desk, at + duration * pos, rng.uniform(540, 4180),
                 .27 * level * shape[i], loc)


def fish(desk, at, pan, *, answer=False, size=1.):
    """Three fin flicks and colored, pitched water. Each fish has its own voice."""
    base = hz(76 if answer else 69)
    d = -1 if answer else 1
    for j, offset in enumerate((0, .096, .231)):
        t = clock(.29)
        x = desk.band(t, 150 + j*80, 1140 + j*430)
        x += .34 * desk.band(t, 1210, 3900)
        x *= window(t, .039, .231) * np.exp(-t*6.3)
        desk.add(at + offset, x, (.015 - .003*j) * size, pan + j * d * .091, .27, .28)
    t = clock(1.23)
    v = phase(base * (.963 + .037 * smooth(t / .157) + .004 * np.sin(t*27)))
    s = np.sin(v) + .43 * np.sin(v * 2.003) + .12 * np.sin(v * 3.011)
    s *= window(t, .084, .46) * np.exp(-t*3.38)
    desk.add(at + .048, s, .077 * size, pan, .31, .39)
    bead(desk, at + .015, base * 2.19, .018 * size, pan)


def doorway(desk, at, level=1.):
    click(desk, at, .078 * level, .017, .91)
    thunk(desk, at + .047, .086 * level)
    silver(desk, at + .03, .76, .013 * level, True)
    for p in (-.83, .83):
        surge(desk, at + .051, .95, .023 * level, 0, p, crest=.28)
    for i, n in enumerate((57, 64, 71)):
        t = clock(1.58)
        sweep = phase(hz(n) * (1 - .095 * np.exp(-t/.084)))
        y = (np.sin(sweep) + .26 * np.sin(sweep * 2.017)) * window(t, .029, 1.25)
        desk.add(at + i*.069, y * np.exp(-t * 1.87), level * .033, (i - 1)*.4, .28, .31)


def recoil(desk, at):
    thunk(desk, at, .159, -.05)
    silver(desk, at + .087, .66, .014, False)
    surge(desk, at, 1.78, .056, .12, .72, crest=.21, scales=45)
    t = clock(1.37)
    a = phase(93 + 191 * np.exp(-2.45*t))
    s = (np.sin(a) + .21 * np.sin(2*a)) * window(t, .062, 1.11)
    desk.add(at, s, .033, .22, .23, .44)


def close(desk, at, gain=1):
    for p in (-.91, .91):
        surge(desk, at - .67, .82, .031 * gain, p, 0, crest=.66)
    silver(desk, at - .43, .62, .012 * gain, False)
    click(desk, at + .017, .096 * gain, .025, 1.39)
    click(desk, at + .115, .068 * gain, .0, .76)
    thunk(desk, at + .042, .183 * gain, .0, weight=.89)


def reunion(desk, at):
    fish(desk, at - .24, .36, size=.86)
    fish(desk, at - .17, -.36, answer=True, size=.82)
    for i in range(32):
        u = i / 32
        bead(desk, at + 1.51*u*u, 1080 + 2640*u, .023 * (1-u), (-1)**i * u)
    surge(desk, at - .43, 2.4, .029, 0, .07, crest=.26)


def run(desk, at, length):
    """A receding train moving to camera left. Rail joints come closer in time."""
    short = length < 8
    t = clock(length)
    u = t / length
    env = window(t, length * .23, length * .54)
    pan = .11 - .93 * smooth((u - .12) / .75)
    shift = 1 - .16 * smooth((u - .38) / .27)
    f = (47 + 141 * (1 - (1 - u)**1.56)) * shift
    a = phase(f)
    vibration = .48 * np.sin(a) + .14 * np.sin(2.009 * a) + .086 * np.sin(4.022 * a)
    vibration += .51 * desk.band(t, 62, 308)
    vibration *= .89 + .19 * drift(desk.rng, t, 3.)
    desk.add(at, vibration * env, .059, pan, .28, .36)
    # Splashes in the gap between shoal cars. Stagger the axles and damp
    # their thud as they vanish behind the kelp rather than hard-panning.
    pos = 0
    while pos < length - .25:
        progress = pos / length
        g = (1 - progress**2) * .077
        place = pan[int(progress * len(t))]
        click(desk, at + pos, .54*g, place, .70 + progress*.46)
        thunk(desk, at + pos + .012, g, place, weight=.52)
        delta = .152 / (1 + progress * 1.44)
        thunk(desk, at + pos + delta, .66 * g, place, weight=.57)
        pos += (.73 if short else 1.23) / (1 + progress * 2.84)
    surge(desk, at + length*.098, length*.66, .037, .94, -.97, crest=.64, scales=94)
    surge(desk, at + length*.37, length*.58, .024, .52, -.89, crest=.33, scales=49)
    silver(desk, at + length*.16, length*.42, .018, True)
