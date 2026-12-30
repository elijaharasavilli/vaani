// Papers to print: one page for a doctor, one page for the staff, and the list for the day of installation.
// Only on the All clinics page. There is never a price on them.
import { html, useState, useEffect, Icon, Seg, Scene, Mark, get, oops, BRAND } from './core.js';

const A = '#075356', O = '#D95B28', INK = '#13211C', MUT = '#53635D', RULE = '#C9D4CF';

const LEAF = {
  en: { head: 'Your whole clinic, on one slip.', sub: 'No busy tone at booking time. No register. No lost papers.',
    rows: [['One missed call is enough', 'Or a WhatsApp message, or the poster at your door. The patient gets a token.'], ['The slip prints by itself', 'Name, age and token are already on it. On your own paper.'], ['The TV calls the patient', 'Token and name, aloud. Nobody has to stand up and ask.'],
      ['You write with your own pen', 'Nothing to type. The counter takes one photo of the slip.'], ['Old slips are open', 'On the next visit, before the patient sits down.'], ['Late people are fair', 'The next patient goes in, and the late one goes soon after.'], ['Works without internet', 'Slips still print and the TV still calls.'], ['Private for each doctor', 'Only you can open your page.']],
    ask: 'See it with your own clinic’s name', call: 'Call or send a WhatsApp message', note: 'Missed call, WhatsApp and poster booking start after we connect your number.' },
  te: { head: 'మీ మొత్తం క్లినిక్, ఒక్క స్లిప్‌లో.', sub: 'బుకింగ్ టైమ్‌లో బిజీ టోన్ లేదు. రిజిస్టర్ లేదు. పేపర్లు పోవు.',
    rows: [['ఒక్క మిస్డ్ కాల్ చాలు', 'లేదా వాట్సాప్ మెసేజ్, లేదా డోర్ దగ్గర పోస్టర్. పేషెంట్‌కు టోకెన్ వస్తుంది.'], ['స్లిప్ దానంతట అదే ప్రింట్ అవుతుంది', 'పేరు, వయసు, టోకెన్ ముందే ఉంటాయి. మీ సొంత పేపర్ మీద.'], ['టీవీ పేషెంట్‌ను పిలుస్తుంది', 'టోకెన్, పేరు గట్టిగా చెబుతుంది. ఎవరూ లేచి అడగక్కర్లేదు.'],
      ['మీ పెన్నుతోనే రాయండి', 'టైప్ చేయనక్కర్లేదు. కౌంటర్‌లో స్లిప్‌కు ఒక్క ఫోటో తీస్తారు.'], ['పాత స్లిప్పులు సిద్ధం', 'మళ్లీ వచ్చినప్పుడు, పేషెంట్ కూర్చునేలోపే.'], ['లేట్ అయినా న్యాయమే', 'తర్వాతి పేషెంట్ వెళ్తారు. లేటైన వారు ఆ వెంటనే వెళ్తారు.'], ['ఇంటర్నెట్ లేకపోయినా పని', 'స్లిప్పులు ప్రింట్ అవుతాయి. టీవీ పిలుస్తూనే ఉంటుంది.'], ['ప్రతి డాక్టర్‌కు ప్రైవేట్ పేజీ', 'కౌంటర్ వాళ్లు, ఓనర్ మీ పేజీని తెరవలేరు.']],
    ask: 'మీ క్లినిక్ పేరుతోనే చూడండి', call: 'కాల్ చేయండి లేదా వాట్సాప్ పంపండి', note: 'మిస్డ్ కాల్, వాట్సాప్, పోస్టర్ బుకింగ్ మీ నంబర్ కనెక్ట్ చేశాక మొదలవుతాయి.' },
};

