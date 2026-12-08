"""Маршрути ШІ-агента (MCP-сервер — recut/mcp.py): огляд проєкту, правки пакетом, кадри, довгі операції у фоні.
Уся робота — у своїх модулях (model, frames, signals, copies, render); тут — лише подання для агента й маршрути.
Правки агента пишуться як «claude»: вікно програми підхоплює їх за ревізією проєкту й показує, що зроблено."""
import time
from datetime import datetime
from pathlib import Path
from . import copies, frames, library, model, signals
from .analysis import analyze
from .camera import detect_cam
from .core import CFG, DATA, HttpError, is_url, PICKED, save_cfg, TASK, WINDOW
from .media import probe
from .projects import edit_project, load_project, new_project, projects, update_project
from .publishing import BUFFER, project_of_file, publish_batch, same_path, save_post
from .render import OWN_KEEP, render_now
from .routes import get, post, ROUTES
from .stt import subtitles, transcript

CLAUDE = "claude"
truthy = lambda v: str(v).lower() in ("1", "true", "yes")

# ── подання проєкту для агента ──
def overview(pid, brief=False):
    p = load_project(pid); model.sort_clips(p); model.sort_cues(p)
    clip = lambda n, c: dict(n=n, a=c["a"], b=c["b"], len=round(model.net(c), 2), on=c.get("on", True),
                             **{k: c[k] for k in ("lock", "cut", "hook", "loop", "why", "score", "g", "gi") if c.get(k) not in (None, [], "")},
                             **({"shown": c["segs"]} if c.get("segs") else {}),
                             **({"own": {i: {k: v for k, v in o.items() if k not in OWN_KEEP and not k.startswith("_")} for i, o in c["own"].items()}} if c.get("own") else {}))
    el = lambda i, e: dict(layer=i, **({"id": e["id"], "type": e["type"]} if brief else e), rect=model.rect(e, p))
    sw, sh, dur, na = model.source(p)
    return dict(id=p["id"], name=p["name"], video=p["video"], source=dict(w=sw, h=sh, dur=dur, tracks=na), copies=copies.status(p["video"]),
                canvas=list(model.canvas(p)), region=p.get("region"), clips=[clip(n, c) for n, c in enumerate(p["clips"], 1)],
                elements=[el(i, e) for i, e in enumerate(p["elements"])],
                speakers=[dict(n=i, id=e["id"], name=e.get("name") or f"Спікер {i}") for i, e in enumerate(model.subs_els(p), 1)],
                cues=dict(count=len(p["cues"]), first=p["cues"][0]["a"] if p["cues"] else None, last=p["cues"][-1]["b"] if p["cues"] else None),
                shorts=[dict(path=f["path"], a=f["a"], b=f["b"], len=f["len"], exists=f["exists"], title=f["post"].get("title", "")) for f in shorts_of(p)],
                settings={k: CFG.get(k) for k in ("n_clips", "min_len", "max_len", "stt", "stt_lang", "sub_words", "encoder", "quality")})

def shorts_of(p):
    """Усі готові шорти проєкту (новіші — першими): файл, відрізок джерела [a, b], пост (назва, опис, хештеги, стан у Buffer)
    і що в шорті кажуть — репліки субтитрів у [a, b] (для склейки — від першого до останнього кліпу)."""
    model.sort_cues(p); out = []
    for r in p["renders"]:
        for f in r["files"]:
            a, b = f.get("a"), f.get("b")
            said = " ".join(q["text"] for q in p["cues"] if a is not None and q["b"] > a and q["a"] < b)
            out.append(dict(project=p["id"], project_name=p["name"], path=f["path"], rendered=datetime.fromtimestamp(r["date"]).isoformat(" ", "minutes"), folder=r["out"], a=a, b=b,
                            len=round(f.get("len", 0), 1), exists=Path(f["path"]).is_file(), thumb=f.get("thumb"), post=f.get("post", {}),
                            **({"said": said[:2000]} if said else {})))
    return out

def cue_list(pid, a=None, b=None, clip=None, words=False):
    p = load_project(pid); model.sort_cues(p); ss = model.subs_els(p)
    names = {e["id"]: e.get("name") or f"Спікер {i}" for i, e in enumerate(ss, 1)}; first = ss[0]["id"] if ss else None
    if clip is not None: c = model.clip_of(p, clip); a, b = c["a"], c["b"]
    inside = lambda q: a is None or (q["b"] > float(a) and q["a"] < float(1e12 if b is None else b))
    return [dict(n=i, a=q["a"], b=q["b"], text=q["text"], speaker=names.get(q.get("sid") or first, ""),
                 **{k: q[src] for k, src in (("fmt", "fmt"), ("style", "own")) if q.get(src)}, **({"k": [round(t, 2) for t in q["k"]]} if words and q.get("k") else {}))
            for i, q in enumerate(p["cues"], 1) if inside(q)]

