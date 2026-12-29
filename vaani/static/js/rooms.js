// The strip at the top of the counter: one line for each doctor's room, with the buttons for that room.
import { html, useState, T, Icon, Modal, nameOf } from './core.js';
import { inside, lineOf } from './line.js';

/** Pick a time. Also used on the doctor's own page. */
export function BreakBox({ choices, pick, close }) {
  return html`<${Modal} title=${T('How long is the break?')} close=${close}><p class="mut" style="margin-bottom:14px;font-size:16px">${T('The TV and the phones of the patients show when the doctor is back.')}</p><div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px">${choices.map((m) => html`<button type="button" class="btn w" key=${m} style="min-height:60px;font-size:18px" onClick=${() => { close(); pick(m); }}>${T('{n} min', { n: m })}</button>`)}</div><//>`;
}
export const backWord = (b) => (b === 'soon' ? T('On a break, back soon') : T('On a break, back at {t}', { t: b }));

export function Rooms({ data, doctors, press, off }) {
  const [box, setBox] = useState(null), rows = doctors.filter((d) => d.session && !d.leave);
  if (!rows.length) return null;
  return html`<section class="card rooms" aria-label=${T('Rooms')}>${rows.map((d) => {
    const v = inside(data.visits, d.id), line = lineOf(data, d.id), n = line[0], go = (kind, x) => press(d, kind, x), fresh = !d.here && !v;
    return html`<div class="rmrow" key=${d.id}><span class="tk" style=${`min-width:58px;height:46px;font-size:19px;${v ? 'background:#FFC61A' : ''}`}>${v ? v.token : '–'}</span>
      <span class="who"><b>${nameOf(d)}${d.room && html`<span class="mut" style="font-weight:500">, ${T('Room {n}', { n: d.room })}</span>`}</b><span class="mut sm">${v ? v.name : d.back ? backWord(d.back) : fresh ? T('Not here yet, {n} patients are waiting', { n: line.length }) : d.here && !data.visits.some((x) => x.doctor === d.id && x.calls) ? T('The doctor is here') : T('Nobody inside')}</span></span>
      <span class="acts">${fresh ? html`<button type="button" class="btn" onClick=${() => go('here')}><${Icon} n="stethoscope"/>${T('Doctor arrived')}</button>`
        : html`${v && html`<button type="button" class="btn w" onClick=${() => go('again')}><${Icon} n="volume-2"/>${T('Call again')}</button><button type="button" class="btn w" onClick=${() => go('missing')}>${T('Not here')}</button>`}
          ${!off && (d.back ? html`<button type="button" class="btn w" onClick=${() => go('break', 0)}>${T('Doctor is back')}</button>` : html`<button type="button" class="btn w" aria-label=${T('Doctor on a break')} title=${T('Doctor on a break')} onClick=${() => setBox(d)}><${Icon} n="clock"/><span class="hidem">${T('Break')}</span></button>`)}
          <button type="button" class="btn nx" disabled=${!v && !n} onClick=${() => go('next')}>${n ? T('Next {t}', { t: n.token }) : v ? T('Finish {t}', { t: v.token }) : T('Nobody is waiting')}${n && html`<${Icon} n="arrow-right"/>`}</button>`}</span></div>`;
  })}${box && html`<${BreakBox} choices=${data.late_choices} close=${() => setBox(null)} pick=${(m) => press(box, 'break', m)}/>`}</section>`;
}
