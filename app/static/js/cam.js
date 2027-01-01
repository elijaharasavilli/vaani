// The staff phone. It scans the QR of a patient, and the laptop prints the slip. It also takes the photo of a slip.
// It knows only today's tokens, and nothing else.
import { render } from './preact.js';
import { html, useState, useEffect, useRef, T, setLang, Icon, Toasts, toast, oops, smaller } from './core.js';
import { Camera } from './scan.js';
import { readBoxes } from './boxes.js';

const store = { get: () => { try { return localStorage.getItem('clinic.cam'); } catch { return null; } }, set: (v) => { try { localStorage.setItem('clinic.cam', v); } catch { /* storage is off */ } } };
let key = location.hash.slice(1) || store.get();
if (location.hash) { store.set(key); history.replaceState(null, '', '/cam'); }

async function call(method, url, body) {
  const form = body instanceof FormData, headers = { 'X-App': '1', 'X-Cam': key || '' };
  if (body && !form) headers['Content-Type'] = 'application/json';
  let r;
  try { r = await fetch(url, { method, headers, body: !body || form ? body : JSON.stringify(body), signal: AbortSignal.timeout(form ? 120000 : 10000) }); } catch { throw Object.assign(new Error(T('No internet now')), { kind: 'offline' }); }
  const d = await r.json().catch(() => null);
  if (!r.ok) throw Object.assign(new Error(T(d?.error || 'Something went wrong. Please try again')), { kind: d?.kind, old: d?.old });
  return d;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
/** The camera is open all the time. One QR after the other. */
function Scan({ out }) {
  const [noCam, setNoCam] = useState(false), [x, setX] = useState(null), [st, setSt] = useState(''), [bad, setBad] = useState(''), [last, setLast] = useState([]), busy = useRef(false), turn = useRef(0), skip = useRef(['', 0]);
  useEffect(() => { let l; const on = () => !document.hidden && navigator.wakeLock?.request('screen').then((y) => { l = y; }).catch(() => {}); on(); document.addEventListener('visibilitychange', on); return () => { document.removeEventListener('visibilitychange', on); l?.release().catch(() => {}); turn.current += 1; }; }, []);
  const next = () => { turn.current += 1; busy.current = false; setX(null); setSt(''); setBad(''); };
  /** Waits until the laptop has printed it. */
  const follow = async (id, v) => {
    const me = turn.current += 1; setSt('wait');
    for (let i = 0; ; i += 1) {
      await sleep(i < 20 ? 500 : 2000);
      if (turn.current !== me) return;
      let r; try { r = await call('GET', `/api/cam/job/${id}`); } catch { continue; }
      if (turn.current !== me) return;
      if (r.state === 'done') { setSt('done'); navigator.vibrate?.([40, 60, 40]); setLast((l) => [v, ...l.filter((y) => y.id !== v.id)].slice(0, 5)); await sleep(1800); if (turn.current === me) next(); return; }
      if (r.state === 'no') { setSt('no'); return; }
      setSt(r.state === 'printing' ? 'printing' : i > 12 ? 'slow' : r.state === 'ask' ? 'laptop' : 'wait');
    }
  };
  const print = async (v, again) => { setBad(''); setSt('wait'); try { const r = await call('POST', '/api/cam/print', { visit: v.id, again }); follow(r.job, { ...v, job: r.job }); setX({ ...v, job: r.job }); } catch (e) { setSt(''); setBad(e.message); } };
  const found = async (code) => {
    if (busy.current || (code === skip.current[0] && Date.now() - skip.current[1] < 6000)) return;
    busy.current = true; skip.current = [code, Date.now()]; navigator.vibrate?.(60);
    try { const v = await call('POST', '/api/cam/scan', { code: code.slice(0, 200) }); setX(v); if (v.job) follow(v.job, v); } catch (e) { if (e.kind === 'unpaired') return out(); setX(e.old ? { old: e.old, code } : { bad: e.message }); }
  };
  /** An old slip: a token for today, and the slip prints at once. */
  const give = async () => { setBad(''); setSt('give'); try { await call('POST', '/api/cam/give', { code: x.code.slice(0, 200) }); const v = await call('POST', '/api/cam/scan', { code: x.code.slice(0, 200) }); setX(v); setSt(''); if (v.job) follow(v.job, v); else print(v); } catch (e) { setSt(''); setBad(e.message); } };
  const close = () => { skip.current[1] = Date.now(); next(); };
  const stop = async () => { try { await call('POST', `/api/cam/job/${x.job}/stop`); } catch { /* it is printed already */ } close(); };
  const says = { wait: T('Sending it to the laptop'), laptop: T('The laptop asks now'), printing: T('The laptop is printing'), slow: T('Not printed yet. The slip waits. Open {b} on the counter laptop and unlock it.', { b: document.title }), done: T('Printed'), no: T('Not printed') }[st];
  return html`<div class=${'scanv' + (x ? ' small' : '')}><${Camera} found=${found} frame fails=${() => setNoCam(true)}/></div>
    ${!x && noCam ? null : !x ? html`<section class="pc" style="text-align:center"><h2>${T('Hold the patient’s QR in the frame')}</h2><p class="mut" style="margin-top:4px">${T('It scans by itself.')}</p></section>`
    : x.bad ? html`<section class="pc" role="alert"><h2>${x.bad}</h2><button type="button" class="btn" style="width:100%;min-height:62px;margin-top:16px" onClick=${close}>${T('Scan the next one')}</button></section>`
    : x.old ? html`<section class="pc" style="text-align:center" role="status"><h2 style="font-size:27px;overflow-wrap:anywhere">${x.old.name}${x.old.age !== null ? `, ${x.old.age}` : ''}</h2><p style="font-size:18px;margin-top:4px">${[x.old.area, x.old.pno].filter(Boolean).join(' · ')}</p><p class="mut" style="margin-top:4px">${T('This slip is from {d}, {n}', { d: x.old.day, n: x.old.doctor_name })}</p>${x.old.session ? html`<button type="button" class="btn" disabled=${st === 'give'} style="width:100%;min-height:84px;font-size:22px;margin-top:16px" onClick=${give}><${Icon} n="printer" s="28"/>${T('Give token and print')}</button>` : html`<p class="off" style="margin-top:14px">${T('{d} has no session now.', { d: x.old.doctor_name })}</p>`}${bad && html`<p role="alert" style="color:var(--rd);font-weight:600;margin-top:12px">${bad}</p>`}<button type="button" class="lk" style="width:100%;margin-top:6px" onClick=${close}>${T('Scan the next one')}</button></section>`
    : html`<section class="pc" style="text-align:center" role="status"><p class="tok" style="font-size:76px">${x.token}</p><h2 style="font-size:25px;margin-top:4px;overflow-wrap:anywhere">${x.name}${x.age !== null ? `, ${x.age}` : ''}</h2><p class="mut">${x.doctor}</p>
      ${says ? html`<p class=${st === 'slow' || st === 'no' ? 'off' : 'chip ' + (st === 'done' ? 'g' : 'b')} style="margin-top:14px;font-size:18px;padding:10px 16px;white-space:normal">${st === 'done' && html`<${Icon} n="check"/>`}${says}</p>${st !== 'done' && html`<div class="row" style="margin-top:14px;flex-wrap:wrap">${st === 'no' && html`<button type="button" class="btn" style="flex:1 1 130px;min-height:58px" onClick=${() => print(x, true)}>${T('Print slip')}</button>`}<button type="button" class="btn w" style="flex:1 1 130px;min-height:58px" onClick=${close}>${T('Scan the next one')}</button>${st === 'slow' && html`<button type="button" class="btn r" style="flex:1 1 130px;min-height:58px" onClick=${stop}>${T('Do not print it')}</button>`}</div>`}`
      : x.new ? html`<button type="button" class="btn" style="width:100%;min-height:84px;font-size:23px;margin-top:16px" onClick=${() => print(x)}><${Icon} n="printer" s="28"/>${T('Print slip')}</button><button type="button" class="lk" style="width:100%;margin-top:6px" onClick=${close}>${T('Somebody else. Scan again')}</button>`
      : html`<p class="chip a" style="margin-top:14px;font-size:17px;padding:9px 14px;white-space:normal">${x.at ? T('This slip was printed at {t}', { t: x.at }) : T('This slip is already printed')}</p><div class="row" style="margin-top:14px;flex-wrap:wrap"><button type="button" class="btn" style="flex:1 1 130px;min-height:58px" onClick=${close}>${T('Scan the next one')}</button><button type="button" class="btn w" style="flex:1 1 130px;min-height:58px" onClick=${() => print(x, true)}>${T('Print again')}</button></div>`}
      ${bad && html`<p role="alert" style="color:var(--rd);font-weight:600;margin-top:12px">${bad}</p>`}</section>`}
    ${last.length > 0 && html`<section class="pc"><h2>${T('Printed just now')}</h2>${last.map((v) => html`<div class="line" key=${v.id}><b style="font-weight:700;min-width:46px">${v.token}</b><span style="flex:1;min-width:0;overflow-wrap:anywhere">${v.name}</span><${Icon} n="check"/></div>`)}</section>`}`;
}

function Cam() {
  const [d, setD] = useState(null), [out, setOut] = useState(false), [busy, setBusy] = useState(null), [off, setOff] = useState(false), [tab, setTab] = useState('scan'), [nx, setNx] = useState(null);
  const load = () => call('GET', '/api/cam').then((x) => { setLang(x.lang); setD(x); setOut(false); setOff(false); }).catch((e) => { if (e.kind === 'unpaired') setOut(true); else setOff(true); });
  useEffect(() => { load(); const t = setInterval(() => !document.hidden && load(), 4000), f = () => !document.hidden && load(); document.addEventListener('visibilitychange', f); return () => { clearInterval(t); document.removeEventListener('visibilitychange', f); }; }, []);
  const send = (v) => async (e) => {
    const files = [...e.target.files]; e.target.value = ''; if (!files.length) return; setBusy(v.id);
    try { for (const f of files) { const b = new FormData(), read = await readBoxes(f, d.boxes); b.append('visit', v.id); b.append('file', await smaller(f)); if (read) b.append('boxes', JSON.stringify(read)); const r = await call('POST', '/api/cam/photo', b); if (r.next) setNx({ ...r.next, v, crop: read.crop }); toast(r.blurred ? T('This photo looks blurred. Take one more.') : T('{t}: the photo is saved', { t: v.token }), { bad: r.blurred }); } } catch (x) { oops(x.name === 'TypeError' || x.name === 'TimeoutError' ? new Error(T('No internet now')) : x); }
    setBusy(null); load();
  };
  const cam = (v, big) => html`<label class=${'btn' + (big ? '' : v.photo ? ' w' : ' s')} style=${big ? 'width:100%;min-height:92px;font-size:22px;margin-top:16px;cursor:pointer' : 'min-width:120px;cursor:pointer'}><${Icon} n="camera" s=${big ? 30 : 20}/><span>${busy === v.id ? T('Saving') : v.photo ? T('One more photo') : big ? T('Take a photo') : T('Photo')}</span><input type="file" accept="image/*" capture="environment" disabled=${busy !== null} onChange=${send(v)} style="position:absolute;opacity:0;width:1px;height:1px"/></label>`;
  const yes = async () => { try { await call('POST', '/api/cam/next', { visit: nx.v.id, day: nx.day }); toast(T('Saved')); } catch (e) { oops(e); } setNx(null); };
  if (out) return html`<header class="ph"><h1>${T('Staff phone')}</h1></header><section class="pc"><h2>${T('This phone is not connected')}</h2><p class="mut" style="margin-top:6px">${T('On the laptop, open Settings, Staff phone, and press “Connect a phone”. Then point this phone at the code.')}</p></section>`;
  if (!d) return html`<header class="ph"><h1>${T('Staff phone')}</h1></header>${off && html`<p class="off" style="margin:12px">${T('No internet now')}</p>`}`;
  const [one, ...rest] = d.rows, need = d.rows.filter((v) => !v.photo).length;
  return html`<header class="ph"><h1>${T('Staff phone')}</h1><p style="color:#CFE6DD">${d.clinic}</p></header>${off && html`<p class="off" style="margin:12px 12px 0">${T('No internet now')}</p>`}
    <div class="seg" role="group" aria-label=${T('Staff phone')} style="display:flex;margin:12px 12px 0;background:#fff;border-radius:16px;padding:5px">${[['scan', 'scan-qr-code', T('Scan QR')], ['photo', 'camera', `${T('Photos')}${need ? ` (${need})` : ''}`]].map(([k, i, w]) => html`<button type="button" key=${k} style="flex:1;min-height:56px;font-size:17px;gap:8px;display:flex;align-items:center;justify-content:center" aria-pressed=${String(tab === k)} onClick=${() => setTab(k)}><${Icon} n=${i}/>${w}</button>`)}</div>
    ${tab === 'scan' ? html`<${Scan} out=${() => setOut(true)}/>` : nx ? html`<section class="pc" style="text-align:center" role="status"><p class="mut">${nx.v.token} · ${nx.v.name}</p><img src=${nx.crop} alt=${T('The boxes on the slip')} style="display:block;width:100%;border-radius:10px;margin:12px 0"/><p style="font-size:18px">${T('The doctor ticked {n} days', { n: nx.days })}</p><p style="font-size:32px;font-weight:700;line-height:1.2;margin:4px 0">${nx.said}</p>${nx.moved && html`<p style="font-weight:600">${T('The clinic is closed on {d}. This is the next open day.', { d: nx.want })}</p>`}${nx.full && html`<p style="font-weight:600;color:#7A4B00">${T('Already {n} patients on this day. Another day may be better.', { n: nx.count })}</p>`}<button type="button" class="btn" style="width:100%;min-height:76px;font-size:22px;margin-top:14px" onClick=${yes}><${Icon} n="check" s="26"/>${T('Yes')}</button><button type="button" class="btn w" style="width:100%;min-height:56px;margin-top:10px" onClick=${() => setNx(null)}>${T('Choose another day on the laptop')}</button></section>` : html`${one ? html`<section class="pc" style="text-align:center"><p class="tok" style="font-size:72px">${one.token}</p><h2 style="font-size:23px;margin-top:6px;overflow-wrap:anywhere">${one.name}</h2>${one.photo && html`<p class="chip g" style="margin-top:10px;font-size:15px">${T('The photo is saved')}</p>`}${cam(one, 1)}</section>` : html`<section class="pc"><h2>${T('Nobody needs a photo now')}</h2><p class="mut" style="margin-top:6px">${T('The next patient comes here by itself.')}</p></section>`}
    ${rest.length > 0 && html`<section class="pc">${rest.map((v) => html`<div class="line" key=${v.id}><b style="font-weight:700;min-width:46px">${v.token}</b><span style="flex:1;min-width:0;overflow-wrap:anywhere">${v.name}</span>${cam(v)}</div>`)}</section>`}`}`;
}
document.getElementById('root').className = 'p app-cam';
render(html`<div class="app" style="display:block;padding:0;min-height:0;background:transparent;font-size:17px"><${Cam}/><${Toasts}/></div>`, document.getElementById('root'));
