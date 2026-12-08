// Спільне: стан проєкту, типи елементів, збереження й undo/redo, рядки поступу, поповери, навігація.
const $ = s => document.querySelector(s), $$ = s => document.querySelectorAll(s);
const api = (p, b) => fetch(p, b === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)})
  .then(async r => { const j = await r.json(); if (j && j.error) throw Object.assign(new Error(j.error), {status: r.status}); if (j && j.aborted) throw Object.assign(new Error('Скасовано'), {cancelled: true}); return j; });
const reportError = text => navigator.sendBeacon('/api/log', JSON.stringify({text: String(text).slice(0, 2000)}));   // помилки сторінки — у журнал програми (data/log.txt)
addEventListener('error', e => reportError(`${e.message} @ ${(e.filename || '').split('/').pop()}:${e.lineno}`));
addEventListener('unhandledrejection', e => reportError('promise: ' + (e.reason?.stack || e.reason)));
const fmt = t => { t = Math.max(0, t || 0); return Math.floor(t / 60) + ':' + (t % 60).toFixed(1).padStart(4, '0'); };
const parse = s => s.trim().split(':').reduce((a, x) => a * 60 + parseFloat(x), 0);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const fileUrl = p => '/file?p=' + encodeURIComponent(p);
const uid = () => Math.random().toString(36).slice(2, 10);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const vid = $('#vid'), pv = $('#pv'), px = pv.getContext('2d'), tl = $('#tl'), tx = tl.getContext('2d');
if (LANG === 'en') for (const f of ['fillText', 'strokeText', 'measureText']) { const o = tx[f].bind(tx); tx[f] = (s, ...a) => o(tr(s), ...a); }   // написи таймлайна — мовою інтерфейсу
$$('#langSw [data-lang]').forEach(b => { b.classList.toggle('on', b.dataset.lang === LANG); b.onclick = () => b.dataset.lang !== LANG && setLang(b.dataset.lang); });

// ── елементи: що вміє кожен і як це показати людині ──
const ANIM = [['none', 'Без'], ['fade', 'Поява'], ['pop', 'Вистрибує'], ['slide', 'Знизу']];
const COLORS = ['#ffffff', '#111111', '#ffcc33', '#ff3b30', '#e91916', '#a970ff', '#4fa3ff', '#5fe08a'];
const SHAPE = [['shape', 'seg', 'Форма', [['rect', 'Прямокутник'], ['round', 'Заокруглена'], ['circle', 'Коло']]],
  ['radius', 'range', 'Заокруглення', [0, 200, 1, 'px'], e => e.shape === 'round'], ['bw', 'range', 'Рамка', [0, 30, 1, 'px']], ['border', 'color', 'Колір рамки', null, e => e.bw > 0]];
const T = (name, ic, col, size, props) => ({name, ic, col, size, props});
const FX = [['zoom', 'Призум'], ['shake', 'Тряска'], ['bw', 'Ч/Б'], ['blur', 'Розмиття'], ['fried', 'Засмажений'], ['flash', 'Спалах']];
const fxName = e => (FX.find(([k]) => k === e.kind) || FX[0])[1];
const NETS = [['tiktok', 'TikTok'], ['youtube', 'YouTube'], ['instagram', 'Instagram'], ['telegram', 'Telegram'], ['twitch', 'Twitch'],
              ['discord', 'Discord'], ['kick', 'Kick'], ['x', 'X'], ['facebook', 'Facebook'], ['threads', 'Threads'], ['linkedin', 'LinkedIn'], ['bluesky', 'Bluesky'], ['mastodon', 'Mastodon']];   // логотипи — app/brands.py
