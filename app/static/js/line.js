// The queue without internet. The same rules as app/line.py and service.py, played on the counter's own copy of today.
const LATE = 'late', SPARE = 900;

const early = (a, b) => (a.arrived < b.arrived ? -1 : a.arrived > b.arrived ? 1 : a.number - b.number);
/** Who goes in, in order. Somebody who cannot wait long goes in after `soon` others, and never later than without it. */
export function order(waiting, lastLane = 'ontime', rule = 'alternate') {
  const line = turns(waiting, lastLane, rule), soon = waiting.filter((w) => w.soon !== null && w.soon !== undefined && !w.urgent).sort((a, b) => a.soon - b.soon || early(a, b));
  if (!soon.length) return line;
  const out = [];
  while (line.length) {
    const pick = line[0].urgent ? line[0] : soon.find((w) => w.soon <= out.length) || line[0];
    line.splice(line.indexOf(pick), 1); if (soon.includes(pick)) soon.splice(soon.indexOf(pick), 1);
    out.push(pick);
  }
  return out;
}

/** The order without anybody who cannot wait long. A late person lets `owed` others go first, then late and on time people take turns. */
function turns(waiting, lastLane, rule) {
  const urgent = waiting.filter((w) => w.urgent).sort(early), late = waiting.filter((w) => !w.urgent && w.lane === LATE).sort(early), ontime = waiting.filter((w) => !w.urgent && w.lane !== LATE).sort((a, b) => a.number - b.number);
  if (rule === 'next') return [...urgent, ...late, ...ontime];
  if (rule === 'end') return [...urgent, ...ontime, ...late];
  const out = [...urgent]; let turnLate = lastLane !== LATE, gone = 0;
  while (late.length || ontime.length) {
    const due = late.find((w) => (w.owed || 0) <= gone);
    if (late.length && (!ontime.length || (turnLate && due))) { const pick = due || late[0]; late.splice(late.indexOf(pick), 1); out.push(pick); turnLate = false; } else { out.push(ontime.shift()); turnLate = true; }
    gone += 1;
  }
  return out;
}

const calls = (vs) => vs.reduce((n, v) => n + (v.calls || 0), 0);
export const inside = (vs, doctor) => vs.find((v) => v.doctor === doctor && v.state === 'inside');
export function lineOf(data, doctor) {
  const mine = data.visits.filter((v) => v.doctor === doctor), total = calls(mine);
  const seen = mine.filter((v) => v.called_at && !v.urgent && v.state !== 'waiting').sort((a, b) => (a.called_at < b.called_at ? 1 : -1))[0];
  const by = new Map(mine.filter((v) => v.state === 'waiting').map((v) => [v.code, v]));
  return order([...by.values()].map((v) => ({ code: v.code, number: v.number, arrived: v.arrived_at || '', lane: v.lane, urgent: v.urgent, owed: Math.max(0, (v.due || 0) - total), soon: v.soon_at === null || v.soon_at === undefined ? null : Math.max(0, v.soon_at - total) })), seen ? seen.lane : 'ontime', data.late_rule).map((w) => by.get(w.code));
}

/** After how many calls somebody goes in who cannot wait long: a few others, then one, then a few others again. */
const soonAt = (mine, after) => Math.max(calls(mine) + after, ...mine.filter((v) => v.state === 'waiting' && !v.urgent && v.soon_at !== null && v.soon_at !== undefined).map((v) => v.soon_at + after + 1));
const alone = (data, v) => data.senior?.auto && v.age !== null && v.age !== undefined && v.age !== '' && +v.age >= data.senior.age;

