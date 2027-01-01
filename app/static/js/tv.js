// The waiting room screen, and the check in stand at the door.
import { html, useState, useEffect, useRef, T, Icon, Mark, useLive, post, setLang, nameOf, clinicTime, uses, dress, BOX, TRY } from './core.js';
import { Camera, useScanner } from './scan.js';
import { sentences, call, wake, voices, ranked } from './say.js';

const CALL = { en: 'Please go in', ta: 'உள்ளே வாருங்கள்', te: 'లోపలికి రండి' }, NEXT = { en: 'Next', ta: 'அடுத்து', te: 'తర్వాత' }, ROOM = { en: 'Room', ta: 'அறை', te: 'గది' };
const WAIT = { en: 'Please wait', ta: 'காத்திருக்கவும்', te: 'వేచి ఉండండి' }, BACK = { en: (x) => (x === 'soon' ? 'The doctor comes back soon' : `The doctor is back at about ${x}`), ta: (x) => (x === 'soon' ? 'மருத்துவர் விரைவில் வருவார்' : `மருத்துவர் சுமார் ${x} மணிக்குத் திரும்புவார்`), te: (x) => (x === 'soon' ? 'డాక్టర్ త్వరలో వస్తారు' : `డాక్టర్ సుమారు ${x} కు తిరిగి వస్తారు`) }, HI = { en: 'Welcome', ta: 'வணக்கம்', te: 'స్వాగతం' };

/** Steps that the counter on this computer could not save yet, for example while it waits for the PIN. The server does not know them. */
const unsent = () => ['steps', 'sync', 'walks'].some((k) => { try { return JSON.parse(localStorage.getItem(BOX + k))?.length > 0; } catch { return false; } });

