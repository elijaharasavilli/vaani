// The waiting room's voice. It uses the voices of the computer or TV that it runs on.
export const VOICE = { en: 'en-IN', ta: 'ta-IN', te: 'te-IN' }, SPEED = { slow: 0.75, normal: 0.9 };
// "en" must be the same as TV_WORDS in settings.py. A clinic can change every sentence.
export const WORDS = {
  en: { call: 'Token {token}, {name}. Please go to room {room}.', noroom: 'Token {token}, {name}. Please go in.', again: 'Calling again.', ready: 'Next is token {token}, {name}. Please be ready.' },
  ta: { call: 'டோக்கன் {token}, {name}, அறை {room}க்கு வாருங்கள்.', noroom: 'டோக்கன் {token}, {name}, உள்ளே வாருங்கள்.', again: 'மீண்டும் அழைக்கிறோம்.', ready: 'அடுத்து டோக்கன் {token}, {name}. தயாராக இருங்கள்.' },
  te: { call: 'టోకెన్ {token}, {name}, గది {room}కు రండి.', noroom: 'టోకెన్ {token}, {name}, లోపలికి రండి.', again: 'మళ్లీ పిలుస్తున్నాం.', ready: 'తర్వాత టోకెన్ {token}, {name}. సిద్ధంగా ఉండండి.' } };
/** Fills a sentence. What is empty, for example the name when names are off, leaves no strange comma behind. */
export const fill = (text, v) => text.replace(/\{(\w+)\}/g, (_, k) => v[k] || '').replace(/\s+/g, ' ').replace(/ ([,.!?])/g, '$1').replace(/,+([,.!?])/g, '$1').replace(/^[\s,.]+/, '').trim();
const blanks = (p, r) => ({ token: `${p.letter} ${p.number}`.trim(), name: p.say, room: r.room, doctor: r.say });
export function sentences(tv, r, again) {
  const w = { ...(WORDS[tv.lang] || WORDS.en), ...tv.words }, first = fill(r.room ? w.call : w.noroom, blanks(r.current, r));
  return { text: again ? `${w.again} ${first}` : first, then: !again && tv.ready && r.next[0] ? fill(w.ready, blanks(r.next[0], r)) : '' };
}

let audio;
export function wake() { audio ||= new AudioContext(); audio.resume?.(); voices(); }
/** Two soft notes, made by the browser, so there is always a sound even without a voice. */
export function chime() {
  if (!audio) return Promise.resolve();
  [[880, 0], [660, 0.22]].forEach(([f, at]) => { const o = audio.createOscillator(), g = audio.createGain(), t = audio.currentTime + at; o.frequency.value = f; o.connect(g); g.connect(audio.destination); g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.35, t + 0.02); g.gain.exponentialRampToValueAtTime(0.001, t + 0.7); o.start(t); o.stop(t + 0.75); });
  return new Promise((r) => setTimeout(r, 850));
}

const synth = () => window.speechSynthesis;
/** Chrome gives an empty list at first and fills it a moment later, so wait for it. */
export async function voices() {
  for (let i = 0; synth() && i < 15; i += 1) { const all = synth().getVoices(); if (all.length) return all; await new Promise((r) => setTimeout(r, 200)); }
  return [];
}
/** Best first: the Indian voice, then British, then any other. A voice from the internet only while there is internet. */
export function ranked(all, l, online = navigator.onLine) {
  const tag = (v) => v.lang.replace('_', '-').toLowerCase(), points = (v) => (tag(v) === VOICE[l].toLowerCase() ? 0 : tag(v) === 'en-gb' ? 10 : 20) + (/natural/i.test(v.name) ? 0 : v.localService ? 1 : 2);
  return all.filter((v) => tag(v).split('-')[0] === l && (v.localService || online)).sort((a, b) => points(a) - points(b));
}

let keep; // Chrome forgets a sentence in the middle when nothing holds on to it
const once = (text, v, speed) => new Promise((done) => {
  const u = keep = new SpeechSynthesisUtterance(text); let over = false, t;
  const end = (ok) => { if (over) return; over = true; clearTimeout(t); if (!ok) synth().cancel(); done(ok); };
  u.voice = v; u.lang = v.lang; u.rate = SPEED[speed] || SPEED.normal;
  u.onstart = () => { clearTimeout(t); t = setTimeout(() => end(true), 20000); }; u.onend = () => end(true); u.onerror = () => end(false);
  t = setTimeout(() => end(false), 5000); synth().resume(); synth().speak(u);
});
/** Says it and gives back the name of the voice, or null when this device could not say it. A broken voice is skipped. */
export async function speak(text, l = 'en', speed = 'normal', online = navigator.onLine) {
  const all = ranked(await voices(), l, online), here = all.find((v) => v.localService); // one voice of this computer is always tried
  for (const v of new Set([...all.slice(0, 2), here].filter(Boolean))) if (await once(text, v, speed)) return v.name;
  return null;
}
/** The whole call: two notes, the sentence as often as the clinic wants, then who is next. */
export async function call(text, { lang = 'en', times = 2, speed = 'normal', voice = true, then = '', online = navigator.onLine } = {}) {
  await chime(); let by = null;
  for (let i = 0; voice && i < times; i += 1) { if (i) await new Promise((r) => setTimeout(r, 600)); by = await speak(text, lang, speed, online); if (!by) break; }
  if (by && then) { await new Promise((r) => setTimeout(r, 900)); await speak(then, lang, speed, online); }
  return by;
}
