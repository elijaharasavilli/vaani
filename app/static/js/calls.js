// The calls of the last two days: who got a token, who needs a call back, and names to look at.
import { html, useState, T, Icon, Field, Loading, post, useLive, toast, oops, phoneShort } from './core.js';

const WHAT = { token: ['g', 'Got a token'], has: ['g', 'Token sent again'], link: ['b', 'Booking link sent'], again: ['', 'Called again'], wait: ['a', 'On the waiting list'], person: ['r', 'Wants a call back'], urgent: ['r', 'Said it is urgent'], landline: ['r', 'Landline, no WhatsApp'], hidden: ['', 'Hidden number'], none: ['', 'Nothing to book'], open: ['a', 'On the phone now'] };

export function Calls({ canWork = true, bare = false }) {
  const live = useLive('/api/calls'), d = live.data;
  if (!d) return html`<${Loading} problem=${live.problem}/>`;
  const now = d.rows.filter((r) => r.todo), p = d.phone;
  const done = async (r, body = {}) => { try { await post(`/api/calls/${r.id}/done`, body); live.load(); toast(T('Done'), { undo: () => post(`/api/calls/${r.id}/done/undo`).then(() => live.load(), oops) }); } catch (e) { oops(e); } };
  return html`${!bare && html`<header class="top"><h1>${T('Calls')}</h1>${p.premium && html`<span class="mut">${p.most ? T('{n} of {m} calls answered this month', { n: p.used, m: p.most }) : T('{n} calls answered this month', { n: p.used })}</span>`}</header>`}
    <div class="ogrid"><section class="card"><h2 style="margin-bottom:8px">${T('Needs somebody')}</h2>${now.map((r) => html`<${Need} r=${r} key=${r.id} done=${done} canWork=${canWork}/>`)}${!now.length && html`<p class="mut" style="padding:14px 0">${T('Nobody waits for a call back.')}</p>`}</section>
      <section class="card"><h2 style="margin-bottom:8px">${T('All calls')}</h2>${d.rows.map((r) => html`<div class="line" key=${r.id}><span style="flex:1;min-width:0"><b style="display:block;font-weight:600">${r.name || (r.phone ? phoneShort(r.phone) : T('Hidden number'))}</b><span class="mut sm">${[r.today ? r.at : `${r.day}, ${r.at}`, r.way === 'talk' ? T('Assistant answered') : T('Missed call')].join(', ')}</span></span>${r.token && html`<b style="font-weight:700">${r.token}</b>`}<span class=${'chip ' + WHAT[r.state][0]}>${T(WHAT[r.state][1])}</span></div>`)}${!d.rows.length && html`<p class="mut" style="padding:14px 0">${T('No calls in the last two days.')}</p>`}</section></div>`;
}

function Need({ r, done, canWork }) {
  const [f, set] = useState({ name: r.name, age: r.age ?? '' });
  if (r.check) return html`<div style="padding:14px 0;border-bottom:1px solid var(--ln,#E3EAE6)"><div class="row"><span class="chip a">${r.token}</span><span style="flex:1"><b style="display:block;font-weight:600">${T('Is this name right?')}</b><span class="mut sm">${T('The assistant did not hear it well.')} ${phoneShort(r.phone)}</span></span></div>
    ${canWork && html`<form class="row" style="margin-top:10px;gap:8px;align-items:end;flex-wrap:wrap" onSubmit=${(e) => { e.preventDefault(); done(r, { name: f.name, age: f.age === '' ? null : +f.age }); }}><span style="flex:3 1 150px"><${Field} label=${T('Name')}><input class="in" required maxlength="80" value=${f.name} onInput=${(e) => set({ ...f, name: e.target.value })}/><//></span><span style="flex:1 1 70px"><${Field} label=${T('Age')}><input class="in" inputmode="numeric" maxlength="3" value=${f.age} onInput=${(e) => set({ ...f, age: e.target.value.replace(/\D/g, '') })}/><//></span><button class="btn">${T('It is right')}</button></form>`}</div>`;
  return html`<div class="line" style="flex-wrap:wrap;padding:14px 0"><span style="flex:1;min-width:150px"><b style="display:block;font-weight:600;font-size:17px">${r.phone}</b><span class="mut sm">${T(WHAT[r.state][1])}, ${r.today ? r.at : `${r.day}, ${r.at}`}</span></span>${canWork && html`<a class="btn w" href=${'tel:' + r.phone}><${Icon} n="phone"/>${T('Call')}</a><button type="button" class="btn" onClick=${() => done(r)}>${T('Done')}</button>`}</div>`;
}
