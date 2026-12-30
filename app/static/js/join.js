// Joining a TV with a code: the TV shows six numbers, somebody at the clinic types them. No password on the TV.
import { html, useState, useEffect, T, Logo, post, toast, oops } from './core.js';

export function TvCode({ done, other }) {
  const [x, setX] = useState(null), [bad, setBad] = useState('');
  const ask = () => post('/api/tv/code').then((r) => { setX(r); setBad(''); }).catch((e) => setBad(e.message));
  useEffect(() => { ask(); }, []);
  useEffect(() => {
    let on = true, t;
    const look = async () => { try { if (x) { const r = await post('/api/tv/wait', { key: x.key }); if (r.ok) return done(); setBad(''); } else await ask(); } catch (e) { if (e.kind === 'gone') ask(); else setBad(e.message); } if (on) t = setTimeout(look, x ? 2500 : 8000); };
    t = setTimeout(look, x ? 2500 : 8000); return () => { on = false; clearTimeout(t); };
  }, [x]);
  return html`<div style="min-height:100dvh;background:#DCEBE4;color:#13211C;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:3vmin;padding:4vmin;font-family:'Instrument Sans',system-ui,sans-serif">
    <${Logo}/><h1 style="margin:0;font-size:max(26px,5vmin);font-weight:600;letter-spacing:-.02em">Join this TV to your clinic</h1>
    <p style="margin:0;font-size:max(56px,17vmin);line-height:1.1;font-weight:700;letter-spacing:.04em;font-variant-numeric:tabular-nums;background:#fff;border-radius:3vmin;padding:2vmin 5vmin" aria-live="polite">${x ? `${x.code.slice(0, 3)} ${x.code.slice(3)}` : '··· ···'}</p>
    <p style="margin:0;font-size:max(18px,3.2vmin);max-width:34em;line-height:1.45">On the clinic laptop, open <b>Settings</b>, then <b>Join a TV</b>, and type this code. The TV opens by itself.</p>
    <p role="alert" style="margin:0;min-height:1.4em;font-size:max(16px,2.4vmin);color:#B02A1C;font-weight:600">${bad}</p>
    <button type="button" class="lk" onClick=${other}>Sign in with the clinic username</button></div>`;
}

export function JoinTv() {
  const [c, setC] = useState(''), [busy, setBusy] = useState(false);
  const go = async (e) => { e.preventDefault(); setBusy(true); try { await post('/api/tv/join', { code: c }); setC(''); toast(T('The TV is joined. It opens in a few seconds.')); } catch (x) { oops(x); } setBusy(false); };
  return html`<h2>${T('Join a TV')}</h2><p class="mut">${T('Open this address on the TV. It shows six numbers. Type them here.')}</p><p class="box" style="font-weight:600;overflow-wrap:anywhere">${location.host}/tv</p>${/^(localhost|127\.)/.test(location.host) && html`<p class="off sm" style="margin-top:8px">${T('This address works only on this computer. A TV needs the real web address.')}</p>`}
    <form class="row" style="margin-top:12px" onSubmit=${go}><input class="in" style="flex:1;min-width:0;font-size:22px;letter-spacing:.12em;text-align:center" aria-label=${T('Code on the TV')} placeholder="123 456" inputmode="numeric" autocomplete="off" maxlength="7" value=${c} onInput=${(e) => setC(e.target.value.replace(/[^\d ]/g, ''))}/><button class="btn" disabled=${busy || c.replace(/\D/g, '').length !== 6}>${T('Join')}</button></form>
    <p class="mut sm" style="margin-top:10px">${T('The TV can only show the waiting room. The clinic owner can sign it out in Doctors.')}</p>`;
}
