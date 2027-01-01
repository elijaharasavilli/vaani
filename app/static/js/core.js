// Shared parts: talking to the server, words in three languages, icons and small pieces of screen.
import { html, useState, useEffect, useLayoutEffect, useRef, useCallback } from './preact.js';
import { ICONS } from './icons.js';
import { WORDS } from './words.js';

// ---------------------------------------------------------------- practice
/** A practice tab got its key in the address. It stays in this tab only (sessionStorage), never in the browser. */
if (location.pathname === '/practice') {
  const [key, page] = location.hash.slice(1).split('/');
  try { if (key) sessionStorage.setItem('practice', key); } catch { /* storage is off */ }
  history.replaceState(null, '', page === 'tv' ? '/tv' : '/app');
}
export const TRY = (() => { try { return sessionStorage.getItem('practice'); } catch { return null; } })();
/** What a page keeps on the device. A practice has its own box, so it never mixes with the real clinic. */
export const BOX = TRY ? 'practice.' : 'clinic.';
/** Pictures, downloads and the live line cannot send a header, so in practice their address carries the key. */
export const own = (url) => (TRY ? url + (url.includes('?') ? '&' : '?') + 'practice=' + encodeURIComponent(TRY) : url);
export function endPractice() {
  try { sessionStorage.removeItem('practice'); Object.keys(localStorage).filter((k) => k.startsWith('practice.')).forEach((k) => localStorage.removeItem(k)); } catch { /* storage is off */ }
  window.close(); location.replace('/app');
}
// Before 1.3 the names of the kept things began with "vaani."
try { Object.keys(localStorage).filter((k) => k.startsWith('vaani.')).forEach((k) => { const to = 'clinic.' + k.slice(6); if (localStorage.getItem(to) === null) localStorage.setItem(to, localStorage.getItem(k)); localStorage.removeItem(k); }); } catch { /* storage is off */ }

/** The name of the product, written by the server from app/brand.py. */
export const BRAND = document.querySelector('meta[name=application-name]')?.content || '';
export { html, useState, useEffect, useLayoutEffect, useRef, useCallback };

