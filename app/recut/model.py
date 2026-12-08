"""Модель проєкту: кліпи, елементи, репліки субтитрів — і операції над ними. Канонічне місце для правил монтажу на сервері:
ними користуються маршрути інтерфейсу (пошук моментів, субтитри, стартовий набір) і ШІ-агент (agent.py). Заготовки — app/presets.json.
Операція — функція (проєкт, аргументи) → результат; змінює лише словник проєкту, записує його edit_project."""
import json, random, re, string
from pathlib import Path
from .art import ART, art
from .core import CANVAS, CFG, HERE, PICKED
from .library import emoji
from .media import duration, probe
from .render import kept
from .stt import realign

CATALOG = json.loads((HERE / "presets.json").read_text("utf-8"))   # групи заготовок, як у меню «Додати елемент»
PRESETS = {i["key"]: i["props"] for g in CATALOG for i in g["items"]}
TYPES = ("video", "cam", "card", "stream", "social", "text", "chat", "image", "progress", "bg", "fx", "music", "subs")
SUB_COLORS = ["#ffffff", "#ffd84d", "#6fd3ff", "#ff8ad8", "#9dff7a", "#ffa45c"]
CENTER = "center"                                                  # x чи y «center» — по центру полотна

uid = lambda: "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
canvas = lambda p: tuple(p.get("canvas") or CANVAS)

_SRC = {}
def source(p):
    """(ширина, висота, тривалість, доріжок) відео проєкту; ffprobe — раз на відео."""
    v = p.get("video") or ""
    if not v: raise ValueError("У проєкті немає відео")
    if v not in _SRC: _SRC[v] = probe(v)
    return _SRC[v]

# ── елементи ──
_ART = {}
def art_size(e):
    """Розмір картинки елемента (без поля під тінь) або None, якщо її не намалювати."""
    key = json.dumps({k: v for k, v in e.items() if k not in ("x", "y", "from", "to", "segs", "anim", "on", "id", "solo")}, sort_keys=True, default=str)
    if key not in _ART:
        try: _ART[key] = art(e)[1:]
        except Exception: _ART[key] = None
    return _ART[key]

def rect(e, p):
    """Прямокутник елемента на полотні [x, y, w, h] або None (фон, ефект, музика). Картинка без x — по центру, як в інтерфейсі."""
    W, H = canvas(p); t = e["type"]
    if t in ART:
        s = art_size(e)
        return s and [round((W - s[0]) / 2) if e.get("x") is None else e["x"], e.get("y", 0), *s]
    if t in ("video", "cam"):
        sw, sh = source(p)[:2]; _, _, w, h = e["src"]
        return [e.get("x", 0), e.get("y", 0), e["w"], round(e["w"] * h * sh / max(1e-6, w * sw))]
    if t == "subs": return [e.get("x", 0), e.get("y", 0), e.get("w", 900), round(float(e.get("size", 84)) * 1.4)]
    if t == "progress": return [0, e.get("y", 0), W, e.get("h", 12)]
    return None

def place(e, p):
    """CENTER у x чи y — справжня координата по центру полотна; прогрес-бар — до свого краю."""
    W, H = canvas(p)
    if e["type"] == "progress": e["x"], e["y"] = 0, 0 if e.get("pos") == "top" else H - int(e.get("h", 12))
    for axis, size in ((0, W), (1, H)):
        k = "xy"[axis]
        if e.get(k) == CENTER: r = rect(dict(e, x=0, y=0), p); e[k] = round((size - r[2 + axis]) / 2) if r else 0

def use_file(e):
    """Файл елемента (картинка, звук) має існувати; інтерфейс отримує право його показати."""
    if e.get("path") and e["type"] in ("image", "music"):
        if not Path(e["path"]).is_file(): raise ValueError(f"Файлу немає: {e['path']}")
        PICKED.add(e["path"])