const STAFF = {
  en: { head: 'At the counter', sub: 'Keep this page near the laptop.', rows: [
    ['Before patients come', 'Press your name and type your PIN. Print a test slip. Switch on the TV.'],
    ['The doctor comes', 'Press “Doctor arrived”. The first patient who is here goes in.'],
    ['A patient with a token', 'Press “Scan QR”, or find the name and press “Print slip”.'],
    ['A patient without a token', 'Press “Walk in”. Write name, age and phone. Press “Give token and print”.'],
    ['The next patient', 'Press “Next”. The TV calls the token and the name.'],
    ['Nobody comes when called', 'Press “Call again”. Still nobody? Press “Not here”.'],
    ['Somebody is late', 'Print the slip as always. The app finds the right place in the queue.'],
    ['After the doctor', 'Take one photo of the slip while the paper is still here.'],
    ['Someone wants a call back', 'Open “Calls”, call, then press “Done”.'],
    ['The internet stops', 'Go on working. Do not close the page. Everything is saved when it is back.']],
    pin: 'Never tell your PIN to anybody. Pressed something wrong? Press “Undo”.', help: 'Help' },
  te: { head: 'కౌంటర్ దగ్గర', sub: 'ఈ పేజీని ల్యాప్‌టాప్ దగ్గర ఉంచండి.', rows: [
    ['పేషెంట్లు వచ్చేముందు', 'మీ పేరు నొక్కి PIN టైప్ చేయండి. ఒక టెస్ట్ స్లిప్ ప్రింట్ చేయండి. టీవీ ఆన్ చేయండి.'],
    ['డాక్టర్ వచ్చినప్పుడు', '“Doctor arrived” నొక్కండి. వచ్చినవారిలో మొదటి పేషెంట్ లోపలికి వెళ్తారు.'],
    ['టోకెన్ ఉన్న పేషెంట్', '“Scan QR” నొక్కండి, లేదా పేరు వెతికి “Print slip” నొక్కండి.'],
    ['టోకెన్ లేని పేషెంట్', '“Walk in” నొక్కండి. పేరు, వయసు, ఫోన్ రాసి “Give token and print” నొక్కండి.'],
    ['తర్వాతి పేషెంట్', '“Next” నొక్కండి. టీవీ టోకెన్, పేరు పిలుస్తుంది.'],
    ['పిలిచినా రాకపోతే', '“Call again” నొక్కండి. అప్పటికీ రాకపోతే “Not here” నొక్కండి.'],
    ['ఎవరైనా లేట్‌గా వస్తే', 'ఎప్పటిలాగే స్లిప్ ప్రింట్ చేయండి. క్యూలో సరైన చోటు యాప్ చూసుకుంటుంది.'],
    ['డాక్టర్ చూశాక', 'స్లిప్ ఇక్కడ ఉండగానే ఒక ఫోటో తీయండి.'],
    ['తిరిగి కాల్ చేయమంటే', '“Calls” తెరిచి, కాల్ చేసి, “Done” నొక్కండి.'],
    ['ఇంటర్నెట్ ఆగిపోతే', 'పని కొనసాగించండి. పేజీ మూసేయకండి. ఇంటర్నెట్ వచ్చాక అన్నీ సేవ్ అవుతాయి.']],
    pin: 'మీ PIN ఎవరికీ చెప్పకండి. తప్పు నొక్కారా? “Undo” నొక్కండి.', help: 'సహాయం' },
};

const DAY = [
  ['Ask for before the day', ['Photo of the doctor’s slip, and one empty slip', 'Logo, if they have one', 'Names of the doctors, room and registration number', 'Days and timings, and when booking opens', 'Paper size and printer name', 'Who sits at the counter in the evening']],
  ['Set up', ['Clinic added, plan chosen', 'Slip looks like the doctor’s own slip', 'Test slip printed on the real paper, nothing is cut', 'TV connected, voice heard from the last chair', 'Doctor’s own PIN typed by the doctor', 'Phone camera takes a clear photo of a slip', 'Clinic login written down for the owner only']],
  ['Teach (20 minutes)', ['Practice mode: ten patients from start to end', 'Late patient, not here, call again', 'Wi-Fi switched off for two minutes, then on again', 'Staff page is near the laptop']],
  ['First evening', ['I sit at the counter until the last patient', 'Every slip has a photo', 'What was slow is written below']],
  ['Day 3', ['Asked the doctor and the counter: what should change?', 'Changes done and shown', 'They want to go on: first bill']],
];

/** A4. mm is the size of a millimetre: 1mm on paper, smaller on the screen. */
const Page = ({ mm, children }) => html`<div class="paper" style=${`width:calc(210 * ${mm});height:calc(297 * ${mm});background:#fff;color:${INK};position:relative;overflow:hidden;line-height:1.35`}>${children}</div>`;