const TYPES = {
  video:  T('Відео', '▶', '#6b8fb8', ['w'], [['vol', 'range', 'Гучність звуку', [0, 200, 1, '%', 100]], ...SHAPE]),
  cam:    T('Вебкамера', '◉', '#b8789a', ['w'], [['detect', 'button', 'Знайти вебкамеру автоматично'], ...SHAPE]),
  card:   T('Плашка відео', '▤', '#c9a75a', ['s'], [['preview', 'file', 'Прев\'ю'], ['logo', 'file', 'Аватар'], ['title', 'area', 'Назва'],
            ['channel', 'text', 'Канал'], ['font', 'font', 'Шрифт'], ['s', 'range', 'Розмір', [30, 250, 1, '%', 100]], ['anim', 'seg', 'Поява', ANIM]]),
  stream: T('Плашка етеру', '◎', '#c9a75a', ['s'], [['logo', 'file', 'Аватар'], ['channel', 'text', 'Нікнейм'], ['title', 'area', 'Назва етеру'],
            ['category', 'text', 'Гра / категорія'], ['badge', 'text', 'Бейдж'], ['font', 'font', 'Шрифт'], ['s', 'range', 'Розмір', [30, 250, 1, '%', 100]], ['anim', 'seg', 'Поява', ANIM]]),
  social: T('Соцмережа', '@', '#6b95c9', ['size'], [['net', 'seg', 'Мережа', NETS], ['handle', 'text', 'Нікнейм чи посилання'],
            ['style', 'seg', 'Вигляд', [['dark', 'Темна плашка'], ['brand', 'Колір мережі'], ['clean', 'Без плашки']]], ['font', 'font', 'Шрифт'],
            ['size', 'range', 'Розмір', [20, 140, 1, 'px']], ['anim', 'seg', 'Поява', ANIM]]),
  text:   T('Текст', 'T', '#9a86c6', ['size'], [['text', 'area', 'Текст'], ['font', 'font', 'Шрифт'], ['size', 'range', 'Розмір', [16, 220, 1, 'px']],
            ['color', 'color', 'Колір'], ['stroke', 'color', 'Колір обведення', null, e => !e.bgOn], ['bgOn', 'toggle', 'Плашка під текстом'], ['bg', 'color', 'Колір плашки', null, e => e.bgOn], ['anim', 'seg', 'Поява', ANIM]]),
  chat:   T('Чат-повідомлення', '“', '#8a7fc0', ['s'], [['name', 'text', 'Нік глядача'], ['nameColor', 'color', 'Колір ніка'], ['text', 'area', 'Повідомлення'],
            ['font', 'font', 'Шрифт'], ['s', 'range', 'Розмір', [40, 220, 1, '%', 100]], ['anim', 'seg', 'Поява', ANIM]]),
  image:  T('Зображення', '▣', '#c49a6c', ['w'], [['path', 'file', 'Файл'], ['w', 'range', 'Ширина', [40, 1080, 1, 'px']], ['anim', 'seg', 'Поява', ANIM]]),
  progress: T('Прогрес-бар', '▬', '#c9a75a', [], [['color', 'color', 'Колір'], ['h', 'range', 'Товщина', [4, 40, 1, 'px']], ['pos', 'seg', 'Де', [['top', 'Згори'], ['bottom', 'Знизу']]]]),
  bg:     T('Фон', '▦', '#7a756e', [], [['style', 'seg', 'Фон', [['blur', 'Розмите відео'], ['color', 'Колір']]], ['blur', 'range', 'Розмиття', [1, 30, 1, ''], e => e.style !== 'color'],
            ['dim', 'range', 'Затемнення', [0, 80, 1, '%', 100], e => e.style !== 'color'], ['color', 'color', 'Колір', null, e => e.style === 'color']]),
  fx:     T('Ефект', '✦', '#d9824a', [], [['kind', 'seg', 'Ефект', FX], ['ease', 'seg', 'Наближення', [['cut', 'Різко'], ['smooth', 'Плавно']], e => e.kind === 'zoom'],
            ['frame', 'button', 'Рамка призуму', null, e => e.kind === 'zoom'], ['amp', 'range', 'Сила тряски', [2, 60, 1, 'px'], e => e.kind === 'shake'], ['blur', 'range', 'Розмиття', [2, 40, 1, ''], e => e.kind === 'blur']]),
  music:  T('Музика', '♪', '#8a70c4', [], [['path', 'audio', 'Трек'], ['vol', 'range', 'Гучність', [0, 200, 5, '%', 100]],
            ['fin', 'seg', 'Наростання', [[0, 'Ні'], [.5, '0.5 с'], [1, '1 с'], [2, '2 с']]], ['fout', 'seg', 'Згасання', [[0, 'Ні'], [.5, '0.5 с'], [1, '1 с'], [2, '2 с']]]]),
  subs:   T('Субтитри', 'CC', '#6aa87a', ['size', 'w'], [['name', 'text', 'Спікер'], ['font', 'font', 'Шрифт'], ['size', 'range', 'Розмір', [30, 160, 1, 'px']],
            ['color', 'color', 'Колір'], ['karaoke', 'toggle', 'Підсвічувати слово, що звучить'], ['hl', 'color', 'Колір підсвітки', null, e => e.karaoke],
            ['upper', 'toggle', 'ВЕЛИКІ ЛІТЕРИ'], ['outline', 'range', 'Обведення', [0, 16, 1, 'px']], ['stroke', 'color', 'Колір обведення', null, e => e.outline > 0], ['anim', 'seg', 'Поява фрази', ANIM.slice(0, 3)]]),
};
const CATALOG = PRESETS.map(g => [g.group, g.items.map(i => [i.label, i.desc, i.props])]);   // заготовки — app/presets.json, спільні з сервером
const preset = key => PRESETS.flatMap(g => g.items).find(i => i.key === key).props;
const SINGLE = ['bg'];
const mk = p => { const o = structuredClone(p); for (const k of ['text', 'channel', 'title', 'category']) if (typeof o[k] === 'string') o[k] = tr(o[k]);   // типовий текст нового елемента — мовою інтерфейсу
  return {id: uid(), on: true, x: null, y: 800, anim: 'none', from: 0, to: 0, ...o}; };
