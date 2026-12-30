// Clinic login once for each device, then "Who is using this?", then a PIN for each person.
import { html, useState, useEffect, useRef, useLayoutEffect, T, Icon, Logo, Toasts, Sure, sure, post, nameOf, Mark, Scene, BRAND } from './core.js';

const deviceName = () => {
  const u = navigator.userAgent, os = /iPad|Tablet/.test(u) ? 'Tablet' : /iPhone/.test(u) ? 'iPhone' : /Android/.test(u) ? 'Android phone' : /Windows/.test(u) ? 'Windows laptop' : /Mac/.test(u) ? 'Mac' : 'Computer';
  return `${os}, ${/Edg\//.test(u) ? 'Edge' : /Firefox/.test(u) ? 'Firefox' : /Chrome/.test(u) ? 'Chrome' : /Safari/.test(u) ? 'Safari' : 'browser'}`;
};

const Frame = ({ children, me }) => html`<div class="si app-si"><div class="lft"><span style="position:absolute;left:24px;top:20px;z-index:2"><${Logo} word h="38"/></span><div class="say" style="padding:112px 40px 0;max-width:560px"><p style="font-size:clamp(28px,2.9vw,42px);line-height:1.12;font-weight:600;letter-spacing:-.025em">${T('One clinic. Every doctor has a private page.')}</p></div><${Scene} name=${me ? me.clinic.name : BRAND} logo=${me?.look?.logo} doctors=${me ? me.people.filter((x) => x.role === 'doctor') : []} style="width:122%;max-width:none;margin:auto 0 auto -7%"/></div><main class="rgt"><div style="width:100%;max-width:430px">${children}</div></main><${Toasts}/><${Sure}/></div>`;
const Problem = ({ text }) => html`<p role="alert" style="min-height:22px;color:var(--rd);font-weight:600;font-size:15px">${text}</p>`;

export function ClinicLogin({ done, demo }) {
  const [user, setUser] = useState(''), [pw, setPw] = useState(''), [eye, setEye] = useState(false), [keep, setKeep] = useState(true), [bad, setBad] = useState(''), [busy, setBusy] = useState(false), [mine, setMine] = useState(false);
  if (mine) return html`<${DoctorPhone} done=${done} back=${() => setMine(false)}/>`;
  const go = async (e) => { e.preventDefault(); setBusy(true); setBad(''); try { await post('/api/clinic/login', { username: user, password: pw, device: deviceName(), keep }); await done(); } catch (x) { setBad(x.message); } finally { setBusy(false); } };
  return html`<${Frame}><form onSubmit=${go} class="stack" style="gap:16px"><div><h1>${T('Sign in to your clinic')}</h1><p class="mut" style="margin-top:7px">${T('Do this once on each laptop or tablet.')}</p></div>
    <label><span style="display:block;margin-bottom:7px">${T('Clinic username')}</span><input class="in" value=${user} onInput=${(e) => setUser(e.target.value)} autocomplete="username" autocapitalize="none" spellcheck="false" required/></label>
    <label><span style="display:block;margin-bottom:7px">${T('Password')}</span><span style="position:relative;display:block"><input class="in" type=${eye ? 'text' : 'password'} value=${pw} onInput=${(e) => setPw(e.target.value)} autocomplete="current-password" required style="padding-right:92px"/><button type="button" onClick=${() => setEye(!eye)} style="position:absolute;right:6px;top:6px;min-height:44px;border:0;border-radius:9px;background:#F2F5F4;padding:0 14px;font-weight:600">${eye ? T('Hide') : T('Show')}</button></span></label>
    <label style="display:flex;align-items:center;gap:11px;min-height:44px"><input type="checkbox" checked=${keep} onChange=${(e) => setKeep(e.target.checked)} style="width:21px;height:21px;accent-color:var(--g)"/><span>${T('Keep this device signed in')}</span></label>
    <${Problem} text=${bad}/><button type="submit" class="btn" style="min-height:56px" disabled=${busy}>${T('Continue')}</button>
    <button type="button" class="lk" onClick=${() => setMine(true)}>${T('I’m a doctor on my own phone')}</button></form><//>`;
}