def make_el(p, base, props=None):
    """Новий елемент: типові поля, заготовка base, свої props (None — прибрати поле)."""
    e = {"id": uid(), "on": True, "x": None, "y": 800, "anim": "none", "from": 0, "to": 0, **json.loads(json.dumps(base)), **(props or {})}
    if e["type"] not in TYPES: raise ValueError(f"Невідомий тип елемента: {e['type']}. Є: {', '.join(TYPES)}")
    e = {k: v for k, v in e.items() if v is not None or k == "x"}; use_file(e)
    if e["type"] == "music" and e.get("path") and not e.get("dur"): e["dur"] = duration(e["path"]); e.setdefault("name", Path(e["path"]).stem)
    place(e, p); return e

def el_of(p, eid):
    e = next((e for e in p["elements"] if e["id"] == eid), None)
    if not e: raise ValueError(f"Немає елемента {eid}")
    return e

def insert(p, e, index=None):
    """Елемент у список шарів: index 0 — найнижчий, -1 — найвищий, None — нагору."""
    n = len(p["elements"]); i = n if index is None else int(index) if int(index) >= 0 else n + 1 + int(index)
    p["elements"].insert(i, e); return e

def center_src(p, aspect):
    """Рамка джерела по центру з пропорцією полотна aspect (ширина/висота) — як centerSrc в інтерфейсі."""
    sw, sh = source(p)[:2]; w = min(1.0, aspect * sh / sw); return [(1 - w) / 2, 0, w, 1]

def starter(p, caption="Підпис до шорта"):
    """Стартовий набір нового проєкту: відео на всю ширину, підпис згори, ніки соцмереж знизу (ряд по центру)."""
    W, H = canvas(p); k = H / 1920
    video = make_el(p, dict(type="video", src=center_src(p, W / H if W >= H else .8), x=0, y=0 if W >= H else round(285 * k), w=W, shape="rect", bw=0, border="#ffffff"))
    cap = make_el(p, dict(type="text", text=caption, size=64, color="#111111", bg="#ffffff", bgOn=True), dict(x=CENTER, y=round(230 * k)))
    socials = [make_el(p, dict(type="social", net=n, handle="@channel" if n == "youtube" else "@nickname", style="dark", size=40), dict(y=round(1690 * k)))
               for n in ("tiktok", "youtube", "instagram")]
    ws = [rect(e, p)[2] for e in socials]; x = round((W - sum(ws) - 18 * (len(ws) - 1)) / 2)
    for e, w in zip(socials, ws): e["x"] = x; x += w + 18
    p["elements"] = [video, cap, *socials]

def needs_starter(p):
    """Елементів немає — або лишилась стара заготовка (відео й плашка з типовим текстом) у проєкті без кліпів."""
    els = p["elements"]
    old = len(els) == 2 and els[0]["type"] == "video" and els[1]["type"] == "card" and els[1].get("title") == "Назва відео" and els[1].get("channel") == "Канал"
    return not els or (old and not p["clips"])

# ── спікери: кожен — свій елемент «Субтитри» зі своїм стилем і місцем; репліка знає свій (sid), без нього — першого ──
def subs_els(p): return [e for e in p["elements"] if e["type"] == "subs"]

def speaker_id(p, who):
    """Спікер за id, назвою чи номером з 1."""
    for i, e in enumerate(subs_els(p), 1):
        if who in (e["id"], e.get("name")) or str(who) == str(i): return e["id"]
    raise ValueError(f"Немає спікера {who}")

def add_speaker_el(p, name=""):
    """Новий спікер: копія стилю останнього, інший колір, рядком вище."""
    ss = subs_els(p); base = {k: v for k, v in (ss[-1] if ss else PRESETS["subs"]).items() if k != "id"}
    e = make_el(p, base, dict(name=name, color=SUB_COLORS[len(ss) % len(SUB_COLORS)]))
    if ss: e["y"] = max(0, int(base.get("y", 1380) - float(base.get("size", 84)) * 1.6))
    p["elements"].append(e); return e

