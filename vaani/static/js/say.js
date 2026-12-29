// The waiting room's voice. It uses the voices of the computer or TV that it runs on.
export const VOICE = { en: 'en-IN', ta: 'ta-IN', te: 'te-IN' }, SPEED = { slow: 0.75, normal: 0.9 };
const SAY = { en: (t, n, r) => `Token ${t}${n ? ', ' + n : ''}. ${r ? 'Please go to room ' + r : 'Please go in'}.`, ta: (t, n, r) => `டோக்கன் ${t}${n ? ', ' + n : ''}${r ? ', அறை ' + r + 'க்கு வாருங்கள்' : ', உள்ளே வாருங்கள்'}.`, te: (t, n, r) => `టోకెన్ ${t}${n ? ', ' + n : ''}${r ? ', గది ' + r + 'కు రండి' : ', లోపలికి రండి'}.` };
export const sentence = (l, token, name, room) => (SAY[l] || SAY.en)(token, name, room);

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
export async function speak(text, l = 'en', speed = 'normal') {
  for (const v of ranked(await voices(), l).slice(0, 3)) if (await once(text, v, speed)) return v.name;
  return null;
}
/** The whole call: two notes, then the sentence as often as the clinic wants. */
export async function call(text, { lang = 'en', times = 2, speed = 'normal', voice = true } = {}) {
  await chime(); let by = null;
  for (let i = 0; voice && i < times; i += 1) { if (i) await new Promise((r) => setTimeout(r, 600)); by = await speak(text, lang, speed); if (!by) break; }
  return by;
}
