"""Кадри для ШІ-агента: джерело в будь-які моменти (сіткою, з координатною сіткою для рамок кадрування)
і кадри готового шорту — справжнім рендером кліпу (RenderSession.encode_clip) у потрібні моменти."""
import base64, io, tempfile, time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from .art import animated
from .core import run
from .media import ffbin, probe
from .model import clip_of, net, source, to_src
from .projects import load_project
from .render import clip_elements, RenderSession
from .twitch import local_input

def font(size):
    try: return ImageFont.load_default(size=size)
    except TypeError: return ImageFont.load_default()

def grab(args, w, what):
    """Перший кадр входу ffmpeg шириною w."""
    r = run([ffbin("ffmpeg"), "-v", "error", *args, "-frames:v", "1", "-vf", f"scale={int(w)}:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"])
    if r.returncode or not r.stdout: raise RuntimeError(f"{what}: " + r.stderr.decode("utf-8", "replace")[-300:])
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")

def grid_on(img):
    """Сітка часток кадру (0.1 … 0.9): по ній задаються рамки кадрування src=[x, y, w, h]."""
    d = ImageDraw.Draw(img, "RGBA"); W, H = img.size; f = font(max(10, W // 70))
    for i in range(1, 10):
        x, y, a = W * i / 10, H * i / 10, 160 if i == 5 else 90
        d.line([(x, 0), (x, H)], fill=(255, 255, 0, a)); d.line([(0, y), (W, y)], fill=(255, 255, 0, a))
        d.text((x + 2, 2), f"{i / 10:.1f}", fill=(255, 255, 0, 230), font=f); d.text((2, y + 2), f"{i / 10:.1f}", fill=(255, 255, 0, 230), font=f)
    return img

def sheet(imgs, labels, cols):
    """Кадри сіткою з підписами; один кадр — як є."""
    if len(imgs) == 1: return imgs[0]
    cols = max(1, min(cols, len(imgs))); w, h = imgs[0].size; rows = -(-len(imgs) // cols); lh = max(14, w // 18)
    out = Image.new("RGB", (cols * w + (cols - 1) * 4, rows * (h + lh + 4) - 4), (20, 20, 20)); d = ImageDraw.Draw(out); f = font(lh - 4)
    for i, (im, lab) in enumerate(zip(imgs, labels)):
        x, y = i % cols * (w + 4), i // cols * (h + lh + 4)
        out.paste(im.resize((w, h)), (x, y + lh)); d.text((x + 4, y + 1), lab, fill=(255, 220, 80), font=f)
    return out

def answer(img):
    buf = io.BytesIO(); img.save(buf, "JPEG", quality=82)
    return dict(img=base64.b64encode(buf.getvalue()).decode(), mime="image/jpeg", size=img.size)

hms = lambda t: f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:04.1f}" if t >= 3600 else f"{int(t // 60)}:{t % 60:04.1f}"

def source_frames(pid, times, w=640, grid=False, cols=3):
    """Кадри джерела в моменти times: один — великий (оригінальна якість), кілька (до 24) — сіткою (~480p; копія запису на диску, якщо є)."""
    p = load_project(pid); dur = source(p)[2]; ts = [min(max(0.0, float(t)), dur - .1) for t in times][:24]
    if not ts: raise ValueError("Потрібні моменти times")
    kind, w = ("best", w) if len(ts) == 1 else ("mid", min(w, 480))
    imgs = [grab(local_input(p["video"], kind, t, t + .5), w, "Кадр") for t in ts]
    return dict(answer(sheet([grid_on(i) for i in imgs] if grid else imgs, [f"{hms(t)} ({t:.1f}s)" for t in ts], cols)), times=ts)

def from_moment(e, t, n):
    """Елемент для кадру з моменту t готового кліпу (довжиною n): частини показу зсунуті на −t, ті, що вже скінчились, — геть."""
    segs = [(float(a or 0), float(b or 0) or n) for a, b in e.get("segs") or [(e.get("from"), e.get("to"))]]
    if segs == [(0, n)] and not e.get("segs"): return e                # увесь кліп
    segs = [(a - t, b - t) for a, b in segs if b > t]
    if not segs: return None
    start = max(0.0, segs[0][0]) if e["type"] == "image" and animated(e) else segs[0][0]   # GIF грає від появи — від'ємного часу не буває
    return dict(e, segs=segs, **{"from": start, "to": segs[-1][1]})

def shorts_frames(pid, clip, times, w=432, cols=3):
    """Кадри готового шорту: кліп clip у моменти times (секунди від початку готового кліпу, до 12) — справжнім рендером ffmpeg.
    Кожен кадр — окремий рендер 0.15 с з моменту t; прогрес-бар тому завжди повний."""
    p = load_project(pid); c = clip_of(p, clip); n = net(c); ts = [min(max(0.0, float(t)), max(0.0, n - .1)) for t in times][:12]
    with tempfile.TemporaryDirectory() as tmp:
        s = RenderSession(pid, p["elements"], p["cues"], tmp, tmp); s.copy_fonts()
        cel = [e for e in clip_elements(s.elements, c) if e["type"] != "music"]
        imgs = []
        for k, t in enumerate(ts):
            a, dst = to_src(c, t), Path(tmp, f"f{k}.mp4")
            s.encode_clip(1, 1, c, [(a, min(a + .15, float(c["b"])))], [x for x in (from_moment(e, t, n) for e in cel) if x], dst, lambda _: None, time.time())
            imgs.append(grab(["-i", str(dst)], w, "Кадр шорту"))
    return answer(sheet(imgs, [f"#{clip} @ {t:.1f}s" for t in ts], cols))

def file_frames(path, times=None, w=432, cols=3):
    """Кадри будь-якого відеофайлу на диску (готовий шорт, чужий ролик) у моменти times (секунди файлу; типово — 6 рівномірно)."""
    if not Path(path).is_file(): raise ValueError(f"Файлу немає: {path}")
    dur = probe(path)[2]; ts = [min(max(0.0, float(t)), max(0.0, dur - .1)) for t in (times or [dur * (k + .5) / 6 for k in range(6)])][:24]
    imgs = [grab(["-ss", f"{t:.3f}", "-i", str(path)], w, "Кадр файлу") for t in ts]
    return dict(answer(sheet(imgs, [f"{hms(t)} ({t:.1f}s)" for t in ts], cols)), times=ts, dur=dur)
