// Reads a QR with the camera, or from a USB scanner, which types like a keyboard.
import { html, useState, useEffect, useRef, T, Modal } from './core.js';

let decoder;
const loadDecoder = () => (decoder ||= new Promise((ok, no) => { const s = document.createElement('script'); s.src = '/static/js/jsqr.js'; s.onload = () => ok(window.jsQR); s.onerror = no; document.head.append(s); }));

export function Camera({ found, back = true }) {
  const v = useRef(), [bad, setBad] = useState('');
  useEffect(() => {
    let stream, stop = false, last = '', at = 0;
    const c = document.createElement('canvas'), g = c.getContext('2d', { willReadFrequently: true });
    (async () => {
      try {
        const read = await loadDecoder();
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: back ? 'environment' : 'user', width: { ideal: 1280 } } });
        if (stop) return stream.getTracks().forEach((t) => t.stop());
        v.current.srcObject = stream; await v.current.play();
        const look = () => {
          if (stop) return;
          const w = v.current.videoWidth, h = v.current.videoHeight;
          if (w) {
            const k = 640 / Math.max(w, h); c.width = w * k; c.height = h * k; g.drawImage(v.current, 0, 0, c.width, c.height);
            const r = read(g.getImageData(0, 0, c.width, c.height).data, c.width, c.height, { inversionAttempts: 'dontInvert' });
            if (r?.data && (r.data !== last || Date.now() - at > 4000)) { last = r.data; at = Date.now(); found(r.data); }
          }
          setTimeout(look, 120);
        };
        look();
      } catch { setBad(T('The camera cannot be opened. Use a USB scanner, or type the code.')); }
    })();
    return () => { stop = true; stream?.getTracks().forEach((t) => t.stop()); };
  }, []);
  return bad ? html`<p class="box">${bad}</p>` : html`<video ref=${v} muted playsinline style="width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:14px;background:#14211D"></video>`;
}

export function ScanBox({ found, close }) {
  const [t, setT] = useState('');
  return html`<${Modal} title=${T('Scan QR')} close=${close}><${Camera} found=${found}/><form style="margin-top:14px" onSubmit=${(e) => { e.preventDefault(); if (t.trim()) { found(t.trim()); setT(''); } }}><label class="fl"><span>${T('A USB scanner types here by itself')}</span><input class="in" autofocus autocomplete="off" value=${t} onInput=${(e) => setT(e.target.value)}/></label></form><//>`;
}

/** A USB scanner types a whole code within a moment and presses Enter. This hears it anywhere on the page. */
export function useScanner(found) {
  const f = useRef(found); f.current = found;
  useEffect(() => {
    let text = '', at = 0;
    const key = (e) => {
      const now = Date.now(); if (now - at > 80) text = ''; at = now;
      if (e.key === 'Enter') { const m = text.toUpperCase().match(/V[2-9A-Z]{12}$/); if (m) { e.preventDefault(); e.stopPropagation(); f.current(m[0]); } text = ''; } else if (e.key.length === 1) text += e.key;
    };
    document.addEventListener('keydown', key, true);
    return () => document.removeEventListener('keydown', key, true);
  }, []);
}
