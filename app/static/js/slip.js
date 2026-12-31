// The printed slip. The same component is the preview on the screen, the paper in the design page and the real print.
import { html, T, uses } from './core.js';
import { render } from './preact.js';

export const PAPERS = { A5: [148, 210], A6: [105, 148], HALF_A4: [210, 148], ROLL80: [80, 150] };
/** The size of a design's paper in millimetres. OWN is what the clinic measured. */
export const sizeOf = (x) => (x.paper === 'OWN' ? [x.own_w || 150, x.own_h || 200] : PAPERS[x.paper]);
export const FIELDS = [['clinic', 'Clinic name'], ['doctor', 'Doctor'], ['token', 'Token'], ['name', 'Name'], ['age', 'Age'], ['date', 'Date'], ['qr', 'QR code'], ['table', 'Medicine table'], ['warning', 'Warning']];
/** Where everything starts on each paper, in millimetres. */
export const START = {
  A5: { clinic: [8, 8], doctor: [8, 19], token: [8, 32], name: [36, 34], age: [36, 42], date: [36, 48], qr: [116, 8], table: [8, 60], warning: [8, 197] },
  A6: { clinic: [6, 6], doctor: [6, 14.5], token: [6, 25.5], name: [28, 25.5], age: [28, 32], date: [28, 37], qr: [80, 6], table: [6, 45], warning: [6, 139] },
  HALF_A4: { clinic: [8, 7], doctor: [8, 18], token: [8, 28], name: [36, 30], age: [36, 38], date: [36, 44], qr: [178, 7], table: [8, 55], warning: [8, 138] },
  ROLL80: { clinic: [5, 5], doctor: [5, 17], token: [5, 30], name: [5, 49], age: [5, 57], date: [5, 63], qr: [28, 73], table: [5, 104], warning: [5, 140] } };
/** Our starting places. For an own size they are taken from the paper that is most like it, and moved in proportion. */
export function startPlaces({ paper, own_w: w, own_h: h }) {
  if (paper !== 'OWN') return START[paper];
  const like = w > h * 1.15 && w >= 150 ? 'HALF_A4' : w >= 125 ? 'A5' : w >= 92 ? 'A6' : 'ROLL80', [a, b] = PAPERS[like], half = (v) => Math.round(v * 2) / 2;
  return Object.fromEntries(Object.entries(START[like]).map(([k, [x, y]]) => [k, [half(Math.min(x * w / a, w - 6)), half(Math.min(y * h / b, h - 6))]]));
}
export const startFields = (x) => Object.fromEntries(Object.entries(startPlaces(typeof x === 'string' ? { paper: x } : x)).map(([k, [a, b]]) => [k, { mode: 'print', x: a, y: b }]));

const S = (n) => `calc(var(--mm)*${n})`;
const GREEN = '#0F5A48';

function Table({ f, w, h, edge, bottom, color }) {
  const width = w - f.x - Math.max(edge, 2), height = Math.max(20, bottom - f.y - 2), rows = Math.max(3, Math.min(9, Math.floor((height - 8) / 13)));
  const small = width < 80, cell = small ? 9 : 12, line = `${S(0.3)} solid ${color}`;
  const own = uses('ta') ? ['காலை', 'மதியம்', 'இரவு', ''] : uses('te') ? ['ఉదయం', 'మధ్యాహ్నం', 'రాత్రి', ''] : null, head = ['Morn', 'Noon', 'Night', 'Qty'].map((b, i) => [own && own[i], b]);
  return html`<div style=${`width:${S(width)};height:${S(height)};border:${line};display:flex;flex-direction:column;color:${color};white-space:nowrap`}>
    <div style=${`display:flex;height:${S(8)};font-size:${S(small ? 2.2 : 2.7)};font-weight:600`}><span style=${`flex:1;padding:${S(2.4)}`}>Medicine</span>${head.map(([a, b]) => html`<span key=${b} style=${`width:${S(cell)};border-left:${line};text-align:center;padding-top:${S(own ? 0.8 : 2.4)};line-height:1.15`}>${own && html`<span style="display:block;font-size:.85em">${a}</span>`}${b}</span>`)}</div>
    ${Array.from({ length: rows }, (_, i) => html`<div key=${i} style=${`flex:1;display:flex;border-top:${line}`}><span style="flex:1"></span>${head.map(([, b]) => html`<span key=${b} style=${`width:${S(cell)};border-left:${line}`}></span>`)}</div>`)}</div>`;
}