const BASE = [1080, 1920];                                         // полотно 9:16: у ньому задано заготовки елементів
const canvasOf = r => r < 1 ? [1080, Math.round(1080 / r)] : [Math.round(1080 * r), 1080];   // коротша сторона — 1080
const CW = () => P?.canvas?.[0] || BASE[0], CH = () => P?.canvas?.[1] || BASE[1];

let audioTracks = 1, cfg = {}, P = null, dur = 0, S = {w: 1920, h: 1080}, curve = [], t0 = 0, lo = 0, hi = 1, step = .5;
let sel = -1, selCue = -1, selEl = null, stopAt = null, mode = 'short', drag = null, guide = null, pvGuides = [], view = {t0: 0, t1: 1}, TW = 0, TH = 0;
let selOwn = null;                                                // вибрано не сам елемент, а його не глобальний екземпляр (у кліпі чи репліці)
const arts = new Map();
// ── глобальний чи ні — у кожному кліпі окремо: не глобальний має свої налаштування лише для цього кліпу (c.own[id]).
//    У списку зліва він — рядок під своїм елементом, і праворуч від списку редагуються саме його налаштування ──
const OWN_KEEP = ['id', 'type', 'on', 'solo', 'from', 'to'];     // це в кліпі завжди спільне
const canOwn = e => !!e && !['subs', 'bg', 'music'].includes(e.type);
const ownOf = (c, e) => c?.own?.[e.id] || null;
function effEl(e, c) {                                            // яким елемент є в кліпі c
  const o = ownOf(c, e); if (!o) return e;
  for (const k of OWN_KEEP) o[k] = e[k]; return o;
}
function setGlobalIn(e, c, on) {
  if (!c || !canOwn(e) || on === !ownOf(c, e)) return;
  if (on) { if (selOwn === c.own[e.id]) selOwn = null; delete c.own[e.id]; if (!Object.keys(c.own).length) delete c.own; }
  else { const o = structuredClone(e); o._own = uid(); (c.own ||= {})[e.id] = o; selEl = e.id; selOwn = o; }
  renderEls(); save();
}
// ── ефект: діє на все під ним у списку; призум — рамка на кадрі джерела: що має показати шар відео під ним ──
const isZoom = e => e?.type === 'fx' && e.kind === 'zoom';
const fxRef = (list, f) => list.slice(0, list.indexOf(f)).reverse().find(g => (g.type === 'video' || g.type === 'cam') && g.on) || null;   // шар, який рамка кадрує
function zoomOf([x, y, w, h], [rx, ry, rw, rh], [fx, fy, fw, fh]) {     // інший шар під ефектом наближається так само
  const nw = w * fw / rw, nh = h * fh / rh;
  return [clamp(fx + (x - rx) * fw / rw, 0, Math.max(0, 1 - nw)), clamp(fy + (y - ry) * fh / rh, 0, Math.max(0, 1 - nh)), nw, nh];
}
function fxSeg(f, c = clipAt(vid.currentTime)) {                  // частина показу ефекту, що йде зараз: {rel, a, b, p} або null
  if (!c) return null; const rel = toOut(c, vid.currentTime), n = net(c);
  const s = segsOf(c, f).find(([a, b]) => rel >= (a || 0) && (!b || rel < b)); if (!s) return null;
  const a = s[0] || 0, b = s[1] || n; return {rel, a, b, p: clamp((rel - a) / Math.max(.01, b - a), 0, 1)};
}
function shownSrc(L, list) {                                      // кадр шару зараз: найближчий призум над ним, що йде, — його рамка (плавно — наїздом)
  for (const f of list.slice(list.indexOf(L) + 1)) {
    if (!isZoom(f) || !f.on || !f.src) continue; const r = fxRef(list, f), s = r && fxSeg(f); if (!s) continue;
    const z = zoomOf(L.src, r.src, f.src), q = f.ease === 'smooth' ? s.p * s.p * (3 - 2 * s.p) : 1;
    return L.src.map((v, k) => v + (z[k] - v) * q);
  }
  return L.src;
}
const pvClip = () => P?.clips.length ? clipAt(vid.currentTime) : null;   // кліп, який зараз показує прев'ю
const aid = e => e._own ? `${e.id}@${e._own}` : e.id;              // картинка елемента: своя в кожного не глобального екземпляра
const els = () => P ? P.elements : [];
const elById = id => els().find(e => e.id === id);
const region = () => P.region || [0, Math.min(dur, 1800)];
const msg = (t, err) => { $('#msg').textContent = t; $('#msg').classList.toggle('err', !!err); };
// кожен спікер — окремий елемент «Субтитри» зі своїм стилем і місцем; репліка знає свій елемент (sid), без нього — першого
const SUB_COLORS = ['#ffffff', '#ffd84d', '#6fd3ff', '#ff8ad8', '#9dff7a', '#ffa45c'];
const subsEls = (list = els()) => list.filter(e => e.type === 'subs');
const cueOwner = (c, list) => subsEls(list).find(e => e.id === c.sid) || subsEls(list)[0];
const rowOf = c => Math.max(0, subsEls().indexOf(cueOwner(c)));    // рядок на таймлайні
const subRows = () => subsEls().length ? subsEls() : [{name: '', color: '#ffffff'}];
const subName = (e, i) => e.name ? tr(e.name) : tr(`Субтитри ${i + 1}`);   // «Доріжка N» від сервера — мовою інтерфейсу
function addSubsEl(list, name, from) {                            // новий спікер: копія стилю, інший колір, рядком вище
  const n = subsEls(list).length, base = from || subsEls(list).at(-1) || preset('subs');
  const el = {...mk(base), id: uid(), name: name ?? tr(`Спікер ${n + 1}`), color: SUB_COLORS[n % SUB_COLORS.length], on: true};
  if (from || n) el.y = Math.max(0, (base.y ?? 1380) - (base.size || 84) * 1.6);
  list.push(el); return el;
}
const ensureSubs = () => subsEls()[0] || (addSubsEl(P.elements, ''), renderEls(), subsEls()[0]);

