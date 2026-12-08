"""Копії запису Twitch на диску: звук усього запису (качається сам, щойно проєкт відкрили) і відео низької якості (на прохання).
Хто читає запис через twitch.local_input — розпізнавання мови, аналіз, кадри, хвиля, — бере копію сам, щойно вона є."""
import threading, time
from .core import is_url, report, TASK
from .media import encode, probe
from .twitch import COPY_EXT, copy_path, local_copy, local_input

NAMES = {"audio": "звук", "low": "відео ~160p", "mid": "відео ~480p", "view": "відео ~720p"}
STATE, _LOCK = {}, threading.Lock()                                # файл копії -> dict(state=working|error, frac, error)

def status(src):
    """Що є на диску для запису: готові копії й ті, що качаються. Файл на диску — копії не потрібні."""
    if not is_url(src): return dict(local=True)
    ready = {k: str(copy_path(src, k)) for k in COPY_EXT if copy_path(src, k).is_file()}
    return dict(ready=ready, working={k: STATE[str(copy_path(src, k))] for k in COPY_EXT if k not in ready and str(copy_path(src, k)) in STATE})

def fetch_copy(src, kind):
    """Копія kind усього запису Twitch — у файл (шматки качаються паралельно, ffmpeg складає їх в один). Повертає шлях."""
    if not is_url(src): return src
    if kind not in COPY_EXT: raise ValueError(f"Копія: {', '.join(COPY_EXT)}")
    if have := local_copy(src, kind): return str(have)             # уже є така сама чи краща
    f = copy_path(src, kind); key = str(f)
    with _LOCK:
        if STATE.get(key, {}).get("state") == "working": raise RuntimeError(f"Копія ({NAMES[kind]}) вже качається")
        STATE[key] = dict(state="working", frac=0.0)
    t0, dur = time.time(), probe(src)[2]
    def say(frac, text):
        STATE[key]["frac"] = round(frac, 3)
        if TASK.current: report("copy", text, frac, t0)
    try:
        inp = local_input(src, kind, 0, dur, lambda fr: say(fr * .9, f"Завантажую {NAMES[kind]} запису"))
        codec = ["-vn", "-ac", "2", "-c:a", "aac", "-b:a", "128k"] if kind == "audio" else ["-c", "copy", "-bsf:a", "aac_adtstoasc"]
        f.parent.mkdir(parents=True, exist_ok=True); tmp = f.with_name(f"{f.stem}.part.{COPY_EXT[kind]}")
        encode([*inp, *codec, "-movflags", "+faststart", str(tmp)], dur, lambda s: say(.9 + .1 * s / max(1, dur), "Складаю файл"))
        tmp.replace(f); STATE.pop(key, None); return key
    except BaseException as e:
        STATE[key] = dict(state="error", error=str(e)[:300]); raise

def prefetch(src):
    """Запис Twitch відкрили — звук усього запису качається у фоні, якщо його ще немає."""
    if is_url(src) and not local_copy(src, "audio") and STATE.get(str(copy_path(src, "audio")), {}).get("state") != "working":
        TASK.spawn("copy", lambda: fetch_copy(src, "audio"))
