// Shared building blocks for the new screens. Only the design's own classes (card, hd, btn, fm, tw, pill, seg ...).
(function () {
const {useState, useEffect, useRef, useCallback} = React;
Object.assign(P, {
  flask: '<path d="M9 3h6M10 3v6L5 19a1.5 1.5 0 0 0 1.3 2h11.4A1.5 1.5 0 0 0 19 19l-5-10V3M7.5 15h9"/>',
  xray: '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><path d="M12 7v10M8 10h8M8 13h8"/>',
  wave: '<path d="M2 12h3l2-6 4 12 3-9 2 3h6"/>',
  heart: '<path d="M19 14c1.5-1.5 3-3.2 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.8 0-3 .5-4.5 2-1.5-1.5-2.7-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4 3 5.5l7 7z"/>',
  pulse: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  msg: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  print: '<path d="M6 9V2h12v7M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v8H6z"/>',
  send: '<path d="m22 2-7 20-4-9-9-4zM22 2 11 13"/>',
  refresh: '<path d="M3 12a9 9 0 0 1 15-6.7L21 8M21 3v5h-5M21 12a9 9 0 0 1-15 6.7L3 16M3 21v-5h5"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  img: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="1.6"/><path d="m21 15-5-5L5 21"/>',
  back: '<path d="m15 18-6-6 6-6"/>', chevr: '<path d="m9 18 6-6-6-6"/>', up: '<path d="M12 19V5M5 12l7-7 7 7"/>', down: '<path d="M12 5v14M19 12l-7 7-7-7"/>'
});
Object.assign(PILL, {Sent: 'lm2', 'In progress': 'lm2', Resulted: 'gr', STAT: 'rd', Routine: 'tl', SENT: 'gr', DEMO: 'tl', FAILED: 'rd', RETRY: 'yl', NOPHONE: 'gy', OK: 'gr', ERROR: 'rd',
  RENUMBERED: 'yl', ASSIGNED: 'tl', UNMATCHED: 'yl', WARN: 'yl', CONFLICT: 'rd', listening: 'gr', error: 'rd', Received: 'gr', Rejected: 'rd', Present: 'gr', Absent: 'rd', 'Sick Leave': 'yl',
  Late: 'lm2', 'Vacation Leave': 'tl', 'Day Off': 'gy', Others: 'tl', admin: 'tl', waiting: 'gy', Appointment: 'tl', Schedule: 'lm2'});
const DN = window.RIS ? {XRAY: 'X-ray', US: 'Ultrasound'} : {LAB: 'Laboratory', XRAY: 'X-ray', US: 'Ultrasound', ECG: 'ECG', ECHO: '2D Echo', OTHER: 'Other'};
if (window.RIS) for (const [k, v] of Object.entries({LAB: 'Laboratory', ECG: 'ECG', ECHO: '2D Echo', OTHER: 'Other'})) Object.defineProperty(DN, k, {value: v, enumerable: false});   // old orders still show their name; the lists show X-ray + Ultrasound only
const peso = n => '₱' + Number(n || 0).toLocaleString('en-PH', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const ft = ts => { if (!ts) return '—'; const d = new Date(ts * 1000); return fd(d) + ', ' + String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };
const pn = p => [p.first, p.middle, p.last, p.suffix].filter(Boolean).join(' ') || '—';
const Pl = s => html`<span className=${'pill ' + (PILL[s] || 'gy')}>${s}</span>`;
const TAS = {border: '1px solid var(--line)', background: 'var(--card)', borderRadius: 10, padding: '9px 12px', outline: 0, width: '100%', font: 'inherit', color: 'var(--text)', minHeight: 90, resize: 'vertical'};
const Empty = (n, t) => html`<tr><td colSpan=${n} style=${{textAlign: 'center', color: 'var(--muted)'}}>${t}</td></tr>`;
const todayISO = () => iso(new Date());

function usePoll(fn, ms, deps) {
  const [d, setD] = useState(null), [err, setErr] = useState(''), ref = useRef(fn); ref.current = fn;
  const load = useCallback(async () => { try { setD(await ref.current()); setErr(''); } catch (e) { setErr(e.message); } }, []);
  useEffect(() => { load(); const t = setInterval(load, ms); return () => clearInterval(t); }, deps || []);
  return [d, load, err];
}
const Seg = (list, v, fn) => html`<div className="seg">${list.map(t => { const k = Array.isArray(t) ? t[0] : t, lb = Array.isArray(t) ? t[1] : t; return html`<button key=${k} type="button" className=${v === k ? 'on' : ''} onClick=${() => fn(k)}>${lb}</button>`; })}</div>`;
const Fld = ({l, v, on, t = 'text', o, full, ph, hint, dis, min, max, step}) => t === 'check'
  ? html`<label className=${'tg ' + (full ? 'full' : '')}><input type="checkbox" checked=${!!v} onChange=${e => on(e.target.checked)}/>${l}</label>`
  : html`<label className=${full ? 'full' : ''}>${l}${o
    ? html`<select value=${v == null ? '' : v} disabled=${dis} onChange=${e => on(e.target.value)}>${o.map(x => { const [a, b] = Array.isArray(x) ? x : [x, x]; return html`<option key=${a} value=${a}>${b}</option>`; })}</select>`
    : t === 'area' ? html`<textarea style=${TAS} value=${v == null ? '' : v} placeholder=${ph} onChange=${e => on(e.target.value)}></textarea>`
    : html`<input type=${t} value=${v == null ? '' : v} placeholder=${ph} disabled=${dis} min=${min} max=${max} step=${step} onChange=${e => on(e.target.value)}/>`}${hint && html`<span className="cap">${hint}</span>`}</label>`;
function AModal({title, children, onClose, onSave, label = 'Save', wide, hideSave, extra}) {
  const [busy, setBusy] = useState(false), [err, setErr] = useState(''); useEsc(onClose);
  const go = async e => { if (e) e.preventDefault(); setBusy(true); setErr(''); try { await onSave(); } catch (x) { setErr(x.message); } setBusy(false); };
  return ReactDOM.createPortal(html`<div className="mdl" onMouseDown=${ev => { if (ev.target === ev.currentTarget) onClose(); }}><div className=${'mdc' + (wide ? ' wide' : '')} role="dialog" aria-modal="true" aria-label=${title} style=${wide === 'xl' ? {width: 'min(1180px,100%)'} : null}>
    <div className="hd"><h2>${title}</h2><button className="ib" type="button" aria-label="Close" onClick=${onClose}>×</button></div>
    <form className="fm" onSubmit=${go} noValidate>${children}${err && html`<p className="er full" role="alert">${err}</p>`}
    <div className="full" style=${{display: 'flex', gap: 10, justifyContent: 'flex-end', flexWrap: 'wrap'}}>${extra}<button className="btn" type="button" onClick=${onClose}>${hideSave ? 'Close' : 'Cancel'}</button>
    ${!hideSave && html`<button className="btn fill" type="submit" disabled=${busy}>${busy ? 'Working…' : label}</button>`}</div></form></div></div>`, document.body);
}
const IB = (icon, label, fn, dis) => html`<button className="ib" type="button" aria-label=${label} title=${label} disabled=${dis} onClick=${fn}><${Ic} n=${icon} s=${16}/></button>`;

// print a result PDF straight from the screen
function printPdf(obr) {
  const f = document.createElement('iframe'); f.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0';
  f.src = '/pdf/' + obr + '.pdf';
  f.onload = () => { try { f.contentWindow.focus(); f.contentWindow.print(); } catch (e) { window.open('/pdf/' + obr + '.pdf', '_blank'); } setTimeout(() => f.remove(), 60000); };
  document.body.appendChild(f);
}
// print any PDF address (a merged PDF of one patient, a blob ...) straight from the screen
function printUrl(u) {
  const f = document.createElement('iframe'); f.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0'; f.src = u;
  f.onload = () => { try { f.contentWindow.focus(); f.contentWindow.print(); } catch (e) { window.open(u, '_blank'); } setTimeout(() => f.remove(), 60000); };
  document.body.appendChild(f);
}
// a picture chosen on the screen -> JPEG (white background) no bigger than `max` pixels -> stored on the server -> asset id
function pickImage(max = 1600, quality = 0.88) {
  return new Promise((resolve, reject) => {
    const inp = document.createElement('input'); inp.type = 'file'; inp.accept = 'image/*';
    inp.onchange = () => {
      const f = inp.files[0]; if (!f) return resolve(null);
      const rd = new FileReader();
      rd.onerror = () => reject(new Error('This file could not be read.'));
      rd.onload = () => { const im = new Image(); im.onerror = () => reject(new Error('This is not a picture the browser can open.'));
        im.onload = async () => { try { const k = Math.min(1, max / Math.max(im.width, im.height)), c = document.createElement('canvas'); c.width = Math.max(1, Math.round(im.width * k)); c.height = Math.max(1, Math.round(im.height * k));
          const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(im, 0, 0, c.width, c.height);
          const r = await API.call('/api/asset', {data: c.toDataURL('image/jpeg', quality)}); resolve({id: r.id, w: c.width, h: c.height}); } catch (e) { reject(e); } };
        im.src = rd.result; };
      rd.readAsDataURL(f);
    };
    inp.click();
  });
}
window.UI = {DN, peso, ft, pn, Pl, TAS, Empty, usePoll, Seg, Fld, AModal, IB, printPdf, printUrl, pickImage, todayISO};
})();