// ── час кліпу без вирізаних пропусків ──
const kept = c => { const out = []; let t = c.a; for (const [x, y] of [...(c.cut || [])].sort((p, q) => p[0] - q[0]).concat([[c.b, c.b]])) { if (Math.min(x, c.b) - t > .05) out.push([t, Math.min(x, c.b)]); t = Math.max(t, y); } return out; };
const net = c => kept(c).reduce((s, [a, b]) => s + b - a, 0);
const toOut = (c, t) => kept(c).reduce((s, [a, b]) => s + Math.max(0, Math.min(t, b) - a), 0);
const toSrc = (c, r, start) => { for (const [a, b] of kept(c)) { if (start ? r < b - a : r <= b - a) return a + r; r -= b - a; } return c.b; };   // на межі вирізаного: кінець — до нього, початок (start) — після
const clipAt = t => P.clips.find(c => t >= c.a && t < c.b);
const locked = c => !!c?.lock;                                    // заблокований кліп не рухається, не обрізається, не ріжеться й не видаляється
const toggleLock = c => { c.lock = !c.lock || undefined; commit(); };
const ctxClip = () => P.clips[sel] || clipAt(vid.currentTime) || P.clips[0];
// ── склейка: кліпи зі спільною міткою c.g рендеряться в один шорт у порядку c.gi; кожен лишається собою (свої плитки, вирізане, хук) ──
const groupOf = c => c?.g ? P.clips.filter(x => x.g === c.g).sort((x, y) => x.gi - y.gi) : c ? [c] : [];
const setVideo = (g, list) => list.forEach((c, i) => { c.g = g; c.gi = i; });
function tidyVideo(g) {                                           // частини без пропусків у порядку; кліп, що лишився сам, — звичайний
  const rest = g ? groupOf(P.clips.find(c => c.g === g)) : [];
  if (rest.length === 1) { delete rest[0].g; delete rest[0].gi; } else setVideo(g, rest);
}
function intoVideo(x, t, after) {                                 // кліп x — у склейку кліпу t, перед ним чи після; t ще окремий — нова склейка з обох
  const old = x.g, list = groupOf(t).filter(c => c !== x); list.splice(list.indexOf(t) + !!after, 0, x);
  setVideo(t.g || uid(), list); if (old !== x.g) tidyVideo(old); commit();
}
function groupClips(cl) {                                         // Ctrl+G: вибрані лассо — склейкою за часом; уже згруповані серед них зливаються
  const gs = new Set(cl.map(c => c.g).filter(Boolean));
  setVideo(uid(), P.clips.filter(c => cl.includes(c) || gs.has(c.g)).sort((x, y) => x.a - y.a));
  msg(`Склейка з ${groupOf(cl[0]).length} кліпів`); commit();
}
function ungroupClip(c, all) {                                    // вийняти кліп зі склейки (all — розклеїти всю)
  const g = c.g; for (const x of all ? groupOf(c) : [c]) { delete x.g; delete x.gi; }
  tidyVideo(g); commit();
}

