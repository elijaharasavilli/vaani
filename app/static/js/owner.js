// The clinic owner: today, doctors and logins, slip design, poster, trying WhatsApp and calls, settings.
import { html, useState, useEffect, useRef, T, Icon, Seg, Shell, Modal, Field, Loading, api, get, post, toast, oops, sure, rupees, useLive, setLang, uses, langRows, RunsOn } from './core.js';
import { Report } from './report.js';
import { Design } from './design.js';
import { Branches } from './branches.js';
import { ClinicSettings, Sessions } from './settings.js';

export function Owner({ me, lock, reload }) {
  const [view, setView] = useState('home');
  setLang('en'); // the set up pages are in English for now
  const nav = [['home', 'layout-dashboard', T('Today')], ...(me.branch ? [['branch', 'store', T('Branches')]] : []), ['people', 'users', T('Doctors')], ['slip', 'receipt-text', T('Slip')], ['poster', 'qr-code', T('Poster')], ...(me.testing ? [['try', 'message-circle', T('Try it')]] : []), ['set', 'settings', T('Settings'), 1]];
  return html`<${Shell} name=${me.clinic.name} nav=${nav} view=${view} go=${setView} lock=${lock} size=${me.prefs.text_size}>
    ${view === 'home' && html`<${Home} me=${me} go=${setView}/>`}
    ${view === 'branch' && html`<${Branches} reload=${reload}/>`}
    ${view === 'people' && html`<${People}/>`}
    ${view === 'slip' && html`<${Design}/>`}
    ${view === 'poster' && html`<${Poster}/>`}
    ${view === 'try' && html`<${Try} me=${me}/>`}
    ${view === 'set' && html`<${ClinicSettings} me=${me} reload=${reload}/>`}<//>`;
}

function Home({ me, go }) {
  const [tab, setTab] = useState('day'), { data: s } = useLive('/api/setup'), { data: f, load: again } = useLive('/api/feedback', { every: 60 });
  const words = { timings: [T('Clinic timings'), 'set'], doctors: [T('Doctors'), 'people'], desk: [T('Front desk staff'), 'people'], fees: [T('Fee of each doctor'), 'people'], slip: [T('Slip design'), 'slip'], print: [T('One test slip printed right, on the front desk'), null] };
  const left = s?.steps.filter((x) => !x.done) || [];
  return html`<header class="top"><h1>${me.clinic.name}</h1><span class="sp hidem"></span><${Seg} style="background:#fff;border-radius:14px;padding:4px" value=${tab} pick=${setTab} rows=${[['day', T('Day')], ['month', T('Month')], ['say', f?.new ? T('Feedback ({n} new)', { n: f.new }) : T('Feedback')]]}/></header>
    ${left.length > 0 && html`<section class="card" style="padding:20px"><h2>${T('Before the first patient')}</h2><p class="mut" style="margin-bottom:8px">${T('{a} of {b} are done', { a: s.steps.length - left.length, b: s.steps.length })}</p>${s.steps.map((x) => html`<div class="line" key=${x.id}><span class="row"><span style=${`width:26px;height:26px;border-radius:50%;display:grid;place-items:center;flex:none;${x.done ? 'background:var(--g);color:#fff' : 'box-shadow:inset 0 0 0 2px #BFCBC6;color:transparent'}`}><${Icon} n="check" s="16"/></span><span style=${x.done ? 'color:var(--mut)' : 'font-weight:600'}>${words[x.id][0]}</span></span>${!x.done && words[x.id][1] && html`<button type="button" class="btn s" style="min-height:44px" onClick=${() => go(words[x.id][1])}>${T('Open')}</button>`}</div>`)}</section>`}
    ${tab === 'day' ? html`<${Report}/>` : tab === 'month' ? html`<${Proof}/>` : html`<${Feedback} f=${f} again=${again} go=${go}/>`}`;
}

