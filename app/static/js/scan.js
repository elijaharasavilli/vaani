// Reads a QR with the camera, or from a USB scanner, which types like a keyboard.
import { html, useState, useEffect, useRef, T, Modal } from './core.js';

let decoder;
const loadDecoder = () => (decoder ||= new Promise((ok, no) => { const s = document.createElement('script'); s.src = '/static/js/jsqr.js'; s.onload = () => ok(window.jsQR); s.onerror = no; document.head.append(s); }));

export function Camera({ found, back = true, frame, fails }) {
  const v = useRef(), [bad, setBad] = useState(''), [miss, setMiss] = useState(false);
  useEffect(() => {
    let stream, stop = false, last = '', at = 0;
    const c = document.createElement('canvas'), g = c.getContext('2d', { willReadFrequently: true });
    if (!window.isSecureContext) { setBad(T('The camera opens only on a safe address that begins with https. Use a USB scanner, or type the code.')); return; }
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
      } catch (e) { setBad(e?.name === 'NotAllowedError' ? T('The camera is not allowed. Allow it for this page in the browser, then open this again.') : T('The camera cannot be opened. Use a USB scanner, or type the code.')); }
    })();
    return () => { stop = true; stream?.getTracks().forEach((t) => t.stop()); };
  }, []);
  useEffect(() => { if (bad) fails?.(); }, [bad]);
  // a photo of the QR works on every address, also without https
  const photo = async (e) => {
    const f = e.target.files[0]; e.target.value = ''; if (!f) return;
    try {
      const read = await loadDecoder(), im = await createImageBitmap(f, { imageOrientation: 'from-image' }), c = document.createElement('canvas'), g = c.getContext('2d', { willReadFrequently: true });
      for (const size of [900, 1500, 500]) {
        const k = Math.min(1, size / Math.max(im.width, im.height)); c.width = im.width * k; c.height = im.height * k; g.drawImage(im, 0, 0, c.width, c.height);
        const r = read(g.getImageData(0, 0, c.width, c.height).data, c.width, c.height, { inversionAttempts: 'dontInvert' });
        if (r?.data) { setMiss(false); found(r.data); return; }
      }
      setMiss(true);
    } catch { setMiss(true); }
  };
  return bad ? html`<div class="box"><p>${bad}</p><label class="btn" style="margin-top:14px;width:100%;min-height:58px;cursor:pointer;position:relative"><span>${T('Take a photo of the QR')}</span><input type="file" accept="image/*" capture="environment" onChange=${photo} style="position:absolute;opacity:0;width:1px;height:1px"/></label>${miss && html`<p role="alert" style="color:var(--rd);font-weight:600;margin-top:10px">${T('No QR was found in this photo. Go closer and try again.')}</p>`}</div>` : html`<video ref=${v} muted playsinline style="width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:14px;background:#14211D"></video>${frame && html`<i></i>`}`;
}

export function ScanBox({ found, close, phone }) {
  const [t, setT] = useState('');
  return html`<${Modal} title=${T('Scan QR')} close=${close}><${Camera} found=${found}/><form style="margin-top:14px" onSubmit=${(e) => { e.preventDefault(); if (t.trim()) { found(t.trim()); setT(''); } }}><label class="fl"><span>${T('A USB scanner types here by itself')}</span><input class="in" autofocus autocomplete="off" value=${t} onInput=${(e) => setT(e.target.value)}/></label></form>${phone && html`<button type="button" class="lk" style="width:100%;margin-top:6px" onClick=${phone}>${T('Scan with a staff phone')}</button>`}<//>`;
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
