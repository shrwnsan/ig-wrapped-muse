#!/usr/bin/env python3
"""Procedural soundtrack + UI SFX for IG Wrapped Reel. Original, royalty-free,
no samples. Optionally ducks under original audio extracted from the three
flashback clips (placed at 4s/8s/12s). Writes a 25.5s stereo WAV.

Usage: python3 make_audio.py [clip1 clip2 clip3] -o out.wav
Clips may be '-' / missing / silent (e.g. a still moment): music then ducks
to 0.62 in that slot instead of the deep 0.16 duck under real clip audio,
matching the v6 reference bed under its silent third flashback.
"""
import argparse, os, subprocess, wave
import numpy as np

SR, DUR = 48000, 25.5
N = int(SR * DUR)
rng = np.random.default_rng(20261216)
t = np.arange(N) / SR

def freq(midi): return 440.0 * 2 ** ((midi - 69) / 12)

def add(buf, sig, start, gain=1.0, pan=0.0):
    i = int(start * SR); j = min(N, i + len(sig))
    if i >= N or j <= i: return
    s = sig[:j - i] * gain
    buf[i:j, 0] += s * np.sqrt((1 - pan) / 2) * np.sqrt(2)
    buf[i:j, 1] += s * np.sqrt((1 + pan) / 2) * np.sqrt(2)

def env_adsr(n, a, d, sustain=0.0):
    e = np.ones(n); na, nd = int(a * SR), int(d * SR)
    if na: e[:na] = np.linspace(0, 1, na)
    if nd: e[na:na + nd] = np.linspace(1, sustain, min(nd, max(0, n - na)))
    return e

def pluck(midi, dur=0.5, bright=0.35):
    n = int(dur * SR); tt = np.arange(n) / SR; f = freq(midi)
    s = (np.sin(2*np.pi*f*tt) + bright*np.sin(4*np.pi*f*tt)
         + 0.12*np.sin(6*np.pi*f*tt))
    return s * np.exp(-tt*7) * env_adsr(n, 0.004, 0.05, 0.7)

def pad(midi, dur):
    n = int(dur * SR); tt = np.arange(n) / SR; f = freq(midi)
    s = np.sin(2*np.pi*f*tt) + 0.4*np.sin(2*np.pi*f*1.003*tt)
    return s * np.minimum(1, tt/0.35) * np.minimum(1, (dur-tt)/0.35)

def bass(midi, dur=0.48):
    n = int(dur * SR); tt = np.arange(n) / SR
    return np.sin(2*np.pi*freq(midi)*tt) * np.exp(-tt*3.2) * env_adsr(n, 0.006, 0.06, 0.75)

def kick():
    n = int(0.22*SR); tt = np.arange(n)/SR
    f = 130*np.exp(-tt*22) + 44
    return np.sin(2*np.pi*np.cumsum(f)/SR) * np.exp(-tt*13)

def hat():
    n = int(0.045*SR)
    s = np.diff(rng.standard_normal(n+1))
    return s * np.exp(-np.arange(n)/SR*90) * 0.5

def pop(f0=620, dur=0.13):
    n = int(dur*SR); tt = np.arange(n)/SR
    f = f0 * (1 + 0.9*np.exp(-tt*30))
    return np.sin(2*np.pi*np.cumsum(f)/SR) * np.exp(-tt*26) * env_adsr(n, 0.003, 0.03, 0.6)

def whoosh(dur=0.42):
    n = int(dur*SR); tt = np.arange(n)/SR
    s = rng.standard_normal(n)
    k = np.linspace(90, 6, n).astype(int)
    c = np.cumsum(np.insert(s, 0, 0)); out = np.zeros(n)
    for i in range(n):
        lo = max(0, i-k[i]); out[i] = (c[i+1]-c[lo])/(i+1-lo)
    return out * np.sin(np.pi*tt/dur)**1.5 * 2.4

def chime(midis=(84, 88, 91), dur=0.9):
    n = int(dur*SR); tt = np.arange(n)/SR; s = np.zeros(n)
    for m in midis:
        s += np.sin(2*np.pi*freq(m)*tt) * np.exp(-tt*4.5)
    return s/len(midis) * env_adsr(n, 0.004, 0.05, 0.8)

def clip_audio(path, seconds=4.0):
    """Decode up to `seconds` of a clip's audio; None if absent/silent."""
    if not path or path == '-' or not os.path.isfile(path) or os.path.getsize(path) > 500_000_000:
        return None
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-t', str(seconds),
                        '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'],
                       capture_output=True, timeout=60)
    if r.returncode or len(r.stdout) < SR:  # <0.25s of audio
        return None
    a = np.frombuffer(r.stdout, dtype=np.float32).reshape(-1, 2).astype(np.float64)
    if np.max(np.abs(a)) < 0.01:
        return None
    peak = np.max(np.abs(a))
    if peak > 0.89: a *= 0.89/peak
    # short fades so clip edges don't click against the music
    f = int(0.06*SR)
    a[:f] *= np.linspace(0, 1, f)[:, None]
    a[-f:] *= np.linspace(1, 0, f)[:, None]
    return a