// ── збереження й undo/redo ──
// На сервер ідуть лише змінені ключі від ревізії P.rev, по одному запиту за раз. Правки інших (Claude, інше вікно)
// підтягує takeServer(): ключі без незбережених правок беруться з сервера. Хтось змінив той самий ключ — 409, беремо серверний стан.
const page = Math.random().toString(36).slice(2);                // це вікно; ним підписані його збереження
const EDITABLE = ['name', 'video', 'region', 'clips', 'elements', 'cues', 'scan', 'music', 'canvas', 'cover'];
let undoSt = [], redoSt = [], curSnap = null, saveT = null, synced = {}, saveQ = Promise.resolve(), queued = 0;
const snapNow = (p = P) => JSON.stringify({clips: p.clips, elements: p.elements, cues: p.cues, region: p.region, music: p.music, canvas: p.canvas});
const resetHist = () => { undoSt = []; redoSt = []; curSnap = snapNow(); };
function record() { const s = snapNow(); if (curSnap !== null && s !== curSnap) { undoSt.push(curSnap); if (undoSt.length > 200) undoSt.shift(); redoSt = []; } curSnap = s; }
const json = v => JSON.stringify(v ?? null);
const dirty = () => EDITABLE.filter(k => json(P[k]) !== synced[k]);
const saving = () => saveT !== null || queued > 0;               // збереження відкладене чи в дорозі
function queue(fn) {                                              // збереження й підтягування — строго по черзі
  queued++; const r = saveQ.then(fn).finally(() => queued--); saveQ = r.catch(() => {}); return r;
}
function adopt(p) { P.rev = p.rev || 0; synced = Object.fromEntries(EDITABLE.map(k => [k, json(p[k])])); }   // стан p — уже на сервері
function save(now) {
  clearTimeout(saveT); saveT = null;
  const go = () => { saveT = null; record(); return queue(sendChanges); };
  if (now) return go(); saveT = setTimeout(go, 400);
}
async function sendChanges() {
  if (!P) return; const keys = dirty(); if (!keys.length) return;
  const id = P.id, base = P.rev || 0, sent = Object.fromEntries(keys.map(k => [k, json(P[k])]));
  try {
    const r = await api('/api/project/save', {id, base, by: page, changes: Object.fromEntries(keys.map(k => [k, P[k]]))});
    if (P?.id !== id) return; Object.assign(synced, sent);
    if (r.rev === base || (r.rev === base + 1 && r.by === page)) P.rev = r.rev; else await takeServer(id);   // писав ще хтось — підтягуємо
  } catch (e) {
    if (e.status !== 409 || P?.id !== id) throw e;
    await takeServer(id, true); msg('Проєкт змінили паралельно — взято свіжий стан, останню правку не збережено', 1);
  }
}
async function takeServer(id, all) {                                   // свіжий проєкт із сервера → ключі, що змінились у вікні
  const p = await api('/api/project?id=' + id); if (P?.id !== id) return [];
  const take = EDITABLE.filter(k => all || json(P[k]) === synced[k]), was = {video: P.video, scan: json(P.scan)};
  const keys = take.filter(k => json(p[k]) !== json(P[k]));
  for (const k in p) if (!EDITABLE.includes(k)) P[k] = p[k];    // ревізія, рендери тощо
  for (const k of take) { P[k] = p[k]; synced[k] = json(p[k]); }
  if (!keys.length) return keys;
  P.elements = P.elements.filter(e => TYPES[e.type]); multi.clear(); record();   // Ctrl+Z скасовує й чужу правку
  sel = Math.min(sel, P.clips.length - 1); selCue = -1; selOwn = null; if (selEl && !elById(selEl)) selEl = null;
  $('#pname').value = P.name; renderAll();
  if (P.video !== was.video) loadVideo(); else if (P.scan && json(P.scan) !== was.scan) showScan(P.scan); else drawTL();
  return keys;
}
const pull = () => P ? queue(() => takeServer(P.id)) : Promise.resolve([]);
function travel(from, to) {
  if (!from.length) return; multi.clear();
  to.push(curSnap); curSnap = from.pop(); Object.assign(P, JSON.parse(curSnap));
  sel = Math.min(sel, P.clips.length - 1); selCue = -1; selOwn = null; renderAll(); save(true);
}
$('#undo').onclick = () => travel(undoSt, redoSt); $('#redo').onclick = () => travel(redoSt, undoSt);