/** What patients wrote after the visit. Only the owner opens this. A name is there only when the patient allowed a call. */
function Feedback({ f, again, go }) {
  if (!f) return html`<${Loading}/>`;
  const seen = async (ids) => { try { await post('/api/feedback/seen', { ids }); again(); } catch (e) { oops(e); } }, fresh = f.rows.filter((r) => !r.seen).map((r) => r.id);
  if (!f.on && !f.rows.length) return html`<section class="card" style="padding:22px;max-width:640px"><h2>${T('Feedback is switched off')}</h2><p class="mut" style="margin:4px 0 14px">${T('Switch it on in Settings, Features. Patients then get one question on their own page after the visit.')}</p><button type="button" class="btn w" onClick=${() => go('set')}>${T('Settings')}</button></section>`;
  return html`<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px;align-items:start">
    <section class="card" style="padding:22px"><span class="num" style="font-size:40px">${f.mean ?? '–'}</span><p style="font-weight:600;font-size:16px;margin-top:8px">${T('stars out of 5, last 30 days')}</p><p class="mut sm">${f.count === 1 ? T('From 1 patient') : T('From {n} patients', { n: f.count })}</p><p class="mut" style="margin-top:14px">${T('Only you see this. Doctors and the front desk cannot open it. The name is hidden unless the patient allows a call.')}</p>${fresh.length > 1 && html`<button type="button" class="btn w" style="margin-top:14px" onClick=${() => seen(fresh)}>${T('I read all of them')}</button>`}</section>
    <section class="card" style="padding:22px"><h2 style="margin-bottom:6px">${T('What patients say')}</h2>${f.rows.map((r) => html`<div key=${r.id} style="border-top:1px solid var(--line);padding:14px 0"><div class="between"><span class="row" style="gap:3px;color:#B47A00" role="img" aria-label=${T('{n} stars', { n: r.stars })}>${[1, 2, 3, 4, 5].map((n) => html`<svg key=${n} width="19" height="19" viewBox="0 0 24 24" fill=${n <= r.stars ? '#FFC61A' : 'none'} stroke=${n <= r.stars ? '#B47A00' : '#B6C2BD'} stroke-width="1.8" stroke-linejoin="round"><path d="m12 2.6 2.9 5.9 6.5 1-4.7 4.6 1.1 6.5L12 17.5l-5.8 3.1 1.1-6.5L2.6 9.5l6.5-1z"/></svg>`)}</span><span class="mut sm">${r.at}</span></div>${r.text && html`<p style="font-size:16px;margin-top:8px;overflow-wrap:anywhere">${r.text}</p>`}<div class="between" style="margin-top:8px"><span class="mut sm">${r.doctor}${r.name && html`<b style="display:block;color:var(--ink);font-weight:600">${r.name}, <a href=${'tel:' + r.phone}>${r.phone}</a></b>`}</span>${!r.seen && html`<button type="button" class="btn s" style="min-height:44px" onClick=${() => seen([r.id])}>${T('I read it')}</button>`}</div></div>`)}${!f.rows.length && html`<p class="mut">${T('Nothing yet. The question comes on the patient’s own page after the visit.')}</p>`}</section></div>`;
}

function Proof() {
  const [m, setM] = useState(''), [p, setP] = useState(null);
  useEffect(() => { get('/api/proof' + (m ? '?month=' + m : '')).then(setP).catch(oops); }, [m]);
  if (!p) return html`<${Loading}/>`;
  const big = (n, w, note) => html`<section class="card" style="padding:22px"><span class="num" style="font-size:40px">${n}</span><p style="font-weight:600;font-size:16px;margin-top:8px">${w}</p><p class="mut sm">${note}</p></section>`;
  return html`<div class="row"><label class="row"><span class="mut">${T('Month')}</span><input class="in" type="month" value=${m || p.iso} max=${p.iso > m ? undefined : m} onInput=${(e) => setM(e.target.value)} style="width:auto"/></label></div>
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:12px">
      ${big(p.auto, T('tokens booked without staff'), T('By WhatsApp, calls and online'))}${big(p.filled, T('empty places filled'), T('Somebody cancelled, the waiting list got the token'))}${big(p.back, T('patients came back after a reminder'), T('Within two weeks of their next visit date'))}${big(p.new, T('new patients'), T('{n} different patients in the month', { n: p.patients }))}</div>
    <section class="card" style="padding:22px;max-width:640px"><h2 style="margin-bottom:8px">${p.month}</h2>${[[T('Clinic days'), p.clinic_days], [T('Booked'), p.booked], [T('Came'), p.came], [T('Did not come'), p.missed], [T('Average wait'), p.wait === null ? '–' : `${p.wait} ${T('min')}`], [T('Collected'), rupees(p.collected)]].map(([k, v]) => html`<div class="line" key=${k}><span>${k}</span><b style="font-weight:600;font-size:18px">${v}</b></div>`)}</section>`;
}