function DoctorPhone({ done, back }) {
  const [phone, setPhone] = useState(''), [key, setKey] = useState(null), [code, setCode] = useState(''), [bad, setBad] = useState(''), [many, setMany] = useState(null), [demo, setDemo] = useState(null);
  const ask = async (e) => { e.preventDefault(); setBad(''); try { const r = await post('/api/phone/ask', { phone }); setKey(r.key); setDemo(r.demo_code); } catch (x) { setBad(x.message); } };
  const go = async (e, person) => { e?.preventDefault(); setBad(''); try { const r = await post('/api/phone/confirm', { key, number: code, person, device: deviceName() }); if (r.choose) setMany(r.choose); else await done(); } catch (x) { setBad(x.message); } };
  return html`<${Frame}><form onSubmit=${key ? go : ask} class="stack" style="gap:16px"><div><h1>${T('Doctor sign in')}</h1><p class="mut" style="margin-top:7px">${key ? T('We sent a code to this number, if it belongs to a doctor.') : T('We send a code to your WhatsApp.')}</p></div>
    ${many ? many.map((m) => html`<button type="button" class="tile" key=${m.person} onClick=${() => go(null, m.person)}><b style="font-weight:600">${m.clinic}</b></button>`)
      : key ? html`<label key="c"><span style="display:block;margin-bottom:7px">${T('Code')}</span><input class="in" inputmode="numeric" autocomplete="one-time-code" value=${code} onInput=${(e) => setCode(e.target.value)}/></label>${demo && html`<p class="box">${T('Demo: the code is {c}', { c: demo })}</p>`}`
      : html`<label key="p"><span style="display:block;margin-bottom:7px">${T('Your mobile number')}</span><input class="in" type="tel" value=${phone} onInput=${(e) => setPhone(e.target.value)}/></label>`}
    <${Problem} text=${bad}/>${!many && html`<button type="submit" class="btn" style="min-height:56px">${key ? T('Open my page') : T('Send the code')}</button>`}<button type="button" class="lk" onClick=${back}>${T('Sign in with the clinic username')}</button></form><//>`;
}

export function Who({ me, done, out }) {
  const [p, setP] = useState(null);
  if (p) return html`<${p.has_pin ? Pin : FirstPin} p=${p} me=${me} done=${done} back=${() => setP(null)}/>`;
  const docs = me.people.filter((x) => x.role === 'doctor'), desk = me.people.filter((x) => x.role === 'desk'), owners = me.people.filter((x) => x.role === 'owner');
  const leave = async () => { if (await sure(T('Sign out the clinic?'), T('This device needs the clinic username and password again.'), T('Sign out'), true)) { await post('/api/clinic/logout'); try { Object.keys(localStorage).filter((k) => k.startsWith('clinic.')).forEach((k) => localStorage.removeItem(k)); } catch { /* storage is off */ } out(); } };
  return html`<${Frame} me=${me}><div class="row" style="gap:12px;margin-bottom:22px"><${Mark} name=${me.clinic.name} size="46"/><span style="min-width:0"><b style="display:block;font-weight:600;font-size:19px;line-height:1.25">${nameOf(me.clinic)}</b>${me.clinic.area && html`<span class="mut" style="font-size:15px">${me.clinic.area}</span>`}</span></div><h1 style="margin-bottom:18px">${T('Who is using this?')}</h1>
    ${desk.length > 0 && html`<h2 style="font-size:16px;font-weight:600;margin:0 0 10px">${T('Front desk and medical counter')}</h2><div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px">${desk.map((x) => html`<button type="button" class="tile" key=${x.id} style="background:var(--mint);min-height:72px" onClick=${() => setP(x)}><span class="av" style="background:var(--g);color:#fff"><${Icon} n="store"/></span><b style="font-size:17px;font-weight:600">${nameOf(x)}</b></button>`)}</div>`}
    ${docs.length > 0 && html`<h2 style="font-size:16px;font-weight:600;margin:24px 0 10px">${T('Doctors')}</h2><div class="stack" style="gap:8px">${docs.map((x, i) => html`<button type="button" class="tile" key=${x.id} onClick=${() => setP(x)}><span class="av" style=${`width:50px;height:50px;font-size:16px;${i % 2 ? 'background:#E1EAFB;color:#1F4E9F' : ''}`}>${x.initials}</span><span style="flex:1;min-width:0"><b style="display:block;font-size:17px;font-weight:600">${nameOf(x)}</b><span class="mut" style="font-size:15px">${[x.treats, x.room && T('Room {n}', { n: x.room })].filter(Boolean).join(', ')}</span></span><span class="mut" style="display:flex;align-items:center;gap:6px;font-size:14px"><${Icon} n="lock" s="17"/>${T('Private')}</span></button>`)}</div>`}
    <div style="display:flex;flex-wrap:wrap;justify-content:space-between;margin-top:12px"><span>${owners.map((x) => html`<button type="button" class="lk" key=${x.id} onClick=${() => setP(x)}>${owners.length > 1 ? x.name : T('Clinic owner')}</button>`)}</span><button type="button" class="lk" onClick=${leave}>${T('Sign out the clinic')}</button></div>
    <div style="display:flex;flex-wrap:wrap;gap:0 14px;border-top:1px solid var(--line);margin-top:8px"><a class="lk" href="/tv">${T('Waiting room screen')}</a>${me.features.door_checkin && html`<a class="lk" href="/door">${T('Check in at the door')}</a>`}</div><//>`;
}

