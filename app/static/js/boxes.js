// The next visit boxes on the slip: how they are printed, and how a photo of them is read. Everything happens in this browser,
// no picture goes to another service. A person always says yes to what was read.

/** Millimetres inside the block. Five black squares: four corners, and one more that shows which side is up. */
export const BLOCK = { w: 84, h: 17, mark: 2.6, marks: [[0, 0], [4.5, 0], [81.4, 0], [0, 14.4], [81.4, 14.4]], tick: 5.5, ticks: [[4, 6.6], [18, 6.6], [32, 6.6], [46, 6.6]], digit: [5.6, 7], digits: [[63.6, 5.8], [69.8, 5.8]] };

const NET = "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", SCALE = [0.009549, 0.013566, 0.004364, 0.003223];
let net;
function weights() {
  if (net) return net;
  const b = Int8Array.from(atob(NET), (c) => c.charCodeAt(0)), out = [], size = [64 * 40, 40 * 10, 40, 10]; let at = 0;
  size.forEach((n, i) => { out.push(Float32Array.from(b.subarray(at, at + n), (x) => x * SCALE[i])); at += n; });
  return (net = out);
}
/** 64 numbers in, [digit, how sure 0 to 1] out. */
function digit(v) {
  const [A, B, a, b] = weights(), h = a.map((x, j) => { let t = x; for (let i = 0; i < 64; i += 1) t += v[i] * A[i * 40 + j]; return Math.max(0, t); });
  const o = [...b].map((x, k) => { let t = x; for (let j = 0; j < 40; j += 1) t += h[j] * B[j * 10 + k]; return t; }), top = Math.max(...o), e = o.map((x) => Math.exp(x - top)), sum = e.reduce((x, y) => x + y, 0);
  return [o.indexOf(top), 1 / sum];
}

/** Ink is what is clearly darker than the paper around it, so a shadow over half the slip does no harm. */
function ink(rgba, w, h) {
  const g = new Uint8Array(w * h), sum = new Float64Array((w + 1) * (h + 1)), dark = new Uint8Array(w * h), r = Math.max(8, Math.round(Math.max(w, h) / 36));
  for (let i = 0, p = 0; i < g.length; i += 1, p += 4) g[i] = Math.min(rgba[p], rgba[p + 1], rgba[p + 2]);      // blue ink is dark in the red part
  for (let y = 0; y < h; y += 1) { let row = 0; for (let x = 0; x < w; x += 1) { row += g[y * w + x]; sum[(y + 1) * (w + 1) + x + 1] = sum[y * (w + 1) + x + 1] + row; } }
  for (let y = 0; y < h; y += 1) {
    const a = Math.max(0, y - r) * (w + 1), b = Math.min(h, y + r + 1) * (w + 1), n = b / (w + 1) - a / (w + 1);
    for (let x = 0; x < w; x += 1) { const l = Math.max(0, x - r), m = Math.min(w, x + r + 1); if (g[y * w + x] * n * (m - l) < (sum[b + m] - sum[a + m] - sum[b + l] + sum[a + l]) * 0.78) dark[y * w + x] = 1; }
  }
  return dark;
}

/** Solid black squares, in any direction. */
function squares(dark, w, h) {
  const seen = new Uint8Array(w * h), stack = new Int32Array(w * h), out = [], most = (Math.max(w, h) / 14) ** 2;
  for (let s = 0; s < seen.length; s += 1) {
    if (!dark[s] || seen[s]) continue;
    let n = 0, top = 0, sx = 0, sy = 0, xx = 0, yy = 0; stack[top++] = s; seen[s] = 1;
    while (top) {
      const p = stack[--top], x = p % w, y = (p - x) / w; n += 1; sx += x; sy += y; xx += x * x; yy += y * y;
      if (x && dark[p - 1] && !seen[p - 1]) { seen[p - 1] = 1; stack[top++] = p - 1; }
      if (x < w - 1 && dark[p + 1] && !seen[p + 1]) { seen[p + 1] = 1; stack[top++] = p + 1; }
      if (y && dark[p - w] && !seen[p - w]) { seen[p - w] = 1; stack[top++] = p - w; }
      if (y < h - 1 && dark[p + w] && !seen[p + w]) { seen[p + w] = 1; stack[top++] = p + w; }
    }
    if (n < 30 || n > most) continue;
    const x = sx / n, y = sy / n, spread = (xx / n - x * x + yy / n - y * y) / n;       // a full square has 1/6, a letter much more
    if (spread < 0.21) out.push({ x, y, s: Math.sqrt(n) });
  }
  return out;
}

const near = (list, x, y, r) => list.reduce((b, q) => { const d = Math.hypot(q.x - x, q.y - y); return d < r && (!b || d < b.d) ? { q, d } : b; }, null)?.q;

