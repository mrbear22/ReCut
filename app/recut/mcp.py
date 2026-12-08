"""MCP-сервер ReCut (stdio): Claude керує програмою — проєкти, пошук моментів, звук і транскрипт, монтаж, дизайн кадру, ефекти й звуки,
субтитри, рендер і публікація. Сам нічого не рахує: говорить з запущеною програмою через її HTTP API (127.0.0.1), а не запущену — запускає.
Вікно програми бачить кожну правку одразу. Лише стандартна бібліотека: працює і в зібраній програмі (runtime\\python.exe app\\shorts.py --mcp)."""
import json, os, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent                      # тека app (так само, як у core.py, але без його побічних дій)
PACKAGED = (HERE.parent / "runtime").is_dir()
ROOT = HERE.parent if PACKAGED else HERE
DATA = Path(os.environ["RECUT_DATA"]) if os.environ.get("RECUT_DATA") else ROOT / "data"
PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

def port():
    try: return int(json.loads((DATA / "settings.json").read_text("utf-8")).get("port", 8765))
    except Exception: return 8765

BASE = lambda: f"http://127.0.0.1:{port()}"

class AppError(Exception): pass

def http(method, path, args=None, timeout=60):
    """Запит до програми: GET — аргументи в рядку запиту, POST — JSON. Помилка програми — AppError з її текстом."""
    args = {k: v for k, v in (args or {}).items() if v is not None}
    url = BASE() + path + ("?" + urllib.parse.urlencode(args) if method == "GET" and args else "")
    req = urllib.request.Request(url, data=json.dumps(args).encode() if method == "POST" else None, headers={"Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: out = json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try: out = json.loads(e.read())
        except ValueError: raise AppError(f"HTTP {e.code}")
    if isinstance(out, dict) and out.get("error"): raise AppError(out["error"])
    if isinstance(out, dict) and out.get("aborted"): raise AppError("скасовано")
    return out

_start_lock = threading.Lock()

def alive():
    try: http("GET", "/api/version", timeout=3); return True
    except (OSError, AppError, ValueError): return False

def ensure_app():
    """Програма не запущена — запускаємо (з вікном, щоб людина бачила роботу; RECUT_MCP_HEADLESS=1 — без вікна) і чекаємо її."""
    if alive(): return
    with _start_lock:
        if alive(): return
        py = HERE.parent / "runtime" / "pythonw.exe" if PACKAGED else Path(sys.executable)
        args = [str(py), str(HERE / "shorts.py")] + (["--no-window"] if os.environ.get("RECUT_MCP_HEADLESS") else [])
        flags = 0x00000008 | 0x00000200 | 0x08000000 if os.name == "nt" else 0   # DETACHED, NEW_GROUP, NO_WINDOW: програма живе далі й без MCP
        subprocess.Popen(args, cwd=str(HERE), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags,
                         close_fds=True, start_new_session=os.name != "nt")
        for _ in range(240):
            if alive(): return
            time.sleep(.5)
        raise AppError("ReCut не запустився за 2 хвилини")

def call(method, path, args=None, timeout=60):
    ensure_app(); return http(method, path, args, timeout)

GUIDE = """# ReCut для Claude — як робити класні шорти

## Порядок роботи
1. `list_projects` / `create_project` (файл на диску або посилання twitch.tv/videos/…) → `open_project` (вікно програми покаже його).
   `get_project` — повний стан: кліпи, елементи з прямокутниками на полотні, спікери, рендери, налаштування.
   `window_state` — що людина зараз бачить і вибрала у вікні («цей кліп», «тут»). `presets` — усі заготовки елементів з їхніми полями.
2. **Розібратись у записі самому** (не покладайся лише на `find_moments` — він примітивний, за гучністю й рухом):
   - `transcript` — що кажуть, з часом (уся область або весь запис; кешується). `words: true` — час кожного слова (для точних вирізів).
   - `audio_profile` — гучність по секундах, яскравість звуку (крик, сміх), тиша, сплески відносно звичайного рівня.
   - `video_profile` — рух, яскравість, зміни сцени. `frames` — подивитись кадри (кілька моментів одразу — сіткою).
   - Twitch: звук усього запису качається сам при відкритті (`media_status`); `download_video` — копія в низькій якості для швидкого огляду кадрів.
3. Кліпи: `edit` з `add_clip` (секунди джерела). Добрий шорт 15–60 с: починається з хука (найсильніша фраза/реакція в перші 1–2 с),
   без розгону, кінець одразу після панчлайну/реакції. Нудне всередині — `cut` (паузи > 0.6 с, «еее», повтори, мертвий ефір; тиша — з audio_profile).
   `set_hook` — повторити найсмачніший шматок на самому початку; `set_loop` — шорт починається з середини, повтор без стику.
4. Дизайн кадру (полотно зазвичай 1080×1920): `frames` з `grid: true` → рамки кадрування src=[x, y, w, h] у частках кадру джерела.
   Типово: вебка згори на всю ширину (`cam`, src — рамка камери; `detect_cam` знайде), гра/основне відео під нею (`video`). Фон — `bg` (розмите відео).
5. Ефекти: `fx` діє на все під ним (порядок шарів — `move_element`). Мемний призум: `add_element` preset `fx`, props {kind: "zoom", ease: "cut"|"smooth",
   src: [рамка на кадрі джерела — обличчя/деталь]}, clips: [n], segs: [[з, до]] — 0.4–1.5 с на реакції; разом з `shake` і звуком — смішно.
   Також `flash` (спалах на склейці), `bw`, `blur`, `fried` (deep-fried мем). Звуки: `sound_packs` → `sound_pack` → `edit` add_sound. Емодзі: `emoji_search` → add_sticker.
   Музика: add_element preset `music` з props {path, vol: 0.15–0.3} — під голос тихо.
6. Підписи: `text` (хук згори, preset `hook`), `chat`, `stream` / `card` (плашки), `social` (нік). Їх видно в усіх кліпах; лише в деяких — `clips` + `segs`,
   а свої налаштування в одному кліпі (інший текст хука на кожен кліп!) — `set_element` з `clip`.
7. Субтитри: `make_subtitles` (clips: [n…] — лише кліпи, швидше), далі `list_cues` і виправ помилки: імена, терміни, пунктуація, розбиття
   (`edit_cues`, `replace_text`, `split_cue`, `merge_cues`). Час слів після правки тексту підганяється до звуку сам.
   Ключові слова — кольором: edit_cues words {індекс: {c: "#ffcc33"}} (також b, i, u, s — масштаб).
8. **Перевір перед рендером**: `preview` — справжні кадри готового шорту (кілька моментів сіткою). Дивись: чи не перекрито обличчя, чи читається текст,
   чи субтитри не налазять на інтерфейс TikTok. Виправ і глянь ще раз.
9. `render` (clips — лише деякі; out — тека, типово renders\\<проєкт>) → `set_post` (назва, опис, хештеги кожному файлу).
   → `buffer_status` → `publish` лише після явної згоди користувача (це публікація на його канали).
   Описи до вже готових відео: `list_shorts` (said — що кажуть, a/b — звідки), за потреби `transcript` на [a, b] і `video_frames` самого файлу.

## Координати й час
- Полотно: пікселі, (0,0) — лівий верхній кут. x: "center" — по центру. rect у get_project — [x, y, w, h] на полотні.
- Безпечна зона TikTok/Shorts/Reels: не клади важливе в нижні ~380 px (опис, кнопки), праві ~140 px (лайки), верхні ~150 px.
  Субтитри — y ≈ 1150–1400, ширина 860–940, розмір 70–96. Хук-текст — y ≈ 200–420.
- Кліп: a, b, cut, hook, loop — секунди ДЖЕРЕЛА. Частини показу елементів (segs, at у add_sound/add_sticker) і `preview` times — секунди ГОТОВОГО
  кліпу (від його початку, без вирізаного). [з, 0] — до кінця кліпу; [[0, 0]] — увесь кліп.
- Кліпи нумеруються з 1 за часом початку; номери зсуваються після додавання/видалення — бери їх з відповіді чи `get_project`.
  Репліки — так само з 1 за часом. В одному виклику `edit` операції йдуть по черзі над тим самим станом; проєкт пишеться раз (одна дія Ctrl+Z у програмі).
- Довгі операції (transcript, find_moments, make_subtitles, render, publish, download_audio, download_video) чекають до `wait` с; не встигли — повертають job, далі `wait_job`.

## Елементи (props)
- video / cam: src [x,y,w,h] частки кадру джерела, x, y, w (ширина на полотні; висота — за пропорцією рамки), shape rect|round|circle, radius, bw (рамка, px), border, vol (лише video, 1 = 100%).
- text: text, font, size, color, stroke, bgOn, bg, anim none|fade|pop|slide. chat: name, nameColor, text, font, s (масштаб).
- stream: logo, channel, title, category, badge, font, s. card: preview, logo, title, channel, font, s. social: net (tiktok, youtube, instagram, telegram, twitch, discord, kick, x, …), handle, style dark|brand|clean, size.
- image: path (PNG/GIF), w. progress: color, h, pos top|bottom. bg: style blur|color, blur, dim (0–0.8), color.
- fx: kind zoom|shake|bw|blur|fried|flash, ease cut|smooth (zoom), src (рамка zoom), amp (shake), blur.
- music: path, vol, fin, fout (с), off (зсув треку). subs (спікер): name, font, size, color, karaoke, hl (колір підсвітки), upper, outline, stroke, anim, x, y, w.
- Усі: on, from/to (с від початку кліпу; 0/0 — увесь кліп), anim. Шрифти — `fonts`.
"""

INSTRUCTIONS = ("ReCut — редактор вертикальних шортів зі стрімів. Перед роботою виклич `guide` (порядок роботи, координати, безпечні зони, поля елементів). "
                "Аналізуй запис сам: transcript + audio_profile + frames/video_profile. Перевіряй дизайн через preview до рендеру. "
                "Публікуй лише з явної згоди користувача.")

# ── інструменти: таблиця даних. route — «МЕТОД /шлях» програми (аргументи інструмента йдуть туди як є); job — довга операція
#    (POST /api/agent/job з kind і fixed, чекає до wait с); image — відповідь містить кадр. Без route і job — LOCAL ──
STR, NUM, INT, BOOL, OBJ = dict(type="string"), dict(type="number"), dict(type="integer"), dict(type="boolean"), dict(type="object")
ARR = lambda it: dict(type="array", items=it)
D = lambda s, d: dict(s, description=d)
ONE_OF = lambda *v: dict(type="string", enum=list(v))
PID = D(STR, "id проєкту (10 символів)")
WAIT = D(NUM, "скільки секунд чекати результату (до 110; типово 50); не встигло — повертається job для wait_job")

def schema(required=(), **props): return dict(type="object", properties=props, required=list(required))

def T(name, doc, args=None, route=None, job=None, fixed=None, image=False, timeout=60):
    return dict(name=name, doc=doc, schema=args or schema(), route=route, job=job, fixed=fixed or {}, image=image, timeout=timeout)

EDIT_DOC = """Правки монтажу пакетом: ops — список {op: назва, ...аргументи}; виконуються по черзі, проєкт пишеться раз (вікно програми оновлюється одразу).
Помилка в будь-якій — не змінюється нічого. Операції:
- set_project {name?, region?: [a,b], canvas_size?: [w,h]}
- add_clip {a, b, why?, on?} · set_clip {clip, a?, b?, on?, lock?, why?} · delete_clips {clips: [n]}
- cut {clip, a, b} — вирізати [a,b] (секунди джерела) · uncut {clip, a?, b?} — повернути (без a — усе)
- set_hook {clip, a?, b?} — шматок джерела повториться на початку (без a — прибрати) · set_loop {clip, t?}
- group_clips {clips: [n у порядку]} — один шорт зі склейки · ungroup_clip {clip}
- add_element {preset? (stream, chat, social, hook, caption, subs, card, image, progress, bg, cam, fx, video, music) | type?, props?, clips?: [n], segs?: [[з,до]], index?}
  — з clips: лише в цих кліпах (на час segs від початку готового кліпу), інакше — в усіх
- set_element {id, props, clip?} — з clip: лише в цьому кліпі (свій текст хука, своя рамка); null у props — прибрати поле · reset_element_in_clip {id, clip}
- delete_element {id} · move_element {id, index} (0 — найнижчий, -1 — найвищий)
- show_in_clip {id, clip, segs} — коли видно в кліпі ([] — сховати, null — як усюди)
- add_sound {clip, path, at?, vol?, name?} · add_sticker {clip, code, at?, length?, w?, x?, y?, anim?} · add_speaker {name?}
- edit_cues {changes?: [{n, text?, a?, b?, speaker?, delete?, words?: {"індекс слова": {c?, b?, i?, u?, s?}}, style?: {color?, size?, y?, …}}], add?: [{a, b, text, speaker?}], realign?}
- replace_text {find, replace, regex?, case?, a?, b?} · split_cue {n, word} · merge_cues {n, count?}
Проєкт тим часом змінила людина в тих самих частинах — відмова «Проєкт змінився»: перечитай get_project і повтори."""

TOOLS = [
    T("guide", "Як працювати з ReCut: порядок роботи над шортами, координати й час, безпечні зони, усі поля елементів. Прочитай на початку."),
    # проєкти
    T("list_projects", "Проєкти (останні — першими): id, назва, відео, скільки кліпів, реплік, шортів.", route="GET /api/agent/projects"),
    T("create_project", "Новий проєкт з відео: шлях до файлу або посилання twitch.tv/videos/… (вже відоме відео — той самий проєкт) зі стартовим набором елементів. Відкриває його у вікні.",
      schema(["video"], video=STR, name=STR, open=BOOL), "POST /api/agent/create", timeout=180),
    T("open_project", "Відкрити проєкт у вікні програми (людина бачитиме монтаж наживо).", schema(["id"], id=PID), "POST /api/agent/focus"),
    T("delete_project", "Видалити проєкт назавжди (відео й готові шорти на диску лишаються). Лише якщо користувач прямо попросив.", schema(["id"], id=PID), "POST /api/project/delete"),
    T("get_project", "Повний стан проєкту: джерело, полотно, кліпи (межі, вирізане, хук, петля, склейки, де видно які елементи), елементи по шарах з усіма "
      "налаштуваннями й прямокутником rect на полотні, спікери, репліки, усі готові шорти (shorts: файл, відрізок джерела, назва), копії запису на диску, налаштування.",
      schema(["id"], id=PID, brief=D(BOOL, "лише id і тип елементів")), "GET /api/agent/overview"),
    # монтаж
    T("edit", EDIT_DOC, schema(["id", "ops"], id=PID, ops=ARR(dict(type="object", properties=dict(op=STR), required=["op"])),
                               note=D(STR, "що зроблено — коротко, людина побачить це у вікні")), "POST /api/agent/op", timeout=300),
    T("list_cues", "Репліки субтитрів (n, a, b, text, speaker, форматування): усі, у [a, b] або в кліпі. words — ще й час кожного слова (k).",
      schema(["id"], id=PID, a=NUM, b=NUM, clip=INT, words=BOOL), "POST /api/agent/cues"),
    # що в записі
    T("frames", "Кадри джерела в моменти times (секунди): один — великий, кілька (до 24) — сіткою з підписами часу. grid — сітка часток кадру (0.1…0.9) для рамок src.",
      schema(["id", "times"], id=PID, times=ARR(NUM), w=D(INT, "ширина кадру, px (типово 640)"), grid=BOOL, cols=INT), "POST /api/agent/frames", image=True, timeout=180),
    T("preview", "Кадри ГОТОВОГО шорту справжнім рендером (елементи, ефекти, субтитри): кліп clip у моменти times — секунди від початку готового кліпу (до 12). "
      "Прогрес-бар на прев'ю завжди повний.", schema(["id", "clip", "times"], id=PID, clip=INT, times=ARR(NUM), w=INT, cols=INT), "POST /api/agent/preview", image=True, timeout=300),
    T("transcript", "Розпізнаний текст запису з часом: рядки «[початок-кінець] текст» у [a, b] (типово — весь запис; розпізнається раз і кешується). words — ще й кожне слово з часом.",
      schema(["id"], id=PID, a=NUM, b=NUM, words=BOOL, wait=WAIT), job="transcript"),
    T("audio_profile", "Звук [a, b] покроково (step с): rms і пік (дБFS), яскравість (Гц; крик, сміх — вище), частка мовлення; тиша (від 1.5 с) і сплески понад звичайний рівень. "
      "Для власного пошуку моментів і нудного.", schema(["id"], id=PID, a=NUM, b=NUM, step=NUM, wait=WAIT), job="audio_profile"),
    T("video_profile", "Відео [a, b] покроково: рух, яскравість, моменти зміни сцени. З копії запису на диску, якщо вона є (download_video).",
      schema(["id"], id=PID, a=NUM, b=NUM, step=NUM, wait=WAIT), job="video_profile"),
    T("media_status", "Копії запису Twitch на диску: готові й ті, що качаються (звук усього запису качається сам, щойно проєкт відкрили).",
      schema(["id"], id=PID), "GET /api/agent/media"),
    T("download_audio", "Звук усього запису Twitch — на диск (якщо ще не скачався сам).", schema(["id"], id=PID, wait=WAIT), job="copy", fixed=dict(kind="audio")),
    T("download_video", "Весь запис Twitch — на диск у низькій якості для швидкого аналізу кадрів і руху (low ~160p, mid ~480p, view ~720p). Займає місце — лише якщо треба.",
      schema(["id", "kind"], id=PID, kind=ONE_OF("low", "mid", "view"), wait=WAIT), job="copy"),
    T("find_moments", "Вбудований пошук моментів (рух, гучність; з локальним ШІ — за змістом) в області region; кліпи — у проєкт (replace — замінити незаблоковані в області). "
      "Грубий — перевір і доповни сам.", schema(["id"], id=PID, region=ARR(NUM), replace=BOOL, wait=WAIT), job="moments"),
    T("make_subtitles", "Розпізнати мову й зробити репліки: для кліпів clips (номери), відрізків spans або області проєкту. Кілька звукових доріжок — кожна окремим спікером.",
      schema(["id"], id=PID, clips=ARR(INT), spans=ARR(ARR(NUM)), words=D(INT, "слів у репліці (типово з налаштувань)"), wait=WAIT), job="subtitles"),
    T("detect_cam", "Знайти вебкамеру на кадрах джерела: src-рамка [x, y, w, h] для елемента cam.", schema(["id"], id=PID, times=ARR(NUM), wait=WAIT), job="detect_cam"),
    # рендер і публікація
    T("render", "Рендер шортів: увімкнені кліпи або лише clips (номери); склейки — одним шортом. out — тека (типово renders\\<проєкт>). Повертає файли.",
      schema(["id"], id=PID, clips=ARR(INT), out=STR, wait=WAIT), job="render"),
    T("list_shorts", "Усі готові шорти проєкту id (без id — усіх проєктів): файл, чи є на диску, відрізок джерела [a, b], довжина, пост (назва, опис, хештеги, стан у Buffer) "
      "і said — що в шорті кажуть (репліки субтитрів). Звідси — описи до відрендерених відео.", schema([], id=PID), "GET /api/agent/shorts"),
    T("video_frames", "Кадри будь-якого відеофайлу на диску — готового шорту як він є (path з list_shorts) чи іншого ролика: моменти times (секунди файлу; типово 6 рівномірно), сіткою.",
      schema(["path"], path=STR, times=ARR(NUM), w=INT, cols=INT), "POST /api/agent/file_frames", image=True, timeout=180),
    T("set_post", "Назва, опис і хештеги (без #) для готового шорту (path — з list_shorts чи render; id проєкту можна не давати). "
      "Повертає збережений пост; файлу немає серед рендерів — помилка.",
      schema(["path"], id=PID, path=STR, title=STR, description=STR, hashtags=ARR(STR)), "POST /api/agent/post"),
    T("buffer_status", "Buffer: чи підключено, канали (id, мережа, назва) і вже заплановані пости.", route="GET /api/agent/buffer", timeout=120),
    T("buffer_connect", "Підключити Buffer ключем API, який користувач сам дав у чаті (порожній — відключити).", schema(["key"], key=STR), "POST /api/buffer/key"),
    T("publish", "ПУБЛІКАЦІЯ через Buffer (лише після явної згоди користувача): plan — [{path, dueAt: ISO-час UTC, channels: [id каналів]}]. Назва й опис — із set_post. "
      "privacy: public|unlisted|private (YouTube). limit — скільки постів тариф тримає в черзі каналу (безкоштовний — 10; 0 — без межі).",
      schema(["id", "plan"], id=PID, plan=ARR(OBJ), privacy=STR, limit=INT, wait=WAIT), job="publish"),
    T("unqueue", "Прибрати шорт з черги Buffer (повернути до редагування).", schema(["id", "path"], id=PID, path=STR), "POST /api/post/unqueue", timeout=120),
    # довгі операції
    T("wait_job", "Чекати довгу операцію (job з попередньої відповіді): поступ або результат.", schema(["job"], job=STR, wait=WAIT), "POST /api/agent/wait", timeout=140),
    T("cancel_job", "Скасувати довгу операцію.", schema(["job"], job=STR), "POST /api/agent/cancel"),
    T("app_status", "Що зараз робить програма: рендер, рядки поступу довгих операцій.", route="GET /api/status"),
    T("window_state", "Що людина зараз бачить у вікні програми: екран (home|editor|pub), проєкт, вибраний кліп і репліка (номери як у get_project), "
      "вибране лассо, елемент, позиція програвача (секунди джерела), область. Для «цей кліп», «тут», «ця репліка».", route="GET /api/agent/window"),
    T("app_log", "Останні рядки журналу програми: помилки сервера й сторінки (коли щось не працює).", schema([], lines=INT), "GET /api/agent/log"),
    T("presets", "Каталог заготовок елементів (те саме, що меню «Додати елемент»): key для add_element preset, назва, опис і всі поля props з типовими значеннями.",
      route="GET /api/agent/presets"),
    # бібліотека
    T("emoji_search", "Анімовані емодзі (Noto) за словами англійською: code для add_sticker.", schema(["q"], q=STR, limit=INT), "GET /api/agent/emoji", timeout=120),
    T("sound_packs", "Паки звуків (CC0): id для sound_pack.", route="GET /api/lib/sounds"),
    T("sound_pack", "Звуки паку: назви й шляхи для add_sound (перший раз пак качається).", schema(["pack"], pack=STR, wait=WAIT), job="sound_pack"),
    T("fonts", "Шрифти, які можна задати елементам і субтитрам.", route="GET /api/fonts"),
    # програма
    T("get_settings", "Налаштування й стан рендеру: кількість і довжина кліпів для find_moments, розпізнавання мови (stt, stt_lang, stt_model), слів у репліці, кодер, якість, мова.",
      route="GET /api/state"),
    T("set_settings", "Змінити налаштування (ключі як у get_settings), напр. {stt: true, stt_lang: \"uk\", n_clips: 10, min_len: 15, max_len: 45, lang: \"en\"}.",
      dict(type="object", additionalProperties=True), "POST /api/config"),
    T("storage", "Місце на диску: скільки займає кожна категорія кешу й моделей.", route="GET /api/storage", timeout=120),
    T("clear_storage", "Очистити категорію: view — кеш перегляду (шматки Twitch, хвилі), speech — розпізнана мова, media — копії записів Twitch, "
      "models — моделі розпізнавання мови (1.6 ГБ, скачаються знову), ai — локальний ШІ (~5 ГБ). Проєкти й шорти не зачіпає.",
      schema(["key"], key=ONE_OF("view", "speech", "media", "models", "ai")), "POST /api/storage/clear", timeout=300),
    T("twitch_status", "Twitch: чи увійшла людина.", route="GET /api/twitch"),
    T("twitch_login", "Увійти в Twitch: відкриє сторінку входу в браузері, людина підтверджує сама.", route="POST /api/twitch/login"),
    T("twitch_logout", "Вийти з Twitch.", route="POST /api/twitch/logout"),
    T("twitch_videos", "Записи етерів каналу (або свого, якщо людина увійшла).", schema(channel=STR), "GET /api/twitch/videos", timeout=120),
    T("check_vod", "Перевірити посилання на запис Twitch: назва, тривалість.", schema(["url"], url=STR), "POST /api/vod", timeout=120),
    T("local_ai_status", "Локальний ШІ (Ollama) для вбудованого пошуку моментів: модель і стан встановлення.", route="GET /api/ai"),
    T("local_ai_setup", "Встановити локальний ШІ (~5 ГБ).", route="POST /api/ai/setup"),
    T("update_check", "Чи є нова версія програми.", route="GET /api/update"),
    T("update_apply", "Встановити нову версію (програма перезапуститься) — лише з дозволу користувача.", route="POST /api/update/apply", timeout=300),
    T("reveal", "Показати файл чи теку в Провіднику.", schema(["path"], path=STR), "POST /api/reveal"),
    T("app_api", "Будь-який маршрут HTTP API програми напряму (усе, для чого немає окремого інструмента): method, path, args (GET — у рядок запиту, POST — JSON). "
      "Список маршрутів: GET /api/agent/routes.", schema(["method", "path"], method=ONE_OF("GET", "POST"), path=STR, args=OBJ)),
]
TOOL = {t["name"]: t for t in TOOLS}
LOCAL = {"guide": lambda a: GUIDE, "app_api": lambda a: call(a["method"], a["path"], a.get("args"), 300)}

def run_tool(name, a):
    t = TOOL.get(name)
    if not t: raise AppError(f"Немає інструмента {name}")
    if name in LOCAL: return LOCAL[name](a)
    if t["job"]: return call("POST", "/api/agent/job", dict(a, **t["fixed"], kind=t["job"]), float(a.get("wait") or 50) + 30)
    method, path = t["route"].split(" ", 1)
    return call(method, path, a, t["timeout"])

def content(t, res):
    """Відповідь інструмента для MCP: кадр — картинкою (і решта полів текстом), інше — JSON чи текст."""
    if t["image"]: return [dict(type="image", data=res.pop("img"), mimeType=res.pop("mime")), dict(type="text", text=json.dumps(res, ensure_ascii=False))]
    return [dict(type="text", text=res if isinstance(res, str) else json.dumps(res, ensure_ascii=False))]

# ── протокол MCP: JSON-RPC рядками в stdin/stdout ──
OUT, LOCK = None, threading.Lock()

def send(msg):
    with LOCK: OUT.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")); OUT.flush()

def handle(m):
    mid, method, params = m.get("id"), m.get("method"), m.get("params") or {}
    if mid is None: return                                         # сповіщення (initialized, cancelled) — відповіді не треба
    try:
        if method == "initialize":
            v = params.get("protocolVersion")
            res = dict(protocolVersion=v if v in PROTOCOLS else PROTOCOLS[0], capabilities=dict(tools={}, prompts={}),
                       serverInfo=dict(name="recut", version="1"), instructions=INSTRUCTIONS)
        elif method == "ping": res = {}
        elif method == "tools/list": res = dict(tools=[dict(name=t["name"], description=t["doc"], inputSchema=t["schema"]) for t in TOOLS])
        elif method == "tools/call":
            name = params.get("name")
            try: res = dict(content=content(TOOL.get(name), run_tool(name, params.get("arguments") or {})))
            except (AppError, OSError, KeyError, ValueError) as e: res = dict(content=[dict(type="text", text=f"Помилка: {e}")], isError=True)
        elif method == "prompts/list": res = dict(prompts=[dict(name="make_shorts", description="Зробити шорти із запису від і до публікації", arguments=[dict(name="video", description="файл чи посилання Twitch", required=False)])])
        elif method == "prompts/get":
            v = (params.get("arguments") or {}).get("video", "")
            res = dict(messages=[dict(role="user", content=dict(type="text", text=f"{GUIDE}\n\nЗроби класні шорти{' з ' + v if v else ''}: знайди найкращі моменти сам "
                       "(транскрипт, звук, кадри), виріж нудне, гарно скомпонуй кадр, додай мемні призуми, звуки й підписи, субтитри без помилок, "
                       "перевір через preview, відрендер і запропонуй назви, описи й хештеги. Публікуй лише після моєї згоди."))])
        else: return send(dict(jsonrpc="2.0", id=mid, error=dict(code=-32601, message=f"Невідомий метод {method}")))
        send(dict(jsonrpc="2.0", id=mid, result=res))
    except Exception as e: send(dict(jsonrpc="2.0", id=mid, error=dict(code=-32603, message=str(e)[:500])))

def serve():
    global OUT
    OUT, sys.stdout = sys.stdout.buffer, sys.stderr                  # будь-який print — у stderr: stdout лише для протоколу
    for line in sys.stdin.buffer:
        if not line.strip(): continue
        try: m = json.loads(line)
        except ValueError: send(dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="Parse error"))); continue
        for one in (m if isinstance(m, list) else [m]): threading.Thread(target=handle, args=(one,), daemon=True).start()
    for t in [t for t in threading.enumerate() if t is not threading.current_thread() and t.daemon]: t.join(5)   # клієнт закрив stdin: доробити відповіді
    with LOCK: os._exit(0)                                         # без завершення інтерпретатора, поки потоки тримають stdout