# ── довгі операції: кожна — функція (параметри) → результат; іде у фоні через TASK.spawn, агент чекає до wait с ──
def job_moments(d):
    p = load_project(d["id"]); r = analyze(p["video"], d.get("region") or p.get("region"), True, CFG.get("stt_lang", ""))
    update_project(d["id"], lambda p: model.merge_moments(p, r, d.get("replace", True)), CLAUDE, f"знайдено моментів: {len(r['clips'])}")
    return overview(d["id"], True)["clips"]

def job_subtitles(d):
    p = load_project(d["id"])
    spans = ([[model.clip_of(p, n)["a"], model.clip_of(p, n)["b"]] for n in d["clips"]] if d.get("clips") else d.get("spans")
             or [p.get("region") or [0, min(model.source(p)[2], 1800)]])
    r = subtitles(p["video"], spans, CFG.get("stt_lang", ""), d.get("words") or CFG.get("sub_words", 3))
    update_project(d["id"], lambda p: model.merge_subs(p, r, spans), CLAUDE, f"субтитри: {len(r['cues'])} реплік")
    return dict(cues=len(r["cues"]), speakers=r["tracks"], list=cue_list(d["id"], min(a for a, _ in spans), max(b for _, b in spans)))

def job_transcript(d):
    p = load_project(d["id"]); dur = model.source(p)[2]; a, b = max(0.0, float(d.get("a") or 0)), min(float(d.get("b") or dur), dur)
    ws, segs = transcript(p["video"], a, b, CFG.get("stt_lang", ""))
    return dict(a=a, b=b, lines=[f"[{x[1]:.1f}-{x[2]:.1f}] {x[0]}" for x in segs], **({"words": [[w[0], round(w[1], 2), round(w[2], 2)] for w in ws]} if d.get("words") else {}))

def job_detect_cam(d):
    dur = model.source(load_project(d["id"]))[2]
    shots = [f"data:image/jpeg;base64,{frames.source_frames(d['id'], [t], 640)['img']}" for t in d.get("times") or [dur * k / 9 for k in range(1, 9)]]
    return dict(src=detect_cam(shots))

video_of = lambda d: load_project(d["id"])["video"]
JOBS = {
    "moments": job_moments, "subtitles": job_subtitles, "transcript": job_transcript, "detect_cam": job_detect_cam,
    "render": lambda d: render_now(d["id"], d.get("clips"), d.get("out")),
    "publish": lambda d: publish_batch(d["id"], d["plan"], d.get("privacy", "public"), int(d.get("limit") or 0)),
    "copy": lambda d: dict(path=copies.fetch_copy(video_of(d), d.get("kind") or "audio")),
    "audio_profile": lambda d: signals.audio_profile(video_of(d), d.get("a", 0), d.get("b", 1e12), float(d.get("step") or 1)),
    "video_profile": lambda d: signals.video_profile(video_of(d), d.get("a", 0), d.get("b", 1e12), float(d.get("step") or 1)),
    "sound_pack": lambda d: [dict(name=s["name"], path=s["path"]) for s in library.sound_pack(d["pack"])],
}

# ── маршрути ──
@get("/api/agent/overview")
def agent_overview(q): return overview(q["id"], truthy(q.get("brief")))

@post("/api/agent/op")
def agent_op(d):
    try: return dict(results=edit_project(d["id"], lambda p: model.apply(p, d["ops"]), CLAUDE, d.get("note") or ", ".join(o.get("op", "") for o in d["ops"])))
    except ValueError as e: raise HttpError(400, str(e))

@post("/api/agent/cues")
def agent_cues(d): return cue_list(d["id"], d.get("a"), d.get("b"), d.get("clip"), d.get("words", False))

@post("/api/agent/frames")
def agent_frames(d): return frames.source_frames(d["id"], d["times"], d.get("w", 640), d.get("grid", False), d.get("cols", 3))

@post("/api/agent/preview")
def agent_preview(d): return frames.shorts_frames(d["id"], d["clip"], d["times"], d.get("w", 432), d.get("cols", 3))

@post("/api/agent/job")
def agent_job(d):
    if d.get("kind") not in JOBS: raise HttpError(400, f"Невідома операція {d.get('kind')!r}. Є: {', '.join(JOBS)}")
    return TASK.view(TASK.spawn(d["kind"], lambda: JOBS[d["kind"]](d)), d.get("wait", 50))

@post("/api/agent/wait")
def agent_wait(d): return TASK.view(d["job"], d.get("wait", 50))

@post("/api/agent/cancel")
def agent_cancel(d): TASK.cancel(d["job"]); return TASK.view(d["job"], 3)