// ---------------------------------------------------------------- doctors and logins
const SEES = [['Today’s queue', 'Own patients', 'Everyone', 'Numbers'], ['Old slips', 'Own patients', 'No', 'No'], ['Today’s slip', 'Own patients', 'Until tablets are given', 'No'], ['Fees', 'Own', 'Yes', 'Yes'], ['Add doctors and staff', 'No', 'No', 'Yes'], ['Timings and slip design', 'No', 'No', 'Yes']];
function People() {
  const [d, setD] = useState(null), [box, setBox] = useState(null), load = () => get('/api/people').then(setD).catch(oops);
  useEffect(() => { load(); }, []);
  if (!d) return html`<${Loading}/>`;
  const live = d.people.filter((p) => p.active), docs = live.filter((p) => p.role === 'doctor'), rest = live.filter((p) => p.role !== 'doctor'), gone = d.people.filter((p) => !p.active);
  const reset = async (p) => { if (!(await sure(T('New login for {n}?', { n: p.name }), T('The old PIN stops at once. {n} chooses a new one with a start code.', { n: p.name }), T('Make a start code')))) return; try { const r = await post(`/api/people/${p.id}/reset`); setBox(['code', p.name, r.start_code]); load(); } catch (e) { oops(e); } };
  const state = (p) => (p.needs_code ? html`<span class="chip a">${T('Needs a start code')}</span>` : p.waiting_start ? html`<span class="chip a">${T('Waiting for first PIN')}</span>` : p.wrong > 4 ? html`<span class="chip r">${T('{n} wrong PINs this week', { n: p.wrong })}</span>` : html`<span class="chip g">${T('Ready')}</span>`);
  const card = (p) => html`<div class="line" key=${p.id} style="align-items:flex-start;padding:14px 0"><span class="av" style="width:46px;height:46px">${p.initials}</span><span style="flex:1;min-width:0"><b style="display:block;font-weight:600;font-size:16px">${p.name}</b><span class="mut sm" style="display:block">${p.role === 'doctor' ? [p.treats, p.room && T('Room {n}', { n: p.room }), p.letter ? T('Tokens {l}1, {l}2', { l: p.letter }) : T('Tokens 1, 2'), T('Fee {f}', { f: rupees(p.settings.fee) })].filter(Boolean).join(', ') : p.role === 'desk' ? T('Front desk and medical counter') : T('Clinic owner')}</span><span class="mut sm">${p.last ? T('Last opened {d}', { d: p.last }) : T('Not opened yet')}</span><span style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px"><button type="button" class="btn s" style="min-height:44px" onClick=${() => setBox(['edit', p])}>${T('Change')}</button><button type="button" class="btn s" style="min-height:44px" onClick=${() => reset(p)}>${p.needs_code ? T('Make a start code') : T('New login')}</button></span></span>${state(p)}</div>`;
  return html`<header class="top"><h1>${T('Doctors and logins')}</h1><span class="sp hidem"></span><button type="button" class="btn w" onClick=${() => setBox(['new', { role: 'desk' }])}><${Icon} n="plus"/>${T('Add staff')}</button><button type="button" class="btn" onClick=${() => setBox(['new', { role: 'doctor' }])}><${Icon} n="plus"/>${T('Add a doctor')}</button></header>
    <div class="ogrid"><div class="col"><section class="card"><div class="hd" style="margin-bottom:6px"><h2>${T('Doctors')}</h2><span class="mut sm">${T('One medical counter for everyone')}</span></div>${docs.map(card)}${!docs.length && html`<p class="mut">${T('Add the first doctor.')}</p>`}</section>
      <section class="card"><h2 style="margin-bottom:6px">${T('Staff and owner')}</h2>${rest.map(card)}</section>
      ${gone.length > 0 && html`<section class="card"><h2 style="margin-bottom:6px">${T('Left the clinic')}</h2>${gone.map((p) => html`<div class="line" key=${p.id}><span>${p.name}</span><button type="button" class="btn s" onClick=${async () => { try { await api('PATCH', `/api/people/${p.id}`, { active: true }); load(); } catch (e) { oops(e); } }}>${T('Bring back')}</button></div>`)}</section>`}</div>
    <div class="col"><section class="card"><h2 style="margin-bottom:8px">${T('Who can see what')}</h2><table class="tb"><thead><tr><th></th><th>${T('Doctor')}</th><th>${T('Counter')}</th><th>${T('Owner')}</th></tr></thead><tbody>${SEES.map((r) => html`<tr key=${r[0]}><td>${T(r[0])}</td>${r.slice(1).map((x, i) => html`<td key=${i} class=${x === 'No' ? 'mut' : ''} style=${x === 'No' ? '' : 'font-weight:600'}>${T(x)}</td>`)}</tr>`)}</tbody></table></section>
      <section class="card"><h2 style="margin-bottom:8px">${T('Signed in devices')}</h2>${d.devices.map((x) => html`<div class="line" key=${x.id}><span>${x.name}<span class="mut sm" style="display:block">${x.seen}</span></span>${x.this ? html`<span class="chip g">${T('This one')}</span>` : html`<button type="button" class="btn s" onClick=${async () => { if (await sure(T('Sign out this device?'), T('It needs the clinic username and password again.'), T('Sign out'), true)) { try { await post(`/api/devices/${x.id}/out`); load(); } catch (e) { oops(e); } } }}>${T('Sign out')}</button>`}</div>`)}</section></div></div>
    ${(box?.[0] === 'new' || box?.[0] === 'edit') && html`<${PersonForm} p=${box[1]} close=${() => setBox(null)} done=${(name, code) => { setBox(code ? ['code', name, code] : null); load(); }}/>`}
    ${box?.[0] === 'code' && html`<${Modal} title=${T('Start code for {n}', { n: box[1] })} close=${() => setBox(null)}>${box[2] ? html`<p style="font-size:44px;font-weight:700;letter-spacing:.08em;text-align:center;padding:14px 0">${box[2]}</p><p class="mut" style="font-size:16px">${T('Tell it only to {n}. With it, {n} chooses an own PIN on the sign in page. It works once, and nobody else sees the PIN.', { n: box[1] })}</p>` : html`<p style="font-size:16px">${T('The start code went to the doctor’s own WhatsApp.')}</p>`}<button type="button" class="btn" style="width:100%;margin-top:18px" onClick=${() => setBox(null)}>${T('Done')}</button><//>`}`;
}

