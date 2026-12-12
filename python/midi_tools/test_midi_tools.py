#!/usr/bin/env python3
"""test_midi_tools.py: check midi_align and midi_clean still do the right thing.

Run after changing either script:  python3 test_midi_tools.py
Builds a fake synth bass stem (pattern B from Hung Up) and a fake Flex Pitch
export with the usual faults, runs the tools, and checks the results.
"""
import os, subprocess, sys, tempfile, wave
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from midi_clean import read_midi, write_midi

SR, BPM = 48000, 125
S16 = 60 / BPM / 4
TPB = 480
TICK = 60 / BPM / TPB
# pattern B: (16th step, MIDI pitch). Low notes on the beat, octave on + and a.
PAT = [(0, 26), (2, 38), (3, 38), (4, 26), (6, 38), (7, 38), (8, 29), (10, 41), (11, 41), (12, 24), (14, 36), (15, 36)]
FIRST, LAST = 8, 16                 # synth bass plays bars 9 to 16; bars 1-8 empty


def build(d):
    rng = np.random.default_rng(0)
    x = np.zeros(int(SR * S16 * 16 * (LAST + 2)))
    notes = []
    for bar in range(FIRST, LAST):
        for st, p in PAT:
            t = (bar * 16 + st) * S16 + rng.uniform(-0.005, 0.008)
            f = 440 * 2 ** ((p - 69) / 12)
            n = int(S16 * 1.8 * SR) if p < 36 else int(S16 * 0.9 * SR)
            tt = np.arange(n) / SR
            env = np.minimum(1, tt / 0.003) * np.exp(-tt * 6)
            if p < 36:                               # filter-envelope bump on the "e" (fools the attack finder)
                env *= 1 + 0.8 * np.exp(-((tt - S16) / 0.01) ** 2)
            i = int(t * SR)
            x[i:i + n] += 0.5 * (2 * ((tt * f) % 1) - 1) * env
            if p == 24:
                continue                             # fault: Flex Pitch misses the low C0
            late = 0.033 + (0.05 if rng.random() < 0.1 else rng.uniform(0, 0.015))   # fault: late detection
            s = (t + late) / TICK
            vel = 127 if bar < LAST - 2 else 20                   # fade-out in the last two bars
            notes.append({'start': round(s), 'end': round(s + (1.8 if p < 36 else 0.8) * S16 / TICK),
                          'pitch': p, 'vel': vel, 'ch': 0})
    for k in range(4):                               # drum bleed in bar 3: noise bursts, no pitch
        i = int((32 + k * 4) * S16 * SR); n = int(0.1 * SR); tt = np.arange(n) / SR
        x[i:i + n] += 0.6 * rng.normal(size=n) * np.exp(-tt * 40)
    x /= np.abs(x).max() * 1.1
    with wave.open(os.path.join(d, 'b.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((x * 32767).astype('<i2').tobytes())
    write_midi(os.path.join(d, 'b.mid'), TPB, notes, [(0, 0x51, (60_000_000 // BPM).to_bytes(3, 'big'))], [])


def run(d, *args):
    r = subprocess.run([sys.executable, *args], cwd=d, capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr)
    return r.stdout


def beat_test(check):
    """beatmap.py on a fake song whose tempo drifts from 112.3 to 108.7 BPM."""
    import shutil
    from beatmap import read_wav, find_beats
    rng = np.random.default_rng(3)
    sr, nb = 44100, 160
    bpm = np.linspace(112.3, 108.7, nb) + 0.6 * np.sin(np.arange(nb) / 9)
    truth = 1.37 + np.concatenate([[0], np.cumsum(60 / bpm[:-1])])
    x = np.zeros((int((truth[-1] + 3) * sr), 2))
    tt = np.arange(int(0.3 * sr)) / sr
    kick = np.sin(2 * np.pi * (50 + 80 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 9)
    hat = rng.normal(size=len(tt)) * np.exp(-tt * 120) * 0.15
    timp = np.sin(2 * np.pi * 90 * tt) * np.exp(-tt * 4) * 0.5
    def add(t, s):
        i = int(t * sr); x[i:i + len(s)] += s[:len(x) - i, None]
    for i, b in enumerate(truth):
        if rng.random() < 0.85: add(b, kick)
        add(b + 0.27, hat)
        if rng.random() < 0.3: add(b + rng.choice([0.13, 0.4]), timp)     # quirky off-beat hits
    x += 0.01 * rng.normal(size=x.shape)
    x /= np.abs(x).max() * 1.1
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'song.wav')
        with wave.open(path, 'wb') as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((x * 32767).astype('<i2').tobytes())
        from beatmap import logic_position
        print('beatmap Logic region position')
        check(logic_position(0.401, 109.45, 2) == '2 4 2 19', 'Human Behaviour: first beat 0.401 s at 109.45 -> 2 4 2 19')
        check(logic_position(60 / 125 * 8, 125, 2) == '1 1 1 1', 'two bars of silence already in the file -> 1 1 1 1')
        print('beatmap on a fake song drifting from 112.3 to 108.7 BPM')
        b = find_beats(read_wav(path)[5], sr, 111)
        err = np.array([np.abs(truth - v).min() for v in b]) * 1000
        check(nb - 4 <= len(b) <= nb and err.max() < 120,
              f'found the beats ({len(b)} of {nb}; a few with no kick may be left out), none in the silence')
        check(np.median(err) < 5, f'beats where the kicks are: median {np.median(err):.1f} ms off')
        if shutil.which('rubberband'):
            run(d, os.path.join(HERE, 'beatmap.py'), 'song.wav', '--bpm', '111', '--stretch')
            b2 = find_beats(read_wav(os.path.join(d, 'song_111bpm.wav'))[5], sr, 111)
            grid = 8 * 60 / 111 + np.arange(len(b2)) * 60 / 111
            dev = np.abs(b2 - grid) * 1000
            check(np.median(dev) < 8, f'stretched file on the 111 grid: median {np.median(dev):.1f} ms off')
            check(abs(b2[0] - 8 * 60 / 111) < 0.01, 'first beat lands on bar 3')
        else:
            print('  skip rubberband not installed, stretch not tested')


def beats_from_test(check):
    """beatmap --beats-from: a guitar stem with loud off-beat strums and no kick takes its beats
    from the drums stem of the same export, so every stem gets the same time map."""
    import shutil
    rng = np.random.default_rng(11)
    sr, nb = 44100, 128
    bpm = np.linspace(127.5, 125.0, nb) + 0.8 * np.sin(np.arange(nb) / 7)
    truth = 0.9 + np.concatenate([[0], np.cumsum(60 / bpm[:-1])])
    n = int((truth[-1] + 2) * sr)
    tt = np.arange(int(0.3 * sr)) / sr
    kick = np.sin(2 * np.pi * (50 + 80 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 9)
    strum = rng.normal(size=len(tt)) * np.exp(-tt * 15)
    drums, gtr = np.zeros(n), np.zeros(n)
    def add(x, t, s, g):
        i = int(t * sr); x[i:i + len(s)] += g * s[:n - i]
    for i, b in enumerate(truth):
        add(drums, b + rng.normal(0, 0.003), kick, 0.9)
        add(gtr, b + 30 / bpm[i], strum, 0.8)              # strums on the "and", nothing on the beat
    with tempfile.TemporaryDirectory() as d:
        for name, x in (('drums.wav', drums), ('gtr.wav', gtr)):
            x = x + 0.003 * rng.normal(size=n)
            with wave.open(os.path.join(d, name), 'wb') as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
                w.writeframes((x / np.abs(x).max() / 1.1 * 32767).astype('<i2').tobytes())
        with wave.open(os.path.join(d, 'other_rate.wav'), 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
            w.writeframes(bytes(2 * 48000 * 5))
        bm = os.path.join(HERE, 'beatmap.py')
        print('beatmap --beats-from on a guitar stem that strums on the off-beats')
        own = run(d, bm, 'drums.wav', '--bpm', '126.2', '--check').splitlines()
        lent = run(d, bm, 'gtr.wav', '--bpm', '126.2', '--check', '--beats-from', 'drums.wav').splitlines()
        check(lent[0] == 'Beats taken from drums.wav', 'says where the beats came from')
        check(own[1:] == [l.replace('gtr.wav', 'drums.wav') for l in lent[2:]] and len(lent) > 2,
              'guitar gets exactly the drums\' beats (same check numbers)')
        r = subprocess.run([sys.executable, bm, 'gtr.wav', '--bpm', '126.2', '--beats-from', 'other_rate.wav'],
                           cwd=d, capture_output=True, text=True)
        check(r.returncode != 0 and 'same export' in r.stderr, 'a stem at another sample rate is refused with a plain message')
        if shutil.which('rubberband'):
            from beatmap import read_wav, find_beats
            run(d, bm, 'drums.wav', '--bpm', '126.2', '--stretch', '--beats-from', 'drums.wav')
            run(d, bm, 'gtr.wav', '--bpm', '126.2', '--stretch', '--beats-from', 'drums.wav')
            dr, gt = read_wav(os.path.join(d, 'drums_126.2bpm.wav')), read_wav(os.path.join(d, 'gtr_126.2bpm.wav'))
            check(abs(dr[4] - gt[4]) <= 2, f'stretched stems the same length ({dr[4]} and {gt[4]} frames)')
            b2 = find_beats(dr[5], sr, 126.2)
            T = 60 / 126.2
            dev = np.abs(b2 - (8 * T + np.arange(len(b2)) * T)) * 1000
            check(np.median(dev) < 8, f'stretched drums on the 126.2 grid: median {np.median(dev):.1f} ms off')
        else:
            print('  skip rubberband not installed, --beats-from stretch not tested')


def break_test(check):
    """beatmap on a steady 92 BPM song with an 8 bar break: no kick, loud off-beat hats over soft on-beat ones.
    The tracker must not slide onto the off-beats there (Lebanese Blonde did)."""
    from beatmap import find_beats, beat_numbers
    rng = np.random.default_rng(5)
    sr, bpm, nbars = 44100, 92.0, 40
    T = 60 / bpm
    truth = 0.5 + np.arange(nbars * 4) * T
    x = np.zeros(int((truth[-1] + 2) * sr))
    tt = np.arange(int(0.3 * sr)) / sr
    kick = np.sin(2 * np.pi * (50 + 80 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 9)
    hat = rng.normal(size=len(tt)) * np.exp(-tt * 90)
    def add(t, s, g):
        i = int(t * sr); x[i:i + len(s)] += g * s[:len(x) - i]
    for i, b in enumerate(truth):
        brk = 16 * 4 <= i < 24 * 4
        if not brk:
            add(b + rng.normal(0, 0.004), kick, 0.9)
        else:
            add(b, hat, 0.12)                                # the break: a soft hat on the beat,
        add(b + T / 2, hat, 0.6 if brk else 0.15)          # loud hats on the off-beats
    x += 0.005 * rng.normal(size=len(x))
    b = find_beats(x / np.abs(x).max() / 1.1, sr, bpm)
    k = beat_numbers(b)
    slope, first = np.polyfit(k, b, 1)
    print('beatmap on a steady 92 song with an 8 bar break of off-beat hats')
    near = np.array([np.abs(truth - v).min() for v in b])
    check((near < 0.05).all(), f'no beats slid onto the off-beats in the break (worst {near.max() * 1000:.0f} ms from a real beat)')
    check(abs(60 / slope - bpm) < 0.02, f'tempo fit stays {60 / slope:.2f} (92.00 wanted)')


def minus_test(check):
    """song_minus_stems.py on a fake split that lost a snare roll in bars 5 and 6."""
    rng = np.random.default_rng(7)
    sr, bpm = 44100, 110
    bar = 240 / bpm
    n = int(12 * bar * sr)
    t = np.arange(n) / sr
    bass = 0.3 * np.sin(2 * np.pi * 55 * t)
    drums = np.zeros(n)
    hit = rng.normal(size=int(0.08 * sr)) * np.exp(-np.arange(int(0.08 * sr)) / sr * 60)
    for k in range(48):                                   # a hit on every beat
        i = int(k * bar / 4 * sr); drums[i:i + len(hit)] += 0.4 * hit
    roll = np.zeros(n)
    for k in range(32):                                   # 16th note roll, bars 5 and 6
        i = int((4 * bar + k * bar / 16) * sr); roll[i:i + len(hit)] += 0.3 * hit
    mix = bass + drums + roll
    def save(path, x, shift=0):
        x = np.roll(x, shift)
        with wave.open(path, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes())
    with tempfile.TemporaryDirectory() as d:
        save(os.path.join(d, 'mix.wav'), mix / 1.5)
        save(os.path.join(d, 'drums.wav'), drums / 1.5, int(0.012 * sr))    # stems come out 12 ms late
        save(os.path.join(d, 'bass.wav'), bass / 1.5, int(0.012 * sr))
        out = run(d, os.path.join(HERE, 'song_minus_stems.py'), 'mix.wav', 'drums.wav', 'bass.wav',
                  '--bpm', str(bpm), '--top', '2')
        print('song_minus_stems on a fake split that lost a snare roll')
        check('-12.0 ms' in out or '-12.' in out.split('shifted')[1][:8], 'found the 12 ms offset')
        top = [l for l in out.splitlines() if l.strip().startswith('bar')]
        bars = sorted(int(l.split()[1]) for l in top)
        check(bars == [5, 6], f'lost roll found in bars 5 and 6 (listed {bars})')
        r, _ = (lambda w: (np.frombuffer(w.readframes(w.getnframes()), np.uint8), 0))(wave.open(os.path.join(d, 'mix_minus_stems.wav'), 'rb'))
        check(len(r) > 0, 'residual WAV written')


def hits_test(check):
    """hits_to_midi.py on a fake drum stem: a human snare roll over a kick on every beat."""
    from midi_clean import read_midi
    rng = np.random.default_rng(11)
    sr, bpm, first = 44100, 109.45, 0.401
    beat = 60 / bpm
    n = int((first + 10 * 4 * beat) * sr)
    x = np.zeros(n)
    tt = np.arange(int(0.25 * sr)) / sr
    kick = np.sin(2 * np.pi * (50 + 60 * np.exp(-tt * 40)) * tt) * np.exp(-tt * 12)
    snare = (rng.normal(size=len(tt)) * 0.6 + np.sin(2 * np.pi * 200 * tt)) * np.exp(-tt * 30)
    def add(t, s, g):
        i = int(t * sr); x[i:i + len(s)] += g * s[:n - i]
    for k in range(40):
        add(first + k * beat, kick, 0.8)
    truth, gains = [], []
    for k in range(32):                                   # bars 5 and 6: 16ths, crescendo, human timing
        t = first + 4 * 4 * beat + k * beat / 4 + rng.normal(0, 0.006)
        g = 0.15 + 0.6 * k / 31
        add(t, snare, g); truth.append(t); gains.append(g)
    for t in (first + 4 * 4 * beat + 3 * beat / 4 + beat / 8, first + 5 * 4 * beat + 9 * beat / 4 + beat / 8):
        add(t, snare, 0.3); truth.append(t); gains.append(0.3)    # two trill notes between 16ths
    truth = np.sort(truth)
    x /= np.abs(x).max() * 1.1
    with tempfile.TemporaryDirectory() as d:
        with wave.open(os.path.join(d, 'drums.wav'), 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((x * 32767).astype('<i2').tobytes())
        run(d, os.path.join(HERE, 'hits_to_midi.py'), 'drums.wav', '--bpm', str(bpm),
            '--first', str(first), '--bars', '4-7')
        tpb, notes, metas, other = read_midi(os.path.join(d, 'drums_snare.mid'))
        print('hits_to_midi on a fake snare roll over a kick')
        check(len(notes) == len(truth), f'one note per snare hit, no kicks ({len(notes)} of {len(truth)})')
        beat_ticks = tpb
        got = np.array(sorted(first + (nn['start'] / beat_ticks - 8) * beat for nn in notes))
        if len(got) == len(truth):
            err = np.abs(got - truth) * 1000
            check(np.median(err) < 2 and err.max() < 12, f'hit times kept, not quantized: median {np.median(err):.1f} ms, worst {err.max():.1f} ms off')
            v = [nn['vel'] for nn in sorted(notes, key=lambda m: m['start'])]
            check(v[-1] > v[0] + 30, f'crescendo kept in velocities ({v[0]} up to {v[-1]})')
        check(min(nn['start'] for nn in notes) >= 8 * tpb + 4 * 4 * tpb - tpb // 8, 'first hit lands at bar 5 after the 2 bar lead-in (file bar 7)')


def kick_test(check):
    """hits_to_midi.py --band kick on a fake kick stem whose boom swells again 35 ms after
    the click, as many dance kicks do: one note per kick, not two."""
    from midi_clean import read_midi
    rng = np.random.default_rng(12)
    sr, bpm, first = 44100, 109.45, 0.401
    beat = 60 / bpm
    tt = np.arange(int(0.3 * sr)) / sr
    d = int(0.035 * sr)
    boom = np.zeros_like(tt)
    boom[d:] = 0.5 * np.sin(2 * np.pi * 50 * tt[:-d]) * np.exp(-tt[:-d] * 10)
    kick = np.sin(2 * np.pi * 90 * tt) * np.exp(-tt * 90) + boom
    n = int((first + 6 * 4 * beat) * sr)
    x = np.zeros(n)
    truth = []
    for k in range(16):                                   # bars 2 to 5, one kick a beat
        t = first + (4 + k) * beat + rng.normal(0, 0.006)
        i = int(t * sr)
        x[i:i + len(kick)] += (1.0 if k % 4 == 0 else 0.6) * kick[:n - i]
        truth.append(t)
    x /= np.abs(x).max() * 1.1
    with tempfile.TemporaryDirectory() as dd:
        with wave.open(os.path.join(dd, 'kick.wav'), 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((x * 32767).astype('<i2').tobytes())
        run(dd, os.path.join(HERE, 'hits_to_midi.py'), 'kick.wav', '--bpm', str(bpm),
            '--first', str(first), '--band', 'kick')
        tpb, notes, metas, other = read_midi(os.path.join(dd, 'kick_kick.mid'))
        print('hits_to_midi --band kick on a kick whose boom swells again')
        check(len(notes) == len(truth), f'one note per kick, no doubles ({len(notes)} of {len(truth)})')
        if len(notes) == len(truth):
            got = np.array(sorted(first + (nn['start'] / tpb - 8) * beat for nn in notes))
            err = np.abs(got - np.array(truth)) * 1000
            check(err.max() < 12, f'kick times kept: worst {err.max():.1f} ms off')
            v = [nn['vel'] for nn in sorted(notes, key=lambda m: m['start'])]
            check(v[0] > v[1] + 5, f'downbeat accent kept in velocities ({v[0]} vs {v[1]})')
        run(dd, os.path.join(HERE, 'hits_to_midi.py'), 'kick.wav', '--bpm', str(bpm),
            '--first', str(first), '--band', 'kick', '--vel', 'linear', '-o', 'kick_lin.mid')
        tpb, notes, metas, other = read_midi(os.path.join(dd, 'kick_lin.mid'))
        v = np.array([nn['vel'] for nn in sorted(notes, key=lambda m: m['start'])])
        if len(v) == len(truth):
            down, soft = v[0::4].mean(), np.delete(v, np.s_[0::4]).mean()
            check(abs(soft / down - 0.6) < 0.06, f'--vel linear: soft kicks at 0.6 of the downbeat level get {soft / down:.2f} of its velocity ({soft:.0f} vs {down:.0f})')
        else:
            check(False, f'--vel linear: one note per kick ({len(v)} of {len(truth)})')


def clock_test(check):
    """clock_check.py on a fake MPC clock: 120 BPM, 0.3 ms jitter, a stop and restart,
    then a change to 126 BPM, with one dropped tick and one doubled tick."""
    from clock_check import analyze, write_csv
    rng = np.random.default_rng(5)
    sd = 0.0003
    events, t = [(0.0, 'start')], 0.0
    def ticks(bpm, count, drop=None, double=None):
        nonlocal t
        step = 60 / bpm / 24
        for k in range(count):
            t += step
            if k == drop:
                continue
            events.append((t + rng.normal(0, sd), 'clock'))
            if k == double:
                events.append((t + rng.normal(0, sd) + 0.0004, 'clock'))
    ticks(120, 24 * 32, drop=400)
    t += 3.0                                              # stopped for 3 s: not jitter, not missing
    events.append((t, 'stop')); events.append((t + 0.001, 'start'))
    ticks(120, 24 * 8)
    ticks(126, 24 * 32, double=300)
    print('midi-clock-check on a fake 120 then 126 BPM clock with 0.3 ms jitter')
    s = analyze(events)
    want = 0.3 * np.sqrt(2)                               # interval jitter from 0.3 ms per tick
    check(abs(s['sd'] - want) < 0.05, f"jitter sd found: {s['sd']:.3f} ms (made with {want:.3f})")
    check(s['missing'] == 1 and s['doubled'] == 1, f"one tick dropped, one doubled (found {s['missing']} and {s['doubled']})")
    check(abs(s['bpm_min'] - 120) < 0.3 and abs(s['bpm_max'] - 126) < 0.3,
          f"tempo range {s['bpm_min']:.2f} to {s['bpm_max']:.2f} (made 120 and 126)")
    check(s['worst'] < 2, f"the stop and the tempo change are not counted as jitter (worst {s['worst']:.3f} ms)")
    with tempfile.TemporaryDirectory() as d:
        write_csv(os.path.join(d, 'ticks.csv'), events)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'clock_check.py'), '--replay', 'ticks.csv'],
                           cwd=d, capture_output=True, text=True)
        check('NOT STEADY' in r.stdout and r.returncode == 1, 'replay of the saved run: verdict NOT STEADY (a tick went missing)')
        steady = [e for i, e in enumerate(events) if i < 300]
        write_csv(os.path.join(d, 'steady.csv'), steady)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'clock_check.py'), '--replay', 'steady.csv'],
                           cwd=d, capture_output=True, text=True)
        check('verdict      STEADY' in r.stdout and r.returncode == 0, 'clean stretch at 0.3 ms: verdict STEADY')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'clock_check.py'), '--replay', 'steady.csv',
                            '--threshold', '0.1'], cwd=d, capture_output=True, text=True)
        check('sd above 0.1 ms' in r.stdout, '--threshold 0.1 makes the same run fail')


def wav_compat_test(check):
    """wav_compat.open_read and beatmap.read_wav on extensible WAVs, the header Logic and
    afconvert write, which Python 3.9's wave module refuses ("unknown format: 65534")."""
    import struct, wave
    from wav_compat import open_read
    from beatmap import read_wav
    def save(path, samples, bits, sub=1, extensible=True):
        ch, sr, block = 2, 44100, 2 * bits // 8
        if extensible:
            fmt = struct.pack('<HHIIHHHHI', 0xFFFE, ch, sr, sr * block, block, bits, 22, bits, 3) + \
                  struct.pack('<H', sub) + bytes(14)
        else:
            fmt = struct.pack('<HHIIHH', 1, ch, sr, sr * block, block, bits)
        v = np.round(samples * (2 ** (bits - 1) - 1)).astype('<i4')
        st = np.repeat(v, 2)
        data = (st.astype('<i2').tobytes() if bits == 16 else
                np.stack([st & 255, st >> 8 & 255, st >> 16 & 255], -1).astype(np.uint8).tobytes())
        body = b'WAVE' + b'LIST' + struct.pack('<I', 4) + b'INFO' + b'fmt ' + struct.pack('<I', len(fmt)) + fmt + \
               b'data' + struct.pack('<I', len(data)) + data
        with open(path, 'wb') as f:
            f.write(b'RIFF' + struct.pack('<I', len(body)) + body)
    print('wav_compat on extensible WAV headers (Logic, afconvert)')
    x = np.sin(np.arange(4410) * 0.05) * 0.5
    with tempfile.TemporaryDirectory() as d:
        for bits in (16, 24):
            ext, plain = os.path.join(d, f'ext{bits}.wav'), os.path.join(d, f'plain{bits}.wav')
            save(ext, x, bits)
            save(plain, x, bits, extensible=False)
            with open_read(ext) as w:
                ok = (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (2, bits // 8, 44100, 4410)
            a, b = read_wav(ext), read_wav(plain)
            check(ok and a[0] == b[0] and np.array_equal(a[5], b[5]),
                  f'{bits}-bit extensible file reads the same as a plain one')
        f = os.path.join(d, 'float.wav')
        save(f, x, 24, sub=3)
        try:
            open_read(f)
            check(False, '32-bit float file gets a plain message')
        except wave.Error as e:
            check('float' in str(e), '32-bit float file gets a plain message, not a crash')


def stem_test(check):
    """stem_check.py on fake Logic stems: 24-bit extensible headers with a bext chunk,
    then one stem a few frames long and one at the wrong sample rate."""
    import struct
    def save(path, frames, sr=44100, bits=24, extensible=True, odd_chunk=True):
        ch, block = 2, 2 * bits // 8
        if extensible:
            fmt = struct.pack('<HHIIHHHHI', 0xFFFE, ch, sr, sr * block, block, bits, 22, bits, 3) + \
                  struct.pack('<H', 1) + bytes(14)
        else:
            fmt = struct.pack('<HHIIHH', 1, ch, sr, sr * block, block, bits)
        extra = b'bext' + struct.pack('<I', 5) + b'abcde' + b'\0' if odd_chunk else b''
        data = bytes(frames * block)
        body = b'WAVE' + extra + b'fmt ' + struct.pack('<I', len(fmt)) + fmt + b'data' + struct.pack('<I', len(data)) + data
        with open(path, 'wb') as f:
            f.write(b'RIFF' + struct.pack('<I', len(body)) + body)
    print('stem-check on fake Logic stems')
    with tempfile.TemporaryDirectory() as d:
        for name in ('Bass', 'Drums', 'Pads'):
            save(os.path.join(d, name + '.wav'), 88200)
        save(os.path.join(d, 'Vox.wav'), 88200, extensible=False, odd_chunk=False)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'stem_check.py'), d], capture_output=True, text=True)
        check(r.returncode == 0 and 'MATCH  (4 files, 44100 Hz, 24 bit int, 0:02.000)' in r.stdout,
              'four matching stems, extensible and plain headers: verdict MATCH')
        save(os.path.join(d, 'Pads.wav'), 88209)
        save(os.path.join(d, 'Vox.wav'), 96000, sr=48000)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'stem_check.py'), d], capture_output=True, text=True)
        check(r.returncode == 1 and 'Pads.wav: 9 frames longer' in r.stdout, 'a stem 9 frames long is caught')
        check('Vox.wav: 48000 Hz, the others are 44100 Hz' in r.stdout, 'a 48 kHz stem among 44.1 kHz ones is caught')


