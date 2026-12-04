// Chat (everyone / department / person) with the list of who is online, and the Inbox (notices for your department only).
(function () {
const {useState, useEffect, useRef} = React;
const {DN, ft, Pl, Empty, usePoll, Seg, IB} = window.UI;
const PAGE_OF = {LAB: 'Laboratory', XRAY: 'X-ray', US: 'Ultrasound', ECG: 'ECG', ECHO: '2D Echo'};
const U = () => window.__unread || {notices: 0, messages: 0};
window.__badge = (nm, x) => nm === 'Inbox' ? (U().notices + U().messages ? String(U().notices + U().messages) : '') : nm === 'Appointment' ? (x.upc ? String(x.upc) : '') : '';
const me = () => window.ME || {};
const nameOf = (ch, people) => { if (ch === 'all') return 'Everyone'; if (ch.startsWith('dept:')) return (DN[ch.slice(5)] || ch.slice(5)) + ' team'; const ids = ch.slice(3).split('-').map(Number), o = ids.find(i => i !== me().id), p = people.find(x => x.id === o); return p ? p.name : 'Person'; };
const dmOf = o => 'dm:' + Math.min(me().id, o) + '-' + Math.max(me().id, o);
const time = ts => { const d = new Date(ts * 1000); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };

function Conversation({ch, people, height = 340}) {
  const [msgs, setMsgs] = useState([]), [pend, setPend] = useState([]), [seen, setSeen] = useState([]), [txt, setTxt] = useState(''), [err, setErr] = useState(''), [zoom, setZoom] = useState(''), [busyImg, setBusyImg] = useState(false), box = useRef(), last = useRef(0), seq = useRef(0), busy = useRef(false);
  const tick = async () => {
    if (busy.current) return; busy.current = true;
    try { const r = await API.call('/api/chat/messages?channel=' + encodeURIComponent(ch) + '&after=' + last.current); if (r.length) { last.current = r[r.length - 1].id; setMsgs(m => [...m, ...r.filter(x => !m.some(y => y.id === x.id))]); }
      setSeen(await API.call('/api/chat/seen?channel=' + encodeURIComponent(ch))); setErr(''); } catch (e) { setErr(e.message); }
    busy.current = false;
  };
  useEffect(() => { setMsgs([]); setPend([]); setSeen([]); last.current = 0; let stop = false; const run = () => { if (!stop) tick(); }; run(); const t = setInterval(run, 2500); return () => { stop = true; clearInterval(t); }; }, [ch]);
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [msgs.length, pend.length]);
  const post = async (text, image, again) => {                    // shows 'Sending…' at once, then 'Delivered' (saved on the server), then 'Seen'
    const id = 'p' + (++seq.current);
    setPend(p => [...p.filter(x => x.id !== again), {id, text, image, state: 'sending', ts: Date.now() / 1000}]);
    try { await API.call('/api/chat/send', {channel: ch, text, image: image || ''}); busy.current = false; await tick(); setPend(p => p.filter(x => x.id !== id)); }
    catch (x) { setPend(p => p.map(y => y.id === id ? {...y, state: 'failed', error: x.message} : y)); }
  };
  const send = e => { e.preventDefault(); const t = txt.trim(); if (!t) return; setTxt(''); post(t, ''); };
  const pic = async () => { setBusyImg(true); try { const r = await window.UI.pickImage(); if (r) post(txt.trim(), r.id); if (r) setTxt(''); } catch (x) { setErr(x.message); } setBusyImg(false); };
  const status = m => { const n = seen.filter(x => x.last_id >= m.id).length; return n ? (ch.startsWith('dm:') ? 'Seen' : 'Seen by ' + n) : 'Delivered'; };
  const Bubble = (m, mine, st, stColor, onRetry) => html`<div key=${m.id} style=${{alignSelf: mine ? 'flex-end' : 'flex-start', maxWidth: '82%'}}><div style=${{fontSize: 10.5, color: 'var(--muted)', textAlign: mine ? 'right' : 'left'}}>${mine ? 'You' : m.from_name} · ${time(m.ts)}</div>
      <div style=${{background: mine ? 'var(--a,#4FB3A9)' : 'var(--line)', color: mine ? '#fff' : 'inherit', padding: m.image && !m.text ? 4 : '7px 11px', borderRadius: 12, wordBreak: 'break-word', whiteSpace: 'pre-wrap', opacity: st === 'Sending…' ? .65 : 1}}>
        ${m.image && html`<img src=${'/asset/' + m.image} alt="Picture" onClick=${() => setZoom(m.image)} style=${{display: 'block', maxWidth: 220, maxHeight: 220, borderRadius: 9, cursor: 'zoom-in', marginBottom: m.text ? 6 : 0}}/>`}${m.text}</div>
      ${st && html`<div style=${{fontSize: 10.5, textAlign: 'right', color: stColor || 'var(--muted)', marginTop: 2}}>${st}${onRetry && html` · <button type="button" className="lnk" style=${{background: 'none', border: 0, padding: 0, font: 'inherit', color: 'inherit', textDecoration: 'underline', cursor: 'pointer'}} onClick=${onRetry}>Try again</button>`}</div>`}</div>`;
  return html`<div style=${{display: 'flex', flexDirection: 'column', height}}><div ref=${box} style=${{flex: 1, overflow: 'auto', padding: 10, display: 'flex', flexDirection: 'column', gap: 6}} aria-live="polite">${!msgs.length && !pend.length && html`<p className="cap" style=${{margin: 'auto'}}>No message yet. Say hello.</p>`}
    ${msgs.map(m => { const mine = m.from_id === me().id; return Bubble(m, mine, mine ? status(m) : '', mine && status(m).startsWith('Seen') ? '#1e88e5' : ''); })}
    ${pend.map(p => Bubble({id: p.id, ts: p.ts, text: p.text, image: p.image}, true, p.state === 'sending' ? 'Sending…' : 'Not sent: ' + p.error, p.state === 'failed' ? '#d33' : '', p.state === 'failed' ? () => post(p.text, p.image, p.id) : null))}</div>
    ${err && html`<p className="er" style=${{margin: '0 10px'}}>${err}</p>`}<form onSubmit=${send} style=${{display: 'flex', gap: 6, padding: 8, borderTop: '1px solid var(--line)', alignItems: 'center'}}>
      <button className="ib" type="button" aria-label="Send a picture" title="Send a picture" disabled=${busyImg} onClick=${pic}><${Ic} n="img" s=${18}/></button>
      <input aria-label="Message" placeholder="Type a message" value=${txt} onChange=${e => setTxt(e.target.value)} maxLength="2000" style=${{flex: 1, border: '1px solid var(--line)', background: 'var(--card)', borderRadius: 10, padding: '8px 12px', outline: 0, color: 'inherit'}}/><button className="btn fill" type="submit">Send</button></form>
    ${zoom && html`<div role="dialog" aria-label="Picture" onClick=${() => setZoom('')} style=${{position: 'fixed', inset: 0, zIndex: 90, background: 'rgba(0,0,0,.82)', display: 'grid', placeItems: 'center', cursor: 'zoom-out'}}><img src=${'/asset/' + zoom} alt="Picture" style=${{maxWidth: '92vw', maxHeight: '92vh', borderRadius: 8}}/></div>`}</div>`;
}
function ChatBody({ch, setCh, height}) {
  const [people] = usePoll(() => API.call('/api/chat/online'), 5000, []), [threads] = usePoll(() => API.call('/api/chat/threads'), 4000, []), [tab, setTab] = useState('Chats'), P = people || [];
  const unread = c => ((threads || []).find(t => t.channel === c) || {}).unread || 0, online = P.filter(p => p.online && p.id !== me().id);
  if (ch) return html`<div><div style=${{display: 'flex', alignItems: 'center', gap: 8, padding: '6px 10px', borderBottom: '1px solid var(--line)'}}><button className="ib" type="button" aria-label="Back to chats" onClick=${() => setCh('')}><${Ic} n="back" s=${16}/></button><b>${nameOf(ch, P)}</b></div><${Conversation} ch=${ch} people=${P} height=${height}/></div>`;
  const chans = ['all', ...Object.keys(window.ME.role === 'admin' ? PAGE_OF : Object.fromEntries((window.ME.perms || []).filter(p => p.startsWith('dept:')).map(p => [p.slice(5), 1]))).map(c => 'dept:' + c), ...(threads || []).map(t => t.channel).filter(c => c.startsWith('dm:'))];
  return html`<div style=${{height, overflow: 'auto'}}><div style=${{padding: 8}}>${Seg([['Chats', 'Chats'], ['People', 'People (' + online.length + ' online)']], tab, setTab)}</div>
    ${tab === 'Chats' ? [...new Set(chans)].map(c => html`<button key=${c} type="button" onClick=${() => setCh(c)} style=${{display: 'flex', width: '100%', justifyContent: 'space-between', alignItems: 'center', padding: '10px 14px', border: 0, borderBottom: '1px solid var(--line)', background: 'transparent', color: 'inherit', cursor: 'pointer', textAlign: 'left'}}>
      <span><b>${nameOf(c, P)}</b><br/><span className="cap">${((threads || []).find(t => t.channel === c) || {last: null}).last ? ((threads || []).find(t => t.channel === c).last.from_name + ': ' + ((threads || []).find(t => t.channel === c).last.text || '\uD83D\uDCF7 Photo')).slice(0, 48) : 'No message yet'}</span></span>${unread(c) > 0 && html`<span className="pill rd">${unread(c)}</span>`}</button>`)
    : P.filter(p => p.id !== me().id).map(p => html`<button key=${p.id} type="button" onClick=${() => setCh(dmOf(p.id))} style=${{display: 'flex', width: '100%', alignItems: 'center', gap: 10, padding: '10px 14px', border: 0, borderBottom: '1px solid var(--line)', background: 'transparent', color: 'inherit', cursor: 'pointer', textAlign: 'left'}}>
      <span aria-label=${p.online ? 'Online' : 'Offline'} style=${{width: 10, height: 10, borderRadius: 10, background: p.online ? '#2ecc71' : '#b8c2c0', flex: 'none'}}></span><span><b>${p.name}</b><br/><span className="cap">${p.position || p.role}${p.online ? ' · online' : ''}</span></span>${unread(dmOf(p.id)) > 0 && html`<span className="pill rd" style=${{marginLeft: 'auto'}}>${unread(dmOf(p.id))}</span>`}</button>`)}</div>`;
}
function ChatDock({go, notify}) {
  const [open, setOpen] = useState(false), [ch, setCh] = useState(''), seen = useRef(null);
  useEffect(() => { let stop = false;                                         // toast for every new notice of MY department
    const tick = async () => { try { const r = await API.call('/api/notifications?unread=1'); if (stop) return; const max = r.reduce((m, n) => Math.max(m, n.id), 0);
      if (seen.current === null) seen.current = max; else if (max > seen.current) { r.filter(n => n.id > seen.current).reverse().slice(-3).forEach(n => notify(n.title + ': ' + n.body)); seen.current = max; } } catch (e) {} };
    tick(); const t = setInterval(tick, 4000); return () => { stop = true; clearInterval(t); }; }, []);
  useEffect(() => { const b = me().birthday || '', t = new Date(), key = 'eg-bday-' + t.toDateString(); try { if (b.slice(5) === String(t.getMonth() + 1).padStart(2, '0') + '-' + String(t.getDate()).padStart(2, '0') && !sessionStorage.getItem(key)) { sessionStorage.setItem(key, '1'); notify('Happy birthday, ' + String(me().name || '').split(' ')[0] + '! \uD83C\uDF82'); } } catch (e) {} }, []);
  const un = U().messages;
  return html`<div style=${{position: 'fixed', right: 18, bottom: 18, zIndex: 40}}>${open && html`<section className="card" role="dialog" aria-label="Chat" style=${{width: 340, maxWidth: 'calc(100vw - 36px)', padding: 0, marginBottom: 10, boxShadow: '0 12px 40px rgba(0,0,0,.22)', overflow: 'hidden'}}>
      <div className="hd" style=${{padding: '10px 14px', margin: 0}}><h2 style=${{fontSize: 15}}>Chat</h2><button className="ib" type="button" aria-label="Close chat" onClick=${() => setOpen(false)}>×</button></div><${ChatBody} ch=${ch} setCh=${setCh} height=${380}/></section>`}
    <button className="btn fill" type="button" aria-label="Open chat" onClick=${() => setOpen(!open)} style=${{borderRadius: 28, padding: '12px 16px', boxShadow: '0 6px 20px rgba(0,0,0,.25)', position: 'relative', marginLeft: 'auto', display: 'flex'}}><${Ic} n="msg" s=${18}/> Chat${un > 0 && html`<span className="pill rd" style=${{position: 'absolute', top: -8, right: -4}}>${un}</span>`}</button></div>`;
}
window.ChatDock = ChatDock;

// ---------------------------------------------------------------- Inbox: notices (new patient / tests, results done) + messages
const bdayUid = n => Number(String(n.obr || '').split(':')[1]) || 0;
const bdayBody = n => bdayUid(n) === me().id ? 'Today is your birthday. Happy birthday!' : n.body;
function Inbox({notify}) {
  const greet = async n => { try { await window.__greet({id: bdayUid(n), name: n.patient_name || ''}); notify('Greeting sent.'); } catch (e) { notify(e.message, 1); } };
  const [tab, setTab] = useState('Notices'), [kind, setKind] = useState(''), [ch, setCh] = useState('');
  const [rows, load, err] = usePoll(() => API.call('/api/notifications'), 3000, []);
  const L = (rows || []).filter(n => !kind || n.kind === kind);
  const open = async n => { try { await API.call('/api/notifications/read', {ids: [n.id]}); load(); } catch (e) {} const p = PAGE_OF[n.dept]; if (p && window.CAN.allowed(p) && window.__go) window.__go(p); };
  const un = (rows || []).filter(n => !n.read).length;
  return html`<section className="card"><div className="hd"><h2>Inbox</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}>${Seg([['Notices', 'Notices' + (U().notices ? ' (' + U().notices + ')' : '')], ['Messages', 'Messages' + (U().messages ? ' (' + U().messages + ')' : '')]], tab, setTab)}
    ${tab === 'Notices' && html`${Seg([['', 'All'], ['new_order', 'New tests'], ['result', 'Results done']], kind, setKind)}<button className="btn" type="button" disabled=${!un} onClick=${async () => { await API.call('/api/notifications/read', {all: true}); load(); }}>Mark all read</button>`}</div></div>
    ${err && html`<p className="er">${err}</p>`}
    ${tab === 'Notices' ? html`<div className="tw"><table><thead><tr><th>When</th><th>What</th><th>Patient and test</th><th>Department</th><th>OBR</th></tr></thead><tbody>${L.length ? L.map(n => html`<tr key=${n.id} style=${{cursor: 'pointer', fontWeight: n.read ? 400 : 700}} onClick=${() => open(n)}><td>${ft(n.ts)}</td><td>${n.kind === 'result' ? html`<span className="pill gr">${n.title}</span>` : n.kind === 'birthday' ? html`<span className="pill">\uD83C\uDF82 ${n.title}</span>` : html`<span className="pill lm2">${n.title}</span>`}</td><td>${n.kind === 'birthday' ? html`${bdayBody(n)}${bdayUid(n) !== me().id && html` <button className="btn" type="button" style=${{marginLeft: 8, padding: '3px 10px'}} onClick=${e => { e.stopPropagation(); greet(n); }}>Greet</button>`}` : n.body}</td><td>${DN[n.dept] || n.dept || 'All'}</td><td>${n.obr}</td></tr>`) : Empty(5, 'No notice yet. New tests and finished results of your department show here.')}</tbody></table></div>`
    : html`<div style=${{border: '1px solid var(--line)', borderRadius: 12, overflow: 'hidden', maxWidth: 560}}><${ChatBody} ch=${ch} setCh=${setCh} height=${440}/></div>`}</section>`;
}
Object.assign(EX, {Inbox});
})();