def ensure_subs(p): return subs_els(p)[0] if subs_els(p) else add_speaker_el(p)

# ── кліпи: номер — з 1 за часом початку (як у списку інтерфейсу); час a, b, cut, hook, loop — секунди джерела ──
def sort_clips(p): p["clips"].sort(key=lambda c: float(c["a"]))
def sort_cues(p): p["cues"].sort(key=lambda c: float(c["a"]))
def keep_of(c): return kept(float(c["a"]), float(c["b"]), c.get("cut", []))
def net(c): return sum(b - a for a, b in keep_of(c))

def clip_of(p, n):
    sort_clips(p)
    if not 1 <= int(n) <= len(p["clips"]): raise ValueError(f"Немає кліпу #{n} (є {len(p['clips'])})")
    return p["clips"][int(n) - 1]

def unlocked(c):
    if c.get("lock"): raise ValueError("Кліп заблоковано (lock) — спершу зніми блокування")
    return c

def to_src(c, r):
    """Секунда готового кліпу (без вирізаного) → секунда джерела."""
    for a, b in keep_of(c):
        if r < b - a: return a + r
        r -= b - a
    return float(c["b"])

def tidy_group(p, g):
    """Склейка після змін: частини по порядку; кліп, що лишився сам, — звичайний."""
    rest = sorted((c for c in p["clips"] if g and c.get("g") == g), key=lambda c: c.get("gi", 0))
    for i, c in enumerate(rest): c["gi"] = i
    if len(rest) == 1: rest[0].pop("g"); rest[0].pop("gi")

def tile(c, eid, at, length):
    """Плитка елемента в кліпі: з at на length с (довше за кліп — до кінця)."""
    end = at + length; c.setdefault("segs", {})[eid] = [[round(at, 3), round(end, 3) if end < net(c) - .05 else 0]]

# ── операції ──
OPS = {}
def op(fn): OPS[fn.__name__] = fn; return fn

@op
def set_project(p, name=None, region=None, canvas_size=None):
    if name is not None: p["name"] = str(name)
    if region is not None: a, b = map(float, region); p["region"] = [max(0.0, a), min(b, source(p)[2])]
    if canvas_size is not None: p["canvas"] = [int(canvas_size[0]), int(canvas_size[1])]
    return dict(name=p["name"], region=p.get("region"), canvas=canvas(p))

@op
def add_clip(p, a, b, why="", on=True):
    a, b, dur = float(a), float(b), source(p)[2]
    if not 0 <= a < b <= dur + .01: raise ValueError(f"Кліп має бути в межах 0…{dur:.1f} і a < b")
    c = dict(a=round(a, 3), b=round(min(b, dur), 3), on=bool(on), **({"why": str(why)[:300]} if why else {}))
    p["clips"].append(c); sort_clips(p); return dict(clip=p["clips"].index(c) + 1)

@op
def set_clip(p, clip, a=None, b=None, on=None, lock=None, why=None):
    c = clip_of(p, clip)
    if lock: c["lock"] = True
    elif lock is not None: c.pop("lock", None)
    if a is not None or b is not None:
        unlocked(c); na, nb = float(c["a"] if a is None else a), float(c["b"] if b is None else b)
        if not 0 <= na < nb <= source(p)[2] + .01: raise ValueError("Межі кліпу поза відео або a >= b")
        c["a"], c["b"] = round(na, 3), round(nb, 3); c["cut"] = [[max(x, na), min(y, nb)] for x, y in c.get("cut", []) if y > na and x < nb]
    if on is not None: c["on"] = bool(on)
    if why is not None: c["why"] = str(why)[:300]
    sort_clips(p); return dict(clip=p["clips"].index(c) + 1, len=round(net(c), 2))

@op
def delete_clips(p, clips):
    cs = [unlocked(clip_of(p, n)) for n in clips]
    p["clips"] = [c for c in p["clips"] if c not in cs]
    for g in {c.get("g") for c in cs}: tidy_group(p, g)
    return dict(left=len(p["clips"]))