def pad_test(check):
    """stem_pad.py on stems Logic trimmed to different lengths (117 bars at 92 wanted)."""
    import struct
    def save(path, frames):
        fmt = struct.pack('<HHIIHHHHI', 0xFFFE, 2, 44100, 44100 * 6, 6, 24, 22, 24, 3) + struct.pack('<H', 1) + bytes(14)
        data = b'\x01' * (frames * 6)
        body = b'WAVE' + b'fmt ' + struct.pack('<I', len(fmt)) + fmt + b'data' + struct.pack('<I', len(data)) + data + b'LGWV' + struct.pack('<I', 3) + b'abc\0'
        with open(path, 'wb') as f:
            f.write(b'RIFF' + struct.pack('<I', len(body)) + body)
    print('stem-pad on stems trimmed to different lengths')
    with tempfile.TemporaryDirectory() as d:
        save(os.path.join(d, 'Bass.wav'), 12845056)
        save(os.path.join(d, 'Guitar.wav'), 12058624)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'stem_pad.py'), d, '--bars', '117', '--bpm', '92'], capture_output=True, text=True)
        check(r.returncode == 0, 'padded without errors')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'stem_check.py'), d], capture_output=True, text=True)
        check('MATCH  (2 files, 44100 Hz, 24 bit int, 5:05.217)' in r.stdout, 'both now exactly 117 bars (13460087 frames): verdict MATCH')
        raw = open(os.path.join(d, 'Guitar.wav'), 'rb').read()
        check(raw.endswith(b'LGWV\x03\x00\x00\x00abc\x00'), 'chunks after the audio kept')
        i = raw.index(b'data') + 8
        check(raw[i + 12058624 * 6 - 1] == 1 and raw[i + 12058624 * 6] == 0, 'original audio kept, silence added after it')


