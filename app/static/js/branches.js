// Branches: the strip to look into another one, and the owner's page with the numbers of all.
import { html, useState, T, Icon, Modal, Loading, Mark, post, useLive, oops, toast, rupees } from './core.js';

const go = async (id, reload) => { try { await post(`/api/branches/${id}/open`); await reload(); } catch (e) { oops(e); } };

/** For an owner with branches, and for a doctor who sits in more than one. */
export function BranchBar({ me, reload }) {
  const b = me.branch, away = b.at !== b.home;
  return html`<div class=${'prac brs' + (away ? ' away' : '')} role="region" aria-label=${T('Branches')}><b class="row" style="gap:8px"><${Icon} n="store"/>${away ? T('You look at another branch') : T('Branch')}</b>
    <span class="row" style="gap:6px;flex-wrap:wrap" role="group" aria-label=${T('Branches')}>${b.rows.map((r) => html`<button type="button" key=${r.id} aria-pressed=${String(r.id === b.at)} onClick=${() => r.id !== b.at && go(r.id, reload)}>${r.area || r.name}</button>`)}</span></div>`;
}

export function Branches({ reload }) {
  const { data: d, problem, load } = useLive('/api/branches', { every: 20 }), [add, setAdd] = useState(null);
  if (!d) return html`<${Loading} problem=${problem}/>`;
  const sum = (f) => d.rows.reduce((a, r) => a + f(r), 0), card = (k, n, note) => html`<section class="card"><span class="mut">${k}</span><div class="num" style="margin-top:8px">${n}</div><p class="mut sm" style="margin-top:4px">${note}</p></section>`;
  const also = async (p) => { try { await post(`/api/branches/${add.id}/doctor`, { person: p.id }); toast(T('{d} also sits in {b} now', { d: p.name, b: add.area || add.name })); setAdd(null); load(); } catch (e) { oops(e); } };
  const others = add ? d.rows.filter((r) => r.id !== add.id).flatMap((r) => r.doctors.map((x) => ({ ...x, from: r.area || r.name }))).filter((x, i, all) => !add.doctors.some((y) => y.same && y.same === (x.same || x.id)) && all.findIndex((y) => (y.same || y.id) === (x.same || x.id)) === i) : [];
  return html`<header class="top"><h1>${T('All branches')}</h1></header>
    <div class="kp" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,170px),1fr))">${card(T('Booked today'), sum((r) => r.today.booked), T('{n} came', { n: sum((r) => r.today.came) }))}${card(T('Waiting now'), sum((r) => r.waiting), T('In every branch together'))}${card(T('Collected today'), rupees(sum((r) => r.today.collected)), T('{n} this month', { n: rupees(sum((r) => r.month.collected)) }))}</div>
    <div class="brg">${d.rows.map((r) => html`<section class="card" key=${r.id}><div class="hd"><span class="row" style=${`gap:12px;min-width:0;--g:${r.look.colour}`}><${Mark} name=${r.name} src=${r.look.logo} size="38"/><span><h2>${r.area || r.name}</h2><span class="mut sm">${r.name}${r.main ? `, ${T('main clinic')}` : ''}</span></span></span></div>
      ${[[T('Booked today'), r.today.booked], [T('Came'), r.today.came], [T('Waiting now'), r.waiting], [T('Did not come'), r.today.missed], [T('Collected today'), rupees(r.today.collected)], [T('Patients this month'), r.month.came], [T('Collected this month'), rupees(r.month.collected)]].map(([k, v]) => html`<div class="line" key=${k}><span>${k}</span><b style="font-weight:600;font-variant-numeric:tabular-nums">${v}</b></div>`)}
      <p class="mut sm" style="margin:12px 0">${r.doctors.map((x) => x.name).join(', ') || T('No doctor yet')}</p>
      <div class="row" style="flex-wrap:wrap"><button type="button" class="btn" style="flex:1 1 130px" disabled=${r.here} onClick=${() => go(r.id, reload)}>${r.here ? T('You are here') : T('Open this branch')}</button><button type="button" class="btn w" style="flex:1 1 130px" onClick=${() => setAdd(r)}><${Icon} n="user-plus"/>${T('Doctor from another branch')}</button></div></section>`)}</div>
    ${add && html`<${Modal} title=${T('Who also sits in {b}?', { b: add.area || add.name })} close=${() => setAdd(null)}><p class="mut" style="margin-bottom:12px">${T('The doctor uses the same PIN in both, and sees the old slips of a patient in both. Timings and room are set in that branch.')}</p>${others.map((x) => html`<button type="button" class="qr" key=${x.id} onClick=${() => also(x)}><span style="flex:1"><b style="display:block;font-weight:600">${x.name}</b><span class="mut sm">${x.from}</span></span><${Icon} n="plus"/></button>`)}${!others.length && html`<p>${T('Every doctor is already here.')}</p>`}<//>`}`;
}