def build(clips, out_path):
    music = np.zeros((N, 2))
    BPM = 112; BEAT = 60/BPM; BAR = 4*BEAT
    CHORDS = [(48, [60,64,67], [72,76,79,84]), (43, [59,62,67], [71,74,79,83]),
              (45, [57,60,64], [69,72,76,81]), (41, [57,60,65], [69,72,77,81])]
    bar_i = 0
    while bar_i*BAR < DUR:
        start = bar_i*BAR; root, pads, arp = CHORDS[bar_i % 4]
        for j, m in enumerate(pads):
            add(music, pad(m, BAR+0.1), start, gain=0.055, pan=(-0.35, 0, 0.35)[j])
        for b in range(4):
            add(music, bass(root + (12 if b == 3 else 0)), start+b*BEAT, gain=0.16)
            add(music, kick(), start+b*BEAT, gain=0.20)
            add(music, hat(), start+(b+0.5)*BEAT, gain=0.10, pan=0.25)
        for e8 in range(8):
            add(music, pluck(arp[[0,1,2,3,2,1,2,3][e8]]), start+e8*BEAT/2,
                gain=0.085, pan=-0.3+0.6*(e8 % 4)/3)
        bar_i += 1

    # Original flashback audio + one continuous duck envelope across the
    # three slots (4-8s, 8-12s, 12-16s): deep duck 0.16 under a clip with
    # real sound, gentle duck 0.62 under a silent/still slot. Building a
    # single envelope (instead of per-slot ramps) keeps the bed flat across
    # slot boundaries and reproduces the v6 curve exactly for the
    # audio/audio/silent pattern: 1.0 -> 0.16 by 4.25s, hold, rise to 0.62
    # by 12.25s, hold to 15.65s, back to 1.0 by 16.45s.
    orig = np.zeros((N, 2)); targets = []
    for i in range(3):
        path = clips[i] if i < len(clips) else '-'
        a = clip_audio(path)
        if a is None:
            targets.append(0.62)
            continue
        targets.append(0.16)
        s0 = int((4+4*i)*SR); j = min(N, s0+len(a))
        orig[s0:j] += a[:j-s0]
    duck_pts = [(0.0, 1.0), (3.65, 1.0), (4.25, targets[0]),
                (7.65, targets[0]), (8.25, targets[1]),
                (11.65, targets[1]), (12.25, targets[2]),
                (15.65, targets[2]), (16.45, 1.0)]
    duck = np.interp(t, [p[0] for p in duck_pts], [p[1] for p in duck_pts])
    duck *= np.minimum(1, t/0.25)
    duck *= np.interp(t, [24.75, 25.5], [1.0, 0.0], left=1.0)
    music *= duck[:, None] * 0.9

    sfx = np.zeros((N, 2))
    add(sfx, pop(560), 0.38, 0.30, pan=-0.2)
    for k in range(9):
        add(sfx, pop(700+k*55, 0.07), 0.55+k*0.13, 0.10, pan=-0.1+k*0.025)
    add(sfx, pop(880), 1.72, 0.34); add(sfx, chime((79, 84), 0.6), 1.74, 0.14, pan=0.15)
    add(sfx, pop(640), 1.62, 0.20, pan=-0.25); add(sfx, pop(700), 1.87, 0.20, pan=-0.25)
    add(sfx, pop(520), 2.02, 0.26, pan=0.3); add(sfx, whoosh(0.4), 2.55, 0.16, pan=-0.1)
    for st in (4.0, 8.0, 12.0):
        add(sfx, whoosh(0.45), st-0.18, 0.20); add(sfx, pop(600), st+0.32, 0.13, pan=0.35)
    add(sfx, whoosh(0.4), 15.9, 0.18)
    for j in range(12):
        add(sfx, pop(520+j*28, 0.06), 16.8+j*0.09, 0.055, pan=-0.45+j*0.08)
    add(sfx, pop(940), 18.18, 0.30, pan=0.2); add(sfx, whoosh(0.42), 18.55, 0.16)
    add(sfx, whoosh(0.4), 20.9, 0.18)
    for j, st in enumerate((21.95, 22.25, 22.55)):
        add(sfx, pop(600+j*80), st, 0.24, pan=-0.25)
    add(sfx, pop(760), 23.05, 0.22, pan=-0.3); add(sfx, pop(540), 23.85, 0.20, pan=0.35)
    add(sfx, chime((72, 76, 79, 84), 1.1), 24.1, 0.16, pan=0.1)

    mix = orig + music + sfx
    peak = np.max(np.abs(mix)); target = 10**(-1.0/20)
    if peak > target: mix *= target/peak
    pcm = (np.clip(mix, -1, 1)*32767).astype(np.int16)
    with wave.open(out_path, 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(f'wrote {out_path} peak {peak:.3f}')
    return out_path

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('clips', nargs='*', help='up to 3 flashback clip paths, - for none')
    ap.add_argument('-o', '--out', default='wrapped-audio.wav')
    a = ap.parse_args()
    build(a.clips, a.out)
