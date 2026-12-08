"""«Сирі» сигнали запису для ШІ-агента: звук і відео покроково — агент сам вирішує, що цікаве, а що нудне.
Запис читається через twitch.local_input: копія на диску (recut/copies.py), якщо є, інакше шматки з мережі."""
import numpy as np
from .core import run
from .media import all_audio, ffbin, probe
from .twitch import local_input

SR = 16000

def span(src, a, b, step):
    dur = probe(src)[2]; a = max(0.0, float(a)); b = min(float(b), dur)
    if b - a < step: raise ValueError("Відрізок закороткий")
    return a, b

def decode(args, what):
    r = run([ffbin("ffmpeg"), "-v", "error", *args])
    if r.returncode: raise RuntimeError(f"{what}: " + r.stderr.decode("utf-8", "replace")[-300:])
    return r.stdout

r1 = lambda v: [round(float(q), 1) for q in v]

def audio_profile(src, a, b, step=1.0):
    """Звук [a, b] покроково: rms і пік (дБFS), яскравість (спектральний центроїд, Гц — крик і сміх яскравіші за спокійну мову),
    частка енергії в смузі мови (300–3400 Гц); тиша (на 12 дБ тихіше за звичайне, від 1.5 с) і сплески понад рівень попередніх 20 с."""
    a, b = span(src, a, b, step)
    x = np.frombuffer(decode([*local_input(src, "audio", a, b), "-vn", *all_audio(probe(src)[3]), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"], "Звук"),
                      np.int16).astype(np.float32) / 32768
    k = int(SR * step); n = len(x) // k
    if not n: return dict(a=a, b=b, step=step, rms=[], silences=[], spikes=[])
    fr = x[:n * k].reshape(n, k); m = min(k, 4096); hz = np.fft.rfftfreq(m, 1 / SR)
    rms = 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-6); peak = 20 * np.log10(np.abs(fr).max(1) + 1e-6)
    spec = np.abs(np.fft.rfft(fr[:, :m] * np.hanning(m), axis=1)) ** 2; tot = spec.sum(1) + 1e-12
    base = float(np.median(rms)); at = lambda i: round(a + i * step, 1)
    quiet = np.r_[rms < base - 12, False]; edges = np.flatnonzero(np.diff(np.r_[False, quiet]))   # початки й кінці тихих відрізків
    silences = [[at(s), at(e)] for s, e in zip(edges[::2], edges[1::2]) if (e - s) * step >= 1.5]
    roll = np.array([np.median(rms[max(0, i - int(20 / step)):i + 1]) for i in range(n)])
    loud = np.r_[(rms - roll > 8) & (rms > base), False]; edges = np.flatnonzero(np.diff(np.r_[False, loud]))
    spikes = [dict(t=at(s), t_end=at(e - 1), db=round(float(rms[s:e].max()), 1), over=round(float((rms - roll)[s:e].max()), 1)) for s, e in zip(edges[::2], edges[1::2])]
    return dict(a=round(a, 2), b=round(b, 2), step=step, typical_db=round(base, 1), rms=r1(rms), peak=r1(peak), bright=[int(q) for q in (spec * hz).sum(1) / tot],
                voice=[round(float(q), 2) for q in spec[:, (hz >= 300) & (hz <= 3400)].sum(1) / tot], silences=silences, spikes=spikes)

def video_profile(src, a, b, step=1.0, fps=4):
    """Відео [a, b] покроково: рух (середня різниця сусідніх кадрів, 0–255), яскравість і моменти зміни сцени (різкий стрибок кадру)."""
    a, b = span(src, a, b, step); W, H = 96, 54
    raw = decode([*local_input(src, "low", a, b), "-an", "-vf", f"fps={fps},scale={W}:{H},format=gray", "-f", "rawvideo", "-"], "Відео")
    fr = np.frombuffer(raw, np.uint8)[:len(raw) // (W * H) * W * H].reshape(-1, H, W).astype(np.int16)
    if len(fr) < 2: return dict(a=a, b=b, step=step, motion=[], bright=[], scene_cuts=[])
    diff = np.r_[0, np.abs(np.diff(fr, axis=0)).mean((1, 2))]; per = max(1, int(round(step * fps))); n = len(fr) // per
    thr = max(25.0, float(np.median(diff)) * 6)
    cuts = [round(a + i / fps, 2) for i in np.flatnonzero((diff > thr) & (diff > 2 * np.r_[0, diff[:-1]]) & (diff > 2 * np.r_[diff[1:], 0]))]
    return dict(a=round(a, 2), b=round(b, 2), step=step, motion=r1(diff[:n * per].reshape(n, per).mean(1)),
                bright=[int(x) for x in fr.mean((1, 2))[:n * per].reshape(n, per).mean(1)], scene_cuts=cuts)