/** Plays what happened without internet, in time order, on a copy of the last data from the server. Nothing in `data` is changed. */
export function play(data, { arrived = [], walks = [], steps = [], again = {} }) {
  const visits = data.visits.map((v) => ({ ...v })), doctors = data.doctors.map((d) => ({ ...d, again: (d.again || 0) + (again[d.id] || 0) }));
  const find = (code) => code && visits.find((v) => v.code === code), after = data.late_after ?? 1;
  const events = [...arrived.map((x) => ({ at: x.at, arrive: x.id })), ...walks.map((x) => ({ at: x.arrived_at, walk: x })), ...steps.map((x) => ({ at: x.at, step: x }))]
    .sort((a, b) => (a.at < b.at ? -1 : a.at > b.at ? 1 : !!a.step - !!b.step));
  for (const e of events) {
    if (e.walk) { if (!find(e.walk.code)) visits.push({ ...e.walk, soon_at: alone(data, e.walk) ? soonAt(visits.filter((x) => x.doctor === e.walk.doctor), data.senior.after) : null }); continue; }
    if (e.arrive !== undefined) {
      const v = visits.find((x) => x.id === e.arrive); if (!v || !['booked', 'missed'].includes(v.state)) continue;
      const mine = visits.filter((x) => x.doctor === v.doctor), top = Math.max(0, ...mine.filter((x) => (x.called_at || x.misses) && x.number <= SPARE).map((x) => x.number));
      v.lane = v.misses || v.number < top ? LATE : 'ontime'; v.due = v.lane === LATE ? calls(mine) + after : 0;
      v.soon_at = alone(data, v) ? soonAt(mine, data.senior.after) : null;
      Object.assign(v, { state: 'waiting', offline: true, arrived_at: e.at, arrived: '' }); continue;
    }
    const { step } = e, d = doctors.find((x) => x.id === step.doctor), out = find(step.out), into = find(step.into), cur = inside(visits, step.doctor);
    if (out && cur === out) {
      if (step.missing) {
        Object.assign(out, { misses: (out.misses || 0) + 1, calls: Math.max(0, (out.calls || 0) - 1), called_at: null, lane: LATE, urgent: false, soon_at: null, local: true });
        if (out.misses > 1) Object.assign(out, { state: 'booked', arrived_at: null });
        else Object.assign(out, { state: 'waiting', arrived_at: e.at, due: calls(visits.filter((x) => x.doctor === step.doctor)) + 1 + Math.max(1, after) });
      } else Object.assign(out, { state: 'counter', local: true });
    }
    if (d) { d.here = d.here || ' '; d.back = null; }
    if (into && into.state === 'waiting' && !inside(visits, step.doctor)) Object.assign(into, { state: 'inside', called_at: e.at, calls: (into.calls || 0) + 1, due: 0, inside_minutes: 0, local: true });
  }
  const next = { ...data, visits, doctors };
  for (const d of doctors) lineOf(next, d.id).forEach((v, i) => { v.place = i; v.about = ''; });
  return next;
}

/** The next step at the counter: the one who is inside leaves, or was not there, and the first one of the line goes in. */
export function nextStep(data, doctor, at, missing = false) {
  const out = inside(data.visits, doctor)?.code || null, then = play(data, { steps: [{ doctor, out, into: null, at, missing }] });
  return { doctor, out, into: lineOf(then, doctor).find((v) => v.code !== out)?.code || null, at, missing };
}

/** The same shape as /api/tv, for the TV window on this computer. */
export function tvData(data) {
  const names = data.features.say_names, plain = (n) => (/[^\u0000-\u024F]/.test(n) ? '' : n);
  const show = (v, d) => ({ id: v.id, token: v.token, number: v.number, letter: d.letter, name: names ? v.name : null, say: names ? v.say ?? plain(v.name) : null, slow: !!v.senior || (v.soon_at ?? null) !== null });
  return { now: data.now, tv: data.tv, say_names: names, rooms: data.doctors.filter((d) => d.session && !d.leave).map((d) => {
    const cur = inside(data.visits, d.id), line = lineOf(data, d.id);
    if (!cur && !line.length && !d.running) return null;
    return { id: d.id, doctor: d.name, say: d.name.replace(/^Dr\./, 'Doctor').replace(/\./g, ' '), room: d.room, current: cur ? show(cur, d) : null, called: cur?.called_at || null, again: d.again || 0, late: cur || d.here ? 0 : d.late || 0, back: cur ? null : d.back, next: line.slice(0, 4).map((v) => show(v, d)) };
  }).filter(Boolean) };
}