/** From millimetres in the block to pixels in the photo, from four points. */
function mapping(mm, px) {
  const A = mm.flatMap(([x, y], i) => [[x, y, 1, 0, 0, 0, -px[i].x * x, -px[i].x * y, px[i].x], [0, 0, 0, x, y, 1, -px[i].y * x, -px[i].y * y, px[i].y]]);
  for (let c = 0; c < 8; c += 1) {
    let p = c; for (let r = c + 1; r < 8; r += 1) if (Math.abs(A[r][c]) > Math.abs(A[p][c])) p = r;
    if (Math.abs(A[p][c]) < 1e-9) return null;
    [A[c], A[p]] = [A[p], A[c]];
    for (let r = 0; r < 8; r += 1) if (r !== c) { const k = A[r][c] / A[c][c]; if (k) for (let j = c; j < 9; j += 1) A[r][j] -= k * A[c][j]; }
  }
  const m = A.map((r, i) => r[8] / r[i]);
  return (x, y) => { const d = m[6] * x + m[7] * y + 1; return [(m[0] * x + m[1] * y + m[2]) / d, (m[3] * x + m[4] * y + m[5]) / d]; };
}

function find(dark, w, h) {
  const all = squares(dark, w, h), c = BLOCK.mark / 2, mm = BLOCK.marks.map(([x, y]) => [x + c, y + c]), [TL, D, TR, BL, BR] = mm, long = (TR[0] - TL[0]) / (D[0] - TL[0]), tall = (BL[1] - TL[1]) / (D[0] - TL[0]);
  const is = (x, y) => { const i = Math.round(y) * w + Math.round(x); return x >= 0 && y >= 0 && x < w && y < h && dark[i]; };
  let best = null;
  for (const a of all) for (const d of all) {
    if (a === d) continue;
    const ux = d.x - a.x, uy = d.y - a.y, gap = Math.hypot(ux, uy), s = (a.s + d.s) / 2;
    if (gap < s * 1.3 || gap > s * 2.2 || a.s / d.s > 1.5 || d.s / a.s > 1.5) continue;
    const size = all.filter((q) => q !== a && q !== d && q.s > s * 0.55 && q.s < s * 1.8);
    for (const tr of size) {                            // the far corner lies on the line of the first two
      const x = tr.x - a.x, y = tr.y - a.y, far = Math.hypot(x, y) / gap, off = Math.abs(ux * y - uy * x) / gap / Math.hypot(x, y);
      if (far < long * 0.72 || far > long * 1.35 || off > 0.09 || x * ux + y * uy < 0) continue;
      const k = Math.hypot(x, y) / long, nx = -y / Math.hypot(x, y) * k * tall, ny = x / Math.hypot(x, y) * k * tall;
      const bl = near(size, a.x + nx, a.y + ny, k * tall * 0.4), br = bl && near(size, tr.x + bl.x - a.x, tr.y + bl.y - a.y, k * tall * 0.4);
      if (!br || bl === br) continue;
      const to = mapping([TL, TR, BL, BR], [a, tr, bl, br]); if (!to) continue;
      const [qx, qy] = to(...D), miss = Math.hypot(qx - d.x, qy - d.y) / gap; if (miss > 0.3) continue;
      let hit = 0, n = 0;                               // the four printed boxes must be there too
      for (const [bx, by] of BLOCK.ticks) for (let t = 0.05; t < 1; t += 0.1) for (const [i, j] of [[t, 0], [t, 1], [0, t], [1, t]]) { let on = 0; for (const e of [-0.25, 0, 0.25]) if (is(...to(bx + i * BLOCK.tick + (i === t ? 0 : e), by + j * BLOCK.tick + (j === t ? 0 : e)))) on = 1; hit += on; n += 1; }
      const score = hit / n - miss; if (hit / n > 0.6 && (!best || score > best.score)) best = { to, score };
    }
  }
  return best?.to || null;
}

/** How much of a box is covered with ink. A printed frame is left out. */
function cover(dark, w, h, to, x, y, bw, bh, edge) {
  let n = 0, hit = 0;
  for (let j = 0.5; j < 40; j += 1) for (let i = 0.5; i < 40; i += 1) {
    const [px, py] = to(x + edge + (i / 40) * (bw - 2 * edge), y + edge + (j / 40) * (bh - 2 * edge)), at = Math.round(py) * w + Math.round(px);
    n += 1; if (dark[at]) hit += 1;
  }
  return hit / n;
}

