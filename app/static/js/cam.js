// The staff phone as the slip camera. It knows today's tokens that need a photo, and nothing else.
import { render } from './preact.js';
import { html, useState, useEffect, T, setLang, Icon, Toasts, toast, oops, smaller } from './core.js';

const store = { get: () => { try { return localStorage.getItem('clinic.cam'); } catch { return null; } }, set: (v) => { try { localStorage.setItem('clinic.cam', v); } catch { /* storage is off */ } } };
let key = location.hash.slice(1) || store.get();
if (location.hash) { store.set(key); history.replaceState(null, '', '/cam'); }

async function call(method, url, body) {
  const r = await fetch(url, { method, headers: { 'X-App': '1', 'X-Cam': key || '' }, body, signal: AbortSignal.timeout(body ? 120000 : 10000) }), d = await r.json().catch(() => null);
  if (!r.ok) throw Object.assign(new Error(T(d?.error || 'Something went wrong. Please try again')), { kind: d?.kind });
  return d;
}

function Cam() {
  const [d, setD] = useState(null), [out, setOut] = useState(false), [busy, setBusy] = useState(null), [off, setOff] = useState(false);
  const load = () => call('GET', '/api/cam').then((x) => { setLang(x.lang); setD(x); setOut(false); setOff(false); }).catch((e) => { if (e.kind === 'unpaired') setOut(true); else setOff(true); });
  useEffect(() => { load(); const t = setInterval(() => !document.hidden && load(), 4000), f = () => !document.hidden && load(); document.addEventListener('visibilitychange', f); return () => { clearInterval(t); document.removeEventListener('visibilitychange', f); }; }, []);
  const send = (v) => async (e) => {
    const files = [...e.target.files]; e.target.value = ''; if (!files.length) return; setBusy(v.id);
    try { for (const f of files) { const b = new FormData(); b.append('visit', v.id); b.append('file', await smaller(f)); const r = await call('POST', '/api/cam/photo', b); toast(r.blurred ? T('This photo looks blurred. Take one more.') : T('{t}: the photo is saved', { t: v.token }), { bad: r.blurred }); } } catch (x) { oops(x.name === 'TypeError' || x.name === 'TimeoutError' ? new Error(T('No internet now')) : x); }
    setBusy(null); load();
  };
  const cam = (v, big) => html`<label class=${'btn' + (big ? '' : v.photo ? ' w' : ' s')} style=${big ? 'width:100%;min-height:92px;font-size:22px;margin-top:16px;cursor:pointer' : 'min-width:120px;cursor:pointer'}><${Icon} n="camera" s=${big ? 30 : 20}/><span>${busy === v.id ? T('Saving') : v.photo ? T('One more photo') : big ? T('Take a photo') : T('Photo')}</span><input type="file" accept="image/*" capture="environment" disabled=${busy !== null} onChange=${send(v)} style="position:absolute;opacity:0;width:1px;height:1px"/></label>`;
  if (out) return html`<header class="ph"><h1>${T('Slip camera')}</h1></header><section class="pc"><h2>${T('This phone is not connected')}</h2><p class="mut" style="margin-top:6px">${T('On the laptop, open a patient at the counter and press “Use my phone as the camera”. Then point this phone at the code.')}</p></section>`;
  if (!d) return html`<header class="ph"><h1>${T('Slip camera')}</h1></header>${off && html`<p class="off" style="margin:12px">${T('No internet now')}</p>`}`;
  const [one, ...rest] = d.rows;
  return html`<header class="ph"><h1>${T('Slip camera')}</h1><p style="color:#CFE6DD">${d.clinic}</p></header>${off && html`<p class="off" style="margin:12px 12px 0">${T('No internet now')}</p>`}
    ${one ? html`<section class="pc" style="text-align:center"><p class="tok" style="font-size:72px">${one.token}</p><h2 style="font-size:23px;margin-top:6px;overflow-wrap:anywhere">${one.name}</h2>${one.photo && html`<p class="chip g" style="margin-top:10px;font-size:15px">${T('The photo is saved')}</p>`}${cam(one, 1)}</section>` : html`<section class="pc"><h2>${T('Nobody needs a photo now')}</h2><p class="mut" style="margin-top:6px">${T('The next patient comes here by itself.')}</p></section>`}
    ${rest.length > 0 && html`<section class="pc">${rest.map((v) => html`<div class="line" key=${v.id}><b style="font-weight:700;min-width:46px">${v.token}</b><span style="flex:1;min-width:0;overflow-wrap:anywhere">${v.name}</span>${cam(v)}</div>`)}</section>`}`;
}
document.getElementById('root').className = 'p app-cam';
render(html`<div class="app" style="display:block;padding:0;min-height:0;background:transparent;font-size:17px"><${Cam}/><${Toasts}/></div>`, document.getElementById('root'));
