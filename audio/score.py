"""Two Lights, One Fare. A score in 60 bpm, with free-time water movements.

The visitor calls A, the waiting fish answers E. Keep the third strike of
the rail bell in reserve until the two fish are together.

SPDX-License-Identifier: MIT
"""
import numpy as np

from acoustics import Desk, clock, phase
from instruments import bell, felt, harmony, hz, pulse, solo
import foley


# MIDI pitch numbers, low to high. The fifth frequently remains in the bass
# while the melody moves to a different room in the same harmony.
BM9 = (35, 42, 50, 57, 61)
G9 = (31, 38, 47, 54, 57)
DF = (30, 45, 50, 57, 64)
AS = (33, 40, 50, 55, 59)
A9 = (33, 40, 49, 57, 59)
EM9 = (40, 47, 55, 62, 66)
D9 = (38, 45, 54, 61, 64)
D6 = (38, 45, 54, 59, 64)


def keys(d, at, notes, gain, *, width=.28, pedal=.84):
    """A hand-voiced phrase. Triples are elapsed time, pitch and accent."""
    for i, (offset, note, amp) in enumerate(notes):
        at_note = at + offset + d.rng.uniform(-.009, .009)
        pan = width * np.clip((note - 57) / 15, -1, 1)
        pan += d.rng.uniform(-.066, .066)
        felt(d, at_note, note, amp * gain, pan, pedal=pedal)


def unsent(d):
    foley.close(d, .13, .85)
    bell(d, .26, 69, .122, .17, distance=.34)
    bell(d, 1.26, 76, .11, -.18, distance=.38)


def answer(d, at):
    foley.close(d, at)
    bell(d, at + .012, 69, .124, .15)
    bell(d, at + 1.006, 76, .112, -.15)
    bell(d, at + 2, 74, .163, 0)
    # The train body takes up the new note exactly one octave lower.
    felt(d, at + 2.018, 62, .111, -.075, pedal=1.19)
    pulse(d, at + 2.023, 38, .138, 2.61)


def lift(d, at, strength):
    for offset, note in ((-.76, 57), (-.55, 64), (-.38, 71)):
        felt(d, at - 1.2 + offset, note, strength * .051,
             -.4 * offset, length=1.2, reverse=True)
    foley.reunion(d, at)
    # Two glints meet in the same place, then split to opposite sides.
    for i, note in enumerate((81, 88, 85, 88, 93, 88)):
        bell(d, at + .059 + i * .156, note, strength * (.046 - i * .004),
             (-1)**i * i * .15, distance=.25, small=True)


def tail(d, at):
    # The two moving lights exchange the first two pitches almost at once.
    bell(d, at, 81, .044, -.23, distance=.49, small=True)
    bell(d, at + .063, 88, .036, .23, distance=.51, small=True)
    felt(d, at + .17, 74, .056, .0, pedal=1.04)
    for i in range(3):
        foley.bead(d, at + i * .09, 890 * (1.13 ** i), .023, (i-1) * .3)


def wait(d, loop=False):
    """First 16 seconds, also a circular arrangement for the interactive wait."""
    unsent(d)
    dynamics = .83 if loop else 1.
    for at, length, chord, level in (
        (-.64, 5.73, BM9, .028),
        (3.23, 5.94, G9, .032),
        (7.34, 5.66, DF, .025),
        (11.51, 5.32, AS, .029)
    ):
        harmony(d, at, length, chord, level * dynamics, rise=1.49, fall=1.51)
    keys(d, 2.54, [
        (0, 54, .87), (.43, 61, .58), (.78, 62, .72), (1.69, 57, .82),
        (2.03, 50, .54), (3.27, 54, .66), (3.72, 59, .58), (4.37, 64, .76),
        (5.66, 54, .65), (6.06, 57, .52), (6.52, 66, .79), (7.21, 64, .45)
    ], .093 * dynamics)
    foley.fish(d, 3.52, .43)
    foley.surge(d, 4.15, 2.29, .03, -.36, .64, scales=28)
    foley.fish(d, 6.21, -.35, answer=True)
    foley.surge(d, 7.62, 2.13, .025, .5, .05)
    foley.fish(d, 8.83, .37, size=.82)
    for i, at in enumerate([5.51, 7.04, 7.67, 9.54, 10.26, 12.04, 13.5, 14.09, 15.11]):
        pulse(d, at, [43, 38, 43, 42, 45, 45, 40, 45, 47][i], .064 + .018*(i % 2))
    if loop:
        keys(d, 11.26, [(0, 45, .89), (.51, 52, .62), (1.24, 62, .75),
                        (2.27, 59, .6), (3.08, 57, .52)], .071)
    else:
        foley.split_flap(d, 11.22)
        foley.fish(d, 13.21, -.4, answer=True, size=1.18)
        foley.surge(d, 14.08, 2.74, .031, -.69, .61)
        solo(d, 12.99, [(0, 57, .74), (1.07, 64, 1), (1.81, 62, .78),
                        (2.55, 59, .88), (3.7, 59, .15)], .032, -.26)


