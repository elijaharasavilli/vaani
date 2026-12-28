// The waiting room screen, and the check in stand at the door.
import { html, useState, useEffect, useRef, T, Icon, Logo, useLive, post, setLang, nameOf, clinicTime } from './core.js';
import { Camera, useScanner } from './scan.js';

const SAY = { en: (t, n, r) => `Token ${t}${n ? ', ' + n : ''}${r ? ', please go to room ' + r : ', please go in'}.`, ta: (t, n, r) => `டோக்கன் ${t}${n ? ', ' + n : ''}${r ? ', அறை ' + r + 'க்கு வாருங்கள்' : ', உள்ளே வாருங்கள்'}.`, te: (t, n, r) => `టోకెన్ ${t}${n ? ', ' + n : ''}${r ? ', గది ' + r + 'కు రండి' : ', లోపలికి రండి'}.` };
const CALL = { en: 'Please go in', ta: 'உள்ளே வாருங்கள்', te: 'లోపలికి రండి' }, NEXT = { en: 'Next', ta: 'அடுத்து', te: 'తర్వాత' }, ROOM = { en: 'Room', ta: 'அறை', te: 'గది' };
const VOICE = { en: 'en-IN', ta: 'ta-IN', te: 'te-IN' };

let audio;
/** Two soft notes, made by the browser, so there is always a sound even without a voice. */
function chime() {
  if (!audio) return Promise.resolve();
  [[880, 0], [660, 0.22]].forEach(([f, at]) => { const o = audio.createOscillator(), g = audio.createGain(), t = audio.currentTime + at; o.frequency.value = f; o.connect(g); g.connect(audio.destination); g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.35, t + 0.02); g.gain.exponentialRampToValueAtTime(0.001, t + 0.7); o.start(t); o.stop(t + 0.75); });
  return new Promise((r) => setTimeout(r, 850));
}
const voiceFor = (l) => { const all = speechSynthesis?.getVoices() || [], want = VOICE[l].toLowerCase(); return all.find((v) => v.lang.replace('_', '-').toLowerCase() === want) || all.find((v) => v.lang.toLowerCase().startsWith(l)); };
const speak = (text, l) => new Promise((done) => { const v = voiceFor(l); if (!v) return done(false); const u = new SpeechSynthesisUtterance(text); u.voice = v; u.lang = v.lang; u.rate = 0.88; const t = setTimeout(() => done(true), 12000); u.onend = u.onerror = () => { clearTimeout(t); done(true); }; speechSynthesis.speak(u); });

export function Tv({ me }) {
  const { data: d, problem } = useLive('/api/tv', { every: 15 }), [on, setOn] = useState(false), seen = useRef(null), line = useRef(Promise.resolve()), [flash, setFlash] = useState({});
  useEffect(() => {
    if (!d) return;
    const now = Object.fromEntries(d.rooms.filter((r) => r.current).map((r) => [r.id, r.current.id + '|' + r.called])), old = seen.current; seen.current = now;
    if (!old) return;
    d.rooms.filter((r) => r.current && now[r.id] !== old[r.id]).forEach((r) => {
      setFlash((f) => ({ ...f, [r.id]: now[r.id] }));
      if (!on) return;
      const c = r.current, l = c.lang, text = SAY[l](`${c.letter} ${c.number}`.trim(), c.name, r.room);
      line.current = line.current.then(async () => { await chime(); await speak(text, l); await new Promise((x) => setTimeout(x, 500)); await speak(text, l); });
    });
  }, [d]);
  useEffect(() => { let w; const ask = async () => { try { w = await navigator.wakeLock?.request('screen'); } catch { /* not allowed, the screen may sleep */ } }; if (on) ask(); const f = () => on && !document.hidden && ask(); document.addEventListener('visibilitychange', f); return () => { document.removeEventListener('visibilitychange', f); w?.release?.(); }; }, [on]);
  const start = () => { audio = new AudioContext(); chime(); speechSynthesis?.getVoices(); document.documentElement.requestFullscreen?.().catch(() => {}); setOn(true); };
  const [now, setNow] = useState(clinicTime()); useEffect(() => { const t = setInterval(() => setNow(clinicTime()), 5000); return () => clearInterval(t); }, []);
  const rooms = d?.rooms || [], many = rooms.length > 2;
  return html`<style>
    .tv{height:100vh;height:100dvh;background:#DCEBE4;color:#13211C;padding:2.4vmin;display:flex;flex-direction:column;gap:2.4vmin;font:600 2.6vmin/1.25 'Instrument Sans','Noto Sans Tamil','Noto Sans Telugu',system-ui,sans-serif;overflow:hidden}
    .tv .rm{flex:1;min-width:0;background:#fff;border-radius:3vmin;padding:3vmin;display:flex;flex-direction:column;gap:2vmin}
    .tv .nowb{flex:1;min-height:0;background:#F1F5F3;border-radius:2.4vmin;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:2vmin}
    .tv .nowb.on{background:#FFC61A}.tv .new{animation:call 1s ease-in-out 6}@keyframes call{50%{background:#14211D;color:#FFC61A}}
    .tv .big{font-size:${many ? 19 : 26}vmin;line-height:1;font-weight:700;letter-spacing:-.03em;font-variant-numeric:tabular-nums}
    .tv .nx{display:flex;gap:1.4vmin;flex-wrap:wrap}.tv .nx span{background:#DDF0E7;color:#0B4F3E;border-radius:1.4vmin;padding:1vmin 2vmin;font-size:4.4vmin;font-weight:700}
    @media (prefers-reduced-motion:reduce){.tv .new{animation:none}}@media (max-aspect-ratio:1/1){.tv .rooms{flex-direction:column}}
  </style><div class="tv">
    <header style="display:flex;align-items:center;gap:2vmin;padding:0 1vmin"><span style="font-size:4.6vmin;letter-spacing:-.02em">${me.clinic.name}</span><span style="font-size:3vmin;color:#53635D">${[me.clinic.names.ta, me.clinic.names.te].filter(Boolean).join('  ')}</span><span style="flex:1"></span>
      ${problem?.kind === 'offline' && html`<${Icon} n="wifi-off" s="28"/>`}<span style="font-size:4.2vmin;font-variant-numeric:tabular-nums">${(d ? clinicTime() : now).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }).toUpperCase()}</span></header>
    <div class="rooms" style="flex:1;min-height:0;display:flex;gap:2.4vmin">${rooms.map((r) => { const c = r.current, l = c?.lang || 'ta'; return html`<section class="rm" key=${r.id}><div style="display:flex;justify-content:space-between;gap:2vmin"><span style="font-size:3.4vmin">${r.doctor}</span>${r.room && html`<span style="font-size:3.4vmin;white-space:nowrap">${ROOM.en} ${r.room}</span>`}</div>
      <div class=${`nowb ${c ? 'on' : ''} ${flash[r.id] ? 'new' : ''}`} key=${flash[r.id] || 'x'} aria-live="polite">${c ? html`<span class="big">${c.token}</span>${c.name && html`<span style=${`font-size:${c.name.length > 14 ? 4.6 : 6.6}vmin;line-height:1.15;margin-top:1.6vmin`}>${c.name}</span>`}<span lang=${l} style="font-size:3.4vmin;margin-top:1vmin;font-weight:500">${CALL[l]}</span>` : html`<span style="font-size:4vmin;color:#53635D">${r.late ? `${r.late} min late` : 'Please wait'}</span><span style="font-size:3.2vmin;color:#53635D;margin-top:1vmin">காத்திருக்கவும்  వేచి ఉండండి</span>`}</div>
      <div><p style="margin:0 0 1vmin;color:#53635D;font-size:2.8vmin">${NEXT.en}  ${NEXT.ta}  ${NEXT.te}</p><div class="nx">${r.next.length ? r.next.map((x) => html`<span key=${x.id}>${x.token}</span>`) : html`<span style="background:#F1F5F3;color:#53635D">–</span>`}</div></div></section>`; })}
      ${!rooms.length && html`<div class="rm" style="align-items:center;justify-content:center;text-align:center"><span style="font-size:6vmin">Welcome</span><span style="font-size:5vmin;margin-top:1vmin">வணக்கம்  స్వాగతం</span></div>`}</div>
    ${!on && html`<button type="button" onClick=${start} style="position:fixed;left:50%;bottom:4vmin;transform:translateX(-50%);border:0;border-radius:16px;background:#0F5A48;color:#fff;font:600 20px/1.3 'Instrument Sans',sans-serif;padding:18px 28px;cursor:pointer;box-shadow:0 18px 40px -14px rgba(10,30,24,.7)">Start the screen with sound</button>`}</div>`;
}

