#!/usr/bin/env python3
"""cc-ramp: write a .mid that slowly moves one control (a pedal's filter, say) across a song.

Each --ramp is BARS:VALUES, moving the control smoothly from the first value at the
start of the first bar to the second value at the end of the last bar. Bars count
from 1 in 4/4, the same bar numbers as the MPC and your song maps. Between ramps the
control holds where the last ramp left it. --program loads a preset at bar 1.

  cc-ramp HungUp_Artifakt.mid --cc 20 --program 5 --ramp 3-112:30-70 --ramp 113-136:70-10
  mpc-pattern HungUp_Artifakt.mid

Then load HungUp_Artifakt.mpcpattern onto the MIDI track that goes to the pedal.
The file has no channel to set on the MPC side: the MPC track's MIDI channel decides
where it goes. --channel only matters if you play the .mid from a computer.

Values are 0 to 127. A new value is written only when it changes, at most every
16th note, so a slow ramp stays smooth without flooding the pedal.
"""
import argparse, re, struct, sys

PPQ = 480                  # divides the MPC's 960, so mpc-pattern converts it exactly
STEP = PPQ // 4            # at most one value per 16th note
BAR = PPQ * 4


def vlq(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(out)


def parse_ramp(text):
    m = re.fullmatch(r'\s*(\d+)\s*-\s*(\d+)\s*:\s*(\d+)\s*-\s*(\d+)\s*', text)
    if not m:
        sys.exit(f'--ramp {text!r}: write it as BARS:VALUES, e.g. 3-112:30-70')
    b1, b2, v1, v2 = map(int, m.groups())
    if b1 < 1 or b2 < b1:
        sys.exit(f'--ramp {text}: bars must start at 1 or later and end at or after the start')
    if not (0 <= v1 <= 127 and 0 <= v2 <= 127):
        sys.exit(f'--ramp {text}: values must be 0 to 127')
    return b1, b2, v1, v2


def events(ramps):
    """[(tick, value)]: one value per change, never more than one per 16th."""
    out, last = [], None
    for b1, b2, v1, v2 in ramps:
        t0, t1 = (b1 - 1) * BAR, b2 * BAR
        for t in range(t0, t1 + 1, STEP):
            v = round(v1 + (v2 - v1) * (t - t0) / (t1 - t0))
            if v != last:
                out.append((t, v))
                last = v
    return out


def write(path, channel, cc, program, points, bpm):
    ch = channel - 1
    body, now = [], 0
    def put(t, data):
        nonlocal now
        body.append(vlq(t - now) + data)
        now = t
    put(0, b'\xff\x03' + vlq(len('cc-ramp')) + b'cc-ramp')
    if bpm:
        put(0, b'\xff\x51\x03' + struct.pack('>I', round(60_000_000 / bpm))[1:])
    if program:
        put(0, bytes([0xC0 | ch, program - 1]))
    for t, v in points:
        put(t, bytes([0xB0 | ch, cc, v]))
    put(now, b'\xff\x2f\x00')
    trk = b''.join(body)
    with open(path, 'wb') as f:
        f.write(b'MThd' + struct.pack('>IHHH', 6, 0, 1, PPQ) + b'MTrk' + struct.pack('>I', len(trk)) + trk)


def main():
    p = argparse.ArgumentParser(prog='cc-ramp', description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('out', help='the .mid to write')
    p.add_argument('--cc', type=int, help='controller number to move (0-127), from the pedal\'s MIDI chart')
    p.add_argument('--ramp', action='append', default=[], metavar='BARS:VALUES',
                   help='e.g. 3-112:30-70 (repeat for more ramps, in song order)')
    p.add_argument('--program', type=int, help='preset to load at bar 1, counted 1-128 like the pedal')
    p.add_argument('--channel', type=int, default=16, help='MIDI channel, 1-16 (default 16)')
    p.add_argument('--bpm', type=float, help='write this tempo into the file (handy in Logic; the MPC ignores it)')
    a = p.parse_args()

    if not a.ramp and not a.program:
        sys.exit('nothing to write: give at least one --ramp or a --program')
    if a.ramp and a.cc is None:
        sys.exit('--ramp needs --cc (the controller number to move)')
    if a.cc is not None and not 0 <= a.cc <= 127:
        sys.exit('--cc must be 0 to 127')
    if a.program is not None and not 1 <= a.program <= 128:
        sys.exit('--program must be 1 to 128')
    if not 1 <= a.channel <= 16:
        sys.exit('--channel must be 1 to 16')
    ramps = [parse_ramp(r) for r in a.ramp]
    for (_, e1, _, _), (s2, _, _, _) in zip(ramps, ramps[1:]):
        if s2 <= e1:
            sys.exit(f'ramps overlap or are out of order (one ends at bar {e1}, the next starts at bar {s2})')

    points = events(ramps)
    write(a.out, a.channel, a.cc, a.program, points, a.bpm)
    if a.program:
        print(f'bar 1: load program {a.program} (channel {a.channel})')
    for b1, b2, v1, v2 in ramps:
        print(f'bars {b1}-{b2}: CC{a.cc} {v1} -> {v2}')
    print(f'{len(points)} CC values written; wrote {a.out}')
    print(f'next: mpc-pattern {a.out}')


if __name__ == '__main__':
    main()
