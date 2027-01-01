// The next visit at the counter: what was read from the photo, the four numbers, or any date.
import { html, useState, useEffect, T, Icon, Seg, Field, get, clinicTime } from './core.js';

/** set(null): nothing chosen yet. set({ none }): no next visit. set({ day, said, ask }): a date, `ask` when nobody said yes to a guess. */
export function NextVisit({ v, boxes, set }) {
  const read = v.read, [pick, setPick] = useState(null), [date, setDate] = useState(''), [yes, setYes] = useState(false), [info, setInfo] = useState(null), [own, setOwn] = useState('');
  const box = boxes || [7, 15, 30, 60], guess = read?.kind === 'tick' && !read.ok;
  useEffect(() => { // a new photo, or a yes on the staff phone
    if (!read) return;
    if (read.ok) { setDate(read.ok); setPick(null); setYes(true); } else if (read.kind === 'tick') { setPick(read.days); setDate(''); setYes(false); } else if (read.kind === 'number') { setOwn(String(read.days)); setPick(null); setDate(''); setYes(false); }
  }, [read?.kind, read?.days, read?.ok]);
  useEffect(() => {
    if (pick === 0) { setInfo(null); set({ none: true }); return; }
    if (!pick && !date) { setInfo(null); set(null); return; }
    let on = true; const t = setTimeout(() => get(`/api/visit/${v.id}/next?` + (date ? 'on=' + date : 'days=' + pick)).then((r) => on && setInfo(r)).catch(() => on && setInfo(null)), 60);
    return () => { on = false; clearTimeout(t); };
  }, [pick, date]);
  const ask = guess && !yes && pick === read.days;
  useEffect(() => { if (info && pick !== 0) set({ day: info.day, said: info.said, ask }); }, [info, ask]);
  const choose = (n) => { setPick(n); setDate(''); setYes(true); }, crop = read?.crop && html`<img src=${read.crop} alt=${T('The boxes on the slip')} style="display:block;width:100%;border-radius:8px"/>`;
  const said = info && html`<b style="font-size:18px;font-weight:700">${info.said}</b>`;
  const more = info && html`${info.moved && html`<p class="sm" style="font-weight:600">${T('The clinic is closed on {d}. This is the next open day.', { d: info.want })}</p>`}${info.count > 0 && html`<p class="sm" style=${info.full ? 'font-weight:600;color:#7A4B00' : ''}>${info.full ? T('Already {n} patients on this day. Another day may be better.', { n: info.count }) : info.count === 1 ? T('1 more patient comes on this day') : T('{n} more patients come on this day', { n: info.count })}</p>`}`;
  return html`<div class="stack" style="gap:9px"><p class="mut sm">${T('Next visit after how many days?')}</p>
    ${ask && html`<div class="box stack" style="gap:9px;background:#FFF6DC">${crop}<div><span class="sm">${T('The doctor ticked {n} days', { n: read.days })}</span><div>${said || '…'}</div>${more}</div><div class="row"><button type="button" class="btn" style="flex:1" disabled=${!info} onClick=${() => setYes(true)}><${Icon} n="check"/>${T('Yes')}</button><button type="button" class="btn w" style="flex:1" onClick=${() => { setPick(null); setYes(true); }}>${T('Change')}</button></div></div>`}
    ${read && !read.ok && read.kind === 'number' && !yes && html`<div class="box stack" style="gap:9px;background:#FFF6DC">${crop}<div class="row" style="align-items:end"><span style="flex:1"><${Field} label=${T('Written by the doctor. How many days?')}><input class="in" inputmode="numeric" maxlength="3" style="font-size:20px;font-weight:600" value=${own} onInput=${(e) => setOwn(e.target.value.replace(/\D/g, ''))}/><//></span><button type="button" class="btn" disabled=${!+own || +own > 365} onClick=${() => choose(+own)}>${T('It is right')}</button></div></div>`}
    ${read && !read.ok && read.kind === 'unclear' && !yes && html`<div class="box stack" style="gap:9px;background:#FFF6DC">${crop}<b style="font-weight:600">${T('This is not clear. Look at the slip and choose.')}</b></div>`}
    ${!ask && html`<${Seg} small value=${date ? null : pick} pick=${choose} rows=${[...box.map((n) => [n, String(n)]), [0, T('No need')]]}/>
      <label class="row sm"><span class="mut">${T('or a date')}</span><input class="in" type="date" min=${((d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`)(clinicTime())} style="flex:1;min-height:44px" value=${date} onInput=${(e) => { setDate(e.target.value); setPick(null); setYes(true); }}/></label>
      ${info && html`<div class="box">${said}${more}</div>`}`}</div>`;
}
