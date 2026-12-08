"""Маршрути ШІ-агента (MCP-сервер — recut/mcp.py): огляд проєкту, правки пакетом, кадри, довгі операції у фоні.
Уся робота — у своїх модулях (model, frames, signals, copies, render); тут — лише подання для агента й маршрути.
Правки агента пишуться як «claude»: вікно програми підхоплює їх за ревізією проєкту й показує, що зроблено."""
from pathlib import Path
from . import copies, frames, library, model, signals
from .analysis import analyze
from .camera import detect_cam
from .core import CFG, HttpError, is_url, PICKED, save_cfg, TASK
from .media import probe
from .projects import edit_project, load_project, new_project, projects, update_project
from .publishing import BUFFER, publish_batch, save_post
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
                renders=[dict(date=r["date"], out=r["out"], files=[dict(path=f["path"], len=round(f.get("len", 0), 1), exists=Path(f["path"]).is_file(),
                         post={k: v for k, v in f.get("post", {}).items() if k in ("title", "description", "hashtags", "buffer")}) for f in r["files"]])
                         for r in p["renders"][:5]],
                settings={k: CFG.get(k) for k in ("n_clips", "min_len", "max_len", "stt", "stt_lang", "sub_words", "encoder", "quality")})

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
def agent_post(d): save_post(d["id"], d["path"], {k: d[k] for k in ("title", "description", "hashtags") if k in d}); return {}

@get("/api/agent/routes")
def agent_routes(q):
    """Усі маршрути програми з першим рядком опису."""
    return [dict(method=m, path=p, doc=(fn.__doc__ or "").strip().split("\n")[0]) for (m, p), fn in sorted(ROUTES.items(), key=lambda x: x[0][1])]