export function Tv({ me }) {
  const live = useLive('/api/tv', { every: 15 }), { problem } = live, [feed, setFeed] = useState(null), beat = useRef(0), d = feed || live.data, [on, setOn] = useState(false), seen = useRef(null), line = useRef(Promise.resolve()), [flash, setFlash] = useState({}), [mute, setMute] = useState(false);
  const tv = d?.tv || { lang: 'en', voice: true, times: 2, speed: 'normal', words: {} }, l = tv.lang, offline = !!feed || problem?.kind === 'offline';
  useEffect(() => { // without internet the counter's window on this same computer says who goes in
    if (!window.BroadcastChannel) return;
    const bus = new BroadcastChannel(BOX);
    const end = () => live.load().then(() => setFeed(null));
    bus.onmessage = (e) => { if (e.data.tv) { beat.current = Date.now(); setFeed(e.data.tv); } else if (e.data.tv === null) end(); };
    bus.postMessage({ hello: 1 });
    const t = setInterval(() => { if (beat.current && Date.now() - beat.current > 20000 && navigator.onLine && !unsent()) { beat.current = 0; end(); } }, 5000);
    return () => { clearInterval(t); bus.close(); };
  }, []);
  useEffect(() => {
    if (!d) return;
    const now = Object.fromEntries(d.rooms.filter((r) => r.current).map((r) => [r.id, { who: r.current.token + '|' + r.called, again: r.again }])), old = seen.current; seen.current = now;
    if (!old) return;
    d.rooms.filter((r) => r.current && (now[r.id].who !== old[r.id]?.who || now[r.id].again > old[r.id].again)).forEach((r) => {
      const again = now[r.id].who === old[r.id]?.who, { text, then } = sentences(tv, r, again);
      setFlash((f) => ({ ...f, [r.id]: now[r.id].who + r.again }));
      if (!on) return;
      line.current = line.current.then(() => call(text, { ...tv, ...(r.current.slow ? { speed: 'slow', times: Math.max(2, tv.times) } : {}), then, online: !offline && navigator.onLine })).then((by) => setMute(tv.voice && !by)).catch(() => setMute(true));
    });
  }, [d]);
  useEffect(() => { let w; const ask = async () => { try { w = await navigator.wakeLock?.request('screen'); } catch { /* not allowed, the screen may sleep */ } }; if (on) ask(); const f = () => on && !document.hidden && ask(); document.addEventListener('visibilitychange', f); return () => { document.removeEventListener('visibilitychange', f); w?.release?.(); }; }, [on]);
  const start = () => { wake(); call('', { voice: false }); voices().then((all) => setMute(tv.voice && !ranked(all, l).length)); document.documentElement.requestFullscreen?.().catch(() => {}); setOn(true); };
  const [now, setNow] = useState(clinicTime()); useEffect(() => { const t = setInterval(() => setNow(clinicTime()), 5000); return () => clearInterval(t); }, []);
  const look = d?.look || me.look; dress(look);
  const rooms = d?.rooms || [], many = rooms.length > 2;
  return html`<style>
    .tv{height:100vh;height:100dvh;background:#DCEBE4;color:#13211C;padding:2.4vmin;display:flex;flex-direction:column;gap:2.4vmin;font:600 2.6vmin/1.25 'Instrument Sans','Noto Sans Tamil','Noto Sans Telugu',system-ui,sans-serif;overflow:hidden}
    .tv .rm{flex:1;min-width:0;background:#fff;border-radius:3vmin;padding:3vmin;display:flex;flex-direction:column;gap:2vmin}
    .tv .nowb{flex:1;min-height:0;background:#F1F5F3;border-radius:2.4vmin;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:2vmin}
    .tv .nowb.on{background:#FFC61A}.tv .new{animation:call 1s ease-in-out 6}@keyframes call{50%{background:#14211D;color:#FFC61A}}
    .tv .big{font-size:${many ? 19 : 26}vmin;line-height:1;font-weight:700;letter-spacing:-.03em;font-variant-numeric:tabular-nums}
    .tv .nx{display:flex;gap:1.4vmin;flex-wrap:wrap}.tv .nx span{background:var(--mint);color:var(--gd);border-radius:1.4vmin;padding:1vmin 2vmin;font-size:4.4vmin;font-weight:700;white-space:nowrap;max-width:100%;overflow:hidden;text-overflow:ellipsis}.tv .nx small{font-size:3vmin;font-weight:600;margin-left:1.4vmin}
    @media (prefers-reduced-motion:reduce){.tv .new{animation:none}}@media (max-aspect-ratio:1/1){.tv .rooms{flex-direction:column}}
  </style><div class="tv">
    <header style="display:flex;align-items:center;gap:2vmin;padding:0 1vmin">${look?.logo && html`<img src=${look.logo} alt="" style="height:8vmin;max-width:24vmin;object-fit:contain"/>`}<span style="font-size:4.6vmin;letter-spacing:-.02em">${me.clinic.name}</span><span style="font-size:3vmin;color:#53635D">${[me.clinic.names.ta, me.clinic.names.te].filter(Boolean).join('  ')}</span><span style="flex:1"></span>
      ${on && mute && html`<span style="font-size:2.2vmin;color:#8A3B12">No voice on this device, only the bell</span>`}${offline && html`<${Icon} n="wifi-off" s="28"/>`}<span style="font-size:4.2vmin;font-variant-numeric:tabular-nums">${(d ? clinicTime() : now).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }).toUpperCase()}</span></header>
    <div class="rooms" style="flex:1;min-height:0;display:flex;gap:2.4vmin">${rooms.map((r) => { const c = r.current; return html`<section class="rm" key=${r.id}><div style="display:flex;justify-content:space-between;gap:2vmin"><span style="font-size:3.4vmin">${r.doctor}</span>${r.room && html`<span style="font-size:3.4vmin;white-space:nowrap">${ROOM[l]} ${r.room}</span>`}</div>
      <div class=${`nowb ${c ? 'on' : ''} ${flash[r.id] ? 'new' : ''}`} key=${flash[r.id] || 'x'} aria-live="polite">${c ? html`<span class="big">${c.token}</span>${c.name && html`<span style=${`font-size:${c.name.length > 14 ? 4.6 : 6.6}vmin;line-height:1.15;margin-top:1.6vmin`}>${c.name}</span>`}<span lang=${l} style="font-size:3.4vmin;margin-top:1vmin;font-weight:500">${CALL[l]}</span>` : html`<span style="font-size:4vmin;color:#53635D">${r.back ? BACK[l](r.back.replace(' ', '\u00a0')) : r.late ? `${r.late} min late` : WAIT[l]}</span>`}</div>
      <div><p style="margin:0 0 1vmin;color:#53635D;font-size:2.8vmin">${NEXT[l]}</p><div class="nx">${r.next.length ? r.next.map((x, i) => html`<span key=${x.token}>${x.token}${!i && tv.ready && x.name && html`<small>${x.name}</small>`}</span>`) : html`<span style="background:#F1F5F3;color:#53635D">–</span>`}</div></div></section>`; })}
      ${!rooms.length && html`<div class="rm" style="align-items:center;justify-content:center;text-align:center"><span style="font-size:6vmin">${HI[l]}</span></div>`}</div>
    ${(look?.runs_on || TRY) && html`<footer style="display:flex;justify-content:space-between;font-size:2vmin;line-height:1;color:#53635D;font-weight:500;padding:0 1vmin"><b style="color:#8A3B12">${TRY ? 'Practice. Nobody here is real.' : ''}</b><span>${look?.runs_on ? html`Runs on <img src="/static/img/logo.svg" alt=${look.runs_on} style="height:3.4vmin;vertical-align:-1vmin"/>` : ''}</span></footer>`}
    ${!on && html`<button type="button" onClick=${start} style="position:fixed;left:50%;bottom:4vmin;transform:translateX(-50%);border:0;border-radius:16px;background:var(--g);color:#fff;font:600 20px/1.3 'Instrument Sans',sans-serif;padding:18px 28px;cursor:pointer;box-shadow:0 18px 40px -14px rgba(10,30,24,.7)">Start the screen with sound</button>`}</div>`;
}

