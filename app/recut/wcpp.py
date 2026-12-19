"""whisper.cpp з Vulkan: розпізнавання мови на відеокартах AMD та Intel під Windows.
faster-whisper (CTranslate2) там уміє лише процесор; whisper.cpp рахує на будь-якій відеокарті з драйвером Vulkan.
Програма (whisper-cli.exe, ~50 МБ, збирає build-whisper-vulkan.sh) і модель у форматі ggml завантажуються один раз, коли вперше знадобляться."""
import functools, json, os, re, subprocess, time, wave, zipfile
from pathlib import Path
from .core import MODELS, ROOT, SP, STT_MODELS, TMP, report
from .net import fetch
from .update import REPO

WCPP_COMMIT = "c331e9ca30b539cb5104150cabd654b6d6cd011c"          # закріплений коміт whisper.cpp: у JSON є час слів (DTW) на шкалі вихідного звуку й з VAD
WCPP_TAG = "whisper-vulkan-" + WCPP_COMMIT[:8]                    # реліз ReCut, у якому лежить зібраний архів
WCPP_ZIP = f"https://github.com/{REPO}/releases/download/{WCPP_TAG}/whisper-vulkan-win-x64.zip"
BIN, GGML = ROOT / "data" / "whispercpp", MODELS / "whispercpp"   # програма — спільна, як data/libs; моделі — поруч з моделями faster-whisper
EXE = BIN / "whisper-cli.exe"
HF = "https://huggingface.co/"
VAD = "ggml-silero-v5.1.2.bin"                                    # та сама Silero VAD, що у faster-whisper: без вигадок на музиці й тиші
DTW = {"large-v3-turbo": "large.v3.turbo", "large-v3": "large.v3"}   # набір голів уваги для часу слів — свій у кожної моделі
model_file = lambda m: GGML / f"ggml-{m}.bin"
SYSDIR = Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32")

@functools.cache
def gpu_names():
    """Назви відеоадаптерів з реєстру Windows (без PowerShell і WMI — миттєво)."""
    if os.name != "nt": return []
    import winreg
    names, cls = [], r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, cls) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    with winreg.OpenKey(k, winreg.EnumKey(k, i)) as s: names.append(str(winreg.QueryValueEx(s, "DriverDesc")[0]))
                except OSError: pass                              # Properties та інші підключі без назви
    except OSError: pass
    return names

def vulkan_gpu():
    """Відеокарта AMD чи Intel (Arc, Iris Xe) з драйвером Vulkan. NVIDIA сюди не потрапляє: для неї — CUDA."""
    return (SYSDIR / "vulkan-1.dll").is_file() and any(re.search(r"AMD|Radeon|Intel.*(Arc|Iris)", n, re.I) for n in gpu_names())

def have_exe(): return EXE.is_file() and (BIN / "COMMIT").is_file() and (BIN / "COMMIT").read_text().strip() == WCPP_COMMIT

def missing(model):
    """Що ще завантажити: [(файл, адреса, розмір)]."""
    out = [] if have_exe() else [(BIN / "whisper-vulkan-win-x64.zip", WCPP_ZIP, 15e6)]
    if not model_file(model).is_file(): out.append((model_file(model), HF + f"ggerganov/whisper.cpp/resolve/main/ggml-{model}.bin", STT_MODELS[model]))
    if not (GGML / VAD).is_file(): out.append((GGML / VAD, HF + "ggml-org/whisper-vad/resolve/main/" + VAD, 9e5))
    return out

def prepare(model):
    """Програма, модель і VAD — один рядок поступу на все. Обірване не лишає битих файлів: качаємо в .part."""
    todo = missing(model)
    if not todo: return
    BIN.mkdir(parents=True, exist_ok=True); GGML.mkdir(parents=True, exist_ok=True)
    size, done, t0 = sum(s for *_, s in todo), 0.0, time.time()
    for dst, url, est in todo:
        part = dst.with_name(dst.name + ".part")
        fetch(url, part, lambda got, total: report("stt", f"Завантажую розпізнавання мови для відеокарти, {size / 1e9:.1f} ГБ",
                                                   min(.99, (done + got / (total or est) * est) / size), t0))
        if dst.suffix == ".zip":
            with zipfile.ZipFile(part) as z: z.extractall(BIN)
            part.unlink()
        else: part.replace(dst)
        done += est