def fall_and_return(d):
    """An unsuccessful hold. A slow solo answers the machinery in the gap."""
    harmony(d, 15.02, 5.91, BM9, .043, rise=2.27, fall=.82, warmth=.41)
    for i, at in enumerate((16.06, 16.8, 17.45, 18.0, 18.46, 18.88, 19.23)):
        pulse(d, at, (35, 42, 47, 42, 50, 54, 57)[i], .087 - .004*i, .85)
    keys(d, 16.34, [(0, 66, .91), (.66, 64, .73), (1.44, 61, .68),
                    (2.18, 59, .65), (2.62, 57, .60)], .11)
    foley.fish(d, 17.39, .45, size=1.21)
    foley.doorway(d, 19.55)
    foley.recoil(d, 20.10)
    felt(d, 20.16, 42, .15, -.14, 4.16, pedal=1.13)
    felt(d, 20.46, 54, .066, .29)
    felt(d, 21.22, 52, .056, -.19)
    foley.fish(d, 22.27, .58, size=.64)
    harmony(d, 21.46, 7.81, (31, 38, 50, 59), .0165, rise=3.29, fall=2.47)
    solo(d, 23.40, [(0, 57, .66), (1.46, 64, 1.), (2.22, 62, .89),
                    (3.09, 59, .78), (3.54, 57, .60), (4.80, 57, .36)],
         .039, .17, timbre='reed')
    keys(d, 24.38, [(0, 38, .82), (.194, 50, .53), (.87, 54, .59),
                    (1.54, 59, .61), (2.53, 62, .78), (3.22, 66, .64)], .086)
    foley.fish(d, 26.52, -.32, answer=True, size=.81)
    harmony(d, 27.08, 4.83, EM9, .026, rise=1.48)
    harmony(d, 29.63, 4.81, A9, .036, rise=1.65, fall=.93)
    keys(d, 28.06, [
        (0, 52, .88), (.50, 59, .58), (.83, 66, .78), (1.56, 64, .68),
        (2.07, 57, .95), (2.43, 61, .58), (2.78, 64, .67), (3.37, 69, .86)
    ], .107)
    for at, note in ((28, 40), (29.52, 47), (30.16, 45), (31.03, 40), (31.53, 45)):
        pulse(d, at, note, .084)
    foley.surge(d, 29.7, 2.87, .031, .92, .07)
    foley.doorway(d, 32.)
    foley.surge(d, 32.15, 1.8, .024, -.68, .31)
    lift(d, 34., 1)