def mpc_pattern_test(check):
    """mpc_pattern.py on a Logic-style file: format 0, 480 per beat, running status, notes off the grid."""
    import json, struct
    trk = b'\x00\xff\x03\x0aBASS SYNTH'
    trk += bytes.fromhex('00ff5103075300' '00b06e00' '8170ff59020100' '82e60e901a7f' '8155801a00' '1b90267f' '7780' '2600' '0e90267f' '6680' '2600' '00ff2f00')
    print('mpc-pattern on a Logic-style .mid')
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, 'bass.mid')
        with open(src, 'wb') as f:
            f.write(b'MThd' + struct.pack('>IHHH', 6, 0, 1, 480) + b'MTrk' + struct.pack('>I', len(trk)) + trk)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'mpc_pattern.py'), src], capture_output=True, text=True)
        check(r.returncode == 0 and 'MATCH: all 3 notes identical' in r.stdout, 'all notes identical in the pattern: verdict MATCH')
        ev = [e for e in json.load(open(os.path.join(d, 'bass.mpcpattern')))['pattern']['events'] if e['type'] == 2]
        check([(e['time'], e['len'], e['1']) for e in ev] == [(92156, 426, 26), (92636, 238, 38), (92902, 204, 38)],
              'times doubled exactly to 960 per beat, counted from the start of the file')
        check('first note at bar 24.9990' in r.stdout, 'first note keeps its 2 ticks early (no quantizing)')