function Leaflet({ l, d, mm }) {
  const S = (n) => `calc(${n} * ${mm})`, t = LEAF[l], te = l === 'te';
  return html`<${Page} mm=${mm}><div style=${`background:${A};color:#fff;height:${S(118)};padding:${S(13)} ${S(15)} 0`}><img src="/static/img/logo-light.svg" alt=${BRAND} style=${`height:${S(13)};display:block`}/><h1 style=${`font-size:${S(te ? 11.5 : 12.4)};line-height:1.12;white-space:nowrap;font-weight:700;margin:${S(8)} 0 0;letter-spacing:-.01em;max-width:none`}>${t.head}</h1><p style=${`font-size:${S(te ? 4.6 : 5.2)};margin-top:${S(3)};color:#D3E6E2`}>${t.sub}</p></div>
    <div style=${`position:absolute;left:${S(22)};width:${S(166)};top:${S(57)}`}><${Scene} name="YOUR CLINIC"/></div>
    <div style=${`display:grid;grid-template-columns:1fr 1fr;column-gap:${S(11)};row-gap:${S(te ? 3.4 : 2.6)};padding:${S(te ? 41 : 37)} ${S(15)} 0`}>${t.rows.map(([a, b]) => html`<div key=${a} style=${`border-top:${S(0.4)} solid ${RULE};padding-top:${S(2.4)}`}><b style=${`display:block;font-weight:700;font-size:${S(te ? 4.5 : 4.7)};line-height:1.25`}>${a}</b><span style=${`font-size:${S(te ? 3.6 : 3.7)};color:${MUT};line-height:1.35;display:block;margin-top:${S(0.8)}`}>${b}</span></div>`)}</div>
    <div style=${`position:absolute;left:${S(15)};right:${S(15)};bottom:${S(17)};background:#F1F5F3;border-radius:${S(4)};padding:${S(6)};display:flex;align-items:center;gap:${S(7)}`}>${d.qr && html`<span style=${`width:${S(27)};height:${S(27)};flex:none`} dangerouslySetInnerHTML=${{ __html: d.qr }}></span>`}<div><b style=${`display:block;font-weight:700;font-size:${S(te ? 5.6 : 6.4)};color:${A};line-height:1.2`}>${t.ask}</b><span style=${`display:block;font-size:${S(4)};margin-top:${S(1.6)}`}>${t.call}</span><b style=${`display:block;font-weight:700;font-size:${S(6.4)};margin-top:${S(0.8)}`}>${d.phone || d.email}</b></div></div>
    <p style=${`position:absolute;left:${S(15)};right:${S(15)};bottom:${S(8)};font-size:${S(3.2)};color:${MUT}`}>${t.note}</p><//>`;
}

function Staff({ l, c, d, mm }) {
  const S = (n) => `calc(${n} * ${mm})`, t = STAFF[l], te = l === 'te';
  return html`<${Page} mm=${mm}><div style=${`padding:${S(14)} ${S(15)} 0;display:flex;justify-content:space-between;align-items:flex-start;gap:${S(8)}`}><div><b style=${`font-weight:600;font-size:${S(5)};color:${c?.look?.colour || A}`}>${c?.name || 'Clinic'}</b><h1 style=${`font-size:${S(12)};line-height:1.1;font-weight:700;margin:${S(1.5)} 0 0`}>${t.head}</h1><p style=${`font-size:${S(4.4)};color:${MUT};margin-top:${S(1.5)}`}>${t.sub}</p></div><img src="/static/img/logo.svg" alt=${BRAND} style=${`height:${S(9)}`}/></div>
    <div style=${`padding:${S(6)} ${S(15)} 0`}>${t.rows.map(([a, b]) => html`<div key=${a} style=${`display:grid;grid-template-columns:${S(56)} 1fr;gap:${S(6)};border-top:${S(0.4)} solid ${RULE};padding:${S(te ? 3.5 : 3.9)} 0`}><b style=${`font-weight:700;font-size:${S(te ? 4.4 : 4.8)};line-height:1.3`}>${a}</b><span style=${`font-size:${S(te ? 4.3 : 4.8)};line-height:1.42`}>${b}</span></div>`)}</div>
    <div style=${`position:absolute;left:${S(15)};right:${S(15)};bottom:${S(13)};background:#F1F5F3;border-radius:${S(4)};padding:${S(5)} ${S(6)};display:flex;justify-content:space-between;gap:${S(8)};align-items:center;font-size:${S(4.3)}`}><span>${t.pin}</span>${d.phone && html`<span style="text-align:right;white-space:nowrap;flex:none">${t.help}<b style=${`display:block;font-weight:700;font-size:${S(5.4)}`}>${d.phone}</b></span>`}</div><//>`;
}