def _cli(model, wav, base, lang=None, vad=True):
    args = [str(EXE), "-m", str(model_file(model)), "-f", str(wav), "-l", lang or "auto", "-mc", "0",   # -mc 0 — як condition_on_previous_text=False
            "-dtw", DTW[model], "-nfa", "-ojf", "-of", str(base)]                                       # час слів — DTW (з flash attention він вимикається)
    return args + (["--vad", "-vm", str(GGML / VAD)] if vad else [])

def probe(model, log):
    """Пробний прохід на секунді тиші: модель вантажиться на відеокарту, а не тихо на процесор. Інакше — помилка (далі faster-whisper)."""
    wav, base = TMP / "wcpp_probe.wav", TMP / "wcpp_probe"
    with wave.open(str(wav), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(bytes(32000))
    try:
        r = subprocess.run(_cli(model, wav, base, "en", vad=False), capture_output=True, **SP)
        err = r.stderr.decode("utf-8", "replace"); log.write(err); log.flush()
        if r.returncode: raise RuntimeError(f"whisper.cpp не запустився (код {r.returncode})")
        gpu = re.search(r"using (Vulkan\d+) backend", err)
        if not gpu: raise RuntimeError("whisper.cpp не знайшов відеокарту з Vulkan")
        name = re.search(rf"ggml_vulkan: {gpu[1][6:]} = ([^|(]+)", err)
        return name[1].strip() if name else gpu[1]
    finally: wav.unlink(missing_ok=True); Path(f"{base}.json").unlink(missing_ok=True)

class GpuCrash(Exception): """whisper-cli впав (скидання драйвера, брак відеопам'яті): процес розпізнавання закривається, програма пробує ще раз чи процесор."""

STAMP = re.compile(r"^\[\d+:\d+:[\d.]+ --> (\d+):(\d+):([\d.]+)\]")

def transcribe(model, pcm, lang, tick, log):
    """PCM s16le 16 кГц моно → [[текст, початок, кінець, [[слово, початок, кінець], …]], …] — те саме, що дає faster-whisper."""
    pcm = Path(pcm); wav, base = pcm.with_suffix(".wav"), pcm.with_suffix("")
    with wave.open(str(wav), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm.read_bytes())
    try:
        p = subprocess.Popen(_cli(model, wav, base, lang), stdout=subprocess.PIPE, stderr=log, **SP)
        for line in p.stdout:                                     # репліки друкуються щойно розпізнані — з них поступ
            if m := STAMP.match(line.decode("utf-8", "replace")): tick(int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]))
        if p.wait(): raise GpuCrash(f"whisper.cpp зупинився з кодом {p.returncode}")
        res = json.loads(Path(f"{base}.json").read_text("utf-8", "replace"), strict=False)["transcription"]
    finally: wav.unlink(missing_ok=True); Path(f"{base}.json").unlink(missing_ok=True)
    out = []
    for sg in res:
        words, end = [], sg["offsets"]["from"] / 1000
        for t in sg.get("tokens", []):
            if t["text"].startswith("[_"): continue              # службові: [_BEG_], [_TT_…]
            a, b = t.get("t_dtw_start", -1), t.get("t_dtw", -1)
            a, b = (a / 100, b / 100) if a >= 0 and b >= 0 else (end, end)   # без DTW-часу — одразу за попереднім токеном
            if t["text"].startswith(" ") or not words: words.append([t["text"].strip(), a, max(a, b)])   # пробіл на початку — нове слово
            else: words[-1][0] += t["text"]; words[-1][2] = max(words[-1][2], b)   # продовження слова чи розділовий знак
            end = words[-1][2]
        out.append([sg["text"].strip(), sg["offsets"]["from"] / 1000, sg["offsets"]["to"] / 1000, [w for w in words if w[0]]])
    return out