@op
def cut(p, clip, a, b):
    """Вирізати [a, b] (секунди джерела) з кліпу: нудне, паузи, зайве."""
    c = unlocked(clip_of(p, clip)); a, b = max(float(a), float(c["a"])), min(float(b), float(c["b"]))
    if b - a < .05: raise ValueError("Шматок поза кліпом або закороткий")
    spans = []
    for x, y in sorted([*map(list, c.get("cut", [])), [round(a, 3), round(b, 3)]]):   # шматки, що перетинаються, — один
        if spans and x <= spans[-1][1]: spans[-1][1] = max(spans[-1][1], y)
        else: spans.append([x, y])
    c["cut"] = spans
    if net(c) < .3: raise ValueError("Після цього від кліпу нічого не лишиться")
    return dict(cut=c["cut"], len=round(net(c), 2))

@op
def uncut(p, clip, a=None, b=None):
    """Повернути вирізане, що перетинає [a, b]; без a — усе."""
    c = clip_of(p, clip); b = a if b is None else b
    c["cut"] = [] if a is None else [x for x in c.get("cut", []) if not (x[1] > float(a) and x[0] < float(b))]
    return dict(cut=c["cut"], len=round(net(c), 2))

@op
def set_hook(p, clip, a=None, b=None):
    """Хук: шматок [a, b] джерела всередині кліпу повториться на самому початку шорту. Без a — прибрати."""
    c = clip_of(p, clip)
    if a is None: c.pop("hook", None); return dict(hook=None)
    a, b = float(a), float(b)
    if not (float(c["a"]) <= a < b <= float(c["b"]) and b - a >= .3): raise ValueError("Хук має бути всередині кліпу, від 0.3 с")
    c["hook"] = [round(a, 3), round(b, 3)]; return dict(hook=c["hook"])

@op
def set_loop(p, clip, t=None):
    """Петля: шорт почнеться з моменту t джерела, а початок кліпу піде в кінець — повтор без стику. Без t — прибрати."""
    c = clip_of(p, clip)
    if t is None: c.pop("loop", None); return dict(loop=None)
    if not float(c["a"]) + .5 < float(t) < float(c["b"]) - .5: raise ValueError("Петля — усередині кліпу, не ближче 0.5 с до країв")
    c["loop"] = round(float(t), 3); return dict(loop=c["loop"])

@op
def group_clips(p, clips):
    """Склейка: ці кліпи в такому порядку стануть одним шортом."""
    cs = [clip_of(p, n) for n in clips]
    if len(cs) < 2: raise ValueError("Склейка — від двох кліпів")
    old, g = {c.get("g") for c in cs}, uid()
    for i, c in enumerate(cs): c["g"], c["gi"] = g, i
    for o in old: tidy_group(p, o)
    return dict(group=g, clips=[p["clips"].index(c) + 1 for c in cs])

@op
def ungroup_clip(p, clip):
    c = clip_of(p, clip); g = c.pop("g", None); c.pop("gi", None); tidy_group(p, g); return {}

@op
def add_element(p, preset=None, type=None, props=None, clips=None, segs=None, index=None):
    """Елемент із заготовки чи типу. clips — лише в цих кліпах (solo), на час segs; інакше — в усіх кліпах."""
    if preset and preset not in PRESETS: raise ValueError(f"Немає заготовки {preset}. Є: {', '.join(PRESETS)}")
    base = PRESETS[preset] if preset else dict(type=type)
    if base.get("type") == "bg" and any(e["type"] == "bg" for e in p["elements"]): raise ValueError("Фон уже є — змінюй його через set_element")
    e = make_el(p, base, props)
    if clips:
        e["solo"] = True
        for n in clips: clip_of(p, n).setdefault("segs", {})[e["id"]] = segs or [[0, 0]]
    insert(p, e, index); return dict(id=e["id"], rect=rect(e, p))

