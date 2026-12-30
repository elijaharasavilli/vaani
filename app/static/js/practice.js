// Practice: the whole app with invented patients, in its own tab. The key lives only in that tab, so the real clinic beside it goes on.
import { html, useState, useEffect, T, Icon, get, post, oops, nameOf, TRY, endPractice } from './core.js';

/** The card in Settings. The new tab is opened first, because a browser only allows that right after a tap. */
export function PracticeCard() {
  const [busy, setBusy] = useState(false);
  const go = async () => {
    const tab = window.open('', '_blank'); setBusy(true);
    try { const { key } = await post('/api/practice'); (tab || window).location.href = '/practice#' + key; } catch (e) { tab?.close(); oops(e); }
    setBusy(false);
  };
  return html`<section class="card"><h2>${T('Practice')}</h2><p class="mut" style="margin-bottom:14px">${T('Try everything with invented patients, in a new tab. The real queue, the TV and real patients are not touched.')}</p><button type="button" class="btn w" disabled=${busy} onClick=${go}><${Icon} n="flask-conical"/>${busy ? T('Loading') : T('Start practice')}</button></section>`;
}

/** The strip on top of every practice page. */
export function PracticeBar({ me, reload }) {
  const [who, setWho] = useState([]);
  useEffect(() => { get('/api/practice').then((r) => setWho(r.people)).catch(() => {}); }, [me.person?.id]);
  const be = async (p) => { try { await post('/api/practice/as', { person: p.id }); await reload(); } catch (e) { oops(e); } };
  const tv = () => { window.open(`/practice#${TRY}/tv`, '_blank'); };
  const end = async () => { try { await post('/api/practice/end'); } catch { /* already over */ } endPractice(); };
  return html`<div class="prac" role="region" aria-label=${T('Practice')}><b class="row" style="gap:8px"><${Icon} n="flask-conical"/>${T('Practice. Nobody here is real.')}</b>
    <span class="row" style="gap:4px;flex-wrap:wrap" role="group" aria-label=${T('Be somebody else')}>${who.map((p) => html`<button type="button" key=${p.id} aria-pressed=${String(p.id === me.person?.id)} onClick=${() => be(p)}>${p.role === 'desk' ? T('Front desk') : nameOf(p)}</button>`)}</span>
    <span style="flex:1"></span><button type="button" onClick=${tv}>${T('Practice TV')}</button><button type="button" class="out" onClick=${end}>${T('End practice')}</button></div>`;
}