// ---------------------------------------------------------------- words
let lang = 'en';
export const setLang = (l) => { lang = l; document.documentElement.lang = l; };
export const getLang = () => lang;
/** What this clinic uses for its patients. English is always there, the others are switched on in Settings. */
export const LANGS = [['en', 'English'], ['ta', 'தமிழ்'], ['te', 'తెలుగు']];
let used = ['en'];
export const setLangs = (x) => { used = x?.length ? x : ['en']; };
export const uses = (l) => used.includes(l);
export const langRows = () => LANGS.filter(([c]) => uses(c));
/** English text is the key. {x} in the text is filled from the second argument. */
export function T(text, v) {
  const k = lang === 'ta' ? 0 : lang === 'te' ? 1 : -1;
  const s = (k >= 0 && WORDS[text] && WORDS[text][k]) || text;
  return v ? s.replace(/\{(\w+)\}/g, (_, n) => v[n] ?? '') : s;
}
export const nameOf = (x) => (x.names && x.names[lang]) || x.name;
export const rupees = (n) => '₹' + Number(n || 0).toLocaleString('en-IN');
export const clock12 = (hhmm) => { const [h, m] = hhmm.split(':').map(Number); return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`; };
export const phoneShort = (p) => (p ? p.replace(/^(\d{2})\d+(\d{4})$/, '$1•••• $2') : '');

// The clinic's clock comes from the server, so a laptop with a wrong time does no harm.
let ahead = 0;
export const setClock = (iso) => { ahead = new Date(iso) - Date.now(); };
export const clinicTime = () => new Date(Date.now() + ahead);

// ---------------------------------------------------------------- server
export class ApiError extends Error { constructor(text, code, kind) { super(text); this.code = code; this.kind = kind; } }
let onLocked = () => {};
export const whenLocked = (f) => { onLocked = f; };

export async function api(method, url, body, { quiet = false } = {}) {
  const headers = { 'X-App': '1' };
  if (TRY) headers['X-Practice'] = TRY;
  if (quiet) headers['X-Quiet'] = '1';
  if (body !== undefined && !(body instanceof FormData)) headers['Content-Type'] = 'application/json';
  let r;
  try {
    r = await fetch(url, { method, headers, body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body), signal: AbortSignal.timeout(body instanceof FormData ? 120000 : 15000) });
  } catch { throw new ApiError(T('No internet now'), 0, 'offline'); }
  const data = r.headers.get('content-type')?.includes('json') ? await r.json() : null;
  if (r.ok) return data;
  if (r.status === 410 && data?.kind === 'practice') { endPractice(); throw new ApiError(T('The practice is over'), 410, 'practice'); }
  if (r.status === 401 && (data?.kind === 'locked' || data?.kind === 'signin')) onLocked(data.kind);
  throw Object.assign(new ApiError(T(data?.error || 'Something went wrong. Please try again'), r.status, data?.kind), { old: data?.old });
}
export const get = (u, o) => api('GET', u, undefined, o);
export const post = (u, b = {}) => api('POST', u, b);

/** Loads a page of data, and loads it again whenever anything in the clinic changes. */
export function useLive(url, { every = 30, onData } = {}) {
  const [data, setData] = useState(null), [problem, setProblem] = useState(null);
  const last = useRef(0), busy = useRef(false), again = useRef(false), keep = useRef(onData);
  keep.current = onData;
  const load = useCallback(async (quiet = true) => {
    if (busy.current) { again.current = true; return; }
    busy.current = true;
    try {
      const d = await get(url, { quiet });
      last.current = Date.now(); if (d.now) setClock(d.now); setData(d); setProblem(null); keep.current?.(d);
    } catch (e) { setProblem(e); } finally {
      busy.current = false;
      if (again.current) { again.current = false; load(); }
    }
  }, [url]);
  useEffect(() => {
    load(false);
    const es = new EventSource(own('/api/live'));
    es.onmessage = () => load();
    es.onopen = () => { if (last.current) load(); };
    const t = setInterval(() => load(), every * 1000), wake = () => !document.hidden && load();
    document.addEventListener('visibilitychange', wake); addEventListener('online', wake); addEventListener('offline', wake);
    return () => { es.close(); clearInterval(t); document.removeEventListener('visibilitychange', wake); removeEventListener('online', wake); removeEventListener('offline', wake); };
  }, [url]);
  return { data, problem, load, setData };
}

// ---------------------------------------------------------------- small pieces
export const Icon = ({ n, s = 20 }) => html`<svg width=${s} height=${s} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" dangerouslySetInnerHTML=${{ __html: ICONS[n] || '' }}></svg>`;
/** Our own logo: the symbol, or with the name. The files are static/img/mark.svg and logo.svg. */
export const Logo = ({ word, h }) => (word ? html`<img src="/static/img/logo.svg" alt=${BRAND} style=${`display:block;height:${h || 34}px;width:auto`}/>` : html`<img class="logo" src="/static/img/mark.svg" alt=${BRAND} style=${`width:${h || 42}px;height:${h || 42}px`}/>`);

let mark = null;
/** The clinic's own colour and logo, for every page. */
export function dress(look) {
  mark = look?.logo || null;
  if (look?.colour) { const s = document.documentElement.style; s.setProperty('--g', look.colour); s.setProperty('--mint', `color-mix(in srgb,${look.colour} 14%,#fff)`); s.setProperty('--gd', `color-mix(in srgb,${look.colour} 84%,#000)`); }
}
/** The clinic's logo. Without one, the first letters of its name. */
export const Mark = ({ name = '', src = mark, size = 42 }) => (src ? html`<img class="logo" src=${src} alt=${name} style=${`width:auto;height:auto;max-width:${size * 1.6}px;max-height:${size}px;object-fit:contain`}/>` : html`<span class="logo mk" role="img" aria-label=${name} style=${`width:${size}px;height:${size}px;font-size:${size * .4}px`}>${name.replace(/^(dr\.?|the)\s+/i, '').split(/\s+/).map((x) => [...x][0]).slice(0, 2).join('').toUpperCase()}</span>`);
/** The clinic from above. Its own name, logo and doctors are on the boards. */
export function Scene({ name = '', logo = null, doctors = [], style = '' }) {
  const text = name.toUpperCase(), size = Math.min(60, 560 / Math.max(6, text.length * 0.68 + (logo ? 3 : 0))), wide = text.length * size * 0.66, w = logo ? size * 1.9 : 0;
  const door = (x, y, d) => d && html`<text transform=${`matrix(.987 -.16 0 1 ${x} ${y})`} fill="#fff" font-weight="700" font-size=${Math.min(20, 160 / Math.max(6, d.name.length * 0.56))}>${d.name}</text>`;
  return html`<svg viewBox="0 0 2000 1180" role="img" aria-label=${name} style=${'display:block;width:100%;height:auto;' + style}><image href="/static/img/clinic.webp" width="2000" height="1180"/>
    <g transform="matrix(1.009 -.1515 .126 1.021 177 248)">${logo && html`<image href=${logo} x=${330 - (wide + w) / 2 - 8} y=${47 - size * 0.62} width=${size * 1.7} height=${size * 1.24} preserveAspectRatio="xMidYMid meet"/>`}<text x=${330 + w / 2} y=${47 + size * 0.36} text-anchor="middle" font-weight="700" font-size=${size} fill="var(--g)" letter-spacing=".5">${text}</text></g>
    ${door(1088, 183, doctors[0])}${door(1428, 131, doctors[1])}</svg>`;
}
export const RunsOn = ({ look, style = '' }) => look?.runs_on && html`<p class="runs" style=${style}>Runs on <img src="/static/img/logo.svg" alt=${look.runs_on}/></p>`;

export const Seg = ({ rows, value, pick, style = '', small }) => html`<div class="seg" role="group" style=${'display:flex;' + style}>${rows.map(([v, w]) => html`<button type="button" key=${v} style=${'flex:1;min-height:44px;' + (small ? 'padding:4px 6px' : '')} aria-pressed=${String(v === value)} onClick=${() => pick(v)}>${w}</button>`)}</div>`;
export const Switch = ({ on, flip, title, note }) => html`<button type="button" class="sw" role="switch" aria-checked=${String(!!on)} onClick=${() => flip(!on)}><span style="flex:1;min-width:0"><span style="display:block;font-weight:600">${title}</span>${note && html`<span class="mut sm">${note}</span>`}</span><span class="track" aria-hidden="true"><i></i></span></button>`;
export const Field = ({ label, children }) => html`<label class="fl"><span>${label}</span>${children}</label>`;

let sayToast = () => {};
/** A short message at the bottom. With `undo`, a button that takes the last step back. */
export const toast = (text, { undo, word, bad } = {}) => sayToast({ text, undo, word, bad, id: Math.random() });
export const oops = (e) => toast(e.message || String(e), { bad: true });
export function Toasts() {
  const [t, set] = useState(null);
  sayToast = set;
  useEffect(() => { if (!t) return; const x = setTimeout(() => set(null), t.undo ? 9000 : 4500); return () => clearTimeout(x); }, [t?.id]);
  if (!t) return null;
  return html`<div class=${'toast' + (t.bad ? ' bad' : '') + (t.undo ? '' : ' solo')} role=${t.bad ? 'alert' : 'status'}><span>${t.text}</span>${t.undo && html`<button type="button" onClick=${() => { set(null); t.undo(); }}>${t.word || T('Undo')}</button>`}</div>`;
}

export function Modal({ title, close, children, wide }) {
  const box = useRef();
  useEffect(() => {
    const before = document.activeElement;
    (box.current.querySelector('[autofocus],input,select,textarea') || box.current.querySelector('button'))?.focus();
    const key = (e) => {
      if (e.key === 'Escape') { e.stopPropagation(); close(); }
      if (e.key === 'Tab') {
        const all = [...box.current.querySelectorAll('button,input,select,textarea,a[href]')].filter((x) => !x.disabled && x.offsetParent);
        if (!all.length) return;
        if (e.shiftKey && document.activeElement === all[0]) { e.preventDefault(); all.at(-1).focus(); } else if (!e.shiftKey && document.activeElement === all.at(-1)) { e.preventDefault(); all[0].focus(); }
      }
    };
    document.addEventListener('keydown', key, true);
    return () => { document.removeEventListener('keydown', key, true); before?.focus?.(); };
  }, []);
  return html`<div class="veil app-veil" onPointerDown=${(e) => e.target === e.currentTarget && close()}><div class="modal" ref=${box} role="dialog" aria-modal="true" aria-label=${title} style=${wide ? 'max-width:760px' : ''}><div class="between" style="margin-bottom:16px"><h2>${title}</h2><button type="button" class="ar" aria-label=${T('Close')} onClick=${close}><${Icon} n="x"/></button></div>${children}</div></div>`;
}

let askUser = () => {};
/** Asks before something that cannot be taken back. Resolves to true or false. */
export const sure = (title, text, yes, danger) => new Promise((done) => askUser({ title, text, yes, danger, done }));
export function Sure() {
  const [q, set] = useState(null);
  askUser = set;
  if (!q) return null;
  const end = (v) => { set(null); q.done(v); };
  return html`<${Modal} title=${q.title} close=${() => end(false)}><p class="mut" style="font-size:16px;margin-bottom:20px">${q.text}</p><div class="row" style="flex-wrap:wrap"><button type="button" class=${'btn' + (q.danger ? ' r' : '')} style="flex:1" onClick=${() => end(true)}>${q.yes}</button><button type="button" class="btn w" style="flex:1" onClick=${() => end(false)}>${T('No, go back')}</button></div><//>`;
}

/** The page frame: menu on the left on a laptop, at the bottom on a phone. */
export function Shell({ nav, view, go, lock, children, size = 0, name }) {
  return html`<div class=${`app big-${size} l-${lang}`}>
    <nav class="rail" aria-label="Pages"><${Mark} name=${name}/>
      ${nav.map(([k, icon, w, end]) => html`${end && html`<span class="sp"></span>`}<button type="button" class="nv" key=${k} aria-current=${view === k ? 'page' : 'false'} onClick=${() => go(k)}><${Icon} n=${icon}/>${w}</button>`)}
      ${!TRY && html`<button type="button" class="nv" onClick=${lock}><${Icon} n="lock"/>${T('Lock')}</button>`}</nav>
    <div class="main">${children}</div><${Toasts}/><${Sure}/></div>`;
}
export const Loading = ({ problem }) => html`<div class="center"><p>${problem ? problem.message : T('Loading')}</p></div>`;

export function LangAndSize({ prefs, save, nolang }) {
  const L = [['en', 'English', 'Main language'], ['ta', 'தமிழ்', 'Tamil'], ['te', 'తెలుగు', 'Telugu']].filter(([c]) => uses(c));
  if (L.length < 2) nolang = true;                 // one language, nothing to choose
  return html`<section class="card">${!nolang && html`<h2>${T('Language')}</h2><p class="mut">${T('For this screen only. Patients always get their own language.')}</p>
    <div role="radiogroup" aria-label=${T('Language')} style="display:flex;flex-wrap:wrap;gap:10px">${L.map(([c, w, s]) => html`<button type="button" class="lang" key=${c} role="radio" lang=${c} aria-checked=${String(prefs.lang === c)} onClick=${() => save({ lang: c })}><b style="font-size:19px;font-weight:600">${w}</b><span class="mut">${T(s)}</span></button>`)}</div>`}
    <h2 style=${nolang ? 'margin:0 0 12px' : 'margin:28px 0 12px'}>${T('Text size')}</h2><${Seg} style="max-width:420px" value=${prefs.text_size} pick=${(v) => save({ text_size: v })} rows=${[[0, T('Normal')], [1, T('Big')], [2, T('Very big')]]}/></section>`;
}

export function ChangePin() {
  const [o, setO] = useState(''), [n, setN] = useState('');
  const go = async (e) => { e.preventDefault(); try { await post('/api/pin/change', { old: o, new: n }); setO(''); setN(''); toast(T('The new PIN is saved')); } catch (x) { oops(x); } };
  return html`<form onSubmit=${go} style="margin-top:26px"><h2 style="margin-bottom:12px">${T('Change my PIN')}</h2><div class="fgrid"><${Field} label=${T('Old PIN')}><input class="in" type="password" inputmode="numeric" autocomplete="off" maxlength="6" value=${o} onInput=${(e) => setO(e.target.value)}/><//><${Field} label=${T('New PIN, 4 to 6 numbers')}><input class="in" type="password" inputmode="numeric" autocomplete="new-password" maxlength="6" value=${n} onInput=${(e) => setN(e.target.value)}/><//></div><button class="btn w" style="margin-top:12px" disabled=${!o || n.length < 4}>${T('Save PIN')}</button></form>`;
}

/** Makes a phone photo smaller before sending it, so a slow line is enough. A PDF goes as it is. */
export async function smaller(file) {
  if (!file.type.startsWith('image/') || file.size < 900000) return file;
  try {
    const im = await createImageBitmap(file, { imageOrientation: 'from-image' }), k = Math.min(1, 2000 / Math.max(im.width, im.height));
    const c = document.createElement('canvas'); c.width = im.width * k; c.height = im.height * k;
    c.getContext('2d').drawImage(im, 0, 0, c.width, c.height);
    const b = await new Promise((r) => c.toBlob(r, 'image/jpeg', 0.86));
    return b && b.size < file.size ? new File([b], 'photo.jpg', { type: 'image/jpeg' }) : file;
  } catch { return file; }
}