function PersonForm({ p, close, done }) {
  const isNew = !p.id, doc = p.role === 'doctor', S = p.settings || {};
  const [f, set] = useState({ name: p.name || (doc ? 'Dr. ' : ''), ta: p.names?.ta || '', te: p.names?.te || '', treats: p.treats || '', degree: p.degree || '', reg_no: p.reg_no || '', room: p.room || '', phone: p.phone || '', letter: p.letter ?? '' });
  const [s, setS] = useState({ fee: S.fee ?? '', follow_up_fee: S.follow_up_fee ?? '', free_days: S.free_days ?? '', minutes_per_patient: S.minutes_per_patient ?? '', most: S.most ?? '', sessions: S.sessions ?? null });
  const inp = (o, up) => (k, label, x = {}) => html`<${Field} label=${label}><input class="in" value=${o[k]} onInput=${(e) => up({ ...o, [k]: x.num ? e.target.value.replace(/\D/g, '') : e.target.value })} inputmode=${x.num ? 'numeric' : undefined} placeholder=${x.ph || ''} lang=${x.lang} maxlength=${x.max || 80} required=${x.req}/><//>`;
  const A = inp(f, set), B = inp(s, setS), num = (v) => (v === '' ? null : +v);
  const save = async (e, confirm = false) => {
    e?.preventDefault();
    const base = { name: f.name, names: Object.fromEntries([['ta', f.ta], ['te', f.te]].filter((x) => x[1])), treats: f.treats, degree: f.degree, reg_no: f.reg_no, room: f.room, phone: f.phone };
    try {
      let id = p.id, code;
      if (isNew) { const r = await post('/api/people', { ...base, role: p.role }); id = r.id; code = r.start_code; } else if (doc && f.letter.toUpperCase() !== p.letter) base.letter = f.letter;
      const more = doc ? { settings: { fee: +s.fee || 0, follow_up_fee: num(s.follow_up_fee), free_days: +s.free_days || 0, minutes_per_patient: num(s.minutes_per_patient), most: num(s.most), sessions: s.sessions } } : {};
      if (!isNew || doc) { const r = await api('PATCH', `/api/people/${id}`, { ...(isNew ? {} : base), ...more, confirm }); if (!r.saved) { if (await sure(T('{n} patients are booked', { n: r.patients }), T('Their session would disappear with these timings. Their tokens stay, but please call them.'), T('Save anyway'), true)) return save(null, true); return; } }
      toast(T('Saved')); done(f.name, code);
    } catch (x) { oops(x); }
  };
  const remove = async (confirm = false) => { if (!confirm && !(await sure(T('{n} left the clinic?', { n: p.name }), T('The login stops now. Old slips stay safe, and you can bring the person back later.'), T('Stop the login'), true))) return; try { const r = await api('PATCH', `/api/people/${p.id}`, { active: false, confirm }); if (!r.saved) { if (await sure(T('{n} patients are booked', { n: r.patients }), T('Use “Leave” on the doctor’s page first, so they get a message.'), T('Stop the login anyway'), true)) return remove(true); return; } done(); } catch (e) { oops(e); } };
  return html`<${Modal} title=${isNew ? (doc ? T('Add a doctor') : T('Add staff')) : p.name} close=${close} wide><form class="stack" style="gap:16px" onSubmit=${save}>
    <div class="fgrid">${A('name', T('Name'), { req: true })}${uses('ta') && A('ta', T('Name in Tamil'), { lang: 'ta' })}${uses('te') && A('te', T('Name in Telugu'), { lang: 'te' })}</div>
    ${doc && html`<div class="fgrid">${A('treats', T('Treats'), { ph: T('Skin'), max: 60 })}${A('degree', T('Degree on the slip'))}${A('reg_no', T('Registration number'), { max: 40 })}${A('room', T('Room'), { max: 20 })}</div>`}
    <div class="fgrid">${A('phone', T('Mobile number'), { max: 20 })}${!isNew && doc && A('letter', T('Token letter'), { max: 2 })}</div>
    ${doc && html`<h2 style="margin-top:4px">${T('Fee and queue')}</h2><div class="fgrid">${B('fee', T('Fee ₹'), { num: 1 })}${B('follow_up_fee', T('Fee for a repeat visit ₹'), { num: 1, ph: T('Same') })}${B('free_days', T('Free repeat visit within days'), { num: 1, ph: '0' })}${B('minutes_per_patient', T('Minutes for each patient'), { num: 1, ph: T('Same as clinic') })}${B('most', T('Most tokens in a session'), { num: 1, ph: T('Same as clinic') })}</div>
      <label style="display:flex;align-items:center;gap:11px;min-height:44px"><input type="checkbox" checked=${s.sessions !== null} onChange=${(e) => setS({ ...s, sessions: e.target.checked ? [] : null })} style="width:21px;height:21px;accent-color:var(--g)"/><span>${T('This doctor has own timings')}</span></label>${s.sessions !== null && html`<${Sessions} rows=${s.sessions} set=${(x) => setS({ ...s, sessions: x })}/>`}`}
    <button class="btn">${isNew ? T('Save and make a start code') : T('Save')}</button>${!isNew && p.role !== 'owner' && html`<button type="button" class="lk" style="color:var(--rd)!important" onClick=${() => remove()}>${T('This person left the clinic')}</button>`}</form><//>`;
}

