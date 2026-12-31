import { render } from './preact.js';
import { html, useState, useEffect, get, post, setLang, setLangs, whenLocked, Loading, T, oops, dress, BOX } from './core.js';
import { PracticeBar } from './practice.js';
import { BranchBar } from './branches.js';
import { ClinicLogin, Who } from './signin.js';
import { Desk } from './desk.js';
import { Doctor } from './doctor.js';
import { Owner } from './owner.js';
import { Tv, Door } from './tv.js';
import { TvCode } from './join.js';

function App() {
  const [me, setMe] = useState(undefined), [typed, setTyped] = useState(false), [problem, setProblem] = useState(null);
  const load = async () => {
    try { const m = await get('/api/me', { quiet: true }); setLangs(m.langs); setLang(m.prefs.lang); dress(m.look); setProblem(null); setMe(m); } catch (e) {
      if (e.code === 401) setMe(null);
      else if (e.kind === 'offline' && ['/app', '/tv'].includes(location.pathname)) { // the counter and its TV window still open without internet
        try { const m = JSON.parse(localStorage.getItem(BOX + 'me')); if (m?.person?.role === 'desk' || (m && location.pathname === '/tv')) { setLangs(m.langs); setLang(m.prefs.lang); dress(m.look); setMe(m); return; } } catch { /* nothing kept */ }
        setProblem(e);
      } else setProblem(e);
    }
  };
  useEffect(() => { load(); whenLocked((kind) => { if (kind === 'signin') setMe(null); else setMe((m) => (m ? { ...m, person: null } : m)); setLang('en'); }); }, []);
  useEffect(() => { if (!problem) return; const t = setInterval(load, 4000); return () => clearInterval(t); }, [problem]);
  if (me === undefined) return html`<div class="app" style="display:block"><${Loading} problem=${problem}/></div>`;
  if (me === null) return location.pathname === '/tv' && !typed ? html`<${TvCode} done=${load} other=${() => setTyped(true)}/>` : html`<${ClinicLogin} done=${load}/>`;
  if (me.tv || location.pathname === '/tv') return html`<${Tv} me=${me}/>`;
  if (location.pathname === '/door') return html`<${Door} me=${me}/>`;
  if (!me.person) return html`<${Who} me=${me} done=${load} out=${() => setMe(null)}/>`;
  const lock = async () => { try { await post('/api/lock'); setLang('en'); await load(); } catch (e) { oops(e); } };
  const Page = { desk: Desk, doctor: Doctor, owner: Owner }[me.person.role];
  return html`${me.kind === 'practice' && html`<${PracticeBar} me=${me} reload=${load}/>`}${me.branch && html`<${BranchBar} me=${me} reload=${load}/>`}<${Page} me=${me} lock=${lock} reload=${load} key=${`${me.person.id}.${me.branch?.at || 0}`}/>`;
}
render(html`<${App}/>`, document.getElementById('root'));
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