function Checklist({ c, mm }) {
  const S = (n) => `calc(${n} * ${mm})`;
  return html`<${Page} mm=${mm}><div style=${`padding:${S(13)} ${S(15)} 0;display:flex;justify-content:space-between;align-items:flex-start`}><div><h1 style=${`font-size:${S(11)};line-height:1.1;font-weight:700;margin:0`}>Day of installation</h1><p style=${`font-size:${S(4.4)};color:${MUT};margin-top:${S(1.5)}`}>${c?.name || 'Clinic'}${c?.area ? `, ${c.area}` : ''}</p></div><img src="/static/img/logo.svg" alt=${BRAND} style=${`height:${S(9)}`}/></div>
    <div style=${`padding:${S(5)} ${S(15)} 0`}>${DAY.map(([h, rows]) => html`<section key=${h} style=${`border-top:${S(0.4)} solid ${RULE};padding:${S(2.8)} 0 ${S(3)}`}><h2 style=${`font-size:${S(5)};font-weight:700;margin:0 0 ${S(1.6)};color:${A}`}>${h}</h2><div style=${`display:grid;grid-template-columns:1fr 1fr;column-gap:${S(8)};row-gap:${S(2)}`}>${rows.map((r) => html`<span key=${r} style=${`display:flex;gap:${S(2.6)};font-size:${S(3.9)};line-height:1.35`}><i style=${`width:${S(4)};height:${S(4)};border:${S(0.4)} solid ${INK};border-radius:${S(0.8)};flex:none;margin-top:${S(0.6)}`}></i>${r}</span>`)}</div></section>`)}</div>
    <div style=${`position:absolute;left:${S(15)};right:${S(15)};bottom:${S(14)}`}><b style=${`font-weight:700;font-size:${S(4.4)}`}>What was slow, and what to change</b>${[0, 1, 2].map((i) => html`<div key=${i} style=${`border-bottom:${S(0.3)} solid ${RULE};height:${S(9)}`}></div>`)}</div><//>`;
}

async function print(page, name) {
  let box = document.getElementById('print'); if (!box) { box = document.createElement('div'); box.id = 'print'; document.body.append(box); }
  let css = document.getElementById('print-size'); if (!css) { css = document.createElement('style'); css.id = 'print-size'; document.head.append(css); }
  css.textContent = '@media print{@page{size:210mm 297mm;margin:0}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}}';
  const { render } = await import('./preact.js'), was = document.title;
  render(null, box); render(page('1mm'), box); await document.fonts?.ready; await Promise.all([...box.querySelectorAll('img')].map((x) => x.decode().catch(() => {})));
  document.title = `${BRAND} ${name}`.replace(/[^\w .-]/g, ''); window.print(); document.title = was;
}

export function Papers({ clinics }) {
  const [d, setD] = useState(null), [l, setL] = useState('en'), [id, setId] = useState(clinics[0]?.id || 0), c = clinics.find((x) => x.id === +id), mm = innerWidth < 700 ? '1.28px' : '1.5px';
  useEffect(() => { get('/api/admin/papers').then(setD).catch(oops); }, []);
  if (!d) return null;
  const card = (title, note, name, page) => html`<section class="card" style="display:grid;gap:12px;align-content:start"><div><h2>${title}</h2><p class="mut">${note}</p></div><div style="background:#DFE7E3;border-radius:12px;padding:12px;display:grid;place-items:center;overflow:hidden">${page(mm)}</div><button type="button" class="btn w" onClick=${() => print(page, name)}><${Icon} n="printer"/>Print or save as PDF</button></section>`;
  return html`<header class="top"><h1>Papers</h1><span class="sp"></span><${Seg} value=${l} pick=${setL} rows=${[['en', 'English'], ['te', 'తెలుగు']]}/></header>
    ${clinics.length > 1 && html`<label class="row" style="gap:10px;flex-wrap:wrap"><span>Clinic on the staff page and the list</span><select class="in" style="width:auto;min-width:220px" value=${id} onChange=${(e) => setId(e.target.value)}>${clinics.map((x) => html`<option key=${x.id} value=${x.id}>${x.name}</option>`)}</select></label>`}
    ${!d.phone && html`<p class="off">Your phone number is not set, so the papers show only the email. Write it into phone.txt, or APP_PHONE on the server.</p>`}
    <div style="display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr))">
      ${card('For the doctor', 'Leave it on the table after the demo.', `for doctors ${l}`, (m) => html`<${Leaflet} l=${l} d=${d} mm=${m}/>`)}
      ${card('For the counter', 'With the clinic’s own name.', `counter ${c?.name || ''} ${l}`, (m) => html`<${Staff} l=${l} c=${c} d=${d} mm=${m}/>`)}
      ${card('For you', 'The day of installation, in English.', `installation ${c?.name || ''}`, (m) => html`<${Checklist} c=${c} mm=${m}/>`)}</div>`;
}