// ── скільки ще чекати: зі справжнього поступу операції; швидкість цього ПК (сервер уточнює її після кожного запуску) — лише поки поступу ще немає ──
const fmtDur = s => {
  if (s < 60) return `${Math.max(5, Math.round(s / 5) * 5)} с`;
  if (s < 600) { const r = Math.round(s / 10) * 10, m = Math.floor(r / 60), x = r % 60; return x ? `${m} хв ${x} с` : `${m} хв`; }
  return s < 3600 ? `${Math.round(s / 60)} хв` : `${Math.floor(s / 3600)} год ${Math.round(s % 3600 / 60)} хв`;
};
const speed = () => ({scan: 5, stt: 10, llm: 20, render: 1, ...cfg.speed});
const plans = {                                                   // етапи операції з очікуваною тривалістю, с
  analyze: (suggest, ai) => { const [a, b] = region(); return [['scan', (b - a) / speed().scan], ...(cfg.stt && suggest ? [['stt', (b - a) / speed().stt]] : []),
    ...(cfg.stt && suggest && ai ? [['llm', (b - a) / speed().llm]] : [])]; },
  subs: () => { const [a, b] = region(); return [['stt', (b - a) * audioTracks / speed().stt]]; },   // кожна доріжка — окремо
  render: clips => [['render', clips.reduce((s, c) => s + net(c) * (hookOk(c) || (c.loop != null && loopOk(c, c.loop)) ? 2 : 1), 0) / speed().render]],   // хук чи петля — кліп кодується двічі
};
const planTotal = p => p.reduce((s, [, e]) => s + e, 0);
// кожна довга операція — свій рядок у індикаторі згори: паралельні аналіз і субтитри не перебивають одне одного
function eta(plan, t0) {                                          // стежить за операцією: show(стан від сервера) → [частка, залишок с або null, етап прострочено]
  const seen = {}; let slow = 1, stageT = 0, lastFrac = 0, pct = 0;
  return s => {
    const now = Date.now(), i = plan.findIndex(p => p[0] === s.stage);
    if (i >= 0 && seen[i] == null) {                              // новий етап: попередні йшли повільніше чи швидше, ніж зазвичай, — так піде й решта
      seen[i] = stageT = now; const planned = planTotal(plan.slice(0, i));
      if (i > 0 && planned > 1) slow = clamp((now - t0) / 1000 / planned, .2, 20);
    }
    if (s.frac != null && s.frac < lastFrac - .2) stageT = now;   // етап почав нову частину (скажімо, завантаження → робота)
    if (s.frac != null) lastFrac = s.frac;
    const elSt = (now - (stageT || t0)) / 1000, cur = i >= 0 ? plan[i][1] * slow : 0, after = i >= 0 ? planTotal(plan.slice(i + 1)) * slow : 0;
    let rem;
    if (s.eta != null) rem = s.eta;                                // сервер бачить, як швидко йде саме зараз
    else if (s.frac > .03 && elSt > 3) rem = elSt * (1 - s.frac) / s.frac;
    else if (i >= 0) rem = cur - elSt;                             // поступу ще немає — за швидкістю ПК; може вийти за межу
    else if (!s.stage) rem = planTotal(plan) * slow - (now - t0) / 1000;
    else rem = null;                                               // етап, якого немає в плані: чесно не знаємо
    if (i >= 0) { const fr = s.frac ?? clamp(elSt / Math.max(1, cur), 0, .95); pct = clamp((planTotal(plan.slice(0, i)) * slow + fr * cur) / Math.max(1, planTotal(plan) * slow), 0, 1); }
    else if (s.frac != null && plan.length < 2) pct = s.frac;
    return [pct, rem == null ? null : rem + after, rem != null && rem <= 0];
  };
}
// кожна довга операція — свій рядок у індикаторі згори; cancel — з кнопкою «Скасувати»
async function busy(btn, label, plan, start, key, cancel) {
  const task = key || uid(), t0 = Date.now(), track = eta(plan, t0);
  const row = document.createElement('div'); row.className = 'bt';
  row.innerHTML = `<i></i><b>${esc(label)}</b><span></span><span class="pb"><b></b></span>${cancel ? '<button class="bx" title="Скасувати" aria-label="Скасувати">✕</button>' : '<span></span>'}`;
  const txt = row.querySelector('span'), bar = row.querySelector('.pb b'), bx = row.querySelector('.bx');
  let live = true, stopping = false, last = {}, deadline = 0;
  if (bx) bx.onclick = () => { stopping = true; bx.disabled = true; txt.textContent = 'Скасовую…'; api('/api/cancel', {key: task}).catch(() => {}); };
  btn.disabled = true; $('#busy').append(row);
  const show = () => {                                            // залишок відлічується щосекунди, а не стрибає з кожною відповіддю
    if (!live || stopping) return;
    const now = Date.now(), [frac, left, late] = track(last), head = last.text && last.text !== label ? last.text + ' · ' : '';
    let when;
    if (left == null || late) { deadline = 0; when = `${late ? 'довше, ніж зазвичай · ' : ''}минуло ${fmtDur((now - t0) / 1000)}`; }
    else {
      const target = now + left * 1000;
      if (!deadline || Math.abs(target - deadline) > Math.max(5000, left * 150)) deadline = target;   // нова оцінка помітно інша — беремо її
      const l = (deadline - now) / 1000; when = l < 3 ? 'ще трохи' : `ще ~${fmtDur(l)}`;
    }
    txt.textContent = txt.title = `${head}${Math.round(frac * 100)}% · ${when}`; bar.style.width = frac * 100 + '%';
  };
  show(); const tick = setInterval(show, 1000);
  const iv = setInterval(async () => { const s = (await api('/api/status').catch(() => ({}))).tasks?.[task]; if (live && s) { last = s; show(); } }, 1000);   // запізніла відповідь не перезапише рядок
  try { return await start(task); } finally {
    live = false; clearInterval(iv); clearInterval(tick); row.remove(); btn.disabled = false;
  }
}
function showRegionLabel() {                                      // скільки чекати — лише в індикаторі згори
  if (!P || !dur) return;
  const [ra, rb] = region(), rl = `Область ${fmt(rb - ra).replace(/\.\d$/, '')}`;
  if ($('#rlen').textContent !== rl) $('#rlen').textContent = rl;
}

// ── поповери: відкрити один, закрити кліком повз ──
function togglePop(id, ev) { ev.stopPropagation(); const p = $(id), on = !p.classList.contains('on'); $$('.pop').forEach(x => x.classList.remove('on')); p.classList.toggle('on', on); }
document.addEventListener('click', e => { if (!e.target.closest('.pop')) $$('.pop').forEach(x => x.classList.remove('on')); });

// ── навігація ──
function show(v) {
  $$('.view').forEach(e => e.classList.toggle('on', e.id === v));
  $$('nav button').forEach(b => b.classList.toggle('on', b.dataset.view === v));
  $('#pname').style.visibility = v === 'editor' && P ? 'visible' : 'hidden';
  if (v === 'home') loadHome(); else if (v === 'pub') loadPub(); else { resizeTL(); if (!tourSeen() && tourI < 0) setTimeout(() => tour(0), 400); }   // новачкам — тур
}
$$('nav button').forEach(b => b.onclick = () => show(b.dataset.view));
$('#pname').oninput = e => { if (P) { P.name = e.target.value; save(); } };