@op
def set_element(p, id, props, clip=None):
    """Змінити налаштування елемента (None — прибрати поле). З clip — лише в цьому кліпі: свій екземпляр (не глобальний)."""
    e = el_of(p, id)
    if clip is not None:
        if e["type"] in ("subs", "bg", "music"): raise ValueError("Субтитри, фон і музика не мають своїх налаштувань у кліпі")
        e = clip_of(p, clip).setdefault("own", {}).setdefault(id, dict(json.loads(json.dumps(e)), _own=uid()))
    for k, v in props.items():
        if k in ("id", "type"): continue
        if v is None and k != "x": e.pop(k, None)
        else: e[k] = v
    use_file(e)
    if e["type"] == "music" and "path" in props: e["dur"] = duration(e["path"])
    place(e, p); return dict(id=id, rect=rect(e, p))

@op
def reset_element_in_clip(p, id, clip):
    """Елемент знову глобальний у кліпі: його налаштування в цьому кліпі — геть."""
    c = clip_of(p, clip); c.get("own", {}).pop(id, None)
    if not c.get("own"): c.pop("own", None)
    return {}

@op
def delete_element(p, id):
    e = el_of(p, id); p["elements"].remove(e)
    for c in p["clips"]:
        for k in ("segs", "own"):
            c.get(k, {}).pop(id, None)
            if k in c and not c[k]: del c[k]
    for q in p["cues"]:
        if q.get("sid") == id: del q["sid"]                       # репліки спікера — першому
    return dict(left=len(p["elements"]))

@op
def move_element(p, id, index):
    """Порядок шарів: 0 — найнижчий, -1 — найвищий. Ефект діє на все, що нижче нього."""
    e = el_of(p, id); p["elements"].remove(e); insert(p, e, index); return dict(order=[x["id"] for x in p["elements"]])

@op
def show_in_clip(p, id, clip, segs=None):
    """Коли видно елемент у кліпі: segs — [[з, до]] від початку готового кліпу (до 0 — до кінця); [] — сховати; None — як усюди."""
    el_of(p, id); c = clip_of(p, clip)
    if segs is None:
        c.get("segs", {}).pop(id, None)
        if "segs" in c and not c["segs"]: del c["segs"]
    else: c.setdefault("segs", {})[id] = [[round(float(a or 0), 3), round(float(b or 0), 3)] for a, b in segs]
    return {}

@op
def add_sound(p, clip, path, at=0, vol=1, name=""):
    """Звук у кліп з секунди at готового кліпу, на всю свою довжину; звук починається з початку файлу."""
    c = clip_of(p, clip); at = float(at)
    e = make_el(p, dict(type="music", fin=0, fout=0), dict(path=path, vol=float(vol), name=name or Path(path).stem, off=-at, solo=True))
    p["elements"].append(e); tile(c, e["id"], at, e["dur"]); return dict(id=e["id"], len=round(e["dur"], 2))

@op
def add_sticker(p, clip, code, at=0, length=2.5, w=300, x=CENTER, y=None, anim="pop"):
    """Анімоване емодзі (код з emoji_search) у кліп: з at на length с."""
    c = clip_of(p, clip)
    e = make_el(p, dict(type="image", path=emoji(code), w=int(w), anim=anim), dict(x=x, y=round(canvas(p)[1] * .38) if y is None else y, solo=True))
    p["elements"].append(e); tile(c, e["id"], float(at), float(length)); return dict(id=e["id"], rect=rect(e, p))

@op
def add_speaker(p, name=""):
    """Ще один спікер — свій елемент «Субтитри» (свій колір і місце)."""
    return dict(id=add_speaker_el(p, name)["id"])

# ── репліки: номер — з 1 за часом ──
def cue_of(p, n):
    sort_cues(p)
    if not 1 <= int(n) <= len(p["cues"]): raise ValueError(f"Немає репліки #{n} (є {len(p['cues'])})")
    return p["cues"][int(n) - 1]

