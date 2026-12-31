// The monthly bill of a clinic. Only on the All clinics page. The browser prints it, or saves it as a PDF.
import { html, useState, useEffect, Icon, Field, Modal, api, get, post, toast, oops, sure, rupees, Switch, BRAND } from './core.js';

/** One A4 page. mm is the size of a millimetre, 1mm on paper and smaller on the screen. */
function Sheet({ b, mm }) {
  const S = (n) => `calc(${n} * ${mm})`, P = b.pay;
  return html`<div class="paper" style=${`width:${S(210)};height:${S(297)};background:#fff;color:#13211C;position:relative;overflow:hidden;padding:${S(18)};font-size:${S(4.2)};line-height:1.45`}>
    <div style="display:flex;justify-content:space-between;align-items:flex-start"><img src="/static/img/logo.svg" alt=${BRAND} style=${`height:${S(13)};margin-left:${S(-1)}`}/><div style="text-align:right"><b style=${`display:block;font-weight:700;font-size:${S(8)};line-height:1.1`}>Bill ${b.number}</b>${b.made}</div></div>
    <div style=${`display:flex;justify-content:space-between;gap:${S(10)};margin-top:${S(20)}`}><div><span style="color:#53635D">For</span><b style=${`display:block;font-weight:600;font-size:${S(6)}`}>${b.clinic}</b>${b.area}</div><div style="text-align:right"><span style="color:#53635D">Time</span><b style=${`display:block;font-weight:600;font-size:${S(6)}`}>${b.period}</b></div></div>
    <table style=${`width:100%;border-collapse:collapse;margin-top:${S(14)};font-size:${S(4.8)}`}>${b.lines.map(([w, n]) => html`<tr key=${w}><td style=${`padding:${S(4.5)} 0;border-top:${S(0.3)} solid #C9D4CF`}>${w}</td><td style=${`padding:${S(4.5)} 0;border-top:${S(0.3)} solid #C9D4CF;text-align:right;font-variant-numeric:tabular-nums`}>${rupees(n)}</td></tr>`)}<tr><td style=${`padding:${S(5)} 0;border-top:${S(0.7)} solid #13211C;font-weight:700;font-size:${S(6)}`}>Total</td><td style=${`padding:${S(5)} 0;border-top:${S(0.7)} solid #13211C;font-weight:700;font-size:${S(6)};text-align:right;font-variant-numeric:tabular-nums`}>${rupees(b.total)}</td></tr></table>
    ${b.paid ? html`<p style=${`margin-top:${S(12)};display:inline-block;border:${S(0.7)} solid #075356;color:#075356;border-radius:${S(3)};padding:${S(3)} ${S(6)};font-weight:700;font-size:${S(6)}`}>Paid on ${b.paid}</p>` : b.qr && html`<div style=${`display:flex;gap:${S(9)};align-items:center;margin-top:${S(12)}`}><span style=${`width:${S(42)};height:${S(42)};flex:none`} dangerouslySetInnerHTML=${{ __html: b.qr }}></span><div><b style=${`display:block;font-weight:600;font-size:${S(5.4)}`}>Pay with any UPI app</b>${P.upi}${P.payee && html`<span style="display:block">${P.payee}</span>`}</div></div>`}
    <p style=${`position:absolute;left:${S(18)};right:${S(18)};bottom:${S(16)};border-top:${S(0.3)} solid #C9D4CF;padding-top:${S(4)};color:#53635D`}>${[P.payee, P.phone].filter(Boolean).join(', ')}${(P.payee || P.phone) && '. '}Thank you.</p></div>`;
}

async function print(b) {
  let box = document.getElementById('print'); if (!box) { box = document.createElement('div'); box.id = 'print'; document.body.append(box); }
  let css = document.getElementById('print-size'); if (!css) { css = document.createElement('style'); css.id = 'print-size'; document.head.append(css); }
  css.textContent = '@media print{@page{size:210mm 297mm;margin:0}}';
  const { render } = await import('./preact.js'), was = document.title;
  render(null, box); render(html`<${Sheet} b=${b} mm="1mm"/>`, box); await document.fonts?.ready; await Promise.all([...box.querySelectorAll('img')].map((x) => x.decode().catch(() => {})));
  document.title = `${BRAND} bill ${b.number} ${b.clinic}`.replace(/[^\w .-]/g, ''); window.print(); document.title = was;      // the name of the PDF
}

export function Bills({ c, load, kids = 0 }) {
  const [rows, setRows] = useState([]), [box, setBox] = useState(null), get2 = () => get(`/api/admin/clinics/${c.id}/bills`).then((r) => setRows(r.bills)).catch(oops);
  useEffect(() => { get2(); }, []);
  const open = rows.find((r) => r.id === box?.[1]);
  const paid = async (b) => { try { await post(`/api/admin/bills/${b.id}/paid`); toast('Marked as paid'); await get2(); load(); } catch (e) { oops(e); } };
  const drop = async (b) => { if (await sure(`Delete bill ${b.number}?`, 'Only bills that are not paid can be deleted.', 'Delete the bill', true)) { try { await api('DELETE', `/api/admin/bills/${b.id}`); setBox(null); get2(); } catch (e) { oops(e); } } };
  return html`<section class="card"><div class="hd"><h2>Bills</h2><span class="row"><button type="button" class="btn s" onClick=${() => setBox(['pay'])}>UPI ID</button><button type="button" class="btn w" onClick=${() => setBox(['new'])}><${Icon} n="plus"/>New bill</button></span></div>
    ${rows.map((b) => html`<button type="button" class="qr" key=${b.id} onClick=${() => setBox(['bill', b.id])}><span style="flex:1;min-width:0"><b style="display:block;font-weight:600">${b.period}</b><span class="mut sm">Bill ${b.number}, ${b.made}</span></span><b style="font-weight:600">${rupees(b.total)}</b><span class=${'chip ' + (b.paid ? 'g' : 'a')}>${b.paid ? 'Paid' : 'Not paid'}</span></button>`)}${!rows.length && html`<p class="mut">No bill yet. Save the price first, then press New bill.</p>`}
    ${box?.[0] === 'new' && html`<${New} c=${c} kids=${kids} close=${() => setBox(null)} done=${async (b) => { await get2(); setBox(['bill', b.id]); }}/>`}${box?.[0] === 'pay' && html`<${Pay} close=${() => setBox(null)} done=${() => { setBox(null); get2(); }}/>`}
    ${box?.[0] === 'bill' && open && html`<${Modal} title=${`Bill ${open.number}`} close=${() => setBox(null)} wide><div style="background:#DFE7E3;border-radius:12px;padding:14px;display:grid;place-items:center;overflow:hidden"><${Sheet} b=${open} mm=${innerWidth < 700 ? '1.15px' : '2.1px'}/></div>${!open.pay.upi && !open.paid && html`<p class="off" style="margin-top:12px;font-weight:500">Add your UPI ID, then the bill shows a QR to pay.</p>`}<div class="row" style="flex-wrap:wrap;margin-top:14px"><button type="button" class="btn" style="flex:1 1 200px" onClick=${() => print(open)}><${Icon} n="printer"/>Print or save as PDF</button>${!open.paid && html`<button type="button" class="btn w" style="flex:1 1 140px" onClick=${() => paid(open)}><${Icon} n="check"/>It is paid</button><button type="button" class="btn r" onClick=${() => drop(open)}>Delete</button>`}</div><//>`}</section>`;
}

function New({ c, kids, close, done }) {
  const d = new Date(), first = c.plan.paid_until ? new Date(new Date(c.plan.paid_until + 'T12:00').getTime() + 864e5) : d, at = first > d ? first : d, p = c.plan;
  const [f, set] = useState({ month: `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, '0')}`, year: false, setup: false, extra: '' }), up = (x) => set({ ...f, ...x }), [busy, setBusy] = useState(false);
  const make = async (e) => { e.preventDefault(); setBusy(true); try { await done(await post(`/api/admin/clinics/${c.id}/bills`, { month: f.month, months: f.year ? 12 : 1, pay_months: f.year ? 10 : null, setup: f.setup, extra_doctors: +f.extra || 0 })); } catch (x) { oops(x); setBusy(false); } };
  const n = f.year ? 10 : 1, total = ((p.monthly || 0) + kids * (p.extra_branch || 0)) * n + (+f.extra || 0) * (p.extra_doctor || 0) * n + (f.setup ? p.setup_fee || 0 : 0);
  return html`<${Modal} title="New bill" close=${close}><form class="stack" style="gap:14px" onSubmit=${make}><${Field} label="First month"><input class="in" type="month" required value=${f.month} onInput=${(e) => up({ month: e.target.value })}/><//><${Switch} on=${f.year} flip=${(year) => up({ year })} title="A whole year" note="They pay 10 months and get 12"/><${Switch} on=${f.setup} flip=${(setup) => up({ setup })} title="Add the setup price" note=${p.setup_fee ? `${rupees(p.setup_fee)}, only on the first bill` : 'Not decided yet'}/>${p.extra_doctor > 0 && html`<${Field} label="Extra doctors"><input class="in" inputmode="numeric" maxlength="2" value=${f.extra} onInput=${(e) => up({ extra: e.target.value.replace(/\D/g, '') })}/><//>`}${kids > 0 && html`<div class="line"><span>More branches</span><b style="font-weight:600">${kids}, ${p.extra_branch === null ? 'no price yet' : rupees(p.extra_branch * kids * n)}</b></div>`}<div class="line"><span>Total</span><b style="font-weight:700;font-size:20px">${rupees(total)}</b></div><button class="btn" style="min-height:56px" disabled=${busy || !total}>${p.monthly ? 'Make the bill' : 'Save the price first'}</button></form><//>`;
}

function Pay({ close, done }) {
  const [f, set] = useState(null);
  useEffect(() => { get('/api/admin/pay').then(set).catch(oops); }, []);
  if (!f) return null;
  const inp = (k, l, ph) => html`<${Field} label=${l}><input class="in" value=${f[k]} placeholder=${ph} autocapitalize="off" onInput=${(e) => set({ ...f, [k]: e.target.value })}/><//>`;
  const save = async (e) => { e.preventDefault(); try { await api('PUT', '/api/admin/pay', f); toast('Saved'); done(); } catch (x) { oops(x); } };
  return html`<${Modal} title="Who is paid?" close=${close}><form class="stack" style="gap:14px" onSubmit=${save}><p class="mut">Printed on every bill. The QR opens the UPI app with the right amount. Try it once with one rupee before you send a bill.</p>${inp('payee', 'Your name, as in the bank', 'Elijah Arasavilli')}${inp('upi', 'UPI ID', 'name@bank')}${inp('phone', 'Phone', '')}<button class="btn" style="min-height:56px">Save</button></form><//>`;
}