def cc_ramp_test(check):
    """cc_ramp.py into mpc_pattern.py: program at bar 1 replaces the header's, ramp exact and smooth."""
    import json
    print('cc-ramp into mpc-pattern (pedal preset + filter sweep)')
    with tempfile.TemporaryDirectory() as d:
        mid = os.path.join(d, 'sweep.mid')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'cc_ramp.py'), mid, '--cc', '20', '--program', '5',
                            '--ramp', '3-4:0-16', '--ramp', '7-8:16-0'], capture_output=True, text=True)
        check(r.returncode == 0 and '33 CC values written' in r.stdout, 'ramp written: one value per change (33)')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'mpc_pattern.py'), mid], capture_output=True, text=True)
        check(r.returncode == 0 and 'MATCH: all 34 CCs and program changes identical' in r.stdout,
              'pattern read back: every CC and the program change identical')
        ev = json.load(open(os.path.join(d, 'sweep.mpcpattern')))['pattern']['events']
        prog = [e for e in ev if e['type'] == 1 and e['1'] == 130]
        check(len(prog) == 1 and prog[0]['time'] == 0 and round(float(prog[0]['2']) * 127) == 4,
              'program 5 sits in the header at bar 1 (one program change, not two)')
        cc = [(e['time'], round(float(e['2']) * 127)) for e in ev if e['type'] == 1 and e['1'] == 20]
        check(cc[0] == (2 * 3840, 0) and cc[16][1] == 16 and 3 * 3840 < cc[16][0] <= 4 * 3840,
              'first ramp: 0 at bar 3 (960 per beat), 16 reached by the end of bar 4')
        check(cc[-1][1] == 0 and 7 * 3840 < cc[-1][0] <= 8 * 3840 and all(b[0] - a[0] >= 240 for a, b in zip(cc, cc[1:])),
              'second ramp ends at 0 at the end of bar 8; never more than one value per 16th')
        check(all(abs(b[1] - a[1]) == 1 for a, b in zip(cc[:17], cc[1:17])), 'ramp is smooth: steps of 1')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'cc_ramp.py'), mid, '--cc', '20', '--ramp', '5-8:0-10',
                            '--ramp', '7-9:10-0'], capture_output=True, text=True)
        check(r.returncode != 0 and 'overlap' in r.stderr, 'overlapping ramps refused')