const HERE = { ta: 'உங்கள் வருகை பதிவானது.', te: 'మీ రాక నమోదైంది.' }, SHOW = { ta: 'உங்கள் QR-ஐ இங்கே காட்டுங்கள்.', te: 'మీ QR ఇక్కడ చూపండి.' };
const also = (x) => ['ta', 'te'].filter(uses).map((l) => x[l]).join(' ');

export function Door({ me }) {
  const [msg, setMsg] = useState(null), [token, setToken] = useState(''), [last4, setLast4] = useState(''), t = useRef();
  setLang('en');
  const go = async (body) => {
    clearTimeout(t.current);
    try { const r = await post('/api/door', body); setMsg({ ok: true, ...r }); } catch (e) { setMsg({ ok: e.kind === 'already', text: e.message }); }
    setToken(''); setLast4(''); t.current = setTimeout(() => setMsg(null), 7000);
  };
  useScanner((c) => go({ code: c }));
  return html`<div class="si" style="background:#DCEBE4;display:block;min-height:100dvh"><div style="max-width:620px;margin:0 auto;padding:28px 18px;display:flex;flex-direction:column;gap:18px;font-size:19px"><div class="row"><${Mark} name=${me.clinic.name}/><b style="font-weight:600;font-size:22px">${nameOf(me.clinic)}</b></div>
    ${msg ? html`<section class="card" role="status" style=${`padding:44px 24px;text-align:center;border-radius:24px;${msg.ok ? 'background:var(--g);color:#fff' : ''}`}>${msg.token ? html`<p style="font-size:84px;line-height:1;font-weight:700">${msg.token}</p><p style="font-size:24px;margin-top:14px">You are checked in. ${msg.before} before you.</p>${also(HERE) && html`<p style="font-size:20px;margin-top:6px">${also(HERE)}</p>`}<p style="margin-top:14px">Take your slip at the counter.</p>` : html`<p style="font-size:24px;font-weight:600">${msg.text}</p>`}</section>`
    : html`<section class="card" style="padding:20px;border-radius:24px"><h1 style="font-size:28px">Show your QR here</h1><p class="mut" style="margin:4px 0 14px">${also(SHOW) || 'It is in your WhatsApp message.'}</p><${Camera} found=${(c) => go({ code: c })} back=${false}/></section>
      <form class="card" style="padding:20px;border-radius:24px;display:grid;grid-template-columns:1fr 1fr;gap:12px" onSubmit=${(e) => { e.preventDefault(); go({ token, last4 }); }}><p style="grid-column:1/-1;font-weight:600">No QR? Type your token and the last 4 numbers of your phone.</p><input class="in" aria-label="Token" placeholder="A12" autocomplete="off" value=${token} onInput=${(e) => setToken(e.target.value)}/><input class="in" aria-label="Last 4 numbers of your phone" placeholder="1234" inputmode="numeric" maxlength="4" autocomplete="off" value=${last4} onInput=${(e) => setLast4(e.target.value)}/><button class="btn" style="grid-column:1/-1;min-height:60px;font-size:20px">I am here</button></form>`}</div></div>`;
}
