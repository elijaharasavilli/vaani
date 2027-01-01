// The front desk and medical counter.
import { html, useState, useEffect, useRef, T, Icon, Seg, Shell, Modal, Field, Loading, LangAndSize, ChangePin, api, get, post, useLive, toast, oops, sure, rupees, nameOf, langRows, phoneShort, smaller, clock12, clinicTime, setClock, BOX, own, TRY, Scene } from './core.js';
import { PracticeCard } from './practice.js';
import { Paper, printSlips } from './slip.js';
import { ScanBox, useScanner } from './scan.js';
import { Report } from './report.js';
import { Calls } from './calls.js';
import { inside, nextStep, play, tvData } from './line.js';
import { Rooms } from './rooms.js';
import { JoinTv } from './join.js';
import { readBoxes } from './boxes.js';
import { NextVisit } from './next.js';

const keep = { get: (k) => { try { return JSON.parse(localStorage.getItem(BOX + k)); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(BOX + k, JSON.stringify(v)); } catch { /* storage is full or off */ } } };
const pad = (n) => String(n).padStart(2, '0');
const localNow = () => { const d = clinicTime(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; };
const TAG = { waiting: ['g', 'Here'], booked: ['', 'Booked'], counter: ['a', 'Collect'], inside: ['b', 'Inside'], done: ['g', 'Done'], test: ['b', 'At test'], missed: ['r', 'Did not come'], cancelled: ['r', 'Cancelled'] };
export const BY = { whatsapp: 'WhatsApp', call: 'Phone call', online: 'Online', walkin: 'Walk in' };
const COLORS = { whatsapp: '#0F5A48', call: '#8DB4EE', online: '#7FC1A9', walkin: '#B4C0BB' };
const sexWord = (v) => [v.age, v.sex && T({ M: 'male', F: 'female', O: 'other' }[v.sex])].filter((x) => x !== null && x !== undefined && x !== '').join(', ');
let BOXES = [7, 15, 30, 60];          // the numbers on the slip, from the clinic's settings
const isSoon = (v) => v.soon_at !== null && v.soon_at !== undefined && !v.urgent;
const who = (h) => [h.age !== null && h.age !== undefined && h.age !== '' ? T('Age {n}', { n: h.age }) : '', h.area, h.pno].filter(Boolean).join(' · ');
const noPhoto = (v) => !v.slips?.length && v.consent !== 'no' && v.id > 0;
/** One or more photos of today's slip. */
async function sendPhotos(v, files) {
  for (const f of files) {
    const b = new FormData(), read = await readBoxes(f, BOXES); b.append('file', await smaller(f)); b.append('kind', 'slip'); if (read) b.append('boxes', JSON.stringify(read));
    const r = await api('POST', `/api/visit/${v.id}/photo`, b);
    toast(r.blurred ? T('This photo looks blurred. Take one more.') : T('The photo is saved'), { bad: r.blurred });
  }
}
const ini = (n) => n.split(/\s+/).map((x) => [...x][0]).slice(0, 2).join('').toUpperCase();

export function Desk({ me, lock, reload }) {
  const [view, setView] = useState('today'), [modal, setModal] = useState(null), [prefs, setPrefs] = useState(me.prefs);
  const live = useLive('/api/desk', { onData: (d) => { keep.set('desk', d); keep.set('me', me); keep.set('ahead', new Date(d.now) - Date.now()); } });
  const offline = live.problem?.kind === 'offline';
  useEffect(() => { if (me.look?.logo) new Image().src = me.look.logo; }, [me.look?.logo]);      // kept by the browser, so a slip has its logo without internet too
  const [waitingSync, setWaitingSync] = useState(() => keep.get('sync') || []), [walks, setWalks] = useState(() => keep.get('walks') || []), [cam, setCam] = useState(null);
  useEffect(() => { get('/api/camera', { quiet: true }).then(setCam).catch(() => {}); }, [live.data]);
  if (!live.data && offline) setClock(Date.now() + (keep.get('ahead') || 0));
  const paperOf = (w, p = keep.get('pack')) => { const s = p?.spare?.find((x) => x.doctor === w.doctor)?.slip; return s && { ...s, name: w.name, age: [w.age, w.sex].filter((x) => x !== null && x !== '').join(' / '), token: w.token, qr: w.qr }; };
  const [steps, setSteps] = useState(() => keep.get('steps') || []), [again, setAgain] = useState({}), sending = useRef(false), pressing = useRef(false);
  const unsent = waitingSync.length + walks.length + steps.length > 0, off = offline || unsent;
  const rows = walks.map((x) => ({ ...x, id: -x.number, token: x.token, state: 'waiting', offline: true, about: '', source: 'walkin', lane: 'ontime', come: x.at, arrived_at: x.at, soon_at: null, senior: x.age !== '' && x.age !== null && +x.age >= (live.data?.senior?.age ?? 65), pno: '', no_wa: false, come_at: '', allergy: '', slips: [], consent: '', old_done: true, calls: 0, due: 0, misses: 0, paper: paperOf(x) }));
  if (live.data?.visit.boxes) BOXES = live.data.visit.boxes;
  const base = live.data || (offline ? keep.get('desk') : null), data = base && (unsent || Object.keys(again).length) ? play(base, { arrived: waitingSync, walks: rows, steps, again }) : base;

  // the TV window on this computer gets everything from here while there is no internet
  const bus = useRef(null), feed = useRef(null);
  feed.current = off && data?.tv ? tvData(data) : null;
  useEffect(() => {
    if (!window.BroadcastChannel) return;
    const b = bus.current = new BroadcastChannel(BOX), tell = () => feed.current && b.postMessage({ tv: feed.current });
    b.onmessage = (e) => e.data.hello && tell();
    const t = setInterval(tell, 4000);
    return () => { clearInterval(t); b.close(); };
  }, []);
  useEffect(() => { if (feed.current) bus.current?.postMessage({ tv: feed.current }); }, [off, waitingSync, walks, steps, again]);
  useEffect(() => { if (!off) { bus.current?.postMessage({ tv: null }); setAgain({}); } }, [off]);

  /** The buttons of one room. Without internet the same step is kept here, and played on the server later. */
  const saveSteps = (x) => { keep.set('steps', x); setSteps(x); };
  const press = async (d, kind, value) => {
    if (pressing.current) return;
    const slow = kind === 'missing' && inside(data.visits, d.id), since = slow && slow.called_at ? (clinicTime() - new Date(slow.called_at)) / 1000 : 999;
    if (slow && (slow.senior || slow.soon_at !== null) && since < 90 && !(await sure(T('Wait a little more?'), T('{t} was called only a moment ago and may need time to walk.', { t: slow.token }), T('Not here, call the next one')))) return;
    pressing.current = true;
    const cur = inside(data.visits, d.id), p = `/api/room/${d.id}/`, undo = (u, b) => () => post(p + u, b).then(() => live.load(), oops), who = nameOf(d);
    try {
      if (!off) {
        try {
          if (kind === 'here') { const r = await post(p + 'here'); toast(r.token ? T('{d} is here. {t} goes in.', { d: who, t: r.token }) : T('{d} is here', { d: who }), { undo: undo('here/undo') }); }
          else if (kind === 'next') { await post(p + 'next', { expect: cur ? cur.id : null }); if (cur) toast(T('{t} is finished', { t: cur.token }), { undo: undo('bring-back'), word: T('Bring back') }); }
          else if (kind === 'again') { await post(p + 'again'); toast(T('The TV calls {t} again', { t: cur.token })); }
          else if (kind === 'missing') { const r = await post(p + 'not-here', { expect: cur.id }); toast(r.waits ? T('{t} is called again later', { t: cur.token }) : T('{t} was not here twice. Print the slip when the patient comes.', { t: cur.token }), { undo: undo('not-here/undo', { visit: r.visit }) }); }
          else if (kind === 'break') await post(p + 'break', { minutes: value });
          live.load(); return;
        } catch (e) { if (e.kind !== 'offline' || kind === 'break') { oops(e); live.load(); return; } }
      }
      if (data.now.slice(0, 10) !== localNow().slice(0, 10)) return toast(T('Today’s list is not on this device. It needs the internet once.'), { bad: true });
      if (kind === 'again') { setAgain({ ...again, [d.id]: (again[d.id] || 0) + 1 }); return toast(T('The TV calls {t} again', { t: cur.token })); }
      const before = keep.get('steps') || [], step = nextStep(data, d.id, localNow(), kind === 'missing');
      if (kind === 'here' && !step.into) return toast(T('Nobody is waiting'), { bad: true });
      saveSteps([...before, step]); live.load();
      toast(kind === 'here' ? T('{d} is here', { d: who }) : kind === 'missing' ? T('{t} is called again later', { t: cur.token }) : cur ? T('{t} is finished', { t: cur.token }) : T('Saved'), { undo: () => saveSteps((keep.get('steps') || []).filter((x) => x.at !== step.at || x.doctor !== step.doctor || x.into !== step.into)), word: kind === 'next' && cur ? T('Bring back') : undefined });
    } finally { pressing.current = false; }
  };

  // keep today's slips ready, so printing goes on without internet
  const booked = data ? data.visits.filter((v) => v.state === 'booked').length : 0;
  useEffect(() => { if (!live.data || offline) return; const t = setTimeout(() => get('/api/desk/pack', { quiet: true }).then((p) => keep.set('pack', p)).catch(() => {}), 1500); return () => clearTimeout(t); }, [booked, offline, !!live.data, waitingSync.length, walks.length]);
  useEffect(() => { // the internet is back: tell the server who came meanwhile
    if (offline || !live.data || !unsent || sending.current) return;
    sending.current = true;
    const send = { arrived: waitingSync, walkins: walks.map(({ doctor, session, number, code, name, phone, age, sex, lang, at, area, way }) => ({ doctor, session, number, code, name, phone, age, sex, lang, at, area: area || '', no_wa: way === 'calls' })), steps };
    post('/api/desk/sync', send).then(async (r) => { await live.load(); keep.set('sync', []); setWaitingSync([]); keep.set('walks', []); setWalks([]); saveSteps([]); r.changes.forEach((c) => sure(T('One token changed'), T('{n} has {a} on the paper. It is {b} now. Please write the new token on the slip.', { n: c.name, a: c.old, b: c.new }), T('I wrote it'))); toast(r.done ? T('Internet is back. {n} arrivals are saved.', { n: r.done }) : T('Internet is back. Everything is saved.')); }).catch(() => {}).finally(() => { sending.current = false; });
  }, [offline, live.data, unsent]);

  /** A walk in while there is no internet: a spare token, printed at once. */
  const walkOffline = async (f, doctor) => {
    const p = keep.get('pack'), s = p?.day === localNow().slice(0, 10) && p.spare?.find((x) => x.doctor === doctor), t = s && s.tokens.find((x) => !walks.some((w) => w.doctor === doctor && w.number === x.number));
    if (!t) { toast(T('No spare token is left on this device. Write a slip by hand for now.'), { bad: true }); return false; }
    const next = [...walks, { ...f, age: f.age === '' ? null : +f.age, doctor, session: s.session, number: t.number, token: t.token, code: t.code, qr: t.qr, at: localNow() }];
    keep.set('walks', next); setWalks(next); setModal(null);
    toast(T('Token {t} for {n}', { t: t.token, n: f.name }));
    await printSlips([paperOf(next.at(-1), p)]);
    return true;
  };
  const print = async (v, again) => {
    const w = v.id < 0 && walks.find((x) => x.code === v.code);
    if (w) return printSlips([paperOf(w)]);
    try {
      const d = await get(`/api/visit/${v.id}/print`);
      if (!again) await post(`/api/visit/${v.id}/arrive`);
      live.load();
      await printSlips([d]);
      if (!again) toast(T('{t} is printed and in the queue', { t: v.token }), { undo: () => post(`/api/visit/${v.id}/arrive/undo`).then(() => live.load(), oops) });
    } catch (e) {
      if (e.kind !== 'offline') return oops(e);
      const p = keep.get('pack'), d = p?.slips?.[v.id];
      if (!d || p.day !== localNow().slice(0, 10)) return toast(T('This slip is not kept on this device. Write it by hand for now.'), { bad: true });
      if (!again) { const next = [...waitingSync.filter((x) => x.id !== v.id), { id: v.id, at: localNow() }]; keep.set('sync', next); setWaitingSync(next); }
      await printSlips([d]);
      if (!again) toast(T('{t} is printed. It joins the queue when the internet is back.', { t: v.token }));
    }
  };
  // a staff phone scanned a QR: this laptop prints the slip, one after the other
  const taken = useRef(new Set()), row = useRef(Promise.resolve());
  const job = (j) => {
    if (taken.current.has(j.id)) return;
    taken.current.add(j.id);
    row.current = row.current.then(async () => {
      let r;
      try { r = await post(`/api/print-jobs/${j.id}/take`); } catch (e) { taken.current.delete(j.id); if (e.kind !== 'again') oops(e); return; }
      try {
        live.load(); await printSlips([r.slip]); await post(`/api/print-jobs/${j.id}/end`, { ok: true });
        toast(T('{t} is printed and in the queue', { t: j.token }), r.new ? { undo: () => post(`/api/visit/${r.visit}/arrive/undo`).then(() => live.load(), oops) } : {});
      } catch (e) { post(`/api/print-jobs/${j.id}/end`, { ok: false }).catch(() => {}); oops(e); }
    });
  };
  const jobs = offline ? [] : live.data?.jobs || [], asking = jobs.find((j) => j.ask && !taken.current.has(j.id));
  useEffect(() => { jobs.filter((j) => !j.ask).forEach(job); }, [live.data]);
  const found = useRef();
  const savePrefs = async (x) => { try { await api('PATCH', '/api/prefs', x); setPrefs({ ...prefs, ...x }); await reload(); } catch (e) { oops(e); } };
  const nav = [['today', 'layout-dashboard', T('Today')], ['pat', 'users', T('Patients')], ...(me.phone?.way !== 'off' || data?.to_call ? [['calls', 'phone', T('Calls')]] : []), ['rep', 'chart-column', T('Report')], ['set', 'settings', T('Settings'), 1]];
  return html`<${Shell} name=${me.clinic.name} nav=${nav} view=${view} go=${setView} lock=${lock} size=${prefs.text_size}>
    ${offline && html`<p class="off" role="status"><${Icon} n="wifi-off"/>${T('No internet. Print slips and press Next here. The TV on this computer goes on. Everything is saved when it comes back.')}</p>`}
    ${view === 'today' && (data ? html`<${Today} ...${{ calls: () => setView('calls'), data, me, live, print, setModal, offline, found, cam, press, off }}/>` : html`<${Loading} problem=${live.problem}/>`)}
    ${view === 'pat' && html`<${Patients}/>`}
    ${view === 'calls' && html`<${Calls}/>`}
    ${view === 'rep' && html`<header class="top"><h1>${T('Report')}</h1></header><${Report} names/>`}
    ${view === 'set' && html`<header class="top"><h1>${T('Settings')}</h1></header><div class="set"><${LangAndSize} prefs=${prefs} save=${savePrefs}/><section class="card"><h2>${T('Printer')}</h2><p class="mut">${T('Print one test slip and look at it.')}</p><button type="button" class="btn w" onClick=${() => setModal(['check'])}><${Icon} n="printer"/>${T('Print a test slip')}</button><${ChangePin}/><p class="mut sm" style="margin-top:22px">${T('Timings, fees and the slip are changed by the clinic owner.')}</p></section>${!TRY && html`<section class="card"><h2>${T('Staff phone')}</h2><p class="mut" style="margin-bottom:14px">${T('Scan a patient’s QR with the phone, and this laptop prints the slip. The phone also takes the photos.')}</p><button type="button" class="btn w" onClick=${() => setModal(['cam'])}><${Icon} n="smartphone"/>${cam?.used ? T('The phone is connected') : T('Connect a phone')}</button><p class="mut sm" style="margin-top:14px">${T('Keep this page open here. To print without the print window, ask for the one time Chrome setting.')}</p></section><section class="card"><${JoinTv}/></section><${PracticeCard}/>`}</div>`}
    ${modal?.[0] === 'walkin' && html`<${WalkIn} start=${modal[1]} data=${data} offline=${offline} walkOffline=${walkOffline} close=${() => setModal(null)} done=${(v) => { setModal(null); live.load(); if (v) print(v, true); }}/>`}
    ${modal?.[0] === 'old' && html`<${OldSlip} x=${modal[1]} data=${data} close=${() => setModal(null)} other=${(x) => setModal(['walkin', x])} done=${(v) => { setModal(null); live.load(); if (v) print(v); }}/>`}
    ${modal?.[0] === 'papers' && html`<${Papers} v=${modal[1]} close=${() => { setModal(null); live.load(); }}/>`}
    ${modal?.[0] === 'edit' && html`<${Edit} v=${modal[1]} close=${() => { setModal(null); live.load(); }}/>`}
    ${modal?.[0] === 'scan' && html`<${ScanBox} close=${() => setModal(null)} phone=${() => setModal(['cam'])} found=${(c) => { setModal(null); found.current?.(c); }}/>`}
    ${asking && html`<${Modal} title=${T('Print this slip?')} close=${() => post(`/api/print-jobs/${asking.id}/end`, { ok: false }).then(() => live.load(), oops)}><div style="text-align:center;padding:4px 0 20px"><b style="display:block;font-size:56px;line-height:1.1;font-weight:700">${asking.token}</b><span style="font-size:21px;font-weight:600">${asking.name}${asking.age !== null ? `, ${asking.age}` : ''}</span></div><div class="row"><button type="button" autofocus class="btn" style="flex:1;min-height:58px" onClick=${() => { job(asking); live.load(); }}><${Icon} n="printer"/>${T('Print slip')}</button><button type="button" class="btn w" style="flex:1" onClick=${() => post(`/api/print-jobs/${asking.id}/end`, { ok: false }).then(() => live.load(), oops)}>${T('Not now')}</button></div><//>`}
    ${modal?.[0] === 'check' && html`<${PrintCheck} close=${() => { setModal(null); live.load(); }}/>`}
    ${modal?.[0] === 'cam' && html`<${PhoneCamera} close=${() => { setModal(null); live.load(); }}/>`}
    ${modal?.[0] === 'nophoto' && html`<${NoPhoto} data=${data} live=${live} phone=${() => setModal(['cam'])} close=${() => setModal(null)}/>`}
    ${modal?.[0] === 'photo' && html`<${Modal} title=${modal[1].token + ', ' + modal[1].name} close=${() => setModal(null)} wide><img src=${own(`/api/slip/${modal[1].slips.at(-1)}.jpg`)} alt=${T('Today’s slip')} style="display:block;width:100%;border-radius:8px"/><//>`}
  <//>`;
}

function Today({ calls, data, me, live, print: send, setModal, offline, found, cam, press, off }) {
  const [doc, setDoc] = useState(0), [tab, setTab] = useState('soon'), [q, setQ] = useState(''), [sel, setSel] = useState(null), [bar, setBar] = useState(null), [feed, setFeed] = useState(0);
  const all = data.visits.filter((v) => v.state !== 'cancelled'), V = all.filter((v) => !doc || v.doctor === doc), dmap = Object.fromEntries(data.doctors.map((d) => [d.id, d]));
  const by = (...s) => V.filter((v) => s.includes(v.state));
  const wait = by('waiting').sort((a, b) => a.place - b.place), soon = by('booked').sort((a, b) => a.come.localeCompare(b.come)), now = [...by('counter'), ...by('inside'), ...by('test')], done = by('done');
  const came = V.length - soon.length - by('missed').length, D = data.doctors.filter((d) => !doc || d.id === doc);
  const waits = D.flatMap((d) => d.waits || []), avg = waits.length ? Math.round(waits.reduce((a, b) => a + b, 0) / waits.length) : null;
  const cash = done.filter((v) => v.paid_by === 'cash').reduce((a, v) => a + v.fee, 0), upi = done.filter((v) => v.paid_by === 'upi').reduce((a, v) => a + v.fee, 0);
  const print = (v, again) => { setSel(v.id); return send(v, again); };       // stay on this patient after printing
  const pick = (id) => { setSel(id); if (innerWidth < 981) setTimeout(() => document.querySelector('.det')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60); };
  const long = wait.filter((v) => v.senior && !isSoon(v) && !v.urgent && v.place > 0 && v.arrived_at && (new Date(data.now) - new Date(v.arrived_at)) / 60000 >= (data.senior?.wait ?? 30));
  const holes = V.filter((v) => v.state === 'done' && noPhoto(v)).length;
  const cur = all.find((v) => v.id === sel) || soon[0] || now[0] || wait[0] || done[0] || null;

  const act = async (f, text, undo) => { try { await f(); live.load(); if (text) toast(text, { undo }); } catch (e) { oops(e); } };
  found.current = async (code) => {
    setQ('');
    try {
      const r = await post('/api/scan', { code }), v = data.visits.find((x) => x.id === r.id);
      setDoc(0); pick(r.id); setFeed((n) => n + 1);
      if (r.state === 'booked' && v) print(v);
      else if (r.state === 'waiting') toast(T('{t} has already arrived', { t: r.token }));
      else if (r.state === 'counter') setTab('now');
    } catch (e) {
      const p = e.kind === 'offline' && keep.get('pack'), id = p && Object.keys(p.slips).find((k) => all.find((v) => v.id === +k)?.code === code.split('/').at(-1).toUpperCase());
      if (e.old) return setModal(['old', e.old]);
      if (id) { const v = all.find((x) => x.id === +id); pick(v.id); if (v.state === 'booked') print(v); else toast(T('{t} has already arrived', { t: v.token })); } else oops(e);
    }
  };
  useScanner((c) => found.current(c));

  const s = q.trim().toLowerCase(), digits = s.replace(/\D/g, '');
  const list = s ? all.filter((v) => v.name.toLowerCase().includes(s) || v.token.toLowerCase() === s || v.token.replace(/\D/g, '') === s || v.pno?.toLowerCase() === s || (digits.length > 2 && v.phone.includes(digits))) : { wait, soon, now: [...now, ...done.slice().reverse()] }[tab];
  const bars = {}; D.forEach((d) => Object.entries(d.came || {}).forEach(([k, x]) => { bars[k] ||= {}; Object.entries(x).forEach(([a, n]) => { bars[k][a] = (bars[k][a] || 0) + n; }); }));
  const BK = Object.keys(bars).sort(), sum = (x) => Object.values(x).reduce((a, b) => a + b, 0), top = Math.max(4, ...BK.map((k) => sum(bars[k]))), bk = BK.includes(bar) ? bar : BK.at(-1);
  const src = Object.keys(BY).map((k) => [k, V.filter((v) => v.source === k).length]).filter((x) => x[1]);
  const rooms = D.slice(0, 2), counter = by('counter');
  const start = D.find((d) => d.session)?.session;

  return html`<div class="notes">
    ${data.check.due && html`<div class="card between" style="flex-wrap:wrap;padding:12px 16px"><span class="row"><${Icon} n="printer"/><span><b style="font-weight:600">${T('Print one test slip before patients come')}</b><span class="mut sm" style="display:block">${T('So nobody waits because of paper or a loose cable.')}</span></span></span><button type="button" class="btn w" onClick=${() => setModal(['check'])}>${T('Print a test slip')}</button></div>`}
    ${data.check.ok === false && html`<div class="card between" style="flex-wrap:wrap;padding:12px 16px;background:var(--rdl)"><span class="row" style="color:var(--rd)"><${Icon} n="triangle-alert"/><b style="font-weight:600">${T('The test slip did not print right')}</b></span><button type="button" class="btn w" onClick=${() => setModal(['check'])}>${T('Try again')}</button></div>`}
    ${data.callers > 0 && !offline && html`<div class="card between" style="flex-wrap:wrap;padding:12px 16px"><span class="row"><${Icon} n="phone"/><span><b style="font-weight:600">${data.callers === 1 ? T('1 caller needs you') : T('{n} callers need you', { n: data.callers })}</b><span class="mut sm" style="display:block">${T('A call back, or a name to look at.')}</span></span></span><button type="button" class="btn w" onClick=${calls}>${T('Open calls')}</button></div>`}
    ${long.length > 0 && html`<div class="card between" style="flex-wrap:wrap;padding:12px 16px;background:#FFF6DC"><span class="row"><${Icon} n="clock"/><span><b style="font-weight:600">${long.length === 1 ? T('1 senior has waited more than {m} minutes', { m: data.senior.wait }) : T('{n} seniors have waited more than {m} minutes', { n: long.length, m: data.senior.wait })}</b><span class="mut sm" style="display:block">${long.slice(0, 3).map((v) => `${v.token} ${v.name}, ${v.age}`).join(' · ')}</span></span></span><button type="button" class="btn w" onClick=${() => { setDoc(0); setQ(''); setTab('wait'); pick(long[0].id); }}>${T('Show')}</button></div>`}
    ${data.to_call > 0 && !offline && html`<div class="card between" style="flex-wrap:wrap;padding:12px 16px"><span class="row"><${Icon} n="phone"/><span><b style="font-weight:600">${data.to_call === 1 ? T('1 patient to call about the next visit') : T('{n} patients to call about the next visit', { n: data.to_call })}</b><span class="mut sm" style="display:block">${T('They have no WhatsApp.')}</span></span></span><button type="button" class="btn w" onClick=${calls}>${T('Open calls')}</button></div>`}
    ${holes > 0 && !offline && html`<div class="card between" style="flex-wrap:wrap;padding:12px 16px"><span class="row"><${Icon} n="camera"/><span><b style="font-weight:600">${holes === 1 ? T('1 slip has no photo') : T('{n} slips have no photo', { n: holes })}</b><span class="mut sm" style="display:block">${T('Take it today. Then the doctor sees it next time.')}</span></span></span><button type="button" class="btn w" onClick=${() => setModal(['nophoto'])}>${T('Show them')}</button></div>`}</div>
    <header class="top"><h1>${T('Front desk')}</h1>
      ${data.doctors.length > 1 && html`<div class="seg dseg" role="group" aria-label=${T('Doctors')} style="background:#fff;border-radius:14px;padding:4px"><button type="button" style="min-height:44px" aria-pressed=${String(!doc)} onClick=${() => setDoc(0)}>${T('All doctors')}</button>${data.doctors.map((d) => html`<button type="button" key=${d.id} style="min-height:44px" aria-pressed=${String(doc === d.id)} onClick=${() => setDoc(d.id)}>${nameOf(d).replace(/^(Dr\.|டாக்டர்|డాక్టర్) (\S\.\s)?/, '$1 ')}</button>`)}</div>`}
      <span class="sp hidem"></span>
      <label class="srch"><${Icon} n="search"/><input id="find" type="search" aria-label=${T('Name, phone or token')} placeholder=${T('Name, phone or token')} value=${q} onInput=${(e) => setQ(e.target.value)} autocomplete="off"/></label>
      <button type="button" class="btn w" onClick=${() => setModal(['walkin'])}><${Icon} n="user-plus"/>${T('Walk in')}</button>
      <button type="button" class="btn" onClick=${() => setModal(['scan'])}><${Icon} n="scan-qr-code"/>${T('Scan QR')}</button></header>

    <${Rooms} data=${data} doctors=${D} press=${press} off=${off}/>
    <div class="kp">
      <section class="card"><div class="hd" style="margin:0"><span class="mut">${T('Booked')}</span><span class="num">${V.length}</span></div><div><div style="display:flex;gap:3px;height:7px">${src.map(([k, n]) => html`<span key=${k} title=${T(BY[k])} style=${`flex:${n};background:${COLORS[k]};border-radius:4px`}></span>`)}</div><div class="sm mut" style="display:flex;gap:2px 10px;flex-wrap:wrap;margin-top:6px">${src.map(([k, n]) => html`<span key=${k}>${T(BY[k])} ${n}</span>`)}</div></div></section>
      <section class="card"><div class="hd" style="margin:0"><span class="mut">${T('Arrived')}</span><span class="num">${came}</span></div><div><div style="height:7px;background:#E4EAE7;border-radius:4px"><span style=${`display:block;height:7px;border-radius:4px;background:var(--g);width:${V.length ? (came / V.length) * 100 : 0}%`}></span></div><div class="sm mut" style="margin-top:6px">${soon.length} ${T('not here yet')}</div></div></section>
      <section class="card"><div class="hd" style="margin:0"><span class="mut">${T('Average wait')}</span><span class="num">${avg === null ? '–' : avg}<span style="font-size:14px;font-weight:500;letter-spacing:0"> ${avg === null ? '' : T('min')}</span></span></div><div class="sm mut">${D.filter((d) => d.pace).map((d) => T('{n} min for each patient', { n: Math.round(d.pace) }))[0] || ''}</div></section>
      <section class="card"><div class="hd" style="margin:0"><span class="mut">${T('Collected')}</span><span class="num">${rupees(cash + upi)}</span></div><div class="sm mut" style="display:flex;justify-content:space-between;flex-wrap:wrap"><span>${T('Cash')} ${rupees(cash)}</span><span>UPI ${rupees(upi)}</span></div></section>
      <section class="card wide" style="flex-direction:row;align-items:center"><div style="align-self:stretch;display:flex;flex-direction:column;justify-content:space-between"><span class="mut">${T('Seen')}</span><span class="num">${done.length + counter.length}<span class="mut" style="font-size:15px;font-weight:500;letter-spacing:0"> / ${V.length}</span></span></div><svg viewBox="0 0 120 66" style="width:112px;height:62px" aria-hidden="true"><path d="M10 60a50 50 0 0 1 100 0" fill="none" stroke="#E4EAE7" stroke-width="12" stroke-linecap="round"/><path d="M10 60a50 50 0 0 1 100 0" fill="none" stroke="var(--g)" stroke-width="12" stroke-linecap="round" pathLength="100" stroke-dasharray=${`${V.length ? ((done.length + counter.length) / V.length) * 100 : 0} 200`} style=${done.length + counter.length ? '' : 'display:none'}/></svg></section>
    </div>

    <div class="grid">
      <div class="col">
        <section class="card live" aria-label=${T('Clinic now')}><div style="position:absolute;left:16px;top:14px;z-index:2"><h2>${T('Clinic now')}</h2>${start && html`<p class="mut sm">${start.name}, ${clock12(start.start)} – ${clock12(start.end)}</p>`}</div>
          <${Scene} name=${me.clinic.name} logo=${me.look?.logo} doctors=${data.doctors} style="aspect-ratio:2000/1180"/>
          <button type="button" class="lab" style="left:29%;top:46%" onClick=${() => { setTab('wait'); setQ(''); if (wait[0]) setSel(wait[0].id); }}><b>${wait.length} ${T('waiting')}</b><span class="mut">${T('Waiting room')}</span></button>
          <button type="button" class="lab" style="left:42%;top:35%" onClick=${() => { setTab('now'); setQ(''); if (counter[0]) pick(counter[0].id); }}><b>${counter.length ? T('{t} collecting', { t: counter[0].token }) : T('Counter is free')}</b><span class="mut">${T('Medical counter')}</span></button>
          ${rooms.map((d, i) => { const v = all.find((x) => x.doctor === d.id && x.state === 'inside'); return html`<button type="button" class="lab" key=${d.id} style=${i ? 'left:80%;top:24%' : 'left:62%;top:30%'} onClick=${() => { setTab('now'); setQ(''); if (v) pick(v.id); }}><b>${d.leave ? T('On leave') : v ? T('{t} inside', { t: v.token }) : T('Nobody inside')}</b><span class="mut">${[d.room ? T('Room {n}', { n: d.room }) : nameOf(d), v && T('{n} min', { n: v.inside_minutes })].filter(Boolean).join(', ')}</span></button>`; })}</section>
        <div class="two" style="flex:1">
          <section class="card" style="display:flex;flex-direction:column"><div class="hd" style="margin-bottom:2px"><h2>${T('Arrivals')}</h2></div>
            ${BK.length ? html`<p class="sm mut" style="min-height:20px">${clock12(bk)}, ${sum(bars[bk])} ${T('came')}</p><div style="flex:1;min-height:104px;max-height:190px;display:flex;gap:6px;align-items:stretch;margin-top:6px">${BK.map((k) => html`<button type="button" class="bar" key=${k} aria-label=${`${clock12(k)}, ${sum(bars[k])}`} onClick=${() => setBar(k)} onMouseEnter=${() => setBar(k)}>${Object.keys(BY).filter((x) => bars[k][x]).reverse().map((x) => html`<span key=${x} style=${`display:block;height:${(bars[k][x] / top) * 100}%;background:${COLORS[x]};border-radius:4px;${k === bk ? 'outline:2px solid #14211D;outline-offset:1px' : ''}`}></span>`)}</button>`)}</div><div class="sm mut" style="display:flex;justify-content:space-between;margin-top:6px"><span>${clock12(BK[0])}</span>${BK.length > 1 && html`<span>${clock12(BK.at(-1))}</span>`}</div>` : html`<p class="mut" style="padding:12px 0">${T('Nobody has come yet.')}</p>`}</section>
          <section class="card"><div class="hd"><h2>${T('Going home')}</h2><span class="chip g">${done.length} ${T('done')}</span></div>${[...counter, ...done.slice().reverse()].slice(0, 4).map((v) => html`<button type="button" class="line" key=${v.id} style="width:100%;border-width:1px 0 0;border-style:solid;background:transparent;text-align:left" onClick=${() => { setTab('now'); pick(v.id); }}><b style="font-weight:700;width:42px">${v.token}</b><span style="flex:1;min-width:0">${v.name}<span class="mut sm" style="display:block">${v.state === 'counter' ? T('Waiting for tablets') : v.next_visit ? T('Next visit {d}', { d: day(v.next_visit) }) : T('No next visit')}</span></span><span class=${'chip ' + (v.state === 'counter' ? 'a' : 'g')}>${v.state === 'counter' ? T('Collect') : v.paid_by === 'upi' ? 'UPI' : T(v.paid_by === 'cash' ? 'Cash' : 'Free')}</span></button>`)}${!done.length && !counter.length && html`<p class="mut" style="padding:12px 0">${T('Nobody has finished yet.')}</p>`}</section>
        </div>
      </div>

      <section class="card quc" style="padding:16px 10px 10px;display:flex;flex-direction:column;min-height:420px"><div style="padding:0 6px 10px"><h2 style="margin-bottom:10px">${T('Today’s queue')}</h2><${Seg} small value=${s ? null : tab} pick=${(k) => { setQ(''); setTab(k); }} rows=${[['wait', `${T('Waiting')} ${wait.length}`], ['now', `${T('Now')} ${now.length}`], ['soon', `${T('To come')} ${soon.length}`]]}/></div>
        <div style="flex:1 1 0;min-height:300px;overflow:auto" class="ql">${list.map((v) => { const b = dmap[v.doctor] && data.doctors.indexOf(dmap[v.doctor]) % 2; return html`<button type="button" class="qr" key=${v.id} aria-pressed=${String(cur?.id === v.id)} onClick=${() => pick(v.id)}><span class="tk" style=${`min-width:48px;font-size:15px;background:${b ? '#E1EAFB' : 'var(--mint)'};color:${b ? '#1F4E9F' : 'var(--gd)'}`}>${v.token}</span><span style="flex:1;min-width:0"><span style="display:block;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${v.name}</span><span class="mut sm" style="display:block">${v.misses && ['booked', 'waiting'].includes(v.state) ? T('Called, was not here') : v.state === 'booked' ? T('Come at {t}', { t: v.come_at }) : v.offline && v.state === 'waiting' ? T('Arrived without internet') : v.state === 'waiting' && v.urgent ? T('Goes in next') : v.state === 'waiting' && isSoon(v) ? T('Goes in sooner') : v.state === 'waiting' && v.lane === 'late' ? T('Came late, {t}', { t: v.arrived }) : [sexWord(v), T(BY[v.source])].filter(Boolean).join(', ')}</span></span>${v.senior && !v.urgent && ['booked', 'waiting'].includes(v.state) ? html`<span class="chip" style="background:#FFF0C2;color:#6B4A00">${T('Senior')}</span>` : html`<span class=${'chip ' + ((v.urgent || isSoon(v)) && v.state === 'waiting' ? 'b' : TAG[v.state][0])}>${T(v.urgent && v.state === 'waiting' ? 'Next' : TAG[v.state][1])}</span>`}</button>`; })}
          ${!list.length && html`<p class="mut" style="padding:18px 9px">${s ? T('Nobody by that name today. Try the phone number.') : tab === 'soon' ? T('Everybody who booked is here.') : T('Nobody here now.')}</p>`}</div>
        ${data.wait_list.length > 0 && html`<p class="box sm" style="margin-top:8px">${T('{n} people are on the waiting list. They get a token by themselves when somebody cancels.', { n: data.wait_list.length })}</p>`}</section>

      ${cur ? html`<${Detail} v=${cur} doc=${dmap[cur.doctor]} data=${data} act=${act} print=${print} setModal=${setModal} offline=${offline} feed=${feed} cam=${cam} off=${off} key=${cur.id}/>` : html`<section class="card det center">${T('Nobody has booked yet. A walk in or a booking will show here.')}</section>`}
    </div>`;
}
const day = (iso) => { const d = new Date(iso + 'T00:00'); return `${d.getDate()} ${d.toLocaleString('en-IN', { month: 'short' })}`; };

function Detail({ v, doc, data, act, print, setModal, offline, feed, cam, off }) {
  const [slip, setSlip] = useState(null);
  useEffect(() => { let on = true; const p = v.paper || keep.get('pack')?.slips?.[v.id]; if (p) setSlip(p); if (!offline && v.id > 0) get(`/api/visit/${v.id}/print`, { quiet: true }).then((d) => on && setSlip(d)).catch(() => {}); return () => { on = false; }; }, [v.id, v.name, v.age, v.sex]);
  const p = `/api/visit/${v.id}`, w = slip ? slip.mm[0] : 148;
  const sooner = () => act(async () => { const on = !isSoon(v), r = await post(p + '/soon', { on }); toast(!on ? T('{t} is back in the normal queue', { t: v.token }) : r.before === 0 ? T('{t} goes in next', { t: v.token }) : T('{t} goes in after {n} more', { t: v.token, n: r.before }), { undo: on ? () => act(() => post(p + '/soon', { on: false })) : undefined }); });
  return html`<section class="card det" style="display:flex;flex-direction:column;gap:14px" aria-label=${v.name}>
    <div class="row"><span class="av" style="width:46px;height:46px;font-size:16px">${ini(v.name)}</span><div style="flex:1;min-width:0"><h2 style="font-size:17px;overflow-wrap:anywhere">${v.name}</h2><p class="mut sm">${[sexWord(v), v.area, v.phone ? phoneShort(v.phone) : v.offline ? '' : T('No phone')].filter(Boolean).join(' · ')}</p><p class="mut sm">${v.pno}${v.phone && v.no_wa ? `${v.pno ? ' · ' : ''}${T('No WhatsApp')}` : ''}${v.senior ? html` <span class="chip" style="background:#FFF0C2;color:#6B4A00;margin-left:4px">${T('Senior')}</span>` : ''}</p></div><span class="tk" style=${`height:46px;min-width:46px;padding:0 8px;font-size:20px;${v.state === 'inside' ? 'background:#FFC61A' : ''}`}>${v.token}</span></div>
    ${v.allergy && html`<p class="chip r" style="font-size:14px;padding:8px 12px;white-space:normal"><${Icon} n="triangle-alert" s="17"/>${T('Allergy: {a}', { a: v.allergy })}</p>`}
    ${v.misses > 0 && ['booked', 'waiting'].includes(v.state) && html`<p class="chip a" style="font-size:14px;padding:8px 12px;white-space:normal">${v.state === 'waiting' ? T('Was called and not here. Is called again after the others.') : T('Was called twice and not here. Print the slip when the patient comes.')}</p>`}
    ${v.state !== 'counter' && v.state !== 'done' && html`<div class="slipbox" aria-hidden="true">${slip && html`<div class=${feed ? 'feed' : ''} key=${feed}><${Paper} d=${slip} mm=${`${(w > 180 ? 250 : 236) / w}px`} ghost/></div>`}</div>`}
    ${data.features.ask_consent && !offline && ['booked', 'waiting', 'counter'].includes(v.state) && html`<${Permission} v=${v} act=${act}/>`}
    ${v.state === 'booked' && html`<div class="stack"><div class="sm between"><span class="mut">${T('Come at')}</span><b style="font-weight:600">${v.come_at}</b></div><div class="sm between"><span class="mut">${T('Booked by')}</span><span>${T(BY[v.source])}</span></div><div class="sm between"><span class="mut">${T('Doctor')}</span><span>${nameOf(doc)}</span></div>
      <button type="button" class="btn" onClick=${() => print(v)}><${Icon} n="printer"/>${T('Print slip')}</button>
      ${!v.old_done && html`<button type="button" class="btn w" onClick=${() => setModal(['papers', v])} disabled=${offline}><${Icon} n="files"/>${T('Add old papers')}</button>`}</div>`}
    ${v.state === 'waiting' && html`<div class="stack"><div class="box"><b>${v.offline ? T('Arrived without internet') : v.place === 0 ? T('Goes in next') : v.place === 1 ? T('1 person before') : T('{n} people before', { n: v.place })}</b>${v.about && html`<p class="mut sm">${T('About {t}', { t: v.about })}</p>`}</div>
      <button type="button" class="btn w" onClick=${() => print(v, true)}><${Icon} n="printer"/>${T('Print again')}</button>
      ${!v.old_done && html`<button type="button" class="btn w" onClick=${() => setModal(['papers', v])} disabled=${offline}><${Icon} n="files"/>${T('Add old papers')}</button>`}
      ${!v.offline && !off && !v.urgent && (isSoon(v) || v.place > (data.senior?.after ?? 2)) && html`<button type="button" class=${'btn' + (v.senior && !isSoon(v) ? '' : ' w')} onClick=${sooner}><${Icon} n=${isSoon(v) ? 'undo-2' : 'clock'}/>${isSoon(v) ? T('Back to the normal place') : T('Let this patient go sooner')}</button>${!isSoon(v) && html`<p class="mut sm" style="text-align:center;margin-top:-4px">${T('For old people, small babies, pregnant women, or anybody who cannot sit long.')}</p>`}`}
      ${!v.offline && !off && html`<div class="row"><button type="button" class="btn s" style="flex:1" onClick=${() => act(() => post(p + '/urgent', { on: !v.urgent }), v.urgent ? T('{t} is back in the normal queue', { t: v.token }) : T('{t} goes in first', { t: v.token }), v.urgent ? undefined : () => act(() => post(p + '/urgent', { on: false })))}>${v.urgent ? T('Back to the normal place') : T('Go next')}</button><button type="button" class="btn s" style="flex:1" onClick=${() => act(() => post(p + '/arrive/undo'), T('{t} is marked as not here', { t: v.token }))}>${T('Not here')}</button></div>`}</div>`}
    ${v.state === 'inside' && html`<div class="box"><b>${T('With the doctor')}</b><p class="mut sm">${T('{n} min inside. The slip comes to you next.', { n: v.inside_minutes })}</p></div>`}
    ${v.state === 'test' && html`<div class="stack"><div class="box"><b>${T('Sent for a test')}</b><p class="mut sm">${T('After the test the patient joins the queue again. No new token is needed.')}</p></div><button type="button" class="btn" onClick=${() => act(() => post(p + '/back'), T('{t} is back in the queue', { t: v.token }))}><${Icon} n="undo-2"/>${T('Back from the test')}</button></div>`}
    ${v.state === 'counter' && v.local && html`<div class="box"><b>${T('Seen by the doctor')}</b><p class="mut sm">${T('Fee, photo and next visit can be saved when the internet is back.')}</p></div>`}
    ${v.state === 'counter' && !v.local && html`<${Collect} v=${v} data=${data} act=${act} setModal=${setModal} cam=${cam}/>`}
    ${v.state === 'done' && html`<div class="stack"><div style="background:var(--mint);border-radius:12px;padding:12px 14px"><b style="font-weight:600">${T('Finished')}</b><p class="sm">${v.next_visit ? T('Next visit {d}. WhatsApp reminds {n} days before.', { d: day(v.next_visit), n: data.visit.reminder_days }) : T('No next visit')}</p><p class="sm">${v.fee ? `${rupees(v.fee)}, ${v.paid_by === 'upi' ? 'UPI' : T('Cash')}` : T('Free')}</p>${v.tablets === 'left' && html`<p class="sm" style="color:var(--rd);font-weight:600">${T('Left without tablets')}</p>`}</div>${noPhoto(v) && html`<${PhotoButton} v=${v} act=${act} word=${T('Photo of the slip')}/>`}<button type="button" class="btn s" onClick=${() => act(() => post(p + '/finish/undo'))}><${Icon} n="undo-2"/>${T('Open again')}</button></div>`}
    ${v.state === 'missed' && html`<div class="stack"><div class="box"><b>${T('Did not come')}</b></div><button type="button" class="btn" onClick=${() => print(v)}><${Icon} n="printer"/>${T('Here now, print slip')}</button></div>`}
    ${['booked', 'waiting', 'counter'].includes(v.state) && !offline && html`<div class="between" style="margin-top:auto"><button type="button" class="lk" onClick=${() => setModal(['edit', v])}>${T('Change details')}</button>${v.state !== 'counter' && html`<button type="button" class="lk" style="color:var(--rd)!important" onClick=${async () => { if (await sure(T('Cancel token {t}?', { t: v.token }), T('{n} gets a message that the token is cancelled.', { n: v.name }), T('Cancel the token'), true)) act(() => post(p + '/cancel'), T('{t} is cancelled', { t: v.token })); }}>${T('Cancel token')}</button>`}</div>`}
  </section>`;
}

/** After the doctor: photo of the slip, next visit, fee, tablets. */
function Permission({ v, act }) {
  const say = (yes) => act(() => post(`/api/visit/${v.id}/consent`, { yes }), yes ? T('Saved: photos are allowed') : T('Saved: no photos for this patient'));
  if (v.consent === 'yes') return null;
  if (v.consent === 'no') return html`<div class="box between"><span>${T('This patient does not want photos')}</span><button type="button" class="lk" onClick=${() => say(true)}>${T('Change')}</button></div>`;
  return html`<div class="box"><b>${T('Ask: may we keep a photo of your slips for the doctor?')}</b><div class="row" style="margin-top:8px"><button type="button" class="btn w" style="flex:1" onClick=${() => say(true)}>${T('Yes')}</button><button type="button" class="btn w" style="flex:1" onClick=${() => say(false)}>${T('No')}</button></div></div>`;
}

function PhotoButton({ v, act, word, quiet }) {
  const [busy, setBusy] = useState(false);
  const go = async (e) => { const files = [...e.target.files]; e.target.value = ''; if (!files.length) return; setBusy(true); try { await sendPhotos(v, files); } catch (x) { oops(x); } await act(async () => {}); setBusy(false); };
  return html`<label class=${'btn' + (quiet ? ' w' : '')} style="width:100%;cursor:pointer"><${Icon} n="camera"/><span>${busy ? T('Saving') : word}</span><input type="file" accept="image/*" capture="environment" onChange=${go} style="position:absolute;opacity:0;width:1px;height:1px"/></label>`;
}

/** The staff phone becomes the camera of this laptop. */
function PhoneCamera({ close }) {
  const [x, setX] = useState(null), [on, setOn] = useState(false);
  useEffect(() => { post('/api/camera').then(setX).catch((e) => { oops(e); close(); }); }, []);
  useEffect(() => { if (!x) return; const t = setInterval(() => get('/api/camera', { quiet: true }).then((r) => setOn(r.used)).catch(() => {}), 1500); return () => clearInterval(t); }, [x]);
  const off = async () => { try { await post('/api/camera/off'); } catch (e) { oops(e); } close(); };
  return html`<${Modal} title=${T('Staff phone')} close=${close}>${on ? html`<div style="text-align:center;padding:14px 0"><span class="av" style="width:74px;height:74px;margin:0 auto 14px;background:var(--g);color:#fff"><${Icon} n="check" s="34"/></span><p style="font-size:19px;font-weight:600">${T('The phone is connected')}</p><p class="mut" style="margin-top:6px;font-size:16px">${T('Scan a QR there and this laptop prints. It works until tonight.')}</p></div><div class="row"><button type="button" class="btn" style="flex:1" onClick=${close}>${T('Done')}</button><button type="button" class="btn w" style="flex:1" onClick=${off}>${T('Stop the phone')}</button></div>`
    : html`<p class="mut" style="font-size:16px">${T('Open the camera of the staff phone and point it here. Nothing to install.')}</p>${x && html`<div style="width:240px;margin:18px auto" role="img" aria-label="QR" dangerouslySetInnerHTML=${{ __html: x.qr }}></div>${/localhost|127\.0\.0/.test(x.url) && html`<p class="off sm">${T('This address works only on this computer. A phone needs the real web address.')}</p>`}`}<p class="mut sm" style="text-align:center">${T('The phone can only scan and take photos for today. It cannot open old slips.')}</p>`}<//>`;
}

function NoPhoto({ data, live, phone, close }) {
  const list = data.visits.filter((v) => v.state === 'done' && noPhoto(v));
  return html`<${Modal} title=${T('Slips without a photo')} close=${close}>${list.map((v) => html`<div class="line" key=${v.id}><b style="font-weight:700;width:44px">${v.token}</b><span style="flex:1;min-width:0">${v.name}</span><span style="width:150px"><${PhotoButton} quiet v=${v} act=${async () => live.load()} word=${T('Photo')}/></span></div>`)}${!list.length && html`<p style="font-size:17px;padding:10px 0">${T('Every slip of today has a photo.')}</p>`}<button type="button" class="btn w" style="width:100%;margin-top:14px" onClick=${phone}><${Icon} n="smartphone"/>${T('Use my phone as the camera')}</button><//>`;
}

/** After the doctor: photo of the slip, next visit, fee, tablets. */
function Collect({ v, data, act, setModal, cam }) {
  const [next, setNext] = useState(null), [pay, setPay] = useState(v.fee_ask ? null : 'free'), [fee, setFee] = useState(String(v.fee_ask)), no = v.consent === 'no';
  useEffect(() => { if (cam?.on) post('/api/camera/target', { visit: v.id }).catch(() => {}); }, [cam?.on]);
  const finish = async (tablets) => {
    if (!no && !v.slips.length && !(await sure(T('No photo of the slip yet'), T('Without a photo the doctor cannot see this slip next time.'), T('Finish without a photo')))) return;
    if (!next && !(await sure(T('No next visit?'), T('No date is chosen for {n}.', { n: v.name }), T('No next visit')))) return;
    if (next?.day && next.ask && !(await sure(T('Next visit on {d}?', { d: next.said }), T('This was read from the photo. Please look at the slip once.'), T('Yes, it is right')))) return;
    const n = Number(fee) || 0;
    if (n && !pay) return toast(T('Choose cash or UPI'), { bad: true });
    act(() => post(`/api/visit/${v.id}/finish`, { fee: n, paid_by: n ? pay : 'free', tablets, ...(next?.day ? { next_visit: next.day } : {}) }), T('{t} is finished', { t: v.token }), () => post(`/api/visit/${v.id}/finish/undo`).then(() => act(async () => {}), oops));
  };
  const steps = v.slips.length > 0;
  return html`<div class="stack" style="gap:14px">
    ${!no && html`<div>${steps ? html`<button type="button" onClick=${() => setModal(['photo', v])} style="border:0;padding:0;background:#E9EFEC;border-radius:12px;display:block;width:100%;height:210px;overflow:hidden" aria-label=${T('Open today’s slip')}><img src=${`/api/slip/${v.slips.at(-1)}.jpg`} alt="" style="display:block;width:78%;margin:12px auto 0;box-shadow:0 10px 22px -10px rgba(19,50,40,.5)"/></button>` : html`<div class="box"><b>${T('Take a photo of the slip')}</b><p class="mut sm">${T('Then the doctor can see it next time, even if the paper is lost.')}</p></div>`}
      <div style="margin-top:10px"><${PhotoButton} quiet=${steps} v=${v} act=${act} word=${steps ? T('One more photo') : T('Photo of the slip')}/></div>
      <button type="button" class="lk" style="width:100%" onClick=${() => setModal(['cam'])}>${cam?.used ? T('The phone is connected') : T('Use my phone as the camera')}</button></div>`}
    <${NextVisit} v=${v} boxes=${data.visit.boxes} set=${setNext}/>
    <div class="between"><label class="row"><span class="sr mut sm">${T('Fee')} ₹</span><input class="in" inputmode="numeric" style="width:92px;font-size:20px;font-weight:600" value=${fee} onInput=${(e) => { setFee(e.target.value.replace(/\D/g, '').slice(0, 6)); }}/></label>${Number(fee) > 0 ? html`<${Seg} value=${pay} pick=${setPay} rows=${[['upi', 'UPI'], ['cash', T('Cash')]]}/>` : html`<span class="chip g">${T('Free')}</span>`}</div>
    <button type="button" class="btn" onClick=${() => finish('given')}><${Icon} n="check"/>${T('Tablets given, finish')}</button>
    <div class="row"><button type="button" class="btn s sm" style="flex:1" onClick=${() => finish('none')}>${T('No tablets needed')}</button><button type="button" class="btn s sm" style="flex:1" onClick=${() => finish('left')}>${T('Left without tablets')}</button></div></div>`;
}

function PatientFields({ f, set, fresh }) {
  const on = (k) => (e) => set({ ...f, [k]: e.target.value });
  return html`<div class="fgrid"><${Field} label=${fresh ? T('Name, or the P-number') : T('Name')}><input class="in" value=${f.name} onInput=${on('name')} required maxlength="80" autocomplete="off"/><//><${Field} label=${T('Age')}><input class="in" inputmode="numeric" value=${f.age} onInput=${(e) => set({ ...f, age: e.target.value.replace(/\D/g, '').slice(0, 3) })}/><//><${Field} label=${T('Area or father’s name')}><input class="in" value=${f.area} onInput=${on('area')} maxlength="80" autocomplete="off"/><//></div>
    <div class="fgrid" style="align-items:end"><div><p class="mut sm" style="margin-bottom:5px">${T('Phone')}</p><${Seg} small value=${f.way} pick=${(v) => set({ ...f, way: v })} rows=${[['wa', 'WhatsApp'], ['calls', T('Only calls')], ['none', T('No phone')]]}/></div>${f.way !== 'none' && html`<${Field} label=${T('Own number, or a son’s or daughter’s')}><input class="in" type="tel" value=${f.phone} onInput=${on('phone')} autocomplete="off"/><//>`}</div>
    <div class="fgrid"><div><p class="mut sm" style="margin-bottom:5px">${T('Sex')}</p><${Seg} small value=${f.sex} pick=${(v) => set({ ...f, sex: v })} rows=${[['M', T('Male')], ['F', T('Female')], ['O', T('Other')]]}/></div>${langRows().length > 1 && html`<div><p class="mut sm" style="margin-bottom:5px">${T('Patient’s language')}</p><${Seg} small value=${f.lang} pick=${(v) => set({ ...f, lang: v })} rows=${langRows()}/></div>`}</div>`;
}

function WalkIn({ data, close, done, offline, walkOffline, start }) {
  const open = data.doctors.filter((d) => d.session && !d.leave), blank = { name: '', phone: '', way: 'wa', age: '', sex: '', lang: 'en', area: '' };
  const from = (h) => ({ name: h.name, phone: h.phone || '', way: h.phone ? (h.no_wa ? 'calls' : 'wa') : 'none', age: h.age ?? '', sex: h.sex || '', lang: 'en', area: h.area || '' });
  const [f, set] = useState(start ? from(start) : blank), [mine, setMine] = useState(start || null), [doc, setDoc] = useState(open.length === 1 ? open[0].id : 0), [hits, setHits] = useState([]), [here, setHere] = useState(true), [busy, setBusy] = useState(false);
  const d = open.find((x) => x.id === doc), [ses, setSes] = useState(null), sid = ses && d?.sessions.some((x) => x.id === ses) ? ses : d?.session?.id;
  const q = mine ? '' : f.phone.replace(/\D/g, '').length >= 5 ? f.phone : f.name.trim().length >= 3 ? f.name.trim() : '';
  useEffect(() => { if (!q || offline) return setHits([]); let on = true; const t = setTimeout(() => get('/api/patients?q=' + encodeURIComponent(q)).then((r) => on && setHits(r.rows.slice(0, 5))).catch(() => {}), 250); return () => { on = false; clearTimeout(t); }; }, [q]);
  const save = async (e) => {
    e.preventDefault(); if (!doc) return toast(T('Choose the doctor'), { bad: true }); setBusy(true);
    const phone = f.way === 'none' ? '' : f.phone;
    if (offline) { if (!(await walkOffline({ ...f, phone }, doc))) setBusy(false); return; }
    try { const r = await post('/api/walkin', { name: f.name, phone, no_wa: f.way === 'calls', area: f.area, sex: f.sex, lang: f.lang, age: f.age === '' ? null : +f.age, patient: mine?.id ?? null, doctor: doc, session: sid, here }); const row = await get('/api/desk'); const v = row.visits.find((x) => x.id === r.id); toast(r.new ? T('Token {t} for {n}', { t: v.token, n: v.name }) : T('{n} already has token {t}', { t: v.token, n: v.name })); done(here ? v : null); } catch (x) { oops(x); setBusy(false); }
  };
  return html`<${Modal} title=${T('Walk in')} close=${close} wide><form class="stack" style="gap:16px" onSubmit=${save}>
    ${!open.length && html`<p class="off">${T('No doctor has a session today.')}</p>`}
    ${mine && html`<div class="box between" style="background:var(--mint)"><span><b style="font-weight:600">${mine.name}</b><span class="mut sm" style="display:block">${[who(mine), mine.last && T('last visit {d}', { d: mine.last })].filter(Boolean).join(' · ')}</span></span><button type="button" class="lk" onClick=${() => { setMine(null); set(blank); }}>${T('Somebody else')}</button></div>`}
    <${PatientFields} f=${f} set=${set} fresh=${!mine}/>
    ${hits.length > 0 && html`<div><p style="font-weight:600;margin-bottom:6px">${T('Came before? Tap the right person.')}</p>${hits.map((h) => html`<button type="button" class="qr" key=${h.id} style="min-height:58px;border:1px solid var(--line);margin-bottom:6px" onClick=${() => { set(from(h)); setMine(h); setHits([]); }}><span class="av">${ini(h.name)}</span><span style="flex:1;min-width:0"><b style="display:block;font-weight:600">${h.name}</b><span class="mut sm">${who(h)}</span></span><span class="mut sm" style="text-align:right">${h.phone ? phoneShort(h.phone) : T('No phone')}<span style="display:block">${h.last ? [h.last, h.doctor].filter(Boolean).join(', ') : T('Not yet')}</span></span></button>`)}<p class="mut sm">${T('Nobody of these? Go on, and this is a new patient.')}</p></div>`}
    ${open.length > 1 && html`<div><p class="mut sm" style="margin-bottom:5px">${T('Doctor')}</p><${Seg} value=${doc} pick=${setDoc} rows=${open.map((x) => [x.id, nameOf(x)])}/></div>`}
    ${d && d.sessions.length > 1 && html`<div><p class="mut sm" style="margin-bottom:5px">${T('Session')}</p><${Seg} value=${sid} pick=${setSes} rows=${d.sessions.map((x) => [x.id, x.name])}/></div>`}
    ${offline && html`<p class="off sm" style="font-weight:500">${T('No internet: this patient gets a spare token with a high number. It joins the queue by itself later.')}</p>`}
    <label style="display:flex;align-items:center;gap:11px;min-height:44px"><input type="checkbox" disabled=${offline} checked=${here} onChange=${(e) => setHere(e.target.checked)} style="width:21px;height:21px;accent-color:var(--g)"/><span>${T('The patient is here now, print the slip')}</span></label>
    <button class="btn" disabled=${busy || !open.length}>${hits.length ? T('New patient, give token') : here ? T('Give token and print') : T('Give token')}</button></form><//>`;
}

/** An old slip was scanned, and there is no token for today. One press, nothing to type. */
function OldSlip({ x, data, close, done, other }) {
  const [busy, setBusy] = useState(false);
  const go = async () => { setBusy(true); try { const r = await post('/api/walkin', { name: x.name, patient: x.patient, doctor: x.doctor, session: x.session, here: false }), row = await get('/api/desk'), v = row.visits.find((y) => y.id === r.id); toast(T('Token {t} for {n}', { t: v.token, n: v.name })); done(v); } catch (e) { oops(e); setBusy(false); } };
  const others = data?.doctors.filter((d) => d.session && !d.leave && d.id !== x.doctor).length > 0;
  return html`<${Modal} title=${T('Came before')} close=${close}><div style="text-align:center;padding:4px 0 18px"><span class="av" style="width:64px;height:64px;font-size:22px;margin:0 auto 12px">${ini(x.name)}</span><b style="display:block;font-size:26px;line-height:1.2;font-weight:700;overflow-wrap:anywhere">${x.name}</b><p style="font-size:17px;margin-top:4px">${who(x)}</p><p class="mut" style="margin-top:4px">${T('This slip is from {d}, {n}', { d: x.day, n: x.doctor_name })}</p></div>
    ${x.session ? html`<button type="button" autofocus class="btn" style="width:100%;min-height:60px;font-size:18px" disabled=${busy} onClick=${go}><${Icon} n="printer"/>${T('Give token and print')}</button>` : html`<p class="off">${T('{d} has no session now.', { d: x.doctor_name })}</p>`}
    ${others && html`<button type="button" class="btn w" style="width:100%;margin-top:10px" onClick=${() => other({ ...x, id: x.patient, last: x.day })}>${T('Token for another doctor')}</button>`}<//>`;
}

function Edit({ v, close }) {
  const [f, set] = useState({ name: v.name, phone: v.phone, way: v.phone ? (v.no_wa ? 'calls' : 'wa') : 'none', age: v.age ?? '', sex: v.sex, lang: v.lang, area: v.area || '', allergy: v.allergy });
  const save = async (e) => { e.preventDefault(); const { way, ...x } = f; try { await api('PATCH', `/api/visit/${v.id}/patient`, { ...x, phone: way === 'none' ? '' : f.phone, no_wa: way === 'calls', age: f.age === '' ? null : +f.age }); toast(T('Saved')); close(); } catch (y) { oops(y); } };
  return html`<${Modal} title=${T('Change details')} close=${close} wide><form class="stack" style="gap:16px" onSubmit=${save}><${PatientFields} f=${f} set=${set}/><${Field} label=${T('Allergies, in the patient’s words')}><input class="in" value=${f.allergy} maxlength="200" onInput=${(e) => set({ ...f, allergy: e.target.value })}/><//><button class="btn">${T('Save')}</button></form><//>`;
}

/** The whole bundle of old papers, once. */
function Papers({ v, close }) {
  const [files, setFiles] = useState([]), [first, setFirst] = useState(''), [last, setLast] = useState(''), [busy, setBusy] = useState(false), [out, setOut] = useState(null);
  const add = (e) => { setFiles([...files, ...e.target.files]); e.target.value = ''; };
  const save = async () => {
    setBusy(true);
    try { const b = new FormData(); for (const f of files) b.append('files', await smaller(f)); if (first) b.append('first', first); if (last) b.append('last', last); setOut(await api('POST', `/api/visit/${v.id}/papers`, b)); } catch (e) { oops(e); }
    setBusy(false);
  };
  if (out) return html`<${Modal} title=${T('Old papers are saved')} close=${close}><p style="font-size:16px">${T('{n} pages are in the file of {p}. The doctor can see them now. Give the papers back.', { n: out.pages, p: v.name })}</p>${out.blurred.length > 0 && html`<p class="off" style="margin-top:14px">${T('These pages look blurred: {l}. Take them again if you can.', { l: out.blurred.join(', ') })}</p>`}<button type="button" class="btn" style="width:100%;margin-top:18px" onClick=${close}>${T('Done')}</button><//>`;
  return html`<${Modal} title=${T('Old papers of {p}', { p: v.name })} close=${close}><div class="stack" style="gap:16px"><p class="mut">${T('Do this once. Start with the oldest paper on top and keep the order.')}</p>
    <div class="row" style="flex-wrap:wrap"><label class="btn" style="flex:1;cursor:pointer"><${Icon} n="camera"/><span>${T('Take a photo')}</span><input type="file" accept="image/*" capture="environment" onChange=${add} style="position:absolute;opacity:0;width:1px;height:1px"/></label><label class="btn w" style="flex:1;cursor:pointer"><${Icon} n="files"/><span>${T('Photos or a PDF')}</span><input type="file" multiple accept="image/*,application/pdf" onChange=${add} style="position:absolute;opacity:0;width:1px;height:1px"/></label></div>
    ${files.length > 0 && html`<div style="max-height:170px;overflow:auto">${files.map((f, i) => html`<div class="line" key=${i}><span>${i + 1}. ${f.type === 'application/pdf' ? 'PDF' : T('Photo')} <span class="mut sm">${Math.round(f.size / 1024)} KB</span></span><button type="button" class="ar" aria-label=${T('Remove page {n}', { n: i + 1 })} onClick=${() => setFiles(files.filter((_, j) => j !== i))}><${Icon} n="x"/></button></div>`)}</div>`}
    <div class="fgrid"><${Field} label=${T('Date on the first paper')}><input class="in" type="date" value=${first} onInput=${(e) => setFirst(e.target.value)}/><//><${Field} label=${T('Date on the last paper')}><input class="in" type="date" value=${last} onInput=${(e) => setLast(e.target.value)}/><//></div>
    <button type="button" class="btn" disabled=${!files.length || busy} onClick=${save}>${busy ? T('Saving') : T('Save {n} papers', { n: files.length })}</button></div><//>`;
}

function PrintCheck({ close }) {
  const [step, setStep] = useState(0);
  const print = async () => { try { const d = await get('/api/print-test'); await printSlips([d]); setStep(1); } catch (e) { oops(e); } };
  const say = async (ok) => { try { await post('/api/print-check', { ok }); if (ok) { toast(T('Good. You are ready.')); close(); } else setStep(2); } catch (e) { oops(e); } };
  return html`<${Modal} title=${T('Test slip')} close=${close}>${step === 0 ? html`<p class="mut" style="margin-bottom:16px;font-size:16px">${T('Put the clinic’s paper in the printer. The name on it is only a sample.')}</p><button type="button" class="btn" style="width:100%" onClick=${print}><${Icon} n="printer"/>${T('Print a test slip')}</button>`
    : step === 1 ? html`<p style="margin-bottom:16px;font-size:17px;font-weight:600">${T('Did it print right?')}</p><div class="row"><button type="button" class="btn" style="flex:1" onClick=${() => say(true)}>${T('Yes')}</button><button type="button" class="btn w" style="flex:1" onClick=${() => say(false)}>${T('No')}</button></div>`
    : html`<ol style="margin:0 0 16px;padding-left:22px;font-size:16px;line-height:1.7"><li>${T('Is the printer switched on, and the cable tight?')}</li><li>${T('Is there paper, and is it the right side up?')}</li><li>${T('In the print window, is the right printer chosen and the size “Actual size”?')}</li><li>${T('Words in the wrong place? The clinic owner can move them in Slip design.')}</li></ol><button type="button" class="btn" style="width:100%" onClick=${print}>${T('Print again')}</button>`}<//>`;
}

function Patients() {
  const [q, setQ] = useState(''), [r, setR] = useState(null);
  useEffect(() => { const t = setTimeout(() => get('/api/patients?q=' + encodeURIComponent(q)).then(setR).catch(oops), q ? 250 : 0); return () => clearTimeout(t); }, [q]);
  return html`<header class="top"><h1>${T('Patients')}</h1><label class="srch"><${Icon} n="search"/><input type="search" value=${q} onInput=${(e) => setQ(e.target.value)} placeholder=${T('Name, phone or P-number')} aria-label=${T('Name, phone or P-number')}/></label></header>
    <section class="card" style="padding:20px 22px;overflow-x:auto"><div class="hd"><h2>${T('All patients')}</h2><span class="chip">${r ? r.total.toLocaleString('en-IN') : ''}</span></div>
    ${r && (r.rows.length ? html`<table class="tb" style="min-width:300px"><thead><tr><th>${T('Name')}</th><th>${T('Phone')}</th><th class="hidem">${T('Visits')}</th><th class="hidem">${T('Last visit')}</th><th class="hidem">${T('Old papers')}</th></tr></thead><tbody>${r.rows.map((p) => html`<tr key=${p.id}><td><span class="row"><span class="av">${ini(p.name)}</span><span><span style="display:block;font-weight:600">${p.name}</span><span class="mut sm">${[sexWord(p), p.area, p.pno].filter(Boolean).join(' · ')}</span></span></span></td><td>${p.phone ? phoneShort(p.phone) : T('No phone')}${p.phone && p.no_wa ? html`<span class="mut sm" style="display:block">${T('No WhatsApp')}</span>` : ''}</td><td class="hidem">${p.visits}</td><td class="hidem">${p.last || T('Not yet')}</td><td class="hidem"><span class=${'chip ' + (p.old_done ? 'g' : '')}>${p.old_done ? T('Scanned') : T('Not scanned')}</span></td></tr>`)}</tbody></table>` : html`<p class="mut">${T('Nobody by that name.')}</p>`)}</section>`;
}
