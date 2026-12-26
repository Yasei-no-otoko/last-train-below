"""Validate the timing and signal levels of delivered WAV files.

SPDX-License-Identifier: MIT
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import wave

import numpy as np
from scipy import signal

from acoustics import RATE, TAU, loudness, peak, rms

ROOT = Path(__file__).resolve().parents[1]
ASSETS = dict(station=16., open=4., hold=1.06, release=1.82, board=2.92, prelude=34., home=38.)
MASTERS = dict(film=72., cut=24.)


def require(good, message):
    if not good:
        raise ValueError(message)


def read(path, duration, web, report):
    rate, width = (24000, 2) if web else (RATE, 3)
    with wave.open(str(path), 'rb') as wav:
        actual = wav.getparams()[:5]
        expected = (2, width, rate, round(duration * rate), 'NONE')
        require(actual == expected, f'{path.name} format {actual}, expected {expected}')
        data = wav.readframes(wav.getnframes())
    require(len(data) == expected[3] * 2 * width, f'{path.name} truncated audio')
    require(path.stat().st_size == 44 + len(data), f'{path.name} noncanonical RIFF')
    if web:
        x = np.frombuffer(data, '<i2') / 32768.
    else:
        raw = np.frombuffer(data, 'u1').reshape(-1, 3).astype(np.int32)
        x = ((raw[:, 2] << 24) | (raw[:, 1] << 16) | (raw[:, 0] << 8)) / 2147483648.
    x = x.reshape(-1, 2)
    top = float(peak(x))
    require(.04 < top < .90, f'{path.name} peak out of range: {top}')
    require(rms(x[:, 0] - x[:, 1]) > .005, f'{path.name} missing spatial information')
    details = dict(sha256=sha256(path.read_bytes()).hexdigest(), frames=len(x),
                   rate_hz=rate, bits=8*width, channels=2,
                   peak_4x_dbtp=round(20*np.log10(top), 3))
    if not web:
        target = -16.9 if path.stem == 'film' else -15.6
        value = loudness(x)
        require(abs(value - target) < .4, f'{path.name} loudness {value:.2f}')
        details.update(lufs_i=round(value, 2))
    if path.stem in ('station', 'open'):
        delta = np.abs(x[0] - x[-1])
        limit = np.quantile(np.abs(np.diff(x, axis=0)), .9999, axis=0)
        require(np.all(delta < limit), f'{path.name} large loop discontinuity {delta}')
        details.update(wrap_step=delta.round(6).tolist(),
                       in_loop_p9999=limit.round(6).tolist())
    else:
        require(np.max(np.abs(x[[0, -1]])) < .008, f'{path.name} abrupt endpoint')
    report[path.name] = details
    return x


def rail_chime(x, rate, start):
    """Check that the three expected strike tones stand out at the cue points."""
    notes = []
    for offset, hz in enumerate((440., 659.2551, 587.3295)):
        a = round((start + offset + .023) * rate)
        block = np.mean(x[a:a+round(.39*rate)], axis=1)
        t = np.arange(len(block)) / rate
        levels = []
        for adjacent in (-1, 0, 1):
            freq = hz * 2**(adjacent/12)
            levels.append(abs(np.mean(np.hanning(len(t)) * block * np.exp(1j*TAU*freq*t))))
        contrast = 20 * np.log10(levels[1] / max(1e-9, levels[0], levels[2]))
        require(levels[1] > .003 and contrast > 7,
                f'Bell at {start+offset}s too weak or misaligned')
        notes.append(dict(time_s=start+offset, hz=hz, contrast_db=round(contrast, 2)))
    return notes


def overlap(parts):
    """Exercise short alternating holds at many positions in the waiting loop."""
    rng = np.random.default_rng(736)
    station = parts['station']
    n = len(station)
    water = np.tile(parts['open'], (4, 1))
    highest = 0.
    for second in range(16):
        # Rapid repeated input, single-active-voice replacement as in game.
        aperture = rng.uniform(0, 1)
        trial = (station * (1-.26*aperture) + water*aperture).copy()
        # One board change, with the first click 680 ms after the request.
        start = round((second + .68) * 24000)
        board = parts['board']
        trial[(start + np.arange(len(board))) % n] += board
        hold = np.zeros_like(station)
        release = np.zeros_like(station)
        i = 0
        while i < n:
            for buf, name, weight in ((hold, 'hold', 1), (release, 'release', .58+.42*aperture)):
                src = parts[name][:n-i]
                buf[i:i+len(src)] = src * weight
                i += rng.integers(1800, 18400)
                if i >= n:
                    break
        highest = max(highest, np.max(np.abs(.8 * (trial + hold + release))))
    require(highest < .97, f'Input stress exceeds headroom: {highest:.2f}')
    return float(highest)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--assets', type=Path, default=ROOT / 'web/assets/audio')
    cli.add_argument('--masters', type=Path, help='Check external film.wav and cut.wav too')
    cli.add_argument('--report', type=Path, help='Optional machine-readable report path')
    args = cli.parse_args()
    report = {}
    parts = {name: read(args.assets/(name+'.wav'), length, True, report)
             for name, length in ASSETS.items()}
    board = parts['board']
    strikes = np.flatnonzero(np.max(np.abs(board), axis=1) > .01)
    require(len(strikes) and strikes[0] < 24, 'Board click needs to start within the first millisecond')
    require(rms(board[35520:37920]) > .014, 'Board latch at +1.48 s missing')
    report['board.wav']['onset_frame'] = int(strikes[0])
    report['home.wav']['rail_bell'] = rail_chime(parts['home'], 24000, 6)
    report['overlap_sample_peak'] = round(overlap(parts), 5)
    if args.masters:
        for name, length in MASTERS.items():
            x = read(args.masters/(name+'.wav'), length, False, report)
            report[name+'.wav']['rail_bell'] = rail_chime(x, RATE, 40 if name == 'film' else 12)
            if name == 'film':
                actual = np.vstack((parts['prelude'], parts['home']))
                ref = signal.resample_poly(.81 * x, 1, 2, axis=0, window=('kaiser', 9.))
                # The separate parts have 2.5 ms tapers for independent playback.
                err = actual - ref
                err[34*24000-72:34*24000+72] = 0
                require(rms(err) < .00003, 'Interactive home or prelude differs from film')
                report['film_match_rms'] = round(rms(err), 8)
    body = json.dumps(report, indent=2, sort_keys=True)
    if args.report:
        args.report.write_text(body + '\n', encoding='utf-8')
    print(body)


if __name__ == '__main__':
    main()