def home(d):
    """Duet, the delayed cadence, a broad departure and a small coda."""
    harmony(d, 33.74, 4.15, DF, .034, rise=.97)
    harmony(d, 36.41, 3.45, EM9, .027, rise=.94)
    keys(d, 34.16, [
        (0, 45, .94), (.074, 54, .85), (.17, 61, .69), (.24, 66, .87),
        (.94, 69, .77), (1.39, 73, .61), (2.29, 71, .79),
        (2.88, 66, .71), (3.37, 64, .62), (4.09, 59, .58)
    ], .112)
    foley.surge(d, 34.37, 1.83, .021, .57, -.61, scales=17)
    foley.surge(d, 36.33, 1.99, .019, -.73, .6, scales=19)
    answer(d, 40.)
    # Give the chime two almost unaccompanied seconds before the downbeat.
    harmony(d, 41.45, 5.48, D9, .047, rise=1.18, fall=1.41, warmth=.31)
    harmony(d, 45.36, 5.47, G9, .043, rise=1.14, fall=1.29, warmth=.34)
    solo(d, 42.30, [(0, 69, .72), (1.00, 76, .91), (1.67, 74, 1),
                    (2.73, 69, .83), (3.41, 71, .72), (4.44, 66, .80),
                    (5.33, 64, .49), (6.53, 64, .36)], .036, .31)
    keys(d, 42.06, [
        (0, 45, .87), (.24, 54, .73), (.57, 61, .72), (1.5, 57, .79),
        (2.31, 54, .61), (3, 52, .77), (3.46, 54, .55),
        (3.97, 43, 1), (4.51, 50, .67), (5.09, 54, .80), (5.49, 59, .64),
        (6.25, 62, .82), (6.95, 66, .79), (7.51, 69, .64)
    ], .104)
    foley.surge(d, 42.38, 4.2, .019, -.66, .82, scales=69)
    foley.click(d, 48.82, .073, .46, .75)
    foley.click(d, 49.08, .058, -.32, .83)
    foley.run(d, 50., 14.7)
    for at, length, chord, level in (
        (49.29, 5.84, BM9, .051), (53.29, 5.78, G9, .050),
        (57.31, 4.57, DF, .044), (60.34, 3.87, EM9, .035),
        (62.81, 3.31, A9, .029), (65.70, 6.08, D6, .018)
    ):
        harmony(d, at, length, chord, level, rise=1.1, fall=1.51, warmth=.36)
    solo(d, 49.93, [
        (0, 57, .83), (.91, 64, .89), (1.52, 66, .98), (2.55, 69, .91),
        (3.40, 66, .81), (4.11, 62, .84), (5.34, 59, .67), (6.69, 59, .38)
    ], .045, -.27, timbre='reed')
    solo(d, 55.16, [
        (0, 71, .44), (.64, 74, .72), (1.15, 78, .94), (2.33, 76, .89),
        (2.83, 74, 1), (4.24, 69, .73), (4.84, 66, .61),
        (5.80, 64, .78), (7.13, 64, .19)
    ], .039, .24)
    # Interleaved rising hands gradually thin to one distant note.
    for bar, tones in enumerate([
        (47, 54, 61, 66, 69, 66, 61, 57), (43, 50, 57, 59, 66, 69, 71, 74),
        (42, 50, 57, 62, 69, 64, 59, 54)
    ]):
        for i, note in enumerate(tones):
            accent = (1., .66, .74, .59, .88, .60, .77, .51)[i]
            felt(d, 50 + 4*bar + .5*i + d.rng.uniform(-.014, .014), note,
                 accent * (.105 - bar * .006), (-1)**i * (.16 + .04*i))
    keys(d, 62.18, [(0, 59, .70), (.81, 57, .80), (1.87, 52, .55)], .092)
    tail(d, 66.)
    felt(d, 66.19, 50, .069, -.12, 4., pedal=1.02)
    foley.bead(d, 68.46, 571, .008, .4)


def film():
    d = Desk(72, 20261225)
    foley.water(d, [(0, 1.36), (3, 1.), (18, 1.22), (20, .94), (21.6, .56),
                    (30, .93), (34, .56), (39, .46), (42, .32), (49, .96),
                    (57, 1.08), (64, .58), (67, .65), (72, .13)])
    wait(d)
    fall_and_return(d)
    home(d)
    return d.mix()


def distant_call():
    """A separate pass preserves the level and timing of the earlier music."""
    d = Desk(4.10, 6740)
    foley.humpback(d)
    return d.mix()