/** d: data from the server. mm: css size of one millimetre. ghost: also show what is already printed on the clinic's pad. */
export function Paper({ d, mm = '1mm', ghost = false, pick, grab, on }) {
  const [w, h] = sizeOf(d.design), F = d.design.fields, edge = d.design.edge, k = (d.design.scale || 100) / 100, qr = d.design.qr_mm || 24, small = w < 125;
  const show = (k) => F[k] && (F[k].mode === 'print' || (ghost && F[k].mode === 'paper'));
  const G = d.look?.colour || GREEN;
  const color = (k, c) => (F[k].mode === 'paper' ? '#A9BDB4' : c);
  const bottom = show('warning') && F.warning.y > F.table.y ? F.warning.y : h - edge;
  const parts = {
    clinic: () => { const own = d.names?.ta || d.names?.te, logo = d.look?.logo; return html`<span style=${`display:flex;align-items:center;gap:${S(2.4)};color:${color('clinic', G)}`}>${logo && html`<img src=${logo} alt="" style=${`flex:none;height:${S(own ? 10.5 : 9)};max-width:${S(22)};object-fit:contain;opacity:${F.clinic.mode === 'paper' ? .4 : 1}`}/>`}<span style="display:block"><span style=${`display:block;font-size:${S(logo && d.clinic.length > 20 ? 4.8 : 6)};line-height:1;font-weight:700`}>${d.clinic}</span>${own && html`<span style=${`display:block;font-size:${S(2.9)};margin-top:${S(0.6)}`}>${own}</span>`}</span></span>`; },
    doctor: () => html`<span style=${`display:block;font-size:${S(3.2)};line-height:1.35;color:${color('doctor', '#10231F')}`}>${d.doctor}${d.reg && html`<br/>${'Reg. No. ' + d.reg}`}</span>`,
    token: () => html`<span style=${`display:block;min-width:${S((small ? 19 : 20) * k)};text-align:center;font-size:${S((small && w !== 80 ? (d.token.length > 3 ? 5.6 : 7) : d.token.length > 3 ? 7.4 : 10) * k)};line-height:${d.token.length > 3 ? 1.35 : 1};font-weight:700;padding:${S(2.2)} ${S(2.5)};border:${S(0.6)} solid ${color('token', '#10231F')};border-radius:${S(2)};color:${color('token', '#10231F')}`}>${d.token}</span>`,
    name: () => html`<span style=${`display:block;font-size:${S((d.name.length > 22 ? 4 : 5.4) * k)};line-height:1.2;font-weight:700;color:${color('name', '#10231F')}`}>${d.name}</span>`,
    age: () => html`<span style=${`display:block;line-height:1.4;font-size:${S(3.8 * k)};color:${color('age', '#10231F')}`}>${d.age}</span>`,
    date: () => html`<span style=${`display:block;line-height:1.4;font-size:${S(3.8 * k)};color:${color('date', '#10231F')}`}>${d.date}</span>`,
    qr: () => html`<span style=${`display:block;width:${S(qr)};height:${S(qr)};color:${color('qr', '#000')};opacity:${F.qr.mode === 'paper' ? .4 : 1}`} dangerouslySetInnerHTML=${{ __html: d.qr }}></span>`,
    table: () => html`<${Table} f=${F.table} w=${w} h=${h} edge=${edge} bottom=${bottom} color=${color('table', G)}/>`,
    warning: () => html`<span style=${`display:block;white-space:pre-wrap;width:${S(w - F.warning.x - Math.max(edge, 2))};font-size:${S(3)};line-height:1.3;color:${color('warning', '#10231F')}`}>${d.design.warning}</span>` };
  return html`<div class="paper" style=${`--mm:${mm};width:${S(w)};height:${S(h)};flex:none`}>
    ${pick && html`<span aria-hidden="true" style=${`position:absolute;inset:${S(edge)};border:1px dashed ${G};border-radius:3px;pointer-events:none`}></span>`}
    ${['table', 'clinic', 'doctor', 'token', 'name', 'age', 'date', 'qr', 'warning'].filter(show).map((k) => { const st = `left:${S(F[k].x)};top:${S(F[k].y)};` + (on === k ? `outline:2px solid ${G};outline-offset:3px;border-radius:2px;` : ''); return pick
      ? html`<button type="button" class="f" key=${k} data-f=${k} style=${st + 'cursor:grab;touch-action:none'} aria-label=${T(FIELDS.find((x) => x[0] === k)[1])} aria-pressed=${String(on === k)} onPointerDown=${(e) => grab(e, k)} onClick=${() => pick(k)}>${parts[k]()}</button>`
      : html`<span class="f" key=${k} style=${st}>${parts[k]()}</span>`; })}</div>`;
}

/** Sends one or more slips to the printer. */
export async function printSlips(list) {
  let box = document.getElementById('print');
  if (!box) { box = document.createElement('div'); box.id = 'print'; document.body.append(box); }
  let css = document.getElementById('print-size');
  if (!css) { css = document.createElement('style'); css.id = 'print-size'; document.head.append(css); }
  const [w, h] = sizeOf(list[0].design);
  css.textContent = `@media print{@page{size:${w}mm ${h}mm;margin:0}}`;
  render(html`${list.map((d, i) => html`<${Paper} key=${i} d=${d}/>`)}`, box);
  await document.fonts?.ready;
  await Promise.all([...box.querySelectorAll('img')].map((x) => x.decode().catch(() => {})));      // the clinic's logo
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  window.print();
}