@post("/api/agent/focus")
def agent_focus(d):
    """Зробити проєкт поточним: вікно програми відкриє його."""
    p = load_project(d["id"]); CFG["project"] = d["id"]; save_cfg(); copies.prefetch(p["video"]); return overview(d["id"], True)

@post("/api/agent/create")
def agent_create(d):
    """Новий проєкт з відео (файл на диску чи запис Twitch; відоме відео — той самий проєкт) зі стартовим набором елементів."""
    v = str(d["video"]).strip()
    if not is_url(v):
        if not Path(v).is_file(): raise HttpError(400, f"Файлу немає: {v}")
        PICKED.add(v)
    pid = next((p["id"] for p in projects() if p["video"] == v), None)
    if not pid:
        probe(v); pid = new_project(video=v, name=d.get("name") or (v.rstrip("/").rsplit("/", 1)[-1] if is_url(v) else Path(v).stem))["id"]
        update_project(pid, model.starter, CLAUDE, "новий проєкт")
    return agent_focus(dict(id=pid)) if d.get("open", True) else overview(pid, True)

@get("/api/agent/projects")
def agent_projects(q):
    return [dict(id=p["id"], name=p["name"], video=p["video"], clips=len(p["clips"]), cues=len(p["cues"]), renders=sum(len(r["files"]) for r in p["renders"]))
            for p in projects()]

@get("/api/agent/emoji")
def agent_emoji(q):
    words = q.get("q", "").lower().split()
    hits = [e for e in library.emoji_list() if all(w in f"{e['t']} {e['g']}".lower() for w in words)]
    return [dict(code=e["c"], tags=e["t"][:80], group=e["g"]) for e in hits[:int(q.get("limit", 40))]]

@get("/api/agent/media")
def agent_media(q): return copies.status(load_project(q["id"])["video"])

@get("/api/agent/buffer")
def agent_buffer(q): return dict(connected=True, channels=BUFFER.channels(), queue=BUFFER.scheduled()) if BUFFER.key else dict(connected=False)

@post("/api/agent/post")
def agent_post(d):
    """Назва, опис і хештеги готового шорту; проєкт — за файлом, якщо id не дано."""
    pid = d.get("id") or project_of_file(d["path"])
    save_post(pid, d["path"], {k: d[k] for k in ("title", "description", "hashtags") if k in d}, CLAUDE)
    return next(f for f in shorts_of(load_project(pid)) if same_path(f["path"], d["path"]))

@get("/api/agent/shorts")
def agent_shorts(q):
    """Готові шорти проєкту id або всіх проєктів."""
    return shorts_of(load_project(q["id"])) if q.get("id") else [f for p in projects() for f in shorts_of(p)]

@post("/api/agent/file_frames")
def agent_file_frames(d): return frames.file_frames(d["path"], d.get("times"), d.get("w", 432), d.get("cols", 3))

@get("/api/agent/window")
def agent_window(q):
    """Що зараз у відкритих вікнах програми: екран, проєкт, вибраний кліп (номер як у get_project), репліка, елемент, позиція програвача."""
    out = []
    for w in WINDOW.values():
        if time.time() - w["seen"] > 5: continue
        v = {k: w.get(k) for k in ("screen", "project", "element", "time", "region", "playing", "mode")}
        if w.get("project"):
            try: p = load_project(w["project"])
            except Exception: p = None
            if p:
                model.sort_clips(p); model.sort_cues(p); v["project_name"] = p["name"]
                at = lambda xs, o: next((i for i, x in enumerate(xs, 1) if o and abs(x["a"] - o["a"]) < 1e-3 and abs(x["b"] - o["b"]) < 1e-3), None)
                v["clip"] = at(p["clips"], w.get("clip")); v["cue"] = at(p["cues"], w.get("cue"))
                v["selected_clips"] = [n for n in (at(p["clips"], c) for c in w.get("lasso_clips") or []) if n]
                v["selected_cues"] = [n for n in (at(p["cues"], c) for c in w.get("lasso_cues") or []) if n]
        out.append(v)
    return dict(windows=out) if out else dict(windows=[], note="Вікно програми не відкрите (або програма працює без вікна)")

@get("/api/agent/log")
def agent_log(q):
    """Останні рядки журналу програми (помилки сервера й сторінки)."""
    f = DATA / "log.txt"
    return dict(lines=f.read_text("utf-8", "replace").splitlines()[-int(q.get("lines", 200)):] if f.is_file() else [])

@get("/api/agent/presets")
def agent_presets(q): return [dict(i, group=g["group"]) for g in model.CATALOG for i in g["items"]]

@get("/api/agent/routes")
def agent_routes(q):
    """Усі маршрути програми з першим рядком опису."""
    return [dict(method=m, path=p, doc=(fn.__doc__ or "").strip().split("\n")[0]) for (m, p), fn in sorted(ROUTES.items(), key=lambda x: x[0][1])]