def teaser():
    # A separate performance for film intervals 0–2 / 11–14 / 19–21 /
    # 31–36 / 40–44 / 51–55 / 64–68. Keep the room continuous at each cut.
    d = Desk(24, 20261226)
    foley.water(d, [(0, 1.12), (6, .97), (8, .88), (12, .58), (14, .5),
                    (17, 1.03), (21, .55), (24, .17)])
    unsent(d)
    foley.split_flap(d, 2.22)
    foley.fish(d, 1.63, .38, size=.82)
    foley.doorway(d, 5.55)
    foley.recoil(d, 6.1)
    foley.doorway(d, 8.)
    lift(d, 10., 1.)
    answer(d, 12.)
    foley.run(d, 15.86, 4.48)
    tail(d, 22.)
    for at, length, chord, level in (
        (-.54, 4.33, BM9, .038), (2.24, 4.38, G9, .035),
        (5.99, 2.38, EM9, .019), (7.32, 3.44, A9, .037),
        (9.70, 2.51, DF, .031), (13.51, 3.73, D9, .051),
        (15.94, 3.28, G9, .052), (18.02, 3.26, A9, .039),
        (20.21, 3.79, D6, .028)
    ):
        harmony(d, at, length, chord, level, rise=.81, fall=.98)
    keys(d, 1.7, [(0, 47, .76), (.43, 54, .55), (1.06, 57, .89),
                  (1.52, 62, .78), (2.11, 69, .65), (2.66, 66, .86),
                  (3.19, 64, .73), (3.52, 59, .63)], .121)
    for i, note in enumerate((43, 50, 47, 45, 49, 52, 57, 61)):
        pulse(d, 7.17 + .32 * i, note, .089)
    keys(d, 9.25, [(0, 57, .88), (.75, 54, .69), (1.2, 64, .94),
                   (1.70, 66, .61), (2.17, 69, .72)], .098)
    solo(d, 14.06, [(0, 69, .66), (1.01, 76, .91), (1.79, 74, 1.),
                    (2.88, 71, .83), (3.63, 69, .78), (4.15, 64, .84),
                    (5.17, 61, .52), (6.68, 62, .17)], .041, .14)
    keys(d, 14.28, [(0, 54, .89), (.67, 57, .74), (1.32, 61, .83),
                    (1.76, 43, 1), (2.24, 54, .72), (2.76, 59, .85),
                    (3.26, 62, .71), (3.68, 66, .64), (4.2, 64, .77),
                    (4.78, 57, .71), (5.28, 52, .55), (6.06, 50, .61)], .119)
    return d.mix()


def station():
    d = Desk(16, 332, loop=True)
    foley.water(d, [(0, 1.), (6.3, 1.24), (10.7, .88), (16, 1.)])
    wait(d, loop=True)
    return d.mix()


def board():
    """Index the first drum at sample zero and seat the last at +1.48 s."""
    d = Desk(2.92, 1122)
    foley.split_flap(d, 0.)
    return d.mix()


def opening():
    # A tonic/fifth shimmer with a four-second counter-current. Every partial
    # wraps on an integer number of cycles, including its slow modulation.
    d = Desk(4, 281, loop=True)
    t = clock(4)
    for i, note in enumerate((45, 57, 64, 69, 76, 81)):
        pitch = round(hz(note)*4) / 4
        a = phase(np.full_like(t, pitch)) + .93 * np.sin((i+1)*np.pi*.5*t)
        y = np.sin(a) + .24 * np.sin(2*a)
        y *= .82 + .18 * np.sin(np.pi*t + i*.76)
        d.add(0, y, .027/(1+i*.31), (-1)**i * .48, .24, .29)
    for i in range(4):
        foley.surge(d, i-.35, 1.85, .021, (-1)**i * .39, (-1)**(i+1)*.82, scales=30)
    return d.mix()


def action(hold):
    d = Desk(1.06 if hold else 1.82, 225 if hold else 226)
    if hold:
        foley.doorway(d, 0)
    else:
        foley.recoil(d, 0)
    return d.mix()
