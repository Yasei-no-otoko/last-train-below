"""Render two scores, six interactive parts and an optional prelude.

SPDX-License-Identifier: MIT
"""
import argparse
from pathlib import Path
import time

import numpy as np

from acoustics import RATE, finish, loudness, write_pcm
import score


def render(destination, name, maker, target, *, web=False, **settings):
    start = time.monotonic()
    print(f'Performing {name}...', flush=True)
    mix = finish(maker(), target, **settings)
    print(f'  {loudness(mix):.2f} LUFS, processing {time.monotonic() - start:.1f}s')
    write_pcm(destination / (name + '.wav'), mix, web=web)
    return mix


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--masters', type=Path, help='Output directory for 48 kHz 24-bit film and cut')
    parser.add_argument('--assets', type=Path, help='Output directory for interactive 24 kHz PCM')
    parser.add_argument('--only', choices=('film', 'cut', 'waiting', 'board'), help='Render just this group')
    args = parser.parse_args()
    if not (args.masters or args.assets):
        parser.error('Set --masters and/or --assets to an output directory')
    if args.only == 'board' and not args.assets:
        parser.error('Set --assets for the interactive board cue')
    for dst in (args.masters, args.assets):
        if dst:
            dst.mkdir(exist_ok=True, parents=True)
    if args.assets and args.only in (None, 'waiting', 'board'):
        render(args.assets, 'board', score.board, -23.8,
               web=True, fade_in=.0003, fade_out=.23, ceiling=-8)
    if args.assets and args.only in (None, 'waiting'):
        render(args.assets, 'hold', lambda: score.action(True), -19.5,
               web=True, fade_in=.001, fade_out=.16, ceiling=-6)
        render(args.assets, 'release', lambda: score.action(False), -19.8,
               web=True, fade_in=.001, fade_out=.21, ceiling=-6)
        render(args.assets, 'open', score.opening, -23.2, web=True, loop=True, ceiling=-7)
        render(args.assets, 'station', score.station, -21.1, web=True, loop=True, ceiling=-5)
    if args.masters and args.only in (None, 'cut'):
        render(args.masters, 'cut', score.teaser, -15.6, fade_out=1.15)
    if args.only in (None, 'film'):
        print('Performing film...', flush=True)
        start = time.monotonic()
        mix = finish(score.film(), -16.9, fade_in=.016, fade_out=2.)
        # The film and the live duet share this last answer. Leave the final
        # half-second and the separate 24-second edit untouched.
        at = round(67.4 * RATE)
        call = finish(score.distant_call(), -34.8, fade_in=.18, fade_out=1.02)
        mix[at:at+len(call)] += call
        print(f'  {loudness(mix):.2f} LUFS, processing {time.monotonic() - start:.1f}s')
        if args.masters:
            write_pcm(args.masters / 'film.wav', mix)
        if args.assets:
            # The two modes share the last 38 seconds. Separate decoding at
            # browser output rates needs a tiny taper at the exact boundary.
            take = mix * .81
            join = 34 * RATE
            ramp = np.sin(np.linspace(0, np.pi/2, 120))[:, None] ** 2
            take[join-len(ramp):join] *= ramp[::-1]
            take[join:join+len(ramp)] *= ramp
            write_pcm(args.assets / 'prelude.wav', take[:join], web=True)
            write_pcm(args.assets / 'home.wav', take[join:], web=True)


if __name__ == '__main__':
    main()