def play_along_test(check):
    """play_along.py on fake 120 BPM stems: right bars, part left out, count-in, past the end."""
    import struct
    sr, bar = 44100, 88200  # 120 BPM: one bar is 2 s
    def save(path, frames, level, extensible=True):
        v = int(level * 2 ** 23)
        one = struct.pack('<i', v)[:3] * 2
        if extensible:
            fmt = struct.pack('<HHIIHHHHI', 0xFFFE, 2, sr, sr * 6, 6, 24, 22, 24, 3) + struct.pack('<H', 1) + bytes(14)
        else:
            fmt = struct.pack('<HHIIHH', 1, 2, sr, sr * 6, 6, 24)
        data = one * frames
        body = b'WAVE' + b'fmt ' + struct.pack('<I', len(fmt)) + fmt + b'data' + struct.pack('<I', len(data)) + data
        with open(path, 'wb') as f:
            f.write(b'RIFF' + struct.pack('<I', len(body)) + body)
    def read16(path):
        raw = open(path, 'rb').read()
        i = raw.index(b'data') + 8
        return np.frombuffer(raw[i:], '<i2').reshape(-1, 2)
    import numpy as np
    print('play-along on fake 120 BPM stems')
    with tempfile.TemporaryDirectory() as top:
        d = os.path.join(top, 'stems')
        os.mkdir(d)
        save(os.path.join(d, 'Song (Kick).wav'), 10 * bar, 0.1)
        save(os.path.join(d, 'Song (Bass).wav'), 10 * bar, 0.2, extensible=False)
        save(os.path.join(d, 'Song (Vocals).wav'), 8 * bar, 0.3)
        out = os.path.join(top, 'loop.wav')
        run = lambda *x: subprocess.run([sys.executable, os.path.join(HERE, 'play_along.py'), d, '--bpm', '120', '--out', out] + list(x),
                                        capture_output=True, text=True)
        r = run('--from', '3', '--to', '4', '--minus', 'bass')
        x = read16(out)
        check(r.returncode == 0 and len(x) == 2 * bar, f'bars 3-4 are exactly 2 bars ({len(x)} frames, {2 * bar} wanted)')
        check(abs(int(x[100, 0]) - round(0.4 * 2 ** 15)) <= 2, 'bass left out: kick + vocals only')
        check('left out: Song (Bass).wav' in r.stdout, 'says which stem was left out')
        r = run('--from', '8', '--to', '9', '--count-in', '1')
        x = read16(out)
        check(len(x) == 3 * bar, 'one bar of count-in added before the bars')
        check(abs(int(x[bar + 100, 0]) - round(0.6 * 2 ** 15)) <= 2 and abs(int(x[2 * bar + 100, 0]) - round(0.3 * 2 ** 15)) <= 2,
              'vocals end at bar 8; bar 9 has kick and bass only')
        r = run('--from', '7', '--minus', 'kick', '--minus', 'vocals')
        check(len(read16(out)) == 4 * bar, 'no --to plays to the end of the song (bars 7-10)')
        r = run('--minus', 'kick', '--minus', 'bass', '--minus', 'vocals')
        check(r.returncode != 0 and 'nothing to play' in (r.stdout + r.stderr), 'leaving everything out is refused')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'play_along.py'), os.path.join(top, 'nope'), '--bpm', '120'], capture_output=True, text=True)
        check(r.returncode != 0 and 'no such folder or file' in r.stderr and 'Traceback' not in r.stderr, 'a missing folder gets a plain message, not a crash')