// ---------------------------------------------------------------- poster
function Poster() {
  const [p, setP] = useState(null);
  useEffect(() => { get('/api/poster').then(setP).catch(oops); }, []);
  if (!p) return html`<${Loading}/>`;
  const print = async () => {
    let box = document.getElementById('print'); if (!box) { box = document.createElement('div'); box.id = 'print'; document.body.append(box); }
    let css = document.getElementById('print-size'); if (!css) { css = document.createElement('style'); css.id = 'print-size'; document.head.append(css); }
    css.textContent = '@media print{@page{size:210mm 297mm;margin:0}}';
    const { render } = await import('./preact.js'); render(null, box); render(html`<${A4} p=${p} mm="1mm"/>`, box); await document.fonts?.ready; await Promise.all([...box.querySelectorAll('img')].map((x) => x.decode().catch(() => {}))); window.print();
  };
  return html`<header class="top"><h1>${T('Booking poster')}</h1><span class="sp"></span><button type="button" class="btn" onClick=${print}><${Icon} n="printer"/>${T('Print the poster')}</button></header>
    <div class="ogrid"><section class="card" style="display:flex;justify-content:center;background:#DFE7E3;overflow:hidden"><${A4} p=${p} mm="min(2.3px, calc((100vw - 100px) / 210))"/></section>
    <div class="col"><section class="card"><h2>${T('How it works')}</h2><p class="mut" style="margin:6px 0 14px;font-size:16px">${T('A patient scans the QR, sees how many people booked, and gets a token on the phone. It joins the same queue as WhatsApp and calls.')}</p><p class="sm mut">${p.whatsapp ? T('The QR opens your WhatsApp, so the poster stays right even if our web address changes.') : T('Test mode: the QR opens this web address. Print the real poster after WhatsApp is connected, then it never has to change.')}</p><p style="margin-top:12px;overflow-wrap:anywhere"><a href=${p.link} target="_blank" rel="noopener" class="lk" style="padding-left:0">${T('Open the booking page')}</a></p>${/localhost|127\.0\.0/.test(p.link) && html`<p class="off sm" style="margin-top:10px">${T('This address works only on this computer. A phone needs the real web address.')}</p>`}</section></div></div>`;
}
const ASK = { ta: ['உங்கள் போனிலேயே டோக்கன் பெறுங்கள்', 'உங்கள் கேமராவை இங்கே காட்டுங்கள்'], te: ['మీ ఫోన్‌లోనే టోకెన్ తీసుకోండి', 'మీ కెమెరాను ఇక్కడ చూపండి'] };
function A4({ p, mm }) {
  const S = (n) => `calc(var(--mm)*${n})`, more = p.langs.filter((l) => ASK[l]);
  return html`<div class="paper" style=${`--mm:${mm};width:${S(210)};height:${S(296)};background:#fff;color:#13211C;flex:none;position:relative`}>
    <div style=${`background:${p.look.colour};color:#fff;padding:${S(p.look.logo ? 11 : 16)} ${S(16)} ${S(p.look.logo ? 9 : 12)};display:flex;align-items:center;gap:${S(8)}`}>${p.look.logo && html`<span style=${`flex:none;background:#fff;border-radius:${S(4)};padding:${S(3)};display:grid;place-items:center`}><img src=${p.look.logo} alt="" style=${`display:block;height:${S(24)};max-width:${S(48)};object-fit:contain`}/></span>`}<div style="min-width:0"><div style=${`font-size:${S(p.name.length > 24 ? 12 : p.name.length > 16 ? 14 : 17)};line-height:1.05;font-weight:700;letter-spacing:-.02em`}>${p.name}</div>${(p.names.ta || p.names.te) && html`<div style=${`font-size:${S(7.4)};margin-top:${S(2)}`}>${[p.names.ta, p.names.te].filter(Boolean).join('   ')}</div>`}${p.area && html`<div style=${`font-size:${S(5.4)};margin-top:${S(2)};opacity:.85`}>${p.area}</div>`}</div></div>
    <div style=${`padding:${S(11)} ${S(16)} 0;display:flex;flex-direction:column;align-items:center;text-align:center`}><div style=${`font-size:${S(13)};line-height:1.1;font-weight:700;letter-spacing:-.02em`}>Get your token on your phone</div><div style=${`font-size:${S(7.4)};line-height:1.35;margin-top:${S(3)};font-weight:600`}>${more.length ? more.map((l) => html`<span key=${l} lang=${l} style="display:block">${ASK[l][0]}</span>`) : 'Scan, choose your doctor, and see your turn.'}</div>
      <div style=${`width:${S(96)};height:${S(96)};margin-top:${S(9)};padding:${S(5)};border:${S(1.4)} solid #13211C;border-radius:${S(7)}`} dangerouslySetInnerHTML=${{ __html: p.qr }}></div>
      <div style=${`font-size:${S(6.4)};font-weight:600;margin-top:${S(6)}`}>Point your camera here</div>${more.length > 0 && html`<div style=${`font-size:${S(5.2)};margin-top:${S(1.5)}`}>${more.map((l) => html`<span key=${l} lang=${l} style=${`margin:0 ${S(1.5)}`}>${ASK[l][1]}</span>`)}</div>`}
      <div style=${`width:100%;border-top:${S(0.5)} solid #C9D4CF;margin-top:${S(8)};padding-top:${S(5)};display:flex;flex-wrap:wrap;justify-content:center;gap:${S(3)} ${S(12)};font-size:${S(5.6)}`}>${p.doctors.slice(0, 6).map((d) => html`<span key=${d.name}><b>${d.name}</b>${d.treats ? ', ' + d.treats : ''}</span>`)}</div></div><${RunsOn} look=${p.look} style=${`position:absolute;left:0;right:0;bottom:${S(6)};text-align:center;font-size:${S(3.6)}`}/></div>`;
}

// ---------------------------------------------------------------- try WhatsApp, calls and the rush
const VOICE = { en: 'en-IN', ta: 'ta-IN', te: 'te-IN' };
function Try({ me }) {
  const [tab, setTab] = useState('wa'), [phone, setPhone] = useState('9840055501');
  return html`<header class="top"><h1>${T('Try it')}</h1><${Seg} style="background:#fff;border-radius:14px;padding:4px" value=${tab} pick=${setTab} rows=${[['wa', 'WhatsApp'], ['missed', T('Missed call')], ...(me.phone?.premium ? [['call', T('Phone call')]] : []), ...(me.demo ? [['rush', T('Rush')]] : [])]}/></header>
    <p class="off" style="font-weight:500"><${Icon} n="flask-conical"/>${T('Test mode. Nothing goes to a real phone. The tokens are real tokens of this clinic, and you see them on the front desk.')}</p>
    ${tab !== 'rush' && html`<label class="row" style="max-width:420px"><span class="mut" style="white-space:nowrap">${T('Pretend to be this phone')}</span><input class="in" type="tel" value=${phone} onChange=${(e) => setPhone(e.target.value)}/></label>`}
    ${tab === 'wa' && html`<${WhatsApp} phone=${phone} key=${phone}/>`}${tab === 'missed' && html`<${Missed} phone=${phone} key=${phone}/>`}${tab === 'call' && html`<${Call} phone=${phone} key=${phone}/>`}${tab === 'rush' && html`<${Rush}/>`}`;
}

function WhatsApp({ phone }) {
  const [rows, setRows] = useState([]), [t, setT] = useState(''), box = useRef(), [busy, setBusy] = useState(false);
  const load = () => get('/api/try/chat?phone=' + encodeURIComponent(phone)).then((r) => setRows(r.rows)).catch(oops);
  useEffect(() => { load(); }, []);
  useEffect(() => { box.current?.scrollTo(0, 1e6); }, [rows]);
  const say = async (text) => { if (!text.trim() || busy) return; setBusy(true); setT(''); try { await post('/api/try/say', { phone, text }); } catch (e) { oops(e); } await load(); setBusy(false); };
  const photo = async (e) => { const f = e.target.files[0]; e.target.value = ''; if (!f) return; const b = new FormData(); b.append('phone', phone); b.append('file', f); try { await api('POST', '/api/try/photo', b); } catch (x) { oops(x); } load(); };
  return html`<div class="ogrid"><section class="card" style="padding:12px"><div class="phone" ref=${box} role="log" aria-label="WhatsApp">${rows.map((m) => html`<div class=${'bub' + (m.me ? ' me' : '')} key=${m.id}>${m.photo && html`<span class="row" style="gap:6px"><${Icon} n="camera" s="17"/>${T('Photo')}</span>`}${m.text}<span class="mut" style="display:block;font-size:12px;text-align:right">${m.at}</span></div>`)}${!rows.length && html`<p class="mut" style="margin:auto;text-align:center">${langRows().length > 1 ? T('Write “hi”, or “Karthik 34”, or in Tamil or Telugu.') : T('Write “hi”, or “Karthik 34”.')}</p>`}</div>
      <form class="row" style="margin-top:10px;gap:8px" onSubmit=${(e) => { e.preventDefault(); say(t); }}><label class="ar" style="cursor:pointer" title=${T('Send a photo of an old slip')}><${Icon} n="camera"/><input type="file" accept="image/*" onChange=${photo} aria-label=${T('Send a photo of an old slip')} style="position:absolute;opacity:0;width:1px;height:1px"/></label><input class="in" value=${t} onInput=${(e) => setT(e.target.value)} aria-label=${T('Message')} placeholder=${T('Message')}/><button class="btn" aria-label=${T('Send')} disabled=${busy}><${Icon} n="send"/></button></form></section>
    <section class="card"><h2 style="margin-bottom:10px">${T('Things to try')}</h2><div style="display:flex;flex-wrap:wrap;gap:8px">${['hi', 'Karthik 34 male', ...(uses('ta') ? ['கார்த்திக் 34'] : []), ...(uses('te') ? ['కార్తీక్ 34'] : []), '1', '2', 'status', 'MORE', 'cancel'].map((x) => html`<button type="button" class="btn s" key=${x} onClick=${() => say(x)}>${x}</button>`)}</div><p class="mut" style="margin-top:16px;font-size:15px">${T('The token comes first. Only then it asks for today’s problem, so nobody loses a place while typing.')}</p></section></div>`;
}

const newRef = () => [...crypto.getRandomValues(new Uint8Array(9))].map((x) => x.toString(36)).join('');
const Sent = ({ text }) => html`<div class="phone" style="min-height:0;height:auto;flex:none"><div class="bub" style="overflow-wrap:anywhere">${text.split(/(https?:\/\/\S+)/).map((x) => (/^http/.test(x) ? html`<a class="lk" style="padding:0;display:inline;min-height:0" href=${x} target="_blank" rel="noopener">${x.replace(/^https?:\/\//, '').replace(/\?.*/, '')}</a>` : x))}</div></div>`;

/** One missed call, and the WhatsApp message that comes back. */
function Missed({ phone }) {
  const [r, setR] = useState(null), [busy, setBusy] = useState(false);
  const go = async () => { setBusy(true); setR(null); try { const x = await post('/api/try/call', { ref: newRef(), phone, event: 'start', missed: true }); setTimeout(() => { setR(x); setBusy(false); }, 700); } catch (e) { oops(e); setBusy(false); } };
  const say = { again: T('This phone called a moment ago. It gets only one message.'), landline: T('A landline has no WhatsApp. The front desk sees it under Calls.'), off: T('Phone booking is off. Switch it on in Settings, Booking.'), hidden: T('This phone number is not complete') }[r?.state];
  return html`<div class="ogrid"><section class="card" style="display:grid;gap:14px;align-content:start"><button type="button" class="btn" style="min-height:64px;font-size:18px" disabled=${busy} onClick=${go}><${Icon} n="phone"/>${busy ? T('Ringing') : T('Give a missed call')}</button>${say && html`<p class="box">${say}</p>`}${r?.message && r.state !== 'again' && html`<p class="mut">${r.state === 'has' ? T('This phone already has a token, so the token comes again:') : T('This comes on WhatsApp:')}</p><${Sent} text=${r.message}/>`}</section>
    <section class="card"><h2 style="margin-bottom:8px">${T('How a missed call works')}</h2><p class="mut" style="font-size:16px">${T('The patient calls and nobody has to pick up. The booking link comes on WhatsApp. It already knows the phone number, so the patient writes only the name and age.')}</p><p class="mut" style="font-size:16px;margin-top:10px">${T('Open the link from the message to try it like a patient.')}</p></section></div>`;
}

function Call({ phone }) {
  const [on, setOn] = useState(false), [log, setLog] = useState([]), [t, setT] = useState(''), [ear, setEar] = useState(false), [msg, setMsg] = useState(null), lang = useRef('en'), box = useRef(), ref = useRef('');
  const Hear = window.SpeechRecognition || window.webkitSpeechRecognition;
  useEffect(() => { box.current?.scrollTo(0, 1e6); }, [log, msg]);
  useEffect(() => () => { speechSynthesis?.cancel(); if (ref.current) post('/api/try/call', { ref: ref.current, phone, event: 'end' }).catch(() => {}); }, []);
  const speak = (texts) => { speechSynthesis?.cancel(); texts.forEach((x) => { const c = /[\u0B80-\u0BFF]/.test(x) ? 'ta' : /[\u0C00-\u0C7F]/.test(x) ? 'te' : 'en', v = speechSynthesis?.getVoices().find((y) => y.lang.replace('_', '-') === VOICE[c]) || (c === 'en' ? null : undefined); if (v === undefined) return; const u = new SpeechSynthesisUtterance(x.replace(/\n(\d)\. /g, '. $1, ')); if (v) u.voice = v; u.lang = VOICE[c]; u.rate = 0.95; speechSynthesis.speak(u); }); };
  const send = async (event, text = '') => {
    if (text) setLog((x) => [...x, { me: 1, text }]);
    setT('');
    try {
      const r = await post('/api/try/call', { ref: ref.current, phone, event, text });
      lang.current = r.lang; setLog((x) => [...x, ...r.say.map((y) => ({ text: y }))]); speak(r.say); if (r.message) setMsg(r.message);
      if (r.action !== 'say') { ref.current = ''; setOn(false); }
    } catch (e) { oops(e); }
  };
  const start = () => { ref.current = newRef(); setOn(true); setLog([]); setMsg(null); send('start'); };
  const listen = () => { const h = new Hear(); h.lang = VOICE[lang.current]; h.onresult = (e) => send('heard', e.results[0][0].transcript); h.onend = () => setEar(false); h.onerror = (e) => { setEar(false); if (e.error !== 'no-speech') toast(T('The microphone could not be used. Type instead.'), { bad: true }); }; speechSynthesis?.cancel(); setEar(true); h.start(); };
  return html`<div class="ogrid"><section class="card" style="padding:12px"><div class="phone" ref=${box} role="log" aria-label=${T('Phone call')} style="background:#E1E9E5">${log.map((m, i) => html`<div class=${'bub' + (m.me ? ' me' : '')} key=${i}>${m.text}</div>`)}${!on && msg && html`<p class="mut" style="text-align:center;margin:10px 0 4px">${T('This comes on WhatsApp:')}</p><${Sent} text=${msg}/>`}${!on && html`<button type="button" class="btn" style="margin:auto;min-height:64px;font-size:18px" onClick=${start}><${Icon} n="phone"/>${log.length ? T('Call again') : T('Call the clinic')}</button>`}</div>
      ${on && html`<div style="margin-top:10px" class="stack"><form class="row" style="gap:8px" onSubmit=${(e) => { e.preventDefault(); if (t.trim()) send('heard', t.trim()); }}><input class="in" value=${t} onInput=${(e) => setT(e.target.value)} placeholder=${T('Say it by typing')} aria-label=${T('Say it by typing')}/>${Hear && html`<button type="button" class="ar" aria-label=${T('Speak')} aria-pressed=${String(ear)} style=${ear ? 'background:var(--rd);color:#fff' : ''} onClick=${listen}><${Icon} n="mic"/></button>`}<button class="btn" aria-label=${T('Send')}><${Icon} n="send"/></button><button type="button" class="btn r" aria-label=${T('End the call')} onClick=${() => send('end')}><${Icon} n="phone-off"/></button></form>
        <div style="display:grid;grid-template-columns:repeat(5,1fr);gap:6px" role="group" aria-label=${T('Keys of the phone')}>${[1, 2, 3, 4, 5, 6, 7, 8, 9, 0].map((n) => html`<button type="button" class="btn s" key=${n} style="font-size:20px" onClick=${() => setT((x) => (/^\d*$/.test(x) ? x + n : String(n)))}>${n}</button>`)}</div></div>`}</section>
    <section class="card"><h2 style="margin-bottom:8px">${T('What the assistant does')}</h2><ul class="mut" style="font-size:16px;margin:0;padding-left:20px;display:grid;gap:8px"><li>${T('It asks the name, then the age, and reads both back.')}</li><li>${T('It gives the token and sends it on WhatsApp.')}</li><li>${T('Press 0, or say “front desk”, and the front desk calls back.')}</li><li>${T('Hang up in the middle, and the booking link comes on WhatsApp.')}</li></ul><p class="mut" style="font-size:16px;margin-top:14px">${T('This is your browser’s own voice, only to try the conversation. On real calls a natural Indian voice will speak.')} ${langRows().length > 1 && T('Tamil and Telugu are read aloud only if this device has those voices.')}</p></section></div>`;
}

function Rush() {
  const [r, setR] = useState(null), [busy, setBusy] = useState(false), [n, setN] = useState(0);
  const go = async () => { setBusy(true); setR(null); setN(0); try { setR(await post('/api/try/rush')); } catch (e) { oops(e); } setBusy(false); };
  useEffect(() => { if (!r) return; if (matchMedia('(prefers-reduced-motion:reduce)').matches) { setN(60); return; } const t = setInterval(() => setN((x) => { if (x >= 60) clearInterval(t); return x + 1; }), 28); return () => clearInterval(t); }, [r]);
  const C = { whatsapp: ['#0F5A48', '#fff', 'WhatsApp'], call: ['#8DB4EE', '#12305F', T('Phone call')], online: ['#7FC1A9', '#0A3A2D', T('Online')] };
  return html`<section class="card" style="padding:24px"><div class="between" style="flex-wrap:wrap"><div><h2 style="font-size:22px">${T('Sixty people book in the same second')}</h2><p class="mut" style="font-size:16px;max-width:36em">${T('WhatsApp, calls and online together, through the real app. Then the sixty test people are removed.')}</p></div><button type="button" class="btn" style="min-height:60px;font-size:18px" disabled=${busy} onClick=${go}>${busy ? T('Booking') : r ? T('Again') : T('Everybody books now')}</button></div>
    ${r && html`<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(58px,1fr));gap:7px;margin-top:22px">${r.rows.map((x, i) => html`<span key=${x.token} title=${C[x.source][2]} style=${`height:52px;border-radius:11px;display:grid;place-items:center;font-weight:700;font-size:17px;background:${C[x.source][0]};color:${C[x.source][1]};visibility:${i < n ? 'visible' : 'hidden'}`}>${x.token}</span>`)}</div>
      <div style="display:flex;flex-wrap:wrap;gap:8px 26px;margin-top:20px;font-size:17px"><span><b style="font-weight:600">${r.rows.length}</b> ${T('tokens in {s} seconds', { s: r.seconds })}</span><span><b style="font-weight:600">${r.same}</b> ${T('tokens given twice')}</span>${Object.values(C).map((c) => html`<span key=${c[2]} class="row" style="gap:7px"><span class="dot" style=${`background:${c[0]};border-radius:3px;width:14px;height:14px`}></span>${c[2]}</span>`)}</div>`}</section>`;
}