function written(dark, w, to, [x, y]) {
  const N = 64, [bw, bh] = BLOCK.digit, e = 0.75, on = new Uint8Array(N * N); let l = N, r = -1, t = N, b = -1;
  for (let j = 0; j < N; j += 1) for (let i = 0; i < N; i += 1) {
    const [px, py] = to(x + e + ((i + 0.5) / N) * (bw - 2 * e), y + e + ((j + 0.5) / N) * (bh - 2 * e));
    if (dark[Math.round(py) * w + Math.round(px)]) { on[j * N + i] = 1; l = Math.min(l, i); r = Math.max(r, i); t = Math.min(t, j); b = Math.max(b, j); }
  }
  if (r < 0) return null;
  const mw = ((r - l + 1) / N) * (bw - 2 * e), mh = ((b - t + 1) / N) * (bh - 2 * e), k = Math.max(mw, mh) / 32, v = new Float32Array(64);       // 32 fine steps over the longer side, in the middle
  for (let j = 0; j < 32; j += 1) for (let i = 0; i < 32; i += 1) {
    const X = l + ((((i + 0.5 - 16) * k + mw / 2) / (bw - 2 * e)) * N), Y = t + ((((j + 0.5 - 16) * k + mh / 2) / (bh - 2 * e)) * N);
    if (X >= 0 && Y >= 0 && X < N && Y < N && on[Math.floor(Y) * N + Math.floor(X)]) v[(j >> 2) * 8 + (i >> 2)] += 1 / 16;
  }
  const top = Math.max(...v) || 1;
  return digit(v.map((q) => q / top));
}

/** What the photo says. null when there are no boxes on this paper. */
export function look(rgba, w, h, days) {
  const dark = ink(rgba, w, h), to = find(dark, w, h);
  if (!to) return null;
  const ticks = BLOCK.ticks.map(([x, y]) => cover(dark, w, h, to, x, y, BLOCK.tick, BLOCK.tick, 0.9)), digits = BLOCK.digits.map(([x, y]) => cover(dark, w, h, to, x, y, ...BLOCK.digit, 0.8));
  const rank = [...ticks].sort((a, b) => b - a), some = digits.some((d) => d > 0.025), one = rank[0] >= 0.05 && rank[1] < Math.max(0.03, rank[0] * 0.3);
  let out = { kind: 'unclear', days: null };
  if (one && !some) out = { kind: 'tick', days: days[ticks.indexOf(rank[0])] };
  else if (rank[0] < 0.02 && !some) out = { kind: 'empty', days: null };
  else if (some && rank[0] < 0.03) {
    const read = BLOCK.digits.map((d, i) => (digits[i] > 0.025 ? written(dark, w, to, d) : null)).filter(Boolean), n = Number(read.map((r) => r[0]).join(''));
    if (n > 0 && read.every((r) => r[1] > 0.7)) out = { kind: 'number', days: n };
  }
  return { ...out, to, ticks, digits };
}

/** The part of the photo with the boxes, straight and big, for the person who checks it. */
function part(im, to, k) {
  const W = 760, m = 2.5, H = Math.round((W * (BLOCK.h + 2 * m)) / (BLOCK.w + 2 * m)), c = document.createElement('canvas'), out = c.getContext('2d'), pic = out.createImageData(W, H);
  const s = document.createElement('canvas'); s.width = im.width; s.height = im.height;
  const g = s.getContext('2d', { willReadFrequently: true }); g.drawImage(im, 0, 0); const src = g.getImageData(0, 0, s.width, s.height).data;
  for (let y = 0; y < H; y += 1) for (let x = 0; x < W; x += 1) {
    const [px, py] = to((x / W) * (BLOCK.w + 2 * m) - m, (y / W) * (BLOCK.w + 2 * m) - m), X = Math.round(px / k), Y = Math.round(py / k), o = (y * W + x) * 4, i = (Y * s.width + X) * 4, ok = X >= 0 && Y >= 0 && X < s.width && Y < s.height;
    for (let q = 0; q < 3; q += 1) pic.data[o + q] = ok ? src[i + q] : 255;
    pic.data[o + 3] = 255;
  }
  c.width = W; c.height = H; out.putImageData(pic, 0, 0);
  return c.toDataURL('image/jpeg', 0.72);
}

/** Reads the boxes of one photo. Never fails: null means that there is nothing to show. */
export async function readBoxes(file, days) {
  if (!file.type.startsWith('image/')) return null;
  try {
    const im = await createImageBitmap(file, { imageOrientation: 'from-image' });
    for (const size of [1800, 2600]) {                  // a photo from far away is tried once more with more detail
      const k = Math.min(1, size / Math.max(im.width, im.height)), c = document.createElement('canvas'), g = c.getContext('2d', { willReadFrequently: true });
      c.width = Math.round(im.width * k); c.height = Math.round(im.height * k); g.drawImage(im, 0, 0, c.width, c.height);
      const r = look(g.getImageData(0, 0, c.width, c.height).data, c.width, c.height, days);
      if (r) return { kind: r.kind, days: r.days, crop: part(im, r.to, k) };
      if (k === 1) break;
    }
  } catch { /* an old browser, or not a picture: the photo itself is still saved */ }
  return null;
}