function Pin({ p, me, done, back }) {
  const [pin, setPin] = useState(''), [bad, setBad] = useState(''), [busy, setBusy] = useState(false);
  const len = useRef(4);
  const press = (k) => { if (busy) return; setBad(''); setPin((x) => (k === '⌫' ? x.slice(0, -1) : (x + k).slice(0, 6))); };
  const send = async (value) => {
    setBusy(true);
    try {
      const r = await post('/api/pin', { person: p.id, pin: value });
      if (r.ok) return done();
      setBad(r.wait ? T('Too many wrong tries. Wait {n} min.', { n: r.wait }) : T('Wrong PIN. {n} tries left.', { n: r.left }));
    } catch (x) { setBad(x.message); }
    setPin(''); setBusy(false);
  };
  useEffect(() => { // 4 numbers open by themselves after a moment, a longer PIN waits for the rest
    if (pin.length < 4 || busy) return;
    const t = setTimeout(() => send(pin), pin.length === 6 ? 0 : 420);
    return () => clearTimeout(t);
  }, [pin]);
  useLayoutEffect(() => { const f = (e) => { if (/^\d$/.test(e.key)) press(e.key); else if (e.key === 'Backspace') press('⌫'); else if (e.key === 'Escape') back(); }; addEventListener('keydown', f); return () => removeEventListener('keydown', f); }, [busy]);
  const n = Math.max(4, pin.length);
  return html`<${Frame} me=${me}><div style="text-align:center"><span class="av" style="width:74px;height:74px;font-size:24px;margin:0 auto 16px">${p.initials}</span><h1 style="font-size:27px">${nameOf(p)}</h1><p class="mut" style="margin:6px 0 24px">${T('Enter your PIN')}</p>
    <div style="display:flex;gap:16px;justify-content:center" aria-label=${T('{n} numbers typed', { n: pin.length })}>${Array.from({ length: n }, (_, i) => html`<span key=${i} style=${`width:16px;height:16px;border-radius:8px;background:${i < pin.length ? 'var(--g)' : '#fff'};box-shadow:inset 0 0 0 2px ${bad ? '#B02A1C' : 'var(--g)'}`}></span>`)}</div>
    <p role="status" style="min-height:24px;margin:12px 0 6px;color:var(--rd);font-weight:600;font-size:15px">${bad}</p>
    <div style="display:grid;grid-template-columns:repeat(3,76px);gap:10px;justify-content:center">${['1', '2', '3', '4', '5', '6', '7', '8', '9', '', '0', '⌫'].map((k, i) => (k ? html`<button type="button" class="key" key=${i} aria-label=${k === '⌫' ? T('Delete') : k} onClick=${() => press(k)}>${k}</button>` : html`<span key=${i}></span>`))}</div>
    <p class="mut" style="font-size:15px;margin:22px auto 0;max-width:350px">${p.role === 'doctor' ? T('Only you know this PIN. The front desk, other doctors and the clinic owner cannot open this page.') : p.role === 'desk' ? T('This opens the queue and the medical counter, never a doctor’s page.') : T('The owner sees counts and fees, never a patient’s slips.')}</p><button type="button" class="lk" onClick=${back}>${T('Not you? Go back')}</button></div><//>`;
}

function FirstPin({ p, me, done, back }) {
  const [code, setCode] = useState(''), [a, setA] = useState(''), [b, setB] = useState(''), [bad, setBad] = useState('');
  const go = async (e) => { e.preventDefault(); if (a !== b) return setBad(T('The two PINs are not the same')); try { const r = await post('/api/pin/first', { person: p.id, code, new: a }); if (r.ok) return done(); setBad(r.wait ? T('Too many wrong tries. Wait {n} min.', { n: r.wait }) : T('Wrong start code. {n} tries left.', { n: r.left })); } catch (x) { setBad(x.message); } };
  const f = (label, v, set, max, auto) => html`<label><span style="display:block;margin-bottom:7px">${label}</span><input class="in" type=${max === 6 && auto ? 'password' : 'text'} inputmode="numeric" maxlength=${max} autocomplete="off" value=${v} onInput=${(e) => set(e.target.value)} required/></label>`;
  return html`<${Frame} me=${me}><form class="stack" style="gap:16px" onSubmit=${go}><div><h1>${nameOf(p)}</h1><p class="mut" style="margin-top:7px">${T('First time here? Type the start code from the clinic owner, then choose your own PIN.')}</p></div>${f(T('Start code'), code, setCode, 6)}${f(T('New PIN, 4 to 6 numbers'), a, setA, 6, 1)}${f(T('Same PIN again'), b, setB, 6, 1)}<${Problem} text=${bad}/><button class="btn" style="min-height:56px">${T('Save and open')}</button><button type="button" class="lk" onClick=${back}>${T('Not you? Go back')}</button></form><//>`;
}