def play_along_follow_test(check):
    """play_along.py --first on a fake live band: claps before the music, tempo drifting 110 to 104."""
    import struct
    rng = np.random.default_rng(5)
    sr, nb = 44100, 96
    bpm = np.linspace(110, 104, nb) + 0.8 * np.sin(np.arange(nb) / 5)
    t0 = 9.3
    truth = t0 + np.concatenate([[0], np.cumsum(60 / bpm[:-1])])
    n = int((truth[-1] + 2) * sr)
    tt = np.arange(int(0.3 * sr)) / sr
    kick = np.sin(2 * np.pi * (50 + 80 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 9)
    clap = rng.normal(size=len(tt)) * np.exp(-tt * 60) * 0.6
    drums, bass = np.zeros(n), np.zeros(n)
    def add(x, t, s):
        i = int(t * sr); x[i:i + len(s)] += s[:n - i]
    for t in np.cumsum(rng.uniform(0.25, 0.6, 40)):     # the crowd clapping, off any grid
        if t < t0 - 0.5: add(drums, t, clap)
    for i, b in enumerate(truth):
        add(drums, b, kick)
        add(bass, b + 0.01, 0.3 * np.sin(2 * np.pi * 55 * tt) * np.exp(-tt * 5))
    def save(path, x):
        x = np.clip(x / 2, -1, 1)
        data = (x * 32767).astype('<i2').repeat(2).tobytes()
        fmt = struct.pack('<HHIIHH', 1, 2, sr, sr * 4, 4, 16)
        body = b'WAVE' + b'fmt ' + struct.pack('<I', 16) + fmt + b'data' + struct.pack('<I', len(data)) + data
        with open(path, 'wb') as f:
            f.write(b'RIFF' + struct.pack('<I', len(body)) + body)
    print('play-along --first on a fake live band drifting from 110 to 104')
    with tempfile.TemporaryDirectory() as top:
        d = os.path.join(top, 'stems')
        os.mkdir(d)
        save(os.path.join(d, 'Live (Drums).wav'), drums)
        save(os.path.join(d, 'Live (Bass).wav'), bass)
        out = os.path.join(top, 'loop.wav')
        cmd = [sys.executable, os.path.join(HERE, 'play_along.py'), d, '--bpm', '107', '--first', f'{t0 + 0.004:.3f}',
               '--from', '17', '--to', '23', '--minus', 'bass', '--out', out]
        r = subprocess.run(cmd, capture_output=True, text=True)
        raw = open(out, 'rb').read() if r.returncode == 0 else b''
        got = (len(raw) - 44) // 4 / sr
        want, steady = truth[92] - truth[64], 7 * 4 * 60 / 107
        check(r.returncode == 0 and abs(got - want) < 0.02 and abs(steady - want) > 0.15,
              f'bars 17-23 are the band\'s own 7 bars: {got:.3f} s ({want:.3f} s wanted; a steady 107 grid would give {steady:.3f})')
        x = np.frombuffer(raw[44:], '<i2').reshape(-1, 2)[:, 0].astype(float) if raw else np.zeros(1)
        onset = np.argmax(np.abs(x) > 0.05 * 32767) / sr
        check(onset < 0.01, f'the loop starts on the downbeat of bar 17 ({onset * 1000:.1f} ms in)')
        check(os.path.exists(os.path.join(d, '.play-along-beats.txt')), 'beats kept for the next run')
        r2 = subprocess.run(cmd, capture_output=True, text=True)
        check(r2.returncode == 0 and 'finding the band' not in r2.stdout, 'second run uses the kept beats')


def anchor_test(check):
    """beatmap --first on a live band whose crowd claps in time, at another tempo, before the
    band comes in, with piano comping on the off-beats (Ramsey Lewis, The In Crowd)."""
    from beatmap import find_beats
    rng = np.random.default_rng(7)
    sr = 44100
    bpm = np.concatenate([np.full(40, 109.5), np.linspace(109.5, 105, 80)])
    t0 = 13.77
    truth = t0 + np.concatenate([[0], np.cumsum(60 / bpm[:-1])])
    x = np.zeros(int((truth[-1] + 2) * sr))
    tt = np.arange(int(0.3 * sr)) / sr
    kick = 0.5 * np.sin(2 * np.pi * (50 + 80 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 9)
    stab = sum(np.sin(2 * np.pi * f * tt) for f in (196, 247, 294, 392)) * np.exp(-tt * 14) * 0.5
    clap = rng.normal(size=len(tt)) * np.exp(-tt * 60) * 0.8
    def add(t, s):
        i = int(t * sr); x[i:i + len(s)] += s[:len(x) - i]
    claps = np.arange(0.3, t0, 0.6)                    # clapping in time at 100 BPM before the band
    for t in claps + 0.02 * rng.normal(size=len(claps)):
        if t < t0 - 0.3: add(t, clap)
    for i, b in enumerate(truth):
        add(b, kick)
        if i < 32:
            add(b + 30 / bpm[i], stab)
            if i % 2: add(b + 30 / bpm[i], 0.6 * clap)
    x += 0.005 * rng.normal(size=len(x))
    print('beatmap --first after a crowd clapping in time at another tempo')
    b = find_beats(x, sr, 106, False, t0)
    err = np.array([np.abs(truth - v).min() for v in b[:32]]) * 1000
    check(b[0] == t0, f'count starts exactly on the given downbeat ({b[0]:.3f} s)')
    check(err.max() < 15, f'first 32 beats on the band, not the claps or off-beats: worst {err.max():.0f} ms off')


def midi_play_test(check):
    """midi_play.py timing: start at a bar, a tempo change, running status, channel rewrite."""
    import struct
    from midi_play import schedule
    def vlq(v):
        out = [v & 0x7F]
        v >>= 7
        while v:
            out.append((v & 0x7F) | 0x80); v >>= 7
        return bytes(reversed(out))
    bar, beat = 1920, 480                       # 480 per beat, 4/4
    ev = [(0, bytes.fromhex('ff580404021808')), (0, bytes.fromhex('ff5103075300')),          # 125 BPM
          (bar, bytes.fromhex('90267f')), (bar + 120, bytes.fromhex('2600')),                  # bar 2: note, then
          (2 * bar, bytes.fromhex('ff510309' + '27c0')),                                     # off by running status
          (2 * bar + beat, bytes.fromhex('90287f')), (2 * bar + beat + 120, bytes.fromhex('802800'))]  # 100 BPM from bar 3
    body, last = b'', 0
    for tk, raw in ev:
        body += vlq(tk - last) + raw; last = tk
    body += b'\x00\xff\x2f\x00'
    print('midi-play timing')
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'part.mid')
        with open(path, 'wb') as f:
            f.write(b'MThd' + struct.pack('>IHHH', 6, 0, 1, 480) + b'MTrk' + struct.pack('>I', len(body)) + body)
        out, bpm, meter = schedule(path, 2, 3)
        ons = [(s, b) for s, b in out if b[0] & 0xF0 == 0x90 and b[2] > 0]
        offs = [b for s, b in out if b[0] & 0xF0 == 0x80 or (b[0] & 0xF0 == 0x90 and b[2] == 0)]
        check(abs(ons[0][0]) < 1e-9 and abs(bpm - 125) < 1e-6 and meter == (4, 4), '--from 2: the bar 2 note plays at once, 125 BPM, 4/4')
        check(abs(ons[1][0] - (4 * 0.48 + 0.6)) < 1e-6, f'bar 3 beat 2, after the tempo change: {ons[1][0]:.3f} s (2.520 wanted)')
        check(all(b[0] & 0x0F == 2 for s, b in out), '--channel 3 sends everything on channel 3')
        check(len(offs) == len(ons) == 2, 'every note gets its note-off (running status read right)')
        out3, bpm3, _ = schedule(path, 3)
        first3 = [s for s, b in out3 if b[0] & 0xF0 == 0x90 and b[2] > 0][0]
        check(abs(bpm3 - 100) < 1e-6 and abs(first3 - 0.6) < 1e-6, '--from 3: starts after the tempo change, first note one beat in at 100 BPM')


def gate_test(check):
    """midi_clean --gate: the Hung Up gallop with lows 2 steps long that touch the next note."""
    print('midi_clean --gate on a gallop whose notes touch (303 slides)')
    q = TPB // 4
    notes = []
    for bar in range(2):
        for st, p in PAT:
            ln = 2 * q if p < 36 else q                      # each note ends exactly where the next starts
            notes.append({'start': (bar * 16 + st) * q, 'end': (bar * 16 + st) * q + ln, 'pitch': p, 'vel': 100, 'ch': 0})
    notes.append({'start': 32 * q, 'end': 32 * q + 3 * q, 'pitch': 26, 'vel': 100, 'ch': 0})   # last note, before nothing
    with tempfile.TemporaryDirectory() as d:
        write_midi(os.path.join(d, 'g.mid'), TPB, notes, [(0, 0x51, (60_000_000 // BPM).to_bytes(3, 'big'))], [])
        run(d, os.path.join(HERE, 'midi_clean.py'), 'g.mid', '--gate', '55', '-o', 'g55.mid')
        _, out, _, _ = read_midi(os.path.join(d, 'g55.mid'))
    out.sort(key=lambda n: n['start'])
    lows = {n['end'] - n['start'] for n in out[:-1] if n['pitch'] < 36}
    highs = {n['end'] - n['start'] for n in out[:-1] if n['pitch'] >= 36}
    check(lows == {round(2 * q * 0.55)}, f'low notes end 55% of the way to the next note ({sorted(lows)} ticks, {round(2 * q * 0.55)} wanted)')
    check(highs == {round(q * 0.55)}, f'octave notes end 55% of the way to the next note ({sorted(highs)} ticks, {round(q * 0.55)} wanted)')
    gaps = [b['start'] - a['end'] for a, b in zip(out, out[1:])]
    check(min(gaps) > 0, f'every note ends before the next starts (smallest gap {min(gaps)} ticks)')
    check(out[-1]['end'] - out[-1]['start'] == 3 * q, 'last note keeps its own length (gate never lengthens)')


def main():
    ok = True
    def check(cond, msg):
        nonlocal ok
        print(('  ok   ' if cond else '  FAIL ') + msg)
        ok &= bool(cond)

    with tempfile.TemporaryDirectory() as d:
        build(d)
        run(d, os.path.join(HERE, 'midi_align.py'), 'b.mid', 'b.wav', '--window', '40')
        run(d, os.path.join(HERE, 'midi_clean.py'), 'b_aligned.mid', '--no-offset', '--fix-late-lows', '--fix-outliers', '0.25')
        tpb, notes, metas, other = read_midi(os.path.join(d, 'b_aligned_clean.mid'))
        q = tpb // 4
        cell = {}
        for n in notes:
            cell.setdefault((round(n['start'] / q), n['pitch']), []).append(n['start'] - round(n['start'] / q) * q)
        want = {((bar * 16 + st), p) for bar in range(FIRST, LAST) for st, p in PAT}

        print('midi_align + midi_clean on a fake pattern B stem')
        check(any(t == 0 and r[0] & 0xF0 == 0xB0 and r[1] == 110 for t, r in other), 'bar 1 marker (CC 110) at tick 0')
        c0 = sum(1 for k in want if k[1] == 24 and k in cell)
        check(c0 >= (LAST - FIRST) - 1, f'missing C0 on beat 4 added: {c0} of {LAST - FIRST} bars')
        extra = sorted(k for k in cell if k not in want)
        check(len(extra) <= 1, f'no extra notes (found {len(extra)}: {extra[:6]})')
        bleed = [k for k in cell if k[0] < FIRST * 16]
        check(not bleed, f'nothing added for drum bleed (found {len(bleed)})')
        offs = [abs(o) for v in cell.values() for o in v]
        check(max(offs) <= q * 0.25, f'every note within 1/4 of a 16th of the grid (worst {max(offs) / q:.2f})')
        loud = [n for n in notes if n['start'] >= (LAST - 2) * 16 * q + q and n['vel'] > 40]
        check(not loud, f'added notes in a fade match the fade (found {len(loud)} loud ones)')
        dup = [k for k, v in cell.items() if len(v) > 1]
        check(not dup, f'no doubled notes (found {len(dup)})')
    beat_test(check)
    anchor_test(check)
    beats_from_test(check)
    break_test(check)
    minus_test(check)
    hits_test(check)
    kick_test(check)
    clock_test(check)
    wav_compat_test(check)
    stem_test(check)
    pad_test(check)
    mpc_pattern_test(check)
    cc_ramp_test(check)
    play_along_test(check)
    play_along_follow_test(check)
    midi_play_test(check)
    gate_test(check)
    print('all good' if ok else 'SOMETHING BROKE')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
