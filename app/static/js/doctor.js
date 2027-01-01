// The doctor's private page: one patient, the old slips, one big Next button. Nothing to type.
import { html, useState, useEffect, useRef, T, Icon, Seg, Shell, Modal, Field, Loading, LangAndSize, ChangePin, Switch, api, get, post, useLive, toast, oops, sure, setLang, nameOf, clinicTime, BOX, own, TRY } from './core.js';
import { PracticeCard } from './practice.js';
import { Report } from './report.js';
import { BreakBox, backWord } from './rooms.js';

const pad = (n) => String(n).padStart(2, '0');
const stamp = () => { const d = clinicTime(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; };
// Only patient numbers and times are kept on the device. The slips stay in memory and go away with the page.
const kept = { get: () => { try { return JSON.parse(localStorage.getItem(BOX + 'steps')) || []; } catch { return []; } }, set: (x) => { try { localStorage.setItem(BOX + 'steps', JSON.stringify(x)); } catch { /* storage is off */ } } };
const pictures = new Map();
const picture = (id) => pictures.get(id) || own(`/api/slip/${id}.jpg`);
async function fetchPictures(line) {
  const want = line.slice(0, 8).flatMap((v) => v.slips.slice(0, 5).map((s) => s.id));
  for (const id of want) if (!pictures.has(id)) { try { const r = await fetch(own(`/api/slip/${id}.jpg`), { headers: { 'X-Quiet': '1' } }); if (!r.ok) return; pictures.set(id, URL.createObjectURL(await r.blob())); } catch { return; } }
  if (pictures.size > 120) for (const [id, url] of [...pictures].slice(0, pictures.size - 120)) if (!want.includes(id)) { URL.revokeObjectURL(url); pictures.delete(id); }
}

/** Keeps the waiting people ready, and remembers each Next that was pressed without internet. */
function useOffline(live) {
  const [pack, setPack] = useState([]), [steps, setSteps] = useState(kept.get), sending = useRef(false), d = live.data;
  const save = (x) => { kept.set(x); setSteps(x); };
  const gone = live.problem?.kind === 'offline';
  useEffect(() => { if (!d || gone || steps.length) return; const t = setTimeout(() => get('/api/doctor/pack', { quiet: true }).then((p) => { setPack(p.line); fetchPictures(p.line); }).catch(() => {}), 900); return () => clearTimeout(t); }, [d?.waiting, d?.current?.id, gone, steps.length]);
  useEffect(() => { if (d?.current) fetchPictures([d.current]); }, [d?.current?.id]);
  useEffect(() => { // back online: the server gets every step at its real time
    if (gone || !d || !steps.length || sending.current) return;
    sending.current = true;
    post('/api/doctor/sync', { steps }).then(() => { save([]); live.load(); toast(T('Internet is back. Everything is saved.')); }).catch(() => {}).finally(() => { sending.current = false; });
  }, [gone, d, steps.length]);
  if (!d || !steps.length && !gone) return { d, off: false, save, steps };
  const went = new Set(steps.map((s) => s.into)), last = steps.at(-1), line = pack.filter((v) => !went.has(v.id));
  const current = last ? pack.find((v) => v.id === last.into) || null : d.current;
  return { off: true, steps, save, d: { ...d, current, next: line.slice(0, 3), waiting: line.length, seen: d.seen + steps.filter((s) => s.out).length, can_bring_back: null } };
}

const age = (p) => [p.age, p.sex && T({ M: 'male', F: 'female', O: 'other' }[p.sex])].filter((x) => x !== null && x !== undefined && x !== '').join(', ');

export function Doctor({ me, lock }) {
  const [view, setView] = useState('today'), live = useLive('/api/doctor'), O = useOffline(live), d = O.d;
  setLang(d?.lang || me.prefs.lang);
  const nav = [['today', 'stethoscope', T('Today')], ['find', 'users', T('Patients')], ['rep', 'chart-column', T('Report')], ['set', 'settings', T('Settings'), 1]];
  return html`<${Shell} name=${me.clinic.name} nav=${nav} view=${view} go=${setView} lock=${lock} size=${d?.text_size ?? me.prefs.text_size}>
    ${O.off && html`<p class="off" role="status"><${Icon} n="wifi-off"/>${T('No internet. Next and the slips of the waiting patients still work. Everything is saved when it comes back.')}</p>`}
    ${view === 'today' && (d ? html`<${Today} d=${d} live=${live} O=${O}/>` : html`<${Loading} problem=${live.problem}/>`)}
    ${view === 'find' && html`<${Find}/>`}
    ${view === 'rep' && html`<header class="top"><h1>${T('Report')}</h1></header><${Report} names/>`}
    ${view === 'set' && html`<${Settings} reload=${live.load}/>`}<//>`;
}

function Today({ d, live, O }) {
  const c = d.current, [box, setBox] = useState(null), busy = useRef(false), lastNext = useRef(0);
  const call = async (f) => { if (busy.current) return; busy.current = true; try { return await f(); } catch (e) { oops(e); } finally { busy.current = false; live.load(); } };
  const back = () => call(async () => { lastNext.current = 0; const r = await post('/api/doctor/bring-back'); toast(T('{t} is back inside', { t: r.token })); });
  const nextHere = () => { // no internet: go on with the people who were waiting
    const step = { out: c ? c.id : null, into: d.next[0]?.id ?? null, at: stamp() };
    O.save([...O.steps, step]);
    if (c) toast(T('{t} is finished', { t: c.token }), { undo: () => { lastNext.current = 0; O.save(kept.get().slice(0, -1)); }, word: T('Bring back') });
  };
  const room = (what, body) => post(`/api/room/${d.me.id}/${what}`, body);
  const again = () => call(async () => { await room('again'); toast(T('The TV calls {t} again', { t: c.token })); });
  const missing = () => call(async () => { const r = await room('not-here', { expect: c.id }); toast(r.waits ? T('{t} is called again later', { t: c.token }) : T('{t} is off the queue until the patient comes', { t: c.token }), { undo: () => call(() => room('not-here/undo', { visit: r.visit })) }); });
  const rest = (minutes) => call(() => room('break', { minutes }));
  const next = () => call(async () => {
    if (!c && !d.next.length) return;
    lastNext.current = Date.now();
    if (O.off) return nextHere();
    try { await post('/api/doctor/next', { expect: c ? c.id : null }); } catch (e) { if (e.kind === 'offline') return nextHere(); throw e; }
    if (c) toast(T('{t} is finished', { t: c.token }), { undo: back, word: T('Bring back') });
  });
  useEffect(() => { // a slide show clicker sends Page Down. Two presses within 3 seconds count once
    const key = (e) => {
      if (box || document.querySelector('.modal') || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
      if (d.clicker && e.key === 'PageDown') { e.preventDefault(); if (!e.repeat && Date.now() - lastNext.current > 3000) next(); }
      if (d.clicker && e.key === 'PageUp') e.preventDefault();
    };
    addEventListener('keydown', key); return () => removeEventListener('keydown', key);
  });
  if (d.leave) return html`<section class="card center"><div><h1 style="font-size:26px;color:var(--ink)">${T('You are on leave today')}</h1><p style="margin-top:8px">${T('Your patients were told.')}</p></div></section>`;
  if (!d.session) return html`<section class="card center"><div><h1 style="font-size:26px;color:var(--ink)">${T('No session today')}</h1><p style="margin:8px 0 18px">${T('Your timings are in the clinic’s Settings.')}</p><button type="button" class="btn w" onClick=${() => setBox('leave')}><${Icon} n="calendar"/>${T('I will be on leave')}</button></div></section>${box === 'leave' && html`<${Leave} close=${() => setBox(null)}/>`}`;
  const n = d.next[0], word = n ? T('Next {t}', { t: n.token }) : c ? T('Finish {t}', { t: c.token }) : T('Nobody is waiting');
  return html`
    <header class="card" style="display:flex;flex-wrap:wrap;align-items:center;gap:12px 18px;padding:14px 16px">
      ${c ? html`<span class="tk" style="background:#FFC61A;height:60px;min-width:74px;padding:0 12px;font-size:27px;border-radius:14px">${c.token}</span><div style="min-width:0;flex:0 1 auto"><h1 style="font-size:25px;line-height:1.2;font-weight:600;letter-spacing:-.01em;overflow-wrap:anywhere">${c.name}</h1><p class="mut" style="font-size:16px">${age(c)}</p></div>
        ${c.allergy && html`<span class="chip r" style="font-size:16px;padding:9px 15px;border-radius:10px;white-space:normal"><${Icon} n="triangle-alert" s="19"/>${T('Allergy: {a}', { a: c.allergy })}</span>`}`
      : html`<div><h1 style="font-size:25px;line-height:1.2;font-weight:600">${d.back ? backWord(d.back) : T('Nobody is inside')}</h1><p class="mut" style="font-size:16px">${d.waiting ? T('{n} waiting', { n: d.waiting }) : T('{n} booked, not here yet', { n: d.away })}</p></div>`}
      <span class="sp"></span>
      ${d.back && !O.off && html`<button type="button" class="btn w" style="min-height:60px" onClick=${() => rest(0)}>${T('I’m back')}</button>`}
      <button type="button" class="btn hb" style="min-width:250px;min-height:60px;font-size:18px" disabled=${!c && !n} onClick=${next}>${word}${n && html`<${Icon} n="arrow-right" s="22"/>`}</button></header>
    <div class="dgrid">
      <${Slips} c=${c} key=${c?.id || 0} live=${live}/>
      <div class="col">
        ${c && !O.off && html`<div class="row" style="gap:8px"><button type="button" class="btn w" style="flex:1;padding:8px" onClick=${again}><${Icon} n="volume-2"/>${T('Call again')}</button><button type="button" class="btn w" style="flex:1;padding:8px" onClick=${missing}>${T('Not here')}</button></div>`}
        ${c && html`<section class="card" style="padding:18px"><p class="mut sm">${T('Reason for today')}</p><p style="font-size:19px;font-weight:600;line-height:1.35;margin-top:3px;overflow-wrap:anywhere">${c.reason || T('Not written')}</p>
          ${c.marks?.length > 0 && html`<${Body} marks=${c.marks}/>`}
          <button type="button" class="btn s" style="width:100%;margin-top:14px" disabled=${O.off} onClick=${() => call(async () => { await post(`/api/doctor/test/${c.id}`); toast(T('{t} is sent for a test. No new token is needed.', { t: c.token })); })}><${Icon} n="flask-conical"/>${T('Send for a test')}</button></section>`}
        <section class="card" style="padding:18px;flex:1;display:flex;flex-direction:column"><div class="hd" style="margin-bottom:8px"><h2>${T('Next')}</h2><span class="mut sm">${T('{a} of {b} seen', { a: d.seen, b: d.booked })}</span></div>
          ${d.next.map((q) => html`<div key=${q.id} class="row" style="border-top:1px solid var(--line);padding:9px 0"><span class="tk" style="min-width:50px;padding:0 6px">${q.token}</span><span style="min-width:0"><span style="display:block;font-weight:600">${q.name}</span><span class="mut sm">${q.urgent ? T('Goes in next') : q.soon ? T('Goes in sooner') : q.lane === 'late' ? T('Came late, {t}', { t: q.arrived }) : T('Came at {t}', { t: q.arrived })}</span></span></div>`)}
          ${!d.next.length && html`<p class="mut" style="padding:8px 0 14px">${T('Nobody is waiting')}</p>`}
          ${d.waiting > d.next.length && html`<p class="mut sm" style="border-top:1px solid var(--line);padding:10px 0">${T('and {n} more', { n: d.waiting - d.next.length })}</p>`}
          <div class="stack" style="margin-top:auto;padding-top:12px">${d.can_bring_back && html`<button type="button" class="btn w" onClick=${back}><${Icon} n="undo-2"/>${T('Bring back {t}', { t: d.can_bring_back })}</button>`}
          ${!d.back && html`<button type="button" class="btn w" disabled=${O.off} onClick=${() => setBox('break')}><${Icon} n="clock"/>${T('Take a break')}</button>`}
          <div class="row" style="gap:8px"><button type="button" class="btn w" style="flex:1;padding:8px" disabled=${O.off} onClick=${() => setBox('late')}><${Icon} n="clock"/>${d.late ? T('{n} min late', { n: d.late }) : T('I’m late')}</button><button type="button" class="btn w" style="flex:1;padding:8px" disabled=${O.off} onClick=${() => setBox('leave')}><${Icon} n="calendar"/>${T('Leave')}</button></div></div></section>
      </div>
    </div>
    ${box === 'late' && html`<${Modal} title=${T('How late today?')} close=${() => setBox(null)}><p class="mut" style="margin-bottom:14px;font-size:16px">${T('{n} people who are not here yet get a message with the new time.', { n: d.away })}</p><div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px">${d.late_choices.map((m) => html`<button type="button" class="btn w" key=${m} style="min-height:60px;font-size:18px" onClick=${() => { setBox(null); call(async () => { const r = await post('/api/doctor/late', { minutes: m }); toast(T('{n} people were told: {m} min late', { n: r.told, m })); }); }}>${T('{n} min', { n: m })}</button>`)}${d.late > 0 && html`<button type="button" class="btn s" style="min-height:60px" onClick=${() => { setBox(null); call(() => post('/api/doctor/late', { minutes: 0 })); }}>${T('On time again')}</button>`}</div><//>`}
    ${box === 'break' && html`<${BreakBox} choices=${d.late_choices} close=${() => setBox(null)} pick=${rest}/>`}
    ${box === 'leave' && html`<${Leave} close=${() => setBox(null)}/>`}`;
}

export function Body({ marks }) {
  const side = marks.filter((m) => m.side === 'B').length > marks.length / 2 ? 'B' : 'F', [s, set] = useState(side), both = new Set(marks.map((m) => m.side)).size > 1;
  return html`<div style="position:relative;aspect-ratio:1/1.05;background:#EEF4F1;border-radius:12px;overflow:hidden;margin-top:14px"><div class="bimg" style="width:auto;height:100%"><img src=${`/static/img/body_${s === 'F' ? 'front' : 'back'}.webp`} alt=${T('Marked by the patient today')}/>${marks.filter((m) => m.side === s).map((m, i) => html`<span class="pin" key=${i} style=${`left:${m.x}%;top:${m.y}%`}><i></i></span>`)}</div>${both && html`<button type="button" class="btn w" style="position:absolute;right:8px;bottom:8px;min-height:44px;padding:4px 12px" onClick=${() => set(s === 'F' ? 'B' : 'F')}>${s === 'F' ? T('Back side') : T('Front side')}</button>`}</div>`;
}

const Holes = ({ days }) => days?.length > 0 && html`<p class="chip a" style="position:absolute;left:50%;bottom:16px;transform:translateX(-50%);z-index:9;font-size:14px;padding:8px 14px;white-space:normal;text-align:center;width:max-content;max-width:calc(100% - 170px)">${T('No photo was taken: {d}', { d: days.join(', ') })}</p>`;

function Slips({ c, live }) {
  const list = c?.slips || [], n = list.length;
  const [i, setI] = useState(() => Math.max(0, list.findIndex((x) => x.star))), [zoom, setZoom] = useState(false);
  const px = useRef(null), wt = useRef(0), v = Math.min(i, Math.max(0, n - 1)), cur = list[v];
  const go = (d) => setI(Math.max(0, Math.min(n - 1, v + d)));
  useEffect(() => {
    const key = (e) => {
      if (zoom && e.key === 'Escape') return setZoom(false);
      if (document.querySelector('.modal') || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
      if (e.key === 'ArrowLeft') go(1); else if (e.key === 'ArrowRight') go(-1); else return;
      e.preventDefault();
    };
    addEventListener('keydown', key); return () => removeEventListener('keydown', key);
  });
  useEffect(() => { // the next two slips are fetched before he asks for them
    list.slice(v, v + 3).forEach((x) => { const im = new Image(); im.src = picture(x.id); });
  }, [v, c?.id]);
  const star = async () => { try { await post(`/api/doctor/star/${cur.id}`, { on: !cur.star }); live.load(); toast(cur.star ? T('The star is removed') : T('This slip opens first from now on')); } catch (e) { oops(e); } };
  if (!c) return html`<section class="stage"><div style="margin:auto;text-align:center;padding:30px"><h2 style="font-size:24px">${T('Press Next to call the first patient')}</h2><p class="mut" style="margin-top:6px;font-size:16px">${T('The old slips open here.')}</p></div></section>`;
  if (!n) return html`<section class="stage"><div style="margin:auto;text-align:center;padding:30px"><h2 style="font-size:24px">${c.missing?.length ? T('No old slips') : T('First visit')}</h2><p class="mut" style="margin:6px auto 0;max-width:320px;font-size:16px">${T('Today’s slip will be here the next time.')}</p></div><${Holes} days=${c.missing}/></section>`;
  const label = cur.star ? (v === 0 ? T('Starred, last visit') : T('Starred, not the last visit')) : cur.from_patient ? T('Sent by the patient') : cur.kind === 'old' ? T('Old paper') : v === 0 ? T('Last visit') : '';
  return html`<section class="stage" aria-label=${T('Old slips')} onPointerDown=${(e) => { px.current = e.clientX; }} onPointerUp=${(e) => { const x = e.clientX - (px.current ?? e.clientX); px.current = null; if (Math.abs(x) > 60) go(x > 0 ? 1 : -1); }}
    onWheel=${(e) => { const w = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY, t = Date.now(); if (Math.abs(w) > 20 && t - wt.current > 350) { wt.current = t; go(w > 0 ? 1 : -1); } }}>
    <div style="position:absolute;top:13px;left:0;right:0;display:flex;justify-content:center;gap:8px;z-index:8;pointer-events:none"><span style="display:inline-flex;align-items:center;gap:12px;background:#fff;border-radius:12px;padding:9px 16px;font-size:16px;min-height:48px;text-align:center"><b style="font-weight:600;white-space:nowrap">${cur.day}</b><span class="mut" style="font-size:14px">${[cur.branch, label].filter(Boolean).map((x) => x + ', ').join('')}${v + 1} / ${n}</span></span><button type="button" class="ar" style=${`pointer-events:auto;background:${cur.star ? '#14211D' : '#fff'};color:${cur.star ? '#FFC61A' : 'inherit'};width:48px;height:48px`} aria-pressed=${String(cur.star)} aria-label=${T('Star this slip, so it opens first')} title=${T('Star this slip, so it opens first')} onClick=${star}><${Icon} n="star"/></button></div>
    ${list.map((x, j) => [x, j]).filter(([, j]) => Math.abs(j - v) < 2).map(([x, j]) => { const q = v - j; return html`<button type="button" class="pg" key=${x.id} style=${`z-index:${q ? 1 : 5};transform:${q ? `translateX(calc(-50% + ${q * 80}%)) rotateY(${-q * 24}deg) scale(.86)` : 'translateX(-50%)'};filter:${q ? 'brightness(.9)' : 'none'}`} tabindex=${q ? -1 : 0} aria-label=${q ? x.day : T('Slip of {d}, open bigger', { d: x.day })} onClick=${() => (q ? setI(j) : setZoom(true))}><img src=${picture(x.id)} alt="" draggable="false"/></button>`; })}
    ${n > 1 && html`<button type="button" class="arw" style="left:16px" aria-label=${T('Older')} disabled=${v >= n - 1} onClick=${() => go(1)}><${Icon} n="arrow-left" s="30"/></button><button type="button" class="arw" style="right:16px" aria-label=${T('Newer')} disabled=${v === 0} onClick=${() => go(-1)}><${Icon} n="arrow-right" s="30"/></button>`}
    <${Holes} days=${c.missing}/>
    ${zoom && html`<div class="zoomv" role="dialog" aria-label=${cur.day} onClick=${() => setZoom(false)}><img src=${picture(cur.id)} alt=${T('Slip of {d}', { d: cur.day })}/><button type="button" class="btn w" style="position:fixed;right:16px;top:16px" onClick=${() => setZoom(false)}><${Icon} n="x"/>${T('Close')}</button></div>`}</section>`;
}

/** The doctor's own old patients: for a phone call, or a question later. */
function Find() {
  const [q, setQ] = useState(''), [rows, setRows] = useState(null), [f, setF] = useState(null), [box, setBox] = useState(false), [join, setJoin] = useState(false), [miss, setMiss] = useState([]);
  useEffect(() => { get('/api/doctor/missed').then((r) => setMiss(r.rows)).catch(() => {}); }, []);
  const open = (id) => get(`/api/doctor/patients/${id}`).then(setF).catch(oops);
  useEffect(() => { let on = true; const t = setTimeout(() => get('/api/doctor/patients?q=' + encodeURIComponent(q)).then((r) => on && setRows(r.rows)).catch(oops), q ? 250 : 0); return () => { on = false; clearTimeout(t); }; }, [q]);
  if (f) {
    return html`<header class="card" style="display:flex;flex-wrap:wrap;align-items:center;gap:12px 16px;padding:14px 16px"><button type="button" class="ar" aria-label=${T('Back')} onClick=${() => setF(null)}><${Icon} n="arrow-left"/></button><div style="min-width:0"><h1 style="font-size:23px;line-height:1.2;font-weight:600;overflow-wrap:anywhere">${f.name}</h1><p class="mut" style="font-size:16px">${[age(f), f.area, f.phone, f.pno].filter(Boolean).join(' · ')}</p></div>
        ${f.allergy && html`<span class="chip r" style="font-size:15px;padding:8px 13px;white-space:normal"><${Icon} n="triangle-alert" s="18"/>${T('Allergy: {a}', { a: f.allergy })}</span>`}${f.booked && html`<span class="chip g" style="font-size:15px;padding:8px 13px">${T('Booked for {d}', { d: f.booked })}</span>`}
        <span class="sp"></span><a class="btn w" href=${own(`/api/doctor/patients/${f.id}/copy.zip`)} download><${Icon} n="files"/>${T('Copy for the patient')}</a>${!f.forget && html`<button type="button" class="btn w" onClick=${() => setJoin(true)}><${Icon} n="users"/>${T('Same person twice?')}</button>`}${!f.forget && html`<button type="button" class="btn w" style="color:var(--rd)!important" onClick=${() => setBox(true)}>${T('Delete')}</button>`}</header>
      ${f.forget && html`<p class="off"><${Icon} n="triangle-alert"/><span style="flex:1">${T('This patient’s slips are deleted on {d}.', { d: f.forget })}</span><button type="button" class="btn w" onClick=${async () => { try { await post(`/api/doctor/patients/${f.id}/keep`); await open(f.id); toast(T('Kept. Nothing is deleted.')); } catch (e) { oops(e); } }}>${T('Keep them')}</button></p>`}
      ${f.joined?.map((j) => html`<p class="box between" key=${j.id} style="flex-wrap:wrap"><span>${T('{n} {p} was joined into this file on {d}.', { n: j.name, p: j.pno, d: j.day })}</span><button type="button" class="btn w" onClick=${async () => { try { await post(`/api/doctor/joins/${j.id}/undo`); await open(f.id); toast(T('They are two files again')); } catch (e) { oops(e); } }}>${T('Undo')}</button></p>`)}
      ${join && html`<${JoinTwo} f=${f} close=${() => setJoin(false)} done=${() => { setJoin(false); open(f.id); }}/>`}
      <${Slips} c=${f} key=${f.id} live=${{ load: () => open(f.id) }}/>${box && html`<${Forget} f=${f} close=${() => setBox(false)} done=${() => { setBox(false); open(f.id); }}/>`}`;
  }
  return html`<header class="top"><h1>${T('My patients')}</h1><label class="srch"><${Icon} n="search"/><input type="search" value=${q} onInput=${(e) => setQ(e.target.value)} placeholder=${T('Name, phone or P-number')} aria-label=${T('Name, phone or P-number')} autocomplete="off"/></label></header>
    ${!q && miss.length > 0 && html`<section class="card" style="padding:14px 16px"><h2>${T('Did not come for the next visit')}</h2><p class="mut sm" style="margin:2px 0 8px">${T('In the last 30 days.')}</p><div style="max-height:230px;overflow:auto">${miss.map((m) => html`<button type="button" class="line" key=${m.id + m.date} style="width:100%;border-width:1px 0 0;border-style:solid;background:transparent;text-align:left;min-height:48px" onClick=${() => open(m.id)}><span style="flex:1"><b style="font-weight:600">${m.name}</b>${m.age !== null ? `, ${m.age}` : ''}</span><span class="mut sm">${m.said_no ? T('Said no') + ', ' : ''}${m.date}</span></button>`)}</div></section>`}
    <section class="card" style="padding:10px 12px">${rows?.map((p) => html`<button type="button" class="qr" key=${p.id} style="min-height:64px" onClick=${() => open(p.id)}><span class="av">${[...p.name][0]?.toUpperCase()}</span><span style="flex:1;min-width:0"><b style="display:block;font-weight:600;font-size:16px">${p.name}</b><span class="mut sm">${[age(p), p.area, p.phone || p.pno].filter(Boolean).join(' · ')}</span></span><span style="text-align:right"><span class="chip">${p.slips === 1 ? T('1 slip') : T('{n} slips', { n: p.slips })}</span><span class="mut sm" style="display:block;margin-top:3px">${p.last || ''}</span></span></button>`)}${rows && !rows.length && html`<p class="mut" style="padding:16px 8px">${q ? T('Nobody by that name.') : T('Your patients come here after their first visit.')}</p>`}</section>`;
}

/** Two files of one person become one. Nothing is deleted, and it can be taken back. */
function JoinTwo({ f, close, done }) {
  const [q, setQ] = useState(f.name.split(' ')[0]), [rows, setRows] = useState([]), [two, setTwo] = useState(null), [busy, setBusy] = useState(false);
  useEffect(() => { let on = true; const t = setTimeout(() => get('/api/doctor/patients?q=' + encodeURIComponent(q)).then((r) => on && setRows(r.rows.filter((x) => x.id !== f.id).slice(0, 8))).catch(oops), 250); return () => { on = false; clearTimeout(t); }; }, [q]);
  const line = (x) => [age(x), x.area, x.phone, x.pno].filter(Boolean).join(' · ');
  const go = async () => { setBusy(true); try { const r = await post(`/api/doctor/patients/${f.id}/join/${two.id}`); done(); toast(T('Now it is one file'), { undo: () => post(`/api/doctor/joins/${r.id}/undo`).then(done, oops) }); } catch (e) { oops(e); setBusy(false); } };
  return html`<${Modal} title=${T('Same person twice?')} close=${close}>${two ? html`<p style="font-size:16px;margin-bottom:12px">${T('All slips and visits come into one file. You can undo it later.')}</p>${[f, two].map((x, i) => html`<div class="box" key=${i} style="margin-bottom:8px"><b>${x.name}</b><p class="mut sm">${line(x)}</p><p class="mut sm">${i ? T('comes into the first file') : T('stays')}</p></div>`)}<div class="row" style="margin-top:14px"><button type="button" class="btn" style="flex:1" disabled=${busy} onClick=${go}>${T('Yes, the same person')}</button><button type="button" class="btn w" style="flex:1" onClick=${() => setTwo(null)}>${T('No')}</button></div>`
    : html`<label class="fl"><span>${T('Find the other file')}</span><input class="in" type="search" value=${q} onInput=${(e) => setQ(e.target.value)} autocomplete="off"/></label><div style="max-height:330px;overflow:auto;margin-top:10px">${rows.map((x) => html`<button type="button" class="qr" key=${x.id} style="min-height:58px" onClick=${() => setTwo(x)}><span style="flex:1;min-width:0"><b style="display:block;font-weight:600">${x.name}</b><span class="mut sm">${line(x)}</span></span><span class="mut sm">${x.last || ''}</span></button>`)}${!rows.length && html`<p class="mut" style="padding:12px 0">${T('Nobody by that name.')}</p>`}</div>`}<//>`;
}

function Forget({ f, close, done }) {
  const [pin, setPin] = useState(''), [bad, setBad] = useState('');
  const go = async (e) => { e.preventDefault(); try { const r = await post(`/api/doctor/patients/${f.id}/forget`, { pin }); if (r.ok) { toast(T('Deleted on {d}. You can still change your mind.', { d: r.on })); done(); } else { setPin(''); setBad(r.wait ? T('Too many wrong tries. Wait {n} min.', { n: r.wait }) : T('Wrong PIN. {n} tries left.', { n: r.left })); } } catch (x) { setBad(x.message); } };
  return html`<${Modal} title=${T('Delete {n}?', { n: f.name })} close=${close}><form onSubmit=${go} class="stack" style="gap:14px"><p style="font-size:16px">${T('Your {n} slips of this patient are deleted after 7 days. Until then you can stop it here. After that nobody can bring them back.', { n: f.slips.length })}</p><p class="off sm" style="font-weight:500">${T('A doctor may have to keep records for some years by law. Check this first, and give the patient a copy.')}</p><${Field} label=${T('Enter your PIN')}><input class="in" type="password" inputmode="numeric" maxlength="6" autocomplete="off" value=${pin} onInput=${(e) => setPin(e.target.value)}/><//><p role="alert" style="color:var(--rd);font-weight:600;min-height:20px">${bad}</p><button class="btn r" disabled=${pin.length < 4}>${T('Delete after 7 days')}</button></form><//>`;
}

function Leave({ close }) {
  const now = clinicTime(), iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const [day, setDay] = useState(iso(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1))), [n, setN] = useState(null);
  useEffect(() => { let on = true; setN(null); if (day) post('/api/doctor/leave', { day }).then((r) => on && setN(r.patients)).catch(oops); return () => { on = false; }; }, [day]);
  const go = async () => { try { const r = await post('/api/doctor/leave', { day, confirm: true }); toast(r.patients ? T('Done. {n} patients were told.', { n: r.patients }) : T('Done. Nobody can book that day.')); close(); } catch (e) { oops(e); } };
  return html`<${Modal} title=${T('Doctor on leave')} close=${close}><${Field} label=${T('Which day?')}><input class="in" type="date" min=${iso(now)} value=${day} onInput=${(e) => setDay(e.target.value)}/><//>
    <div class="box" style="margin:14px 0"><b>${n === null ? '…' : n ? T('{n} patients already have a token', { n }) : T('Nobody has booked that day')}</b><p class="mut sm">${n ? T('Their tokens are cancelled and each one gets a message to choose another day. A sent message cannot be taken back.') : T('Booking for that day will be closed.')}</p></div>
    <button type="button" class=${'btn' + (n ? ' r' : '')} style="width:100%" disabled=${n === null} onClick=${go}>${n ? T('Yes, tell {n} patients', { n }) : T('Close that day')}</button><//>`;
}

function Settings({ reload }) {
  const [x, setX] = useState(null), load = () => get('/api/doctor/prefs').then(setX).catch(oops);
  useEffect(() => { load(); }, []);
  if (!x) return html`<${Loading}/>`;
  const save = async (p) => { try { await api('PATCH', '/api/doctor/prefs', p); await load(); reload(); } catch (e) { oops(e); } };
  const locks = [...new Set([2, 5, 15, x.prefs.lock_minutes])].sort((a, b) => a - b);
  return html`<header class="top"><h1>${T('Settings')}</h1></header><div class="set"><${LangAndSize} prefs=${x.prefs} save=${save}/>
    <section class="card"><h2>${T('Only you can open this page')}</h2><p class="mut">${T('The front desk, other doctors and the clinic owner cannot see your old slips.')}</p><p style="font-weight:600;margin-bottom:10px">${T('Lock by itself after')}</p><${Seg} style="max-width:420px" value=${x.prefs.lock_minutes} pick=${(v) => save({ lock_minutes: v })} rows=${locks.map((n) => [n, T('{n} min', { n })])}/>
      <div style="margin-top:16px"><${Switch} on=${x.prefs.clicker} flip=${(v) => save({ clicker: v })} title=${T('Small clicker calls the next patient')} note=${T('A slide show clicker in your hand. Two quick presses count once.')}/></div>
      <p style="font-weight:600;margin:20px 0 6px">${T('Who opened it')}</p>${x.opened.map((o, i) => html`<div class="line" key=${i}><span>${o.at}<span class="mut sm" style="display:block">${o.device}</span></span><span class=${'chip ' + (o.ok ? 'g' : 'r')}>${o.ok ? T('Opened') : T('Wrong PIN')}</span></div>`)}</section>
    <section class="card"><${ChangePin}/></section>${!TRY && html`<${PracticeCard}/>`}</div>`;
}