def word_times(q):
    """Час кожного слова репліки: свій (k) або рівномірно."""
    n = len(q["text"].split())
    return q["k"] if len(q.get("k") or []) == n else [q["a"] + i * (q["b"] - q["a"]) / n for i in range(n)]

def word_fmt(q):
    n = len(q["text"].split()); return q["fmt"] if len(q.get("fmt") or []) == n else [None] * n

def retext(q, text, video, realign_words, warnings):
    """Новий текст репліки. Час слів — за звуком (realign_words), інакше лишається, якщо слів стільки ж; форматування — так само."""
    same = len(text.split()) == len(q["text"].split()); q["text"] = text
    if realign_words and text:
        try: q["k"] = realign(video, float(q["a"]), float(q["b"]), text, CFG.get("stt_lang", "")); same = True
        except Exception as e: warnings.append(f"час слів «{text[:30]}»: {e}")
    if not same: q.pop("k", None); q.pop("fmt", None)

@op
def edit_cues(p, changes=(), add=(), realign=True):
    """Пакет правок реплік. changes: [{n, text?, a?, b?, speaker?, delete?, words?: {номер слова з 0: формат}, style?}];
    add: [{a, b, text, speaker?}]. Номери n — як були до цього виклику."""
    sort_cues(p); orig, gone, warn = list(p["cues"]), [], []
    for ch in changes:
        if not 1 <= int(ch["n"]) <= len(orig): raise ValueError(f"Немає репліки #{ch['n']}")
        q = orig[int(ch["n"]) - 1]
        if ch.get("delete"): gone.append(q); continue
        q["a"], q["b"] = round(float(ch.get("a", q["a"])), 3), round(float(ch.get("b", q["b"])), 3)
        if q["b"] <= q["a"]: raise ValueError(f"Репліка #{ch['n']}: кінець раніше за початок")
        if q.get("k"): q["k"] = [min(max(t, q["a"]), q["b"]) for t in q["k"]]
        if "speaker" in ch: q["sid"] = speaker_id(p, ch["speaker"])
        if "text" in ch and ch["text"] != q["text"]: retext(q, " ".join(str(ch["text"]).split()), p["video"], realign, warn)
        if ch.get("words"):
            f = word_fmt(q)
            for i, v in ch["words"].items():
                if 0 <= int(i) < len(f): f[int(i)] = {**(f[int(i)] or {}), **v} if v else None
            q["fmt"] = f
            if not any(f): del q["fmt"]
        if "style" in ch:
            if ch["style"]: q["own"] = {**q.get("own", {}), **ch["style"]}
            else: q.pop("own", None)
    p["cues"] = [q for q in p["cues"] if all(q is not g for g in gone)]
    for x in add:
        q = dict(a=round(float(x["a"]), 3), b=round(float(x["b"]), 3), text="", sid=speaker_id(p, x["speaker"]) if "speaker" in x else ensure_subs(p)["id"])
        retext(q, " ".join(str(x["text"]).split()), p["video"], realign, warn); p["cues"].append(q)
    sort_cues(p); return dict(cues=len(p["cues"]), warnings=warn)

@op
def replace_text(p, find, replace, regex=False, case=False, a=None, b=None, realign=True):
    """Знайти й замінити в репліках (усіх чи в [a, b]): імена, терміни, повторювані помилки розпізнавання.
    Час слів перераховується, лише коли змінилась кількість слів (realign=False — ніколи)."""
    pat, warn, hit = re.compile(find if regex else re.escape(find), 0 if case else re.I), [], 0
    for q in p["cues"]:
        if a is not None and not (q["b"] > float(a) and q["a"] < float(1e12 if b is None else b)): continue
        t = " ".join(pat.sub(replace, q["text"]).split())
        if t != q["text"]: hit += 1; retext(q, t, p["video"], realign and len(t.split()) != len(q["text"].split()), warn)
    p["cues"] = [q for q in p["cues"] if q["text"]]
    return dict(changed=hit, warnings=warn)