export function Door({ me }) {
  const [msg, setMsg] = useState(null), [token, setToken] = useState(''), [last4, setLast4] = useState(''), t = useRef();
  setLang('en');
  const go = async (body) => {
    clearTimeout(t.current);
    try { const r = await post('/api/door', body); setMsg({ ok: true, ...r }); } catch (e) { setMsg({ ok: e.kind === 'already', text: e.message }); }
    setToken(''); setLast4(''); t.current = setTimeout(() => setMsg(null), 7000);
  };
  useScanner((c) => go({ code: c }));
  return html`<div class="si" style="background:#DCEBE4;display:block;min-height:100dvh"><div style="max-width:620px;margin:0 auto;padding:28px 18px;display:flex;flex-direction:column;gap:18px;font-size:19px"><div class="row"><${Logo}/><b style="font-weight:600;font-size:22px">${nameOf(me.clinic)}</b></div>
    ${msg ? html`<section class="card" role="status" style=${`padding:44px 24px;text-align:center;border-radius:24px;${msg.ok ? 'background:#0F5A48;color:#fff' : ''}`}>${msg.token ? html`<p style="font-size:84px;line-height:1;font-weight:700">${msg.token}</p><p style="font-size:24px;margin-top:14px">You are checked in. ${msg.before} before you.</p><p style="font-size:20px;margin-top:6px">உங்கள் வருகை பதிவானது. மீ రాక నమోదైంది.</p><p style="margin-top:14px">Take your slip at the counter.</p>` : html`<p style="font-size:24px;font-weight:600">${msg.text}</p>`}</section>`
    : html`<section class="card" style="padding:20px;border-radius:24px"><h1 style="font-size:28px">Show your QR here</h1><p class="mut" style="margin:4px 0 14px">உங்கள் QR-ஐ இங்கே காட்டுங்கள். మీ QR ఇక్కడ చూపండి.</p><${Camera} found=${(c) => go({ code: c })} back=${false}/></section>
      <form class="card" style="padding:20px;border-radius:24px;display:grid;grid-template-columns:1fr 1fr;gap:12px" onSubmit=${(e) => { e.preventDefault(); go({ token, last4 }); }}><p style="grid-column:1/-1;font-weight:600">No QR? Type your token and the last 4 numbers of your phone.</p><input class="in" aria-label="Token" placeholder="A12" autocomplete="off" value=${token} onInput=${(e) => setToken(e.target.value)}/><input class="in" aria-label="Last 4 numbers of your phone" placeholder="1234" inputmode="numeric" maxlength="4" autocomplete="off" value=${last4} onInput=${(e) => setLast4(e.target.value)}/><button class="btn" style="grid-column:1/-1;min-height:60px;font-size:20px">I am here</button></form>`}</div></div>`;
}
