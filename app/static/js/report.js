import { html, useState, useEffect, T, Icon, get, oops, rupees, Loading } from './core.js';

const shift = (iso, n) => { const d = new Date(iso + 'T12:00'); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const Rows = ({ rows }) => rows.map(([k, v]) => html`<div class="line" key=${k}><span>${k}</span><b style="font-weight:600;font-size:18px">${v}</b></div>`);

/** One day. `names` shows lists of patients, only for the front desk and the doctor. */
export function Report({ names }) {
  const [day, setDay] = useState(''), [r, setR] = useState(null), [today, setToday] = useState('');
  useEffect(() => { get('/api/report' + (day ? '?day=' + day : '')).then((x) => { setR(x); if (!day) setToday(x.iso); }).catch(oops); }, [day]);
  if (!r) return html`<${Loading}/>`;
  const t = r.total, top = Math.max(1, ...r.week.map((w) => w.came + w.missed));
  const list = (title, rows, note, tag) => rows?.length > 0 && html`<section class="card" style="padding:22px"><h2>${title}</h2><p class="mut" style="margin-bottom:10px">${note}</p>${rows.map((x) => html`<div class="line" key=${x.id}><b style="font-weight:700;width:44px">${x.token}</b><span style="flex:1">${x.name}</span>${tag?.(x)}</div>`)}</section>`;
  return html`<div class="row" style="flex-wrap:wrap"><button type="button" class="ar" style="background:#fff" aria-label=${T('Day before')} onClick=${() => setDay(shift(r.iso, -1))}><${Icon} n="arrow-left"/></button><span class="pill" style="font-weight:600">${r.iso === today ? T('Today') + ', ' : ''}${r.day}</span><button type="button" class="ar" style="background:#fff" aria-label=${T('Day after')} disabled=${r.iso >= today} onClick=${() => setDay(shift(r.iso, 1))}><${Icon} n="arrow-right"/></button></div>
  <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:12px;align-items:start">
    <section class="card" style="padding:22px"><h2 style="margin-bottom:10px">${r.day}</h2><${Rows} rows=${[[T('Booked'), t.booked], [T('Came'), t.came], [T('Did not come'), t.missed], [T('Average wait'), t.wait === null ? '–' : `${t.wait} ${T('min')}`], [T('Cash'), rupees(t.cash)], ['UPI', rupees(t.upi)], [T('Collected'), rupees(t.collected)]]}/></section>
    <section class="card" style="padding:22px;display:flex;flex-direction:column"><h2>${T('Patients, last days')}</h2><p class="mut">${T('Came, and booked but did not come')}</p><div style="height:240px;display:flex;gap:12px;align-items:flex-end;margin-top:18px">${r.week.map((w, i) => html`<div key=${w.day} style="flex:1;text-align:center;min-width:0;max-width:74px"><b style="font-weight:600">${w.came}</b><div title=${`${T('Did not come')} ${w.missed}`} style=${`height:${(w.missed / top) * 165}px;background:#F0C9C3;border-radius:6px 6px 2px 2px;margin-top:6px`}></div><div style=${`height:${(w.came / top) * 165}px;background:${i === r.week.length - 1 ? 'var(--g)' : '#A9D2C1'};border-radius:2px 2px 6px 6px;margin:2px 0 6px`}></div><span class="mut sm">${w.day}</span></div>`)}</div></section>
    ${r.doctors.length > 1 && html`<section class="card" style="padding:22px"><h2 style="margin-bottom:10px">${T('Each doctor')}</h2>${r.doctors.map((d) => html`<div class="line" key=${d.id}><span>${d.name}<span class="mut sm" style="display:block">${T('{a} booked, {b} came', { a: d.booked, b: d.came })}</span></span><b style="font-weight:600;font-size:18px">${rupees(d.collected)}</b></div>`)}</section>`}
    ${names && html`${list(T('Still at the counter'), r.open, T('Finish these before you close'))}${list(T('No photo of the slip'), r.no_photo, T('Take the photo now, while the paper is here'))}${list(T('Left without tablets'), r.no_tablets, T('Call them once'))}${list(T('Did not come'), r.missed, T('A WhatsApp asks each one to book again'), (x) => html`<span class=${'chip ' + (x.again ? 'g' : '')}>${x.again ? T('Booked again') : T('Asked')}</span>`)}`}
  </div>`;
}