@op
def split_cue(p, n, word):
    """Розрізати репліку перед словом word (з 0): друга частина починається з часу цього слова."""
    q = cue_of(p, n); ws, k, f, w = q["text"].split(), word_times(q), word_fmt(q), int(word)
    if not 0 < w < len(ws): raise ValueError("Слово для розрізу — від 1 до кількості слів − 1")
    r = dict(q, a=k[w], text=" ".join(ws[w:]), k=k[w:], fmt=f[w:]); q.update(b=k[w], text=" ".join(ws[:w]), k=k[:w], fmt=f[:w])
    for x in (q, r):
        if not any(x["fmt"]): del x["fmt"]
    p["cues"].append(r); sort_cues(p); return dict(cues=len(p["cues"]))

@op
def merge_cues(p, n, count=2):
    """Злити count реплік від #n в одну."""
    cue_of(p, n); qs = p["cues"][int(n) - 1:int(n) - 1 + int(count)]
    if len(qs) < 2: raise ValueError("Нема чого зливати")
    k, f = [t for q in qs for t in word_times(q)], [x for q in qs for x in word_fmt(q)]
    qs[0].update(b=qs[-1]["b"], text=" ".join(q["text"] for q in qs), k=k, **({"fmt": f} if any(f) else {}))
    p["cues"] = [q for q in p["cues"] if all(q is not x for x in qs[1:])]; return dict(cues=len(p["cues"]))

def apply(p, ops):
    """Операції по черзі над словником проєкту; помилка — ValueError з номером операції (проєкт тоді не записують)."""
    out = []
    for i, o in enumerate(ops, 1):
        args = {k: v for k, v in o.items() if k != "op"}
        if o.get("op") not in OPS: raise ValueError(f"Невідома операція {o.get('op')!r}. Є: {', '.join(sorted(OPS))}")
        try: out.append(dict(op=o["op"], **OPS[o["op"]](p, **args)))
        except (TypeError, ValueError, KeyError) as e: raise ValueError(f"Операція {i} ({o['op']}): {e} — нічого не змінено") from e
    sort_clips(p); sort_cues(p); return out

# ── результати довгих операцій — у проєкт (інтерфейс і агент однаково) ──
def merge_moments(p, r, replace=True):
    """Знайдені моменти: крива активності й область; нові кліпи замінюють незаблоковані кліпи області
    (replace=False — лише додаються там, де кліпів ще немає). Нічого не знайшли — старі лишаються."""
    p["region"] = r["region"]; p["scan"] = dict(region=r["region"], step=r["step"], curve=r["curve"])
    if not r["clips"]: return
    ra, rb = r["region"]; outside = lambda c: c["b"] <= ra or c["a"] >= rb
    old = [c for c in p["clips"] if outside(c) or c.get("lock") or not replace]
    new = [dict(c, on=True) for c in r["clips"] if not any(c["a"] < o["b"] and c["b"] > o["a"] for o in old if not outside(o))]
    p["clips"] = old + new; sort_clips(p)

def merge_subs(p, r, spans):
    """Розпізнані репліки замінюють старі у відрізках spans. Кілька доріжок — кожна свій спікер (бракує — додаємо)."""
    first = ensure_subs(p)
    if r["tracks"] > 1:
        if not first.get("name"): first["name"] = "Доріжка 1"
        while len(subs_els(p)) < r["tracks"]: add_speaker_el(p, f"Доріжка {len(subs_els(p)) + 1}")
    own = subs_els(p)
    for q in r["cues"]:
        sp = q.pop("sp", 0)
        if sp < len(own): q["sid"] = own[sp]["id"]
    inside = lambda q: any(q["a"] < b and q["b"] > a for a, b in spans)
    p["cues"] = [q for q in p["cues"] if not inside(q)] + r["cues"]; sort_cues(p)
