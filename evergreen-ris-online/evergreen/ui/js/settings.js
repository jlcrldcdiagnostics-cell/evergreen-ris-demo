// Settings: one button per setting. Admin only. Everything here is saved by the backend (settings.json / database).
(function () {
const {useState, useEffect, useRef} = React;
const {DN, peso, ft, pn, Pl, TAS, Empty, usePoll, Seg, Fld, AModal, IB, printPdf, pickImage, todayISO} = window.UI;
const FL = {hl7_in: '1. HL7_IN (read here)', hl7_archive: '2. backup_orders (done: archive)', hl7_error: 'HL7_ERROR (could not read)', hl7_out: 'HL7_OUT (orders for machines)',
  foreign_in: '3. FOREIGN_HL7 (read here)', foreign_archive: '4. FOREIGN_HL7_ARCHIVE (done)', foreign_error: 'FOREIGN_HL7_ERROR', results_in: 'RESULTS_IN (machine results)',
  results_archive: 'RESULTS_ARCHIVE', pdf: 'PDF_RESULTS (OBR.pdf)'};
function Hl7Monitor({notify}) {
  const [fo, , e1] = usePoll(() => API.call('/api/folders'), 4000, []), [log, loadLog] = usePoll(() => API.call('/api/hl7/log?limit=80'), 4000, []), [paste, setPaste] = useState(false);
  const act = async (fn, ok) => { try { const r = await fn(); notify(ok || (r && r.message) || 'Done.'); loadLog(); } catch (e) { notify(e.message, 1); } };
  const PS = () => { const [t, setT] = useState(''), [k, setK] = useState('standard'); return html`<${AModal} title="Paste an HL7 message" label="Read it" wide=${true} onClose=${() => setPaste(false)} onSave=${async () => { const r = await API.call('/api/hl7/import', {kind: k, text: t}); notify(r.message); setPaste(false); loadLog(); }}>
    <${Fld} l="Kind" v=${k} on=${setK} o=${[['standard', 'Standard HL7'], ['foreign', 'FOREIGN HL7 (WEBCIMS, other system)'], ['result', 'Result (ORU)']]} full=${true}/><${Fld} l="HL7 text" t="area" v=${t} on=${setT} full=${true}/><//>`; };
  return html`<div><section className="card" style=${{marginBottom: 18}}><div className="hd"><h2>HL7 folders</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
    <button className="btn fill" type="button" onClick=${() => act(async () => { const r = await API.call('/api/hl7/scan', {}); return {message: r.ok + ' file(s) read, ' + r.error + ' with errors.'}; })}><${Ic} n="refresh" s=${14}/> Read folders now</button>
    <button className="btn" type="button" onClick=${() => act(() => API.call('/api/hl7/sample', {kind: 'standard'}), 'Sample HL7 file written to HL7_IN. It is read in a few seconds.')}>Test: standard file</button>
    <button className="btn" type="button" onClick=${() => act(() => API.call('/api/hl7/sample', {kind: 'foreign'}), 'Sample FOREIGN file (WEBCIMS style) written. It is read in a few seconds.')}>Test: foreign file</button>
    <button className="btn" type="button" onClick=${() => setPaste(true)}>Paste HL7</button></div></div>
    <p className="cap" style=${{marginBottom: 10}}>A file is read from an input folder, then moved to its archive (done) or error folder. The number is how many files are in the folder now.</p>${e1 && html`<p className="er">${e1}</p>`}
    <div className="wg">${Object.entries(FL).map(([k, t]) => html`<div className="faq" key=${k} style=${{border: '1px solid var(--line)', borderRadius: 12, padding: 12}}><b>${t}</b><span className="cap" style=${{wordBreak: 'break-all'}}>${fo && fo[k] ? fo[k].path : ''}</span>
      <div style=${{display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 6}}><span className="big" style=${{margin: 0}}><b style=${{fontSize: 22}}>${fo && fo[k] ? fo[k].files : '…'}</b></span>${IB('folder', 'Open folder', () => API.call('/api/open-folder', {key: k}).catch(e => notify(e.message, 1)))}</div></div>`)}</div></section>
  <section className="card"><div className="hd"><h2>Activity</h2></div><div className="tw"><table><thead><tr><th>Time</th><th>Way</th><th>Kind</th><th>File / OBR</th><th>Result</th><th>Detail</th></tr></thead><tbody>
    ${(log || []).length ? log.map(r => html`<tr key=${r.id}><td>${ft(r.ts)}</td><td>${r.direction}</td><td>${r.kind}</td><td><b>${r.name}</b></td><td>${Pl(r.status)}</td><td style=${{maxWidth: 360, overflowWrap: 'anywhere'}}>${r.detail}</td></tr>`) : Empty(6, 'Nothing yet.')}</tbody></table></div></section>${paste && html`<${PS}/>`}</div>`;
}

// ---------------------------------------------------------------- SMS
function SmsPage({notify}) {
  const [s, , e1] = usePoll(() => API.call('/api/sms/status'), 4000, []), [log, loadLog] = usePoll(() => API.call('/api/sms/log'), 4000, []), [no, setNo] = useState(''), [tx, setTx] = useState('Evergreen SMS test.');
  const run = async () => { try { const r = await API.call('/api/sms/test', {number: no, text: tx}); notify(r.message); loadLog(); } catch (e) { notify(e.message, 1); } };
  return html`<div><div className="g"><${Stat} icon="msg" title="Automatic SMS" cap=${s ? (s.demo ? 'Demo: nothing is really sent.' : 'Port ' + s.port) : ''}><div className="big"><b>${s && s.enabled ? 'On' : 'Off'}</b>${s && Pl(s.demo ? 'DEMO' : (s.connected ? 'SENT' : 'listening'))}</div><//>
    <${Stat} icon="file" title="Waiting" cap="Result PDF ready, SMS not sent yet."><div className="big"><b>${s ? s.waiting : '…'}</b></div><//>
    <${Stat} icon="send" title="Sent" cap=${s && s.demo_count ? s.demo_count + ' in demo' : 'By the modem.'}><div className="big"><b>${s ? s.sent : '…'}</b></div><//>
    <${Stat} icon="bell" title="Failed / no phone" cap=${s && s.last_error ? s.last_error : 'Check the patient mobile number.'}><div className="big"><b>${s ? s.failed + s.nophone : '…'}</b></div><//></div>${e1 && html`<p className="er">${e1}</p>`}
  <div className="g"><section className="card s4"><div className="hd"><h2>Test SMS</h2></div><div className="fm"><${Fld} l="Mobile number" v=${no} on=${setNo} ph="09171234567"/><${Fld} l="Message" t="area" v=${tx} on=${setTx} full=${true}/>
    <div className="full"><button className="btn fill" type="button" onClick=${run}>Send test</button></div></div><p className="cap" style=${{marginTop: 10}}>The modem, the mode and the message texts are in Settings > SMS.</p></section>
  <section className="card s8"><div className="hd"><h2>SMS log</h2></div><div className="tw"><table><thead><tr><th>Time</th><th>OBR</th><th>Patient</th><th>Number</th><th>Status</th></tr></thead><tbody>
    ${(log || []).length ? log.map(r => html`<tr key=${r.id}><td>${ft(r.ts)}</td><td><b>${r.obr}</b></td><td>${r.name}</td><td>${r.phone}</td><td>${Pl(r.status)}<small>${r.detail}</small></td></tr>`) : Empty(5, 'No SMS yet.')}</tbody></table></div></section></div></div>`;
}

// ---------------------------------------------------------------- Settings (added under the original Settings card)
const MODES = [['mllp_client', 'Send HL7 to it (TCP) - HCLAB / LIS'], ['astm_server', 'Analyzer connects to us (ASTM over LAN) - Sysmex XN/XS'], ['astm_serial', 'Analyzer on a COM port (ASTM)'], ['dicom', 'DICOM worklist - X-ray / Ultrasound'], ['folder', 'Folder / files - ECG and others']];
const TYPES = ['Laboratory', 'X-ray', 'Ultrasound', 'ECG', '2D Echo'];
// a list of EXTRA places that also get a copy of the files (the main folders stay as they are, the HL7 format is not changed)
function PathList({rows, setRows, ph, depts}) {
  const [res, setRes] = useState({}), upd = (i, o) => { setRows(rows.map((x, j) => j === i ? {...x, ...o} : x)); setRes({...res, [i]: null}); };
  const test = async i => { try { setRes({...res, [i]: await API.call('/api/outputs/test', {path: rows[i].path})}); } catch (e) { setRes({...res, [i]: {ok: false, error: e.message}}); } };
  return html`<div className="full"><div style=${{display: 'grid', gridTemplateColumns: depts ? '24px 150px minmax(0,1fr) 150px 150px 40px' : '24px 150px minmax(0,1fr) 150px 40px', gap: 6, alignItems: 'center'}}>
    ${rows.length > 0 && html`<span></span><span className="cap">Name</span><span className="cap">Path</span>${depts && html`<span className="cap">Send what</span>`}<span className="cap">Check</span><span></span>`}
    ${rows.map((x, i) => html`<${React.Fragment} key=${i}><input type="checkbox" aria-label="Use this path" checked=${x.enabled !== false} onChange=${e => upd(i, {enabled: e.target.checked})}/>
      <input aria-label="Name" className="cx" value=${x.name || ''} placeholder="Name" onChange=${e => upd(i, {name: e.target.value})}/><input aria-label="Path" className="cx" value=${x.path || ''} placeholder=${ph} onChange=${e => upd(i, {path: e.target.value})}/>
      ${depts && html`<select aria-label="Send what" className="cx" value=${x.depts || ''} onChange=${e => upd(i, {depts: e.target.value})}><option value="">All departments</option><option value="LAB">Laboratory only</option><option value="XRAY">X-ray only</option><option value="US">Ultrasound only</option><option value="ECG">ECG only</option></select>`}
      <span style=${{display: 'flex', gap: 6, alignItems: 'center'}}><button className="btn" type="button" onClick=${() => test(i)}>Test</button>${res[i] && (res[i].ok ? html`<span className="cap" style=${{color: 'var(--a,#2E8B83)'}}>✓ works</span>` : html`<span className="cap er" title=${res[i].error}>✗ cannot write</span>`)}</span>
      ${IB('trash', 'Remove this path', () => setRows(rows.filter((_, j) => j !== i)))}<//>`)}</div>
    ${rows.some((_, i) => res[i] && !res[i].ok) && html`<p className="er" style=${{marginBottom: 0}}>${(Object.values(res).find(r => r && !r.ok) || {}).error}</p>`}
    <button className="btn" type="button" style=${{marginTop: 8}} onClick=${() => setRows([...rows, {name: '', path: '', enabled: true, depts: ''}])}><${Ic} n="plus" s=${14}/> Add a path</button></div>`;
}
function FoldersTab({cfg, save}) {
  const [f, setF] = useState(cfg.folders), s = k => v => setF({...f, [k]: v});
  const o0 = cfg.outputs || {}, [hx, setHx] = useState((o0.hl7_paths || []).map(x => ({...x}))), [px, setPx] = useState((o0.pdf_paths || []).map(x => ({...x})));
  const [pm, setPm] = useState(false), [useSrc, setUseSrc] = useState(!cfg.lab || cfg.lab.use_source_pdf !== false), [ecg, setEcg] = useState((cfg.ecg || {}).pdf_folder || ''), [echo, setEcho] = useState((cfg.ecg || {}).echo_pdf_folder || '');
  const L = {root: 'Main folder (everything below is inside it)', hl7_in: 'HL7 IN - orders are read here', hl7_archive: 'HL7 ARCHIVE / backup - done files (the SMS sender reads this)', hl7_error: 'HL7 ERROR', hl7_out: 'HL7 OUT - orders for machines',
    foreign_in: 'FOREIGN HL7 - read here (WEBCIMS ...)', foreign_archive: 'FOREIGN HL7 ARCHIVE - done files', foreign_error: 'FOREIGN HL7 ERROR', results_in: 'RESULTS IN - HL7 results from machines', results_archive: 'RESULTS ARCHIVE', pdf: 'PDF results (named by OBR number)'};
  const clean = rows => rows.filter(x => (x.path || '').trim()).map(x => ({name: (x.name || '').trim() || x.path.trim(), path: x.path.trim(), enabled: x.enabled !== false, depts: x.depts || ''}));
  return html`<form className="fm" onSubmit=${e => { e.preventDefault(); save({folders: f, outputs: {hl7_paths: clean(hx), pdf_paths: clean(px)}, lab: {use_source_pdf: useSrc}, ecg: {pdf_folder: ecg.trim(), echo_pdf_folder: echo.trim()}}, 'Folders saved. They are created if missing.'); }}>${Object.keys(L).map(k => html`<${Fld} key=${k} l=${L[k]} v=${f[k]} on=${s(k)} full=${k === 'root'} hint=${k !== 'root' ? 'A name = inside the main folder. A full path (C:\\...) = anywhere else.' : null}/>`)}
    <div className="full"><h3 style=${{margin: '14px 0 4px', fontSize: 14}}>Extra HL7 paths - where else the order files go</h3><p className="cap" style=${{margin: '0 0 8px'}}>The folders above stay as they are and the HL7 file keeps the same format. Every order file written to HL7 OUT (charging, send out) is ALSO copied to each path below. Add as many as you need (another PC's shared folder, a second HCLAB, a branch over Tailscale: <b>\\\\100.x.y.z\\HL7</b>). Untick to pause one.</p></div>
    <${PathList} rows=${hx} setRows=${setHx} ph="D:\\HL7_COPY  or  \\\\192.168.0.120\\HL7" depts=${true}/>
    <div className="full"><h3 style=${{margin: '14px 0 4px', fontSize: 14}}>Extra PDF paths - where else the result PDFs go</h3><p className="cap" style=${{margin: '0 0 8px'}}>Every result PDF (named by the OBR number) is ALSO copied to each path below, besides the PDF results folder above.</p></div>
    <${PathList} rows=${px} setRows=${setPx} ph="D:\\PDF_COPY  or  \\\\192.168.0.120\\PDF" depts=${true}/>
    <div className="full"><h3 style=${{margin: '14px 0 4px', fontSize: 14}}>Result PDFs from the machines (the program takes them by itself)</h3></div>
    <div className="full"><button className="btn" type="button" onClick=${() => setPm(true)}><${Ic} n="folder" s=${14}/> Additional HCLAB result PDF paths…</button><p className="cap" style=${{margin: '6px 0 0'}}>C:\\hcini\\PDF is connected by itself and is not shown in the Laboratory screen. Add more paths here only when HCLAB leaves PDFs somewhere else, or for another branch over Tailscale (send-out tests: \\\\100.x.y.z\\hcini\\PDF). Evergreen collects ALL the OBR PDFs of the patient and prints them together.</p></div>${pm && window.LabPathsModal && html`<${window.LabPathsModal} notify=${() => {}} onClose=${() => setPm(false)}/>`}
    <${Fld} l="Use HCLAB's own PDF instead of making a new one" t="check" v=${useSrc} on=${setUseSrc} full=${true}/>
    <${Fld} l="ECG PDF folder (the ECG machine saves its PDF here)" v=${ecg} on=${setEcg} full=${true} hint="The file name holds the OBR number, the patient number or the patient name. Example: 012611210005.pdf or DELA CRUZ JUAN.pdf"/>
    <${Fld} l="2D Echo PDF folder" v=${echo} on=${setEcho} full=${true}/>
    <div className="full"><button className="btn fill" type="submit">Save folders</button></div></form>`;
}
// Send Out settings: the batch screen only has what the nurse needs; the rest is here
function SendOutTab({cfg, save}) {
  const c = cfg.sendout || {}, [auto, setAuto] = useState(c.auto_receive !== false), [lp, setLp] = useState(c.local_path || ''), [rc, setRc] = useState(c.default_receiver || ''), [paid, setPaid] = useState(c.paid_only !== false), [brs, setBrs] = useState([]), [ok, setOk] = useState(null);
  useEffect(() => { API.call('/api/pages').then(r => setBrs(r.branches || [])).catch(() => {}); }, []);
  const test = async () => { try { setOk(await API.call('/api/outputs/test', {path: lp})); } catch (e) { setOk({ok: false, error: e.message}); } };
  return html`<form className="fm" onSubmit=${e => { e.preventDefault(); save({sendout: {auto_receive: auto, local_path: lp.trim(), default_receiver: rc, paid_only: paid}}, 'Send Out settings saved.'); }}>
    <${Fld} l="Put a batch into HCLAB by itself when it arrives at this branch (untick: the lab presses Receive)" t="check" v=${auto} on=${setAuto} full=${true}/>
    <${Fld} l="Only paid (or guarantor) tests can be sent out" t="check" v=${paid} on=${setPaid} full=${true}/>
    <${Fld} l="Receiving branch that is chosen first" v=${rc} on=${setRc} o=${[['', 'The one used last'], ...brs.map(b => [b.code, b.name])]}/>
    <div className="full"><${Fld} l="Extra folder for the batch files (.hl7 and .csv) - optional" v=${lp} on=${v => { setLp(v); setOk(null); }} full=${true} ph="D:\\SENDOUT  or  \\\\192.168.0.120\\SENDOUT" hint="Every submitted batch is always saved in the SENDOUT folder inside the main HL7 folder. Type a path here to get a copy somewhere else too. Nobody sees this on the batch screen."/>
      <div style=${{display: 'flex', gap: 8, alignItems: 'center', marginTop: 6}}><button className="btn" type="button" disabled=${!lp.trim()} onClick=${test}>Test the path</button>${ok && (ok.ok ? html`<span className="cap" style=${{color: 'var(--a,#2E8B83)'}}>✓ works</span>` : html`<span className="cap er">✗ ${ok.error}</span>`)}</div></div>
    <div className="full"><button className="btn fill" type="submit">Save</button></div></form>`;
}
function MachineModal({m, onClose, onSave}) {
  const [f, setF] = useState(m), s = k => v => setF({...f, [k]: v}), dep = d => setF({...f, depts: f.depts.includes(d) ? f.depts.filter(x => x !== d) : [...f.depts, d]});
  return html`<${AModal} title=${m.id ? 'Edit machine' : 'Add machine'} wide=${true} onClose=${onClose} onSave=${() => onSave(f)}>
    <${Fld} l="Name" v=${f.name} on=${s('name')}/><${Fld} l="Type" v=${f.type} on=${s('type')} o=${TYPES}/><${Fld} l="Brand" v=${f.vendor} on=${s('vendor')} ph="Sysmex"/><${Fld} l="Model" v=${f.model} on=${s('model')} ph="XN-550"/>
    <${Fld} l="How it connects" v=${f.mode} on=${s('mode')} o=${MODES} full=${true}/>
    <${Fld} l="IP address (of the machine / HCLAB)" v=${f.host} on=${s('host')}/><${Fld} l="Port" t="number" v=${f.port} on=${s('port')}/><${Fld} l="COM port (serial)" v=${f.com} on=${s('com')} ph="COM3"/><${Fld} l="Baud" t="number" v=${f.baud} on=${s('baud')}/>
    <${Fld} l="AE Title (DICOM)" v=${f.ae_title} on=${s('ae_title')}/><${Fld} l="Folder we write orders to" v=${f.folder_out} on=${s('folder_out')}/><${Fld} l="Folder we read results / PDFs from" v=${f.folder_in} on=${s('folder_in')} full=${true}/>
    <div className="full" style=${{display: 'flex', gap: 16, flexWrap: 'wrap'}}><span className="cap">Does these tests:</span>${Object.entries(DN).filter(x => x[0] !== 'OTHER').map(([k, v]) => html`<label key=${k} className="tg" style=${{border: 0, padding: 0}}><input type="checkbox" checked=${f.depts.includes(k)} onChange=${() => dep(k)}/>${v}</label>`)}</div>
    <${Fld} l="Send every new order to it by itself" t="check" v=${f.auto_send} on=${s('auto_send')} full=${true}/><${Fld} l="Enabled (connection on)" t="check" v=${f.enabled} on=${s('enabled')} full=${true}/><//>`;
}
function MachinesTab({cfg, save, notify}) {
  const [m, setM] = useState(null), [li, setLi] = useState(cfg.listener), [dc, setDc] = useState(cfg.dicom), [info, loadInfo] = usePoll(() => API.call('/api/machines'), 5000, []);
  const upsert = async f => { const id = f.id || (f.name.toLowerCase().replace(/[^a-z0-9]+/g, '') || 'm') + Date.now() % 1000; if (!f.name.trim()) throw new Error('Give the machine a name.');
    const l = cfg.machines.some(x => x.id === id) ? cfg.machines.map(x => x.id === id ? {...f, id, port: Number(f.port) || 0, baud: Number(f.baud) || 9600} : x) : [...cfg.machines, {...f, id, port: Number(f.port) || 0, baud: Number(f.baud) || 9600}];
    await save({machines: l}, 'Machine saved and connections restarted.'); setM(null); loadInfo(); };
  const test = async x => { try { const r = await API.call('/api/machines/test', x); notify(x.name + ': ' + r.message, !r.ok); } catch (e) { notify(e.message, 1); } };
  const blank = window.RIS ? {id: '', name: '', type: 'X-ray', vendor: '', model: '', mode: 'dicom', host: '', port: 104, com: '', baud: 9600, ae_title: '', folder_out: '', folder_in: '', depts: ['XRAY'], auto_send: false, enabled: true} : {id: '', name: '', type: 'Laboratory', vendor: '', model: '', mode: 'mllp_client', host: '', port: 0, com: '', baud: 9600, ae_title: '', folder_out: '', folder_in: '', depts: ['LAB'], auto_send: false, enabled: true};
  return html`<div>
    <div className="hd"><h2 style=${{fontSize: 15, margin: 0}}>Connected machines</h2><button className="btn fill" type="button" onClick=${() => setM(blank)}><${Ic} n="pc" s=${16}/> Add machine</button></div>
    <div className="tw"><table><thead><tr><th>Name</th><th>Type</th><th>Connection</th><th>Address</th><th>State</th><th>Actions</th></tr></thead><tbody>${cfg.machines.filter(x => !window.RIS || (x.depts || []).some(d => d === 'XRAY' || d === 'US')).map(x => html`<tr key=${x.id}><td><b>${x.name}</b><small>${[x.vendor, x.model].filter(Boolean).join(' ')}</small></td><td>${x.type}</td>
      <td>${(MODES.find(o => o[0] === x.mode) || [0, x.mode])[1]}</td><td>${x.mode === 'folder' ? (x.folder_in || x.folder_out || '—') : x.mode === 'astm_serial' ? x.com : x.host + (x.port ? ':' + x.port : '')}</td><td>${Pl(x.enabled ? 'OK' : 'off')}${x.auto_send && html`<small>auto-send</small>`}</td>
      <td><div className="act"><button className="btn" type="button" onClick=${() => test(x)}>Test connection</button>${IB('pen', 'Edit', () => setM(x))}${IB('trash', 'Remove', () => save({machines: cfg.machines.filter(y => y.id !== x.id)}, 'Machine removed.'))}</div></td></tr>`)}</tbody></table></div>
    <h2 style=${{fontSize: 15, margin: '18px 0 6px'}}>This computer listens for machines</h2>
    <form className="fm" onSubmit=${e => { e.preventDefault(); save({listener: {...li, port: Number(li.port)}, dicom: {...dc, port: Number(dc.port)}}, 'Saved. Listeners restarted.'); loadInfo(); }}>
      <${Fld} l="HL7 listener ON (HCLAB, Sysmex and other machines send results here)" t="check" v=${li.enabled} on=${v => setLi({...li, enabled: v})} full=${true}/><${Fld} l="HL7 port (MLLP)" t="number" v=${li.port} on=${v => setLi({...li, port: v})}/>
      <${Fld} l=${(cfg.mwl && cfg.mwl.enabled ? 'DICOM pictures ON (machines send their images here; the worklist comes from the MWL server)' : 'DICOM worklist ON (X-ray / ultrasound ask us for patients)') + (info && !info.dicom ? ' - needs pynetdicom' : '')} t="check" v=${dc.enabled} on=${v => setDc({...dc, enabled: v})} full=${true}/>
      <${Fld} l="Our AE Title" v=${dc.ae_title} on=${v => setDc({...dc, ae_title: v})}/><${Fld} l="DICOM port" t="number" v=${dc.port} on=${v => setDc({...dc, port: v})}/>
      <div className="full"><button className="btn fill" type="submit">Save and apply</button></div></form>
    <div style=${{marginTop: 12}}>${info && info.status.map(s => html`<div className="faq" key=${s.key}><b>${s.label}</b> ${Pl(s.state)}</div>`)}${info && !info.status.length && html`<p className="cap">Nothing is listening yet. Turn a listener or a machine on.</p>`}</div>
    ${m && html`<${MachineModal} m=${m} onClose=${() => setM(null)} onSave=${upsert}/>`}</div>`;
}
function Hl7Tab({cfg, save, notify}) {
  const [h, setH] = useState(cfg.hl7), [txt, setTxt] = useState(''); useEffect(() => { API.call('/api/profiles').then(r => setTxt(r.text)).catch(() => {}); }, []);
  const s = k => v => setH({...h, [k]: v});
  return html`<div><form className="fm" onSubmit=${e => { e.preventDefault(); save({hl7: {...h, poll_seconds: Number(h.poll_seconds), settle_seconds: Number(h.settle_seconds)}}); }}>
    <${Fld} l="Sending application (MSH-3)" v=${h.sending_app} on=${s('sending_app')}/><${Fld} l="Sending facility" v=${h.sending_facility} on=${s('sending_facility')}/><${Fld} l="HL7 version" v=${h.version} on=${s('version')}/>
    <${Fld} l="Look in the folders every (seconds)" t="number" v=${h.poll_seconds} on=${s('poll_seconds')}/><${Fld} l="Wait until a file is this old (seconds)" t="number" v=${h.settle_seconds} on=${s('settle_seconds')}/>
    <${Fld} l="Foreign profile" v=${h.foreign_default_profile} on=${s('foreign_default_profile')} o=${[['AUTO', 'Automatic (from the sender name)'], 'WEBCIMS', 'GENERIC']}/>
    <${Fld} l="Write an order file in HL7_OUT for every charge" t="check" v=${h.write_out_orders} on=${s('write_out_orders')} full=${true}/><${Fld} l="Write the charge into the backup folder (for the SMS sender)" t="check" v=${h.archive_standard_orders} on=${s('archive_standard_orders')} full=${true}/>
    <div className="full"><button className="btn fill" type="submit">Save</button></div></form>
    <h2 style=${{fontSize: 15, margin: '18px 0 4px'}}>How to read FOREIGN HL7</h2><p className="cap" style=${{marginBottom: 8}}>For each system, list where each piece of information is (first one with a value wins). To add another system, copy the WEBCIMS block and change <b>match</b>.</p>
    <textarea style=${{...TAS, minHeight: 260, fontFamily: 'Consolas, monospace', fontSize: 12.5}} value=${txt} onChange=${e => setTxt(e.target.value)}></textarea>
    <button className="btn fill" type="button" style=${{marginTop: 10}} onClick=${async () => { try { await API.call('/api/profiles', {text: txt}); notify('Foreign profiles saved. They are used by the next file.'); } catch (e) { notify('Not saved: ' + e.message, 1); } }}>Save profiles</button></div>`;
}
function SmsTab({cfg, save}) {
  const [s, setS] = useState(cfg.sms), [info] = usePoll(() => API.call('/api/machines'), 20000, []), k = x => v => setS({...s, [x]: v});
  return html`<form className="fm" onSubmit=${e => { e.preventDefault(); save({sms: {...s, mode: Number(s.mode), baud: Number(s.baud), delay_seconds: Number(s.delay_seconds), wait_minutes: Number(s.wait_minutes)}}); }}>
    <${Fld} l="Automatic SMS ON" t="check" v=${s.enabled} on=${k('enabled')} full=${true}/><${Fld} l="Demo (log only, nothing is sent)" t="check" v=${s.demo} on=${k('demo')} full=${true}/>
    <${Fld} l="Modem COM port" v=${s.port} on=${k('port')} o=${[['', 'Choose…'], ...((info && info.ports) || []).map(p => [p[0], p[0] + ' ' + p[1]])]}/><${Fld} l="Baud" t="number" v=${s.baud} on=${k('baud')}/><${Fld} l="SIM PIN (if any)" t="password" v=${s.pin} on=${k('pin')}/>
    <${Fld} l="Mode" v=${s.mode} on=${k('mode')} o=${[[1, '1 - one SMS when ALL tests of the charge are ready'], [2, '2 - one SMS for EACH test']]}/><${Fld} l="Seconds between SMS" t="number" v=${s.delay_seconds} on=${k('delay_seconds')}/><${Fld} l="Wait after the last result (minutes)" t="number" v=${s.wait_minutes} on=${k('wait_minutes')}/>
    <${Fld} l="Message - all tests ready ({name} {tests} {branch})" t="area" v=${s.msg_all} on=${k('msg_all')} full=${true}/><${Fld} l="Message - one test ({test} {obr} {branch})" t="area" v=${s.msg_one} on=${k('msg_one')} full=${true}/>
    <div className="full"><button className="btn fill" type="submit">Save SMS settings</button></div></form>`;
}
function BranchTab({cfg, save, notify}) {
  const [b, setB] = useState({...cfg.branch, token: ''}), [lan, setLan] = useState(cfg.server.lan), [st, load] = usePoll(() => API.call('/api/sync/status'), 5000, []), k = x => v => setB({...b, [x]: v});
  const [list, setList] = useState((cfg.branches || []).map(x => ({...x, saved: true}))), upd = (i, o) => setList(list.map((x, j) => j === i ? {...x, ...o} : x));
  const patch = () => { const o = {...b, sync_minutes: Number(b.sync_minutes)}; if (!o.token) delete o.token; const cur = list.find(x => x.code === b.code) || list[0]; if (cur) { o.code = cur.code; o.name = cur.name; o.id = cur.id || o.id; } return {branches: list.filter(x => x.name.trim() && x.code.trim()).map(x => ({name: x.name.trim(), code: x.code.trim().toUpperCase()})), branch: o, server: {lan}}; };
  return html`<div><form className="fm" onSubmit=${e => { e.preventDefault(); save(patch(), 'Branch settings saved. A restart is needed to change "other computers".'); }}>
    <div className="full"><b>Branch list</b><p className="cap" style=${{margin: '2px 0 8px'}}>People pick their branch when they sign in. The CODE starts the patient number (CALA2611210007), the charge number (CALA-261121-0013), the HL7 file name and the result number. The branch's place in this list is the 2 digits in front of every OBR number, so add new branches at the END and do not delete or reorder old ones.</p>
      <div style=${{display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 110px 70px', gap: 6, alignItems: 'center'}}><span className="cap">Branch name</span><span className="cap">Code</span><span className="cap">OBR no.</span>
      ${list.map((x, i) => html`<${React.Fragment} key=${i}><input aria-label="Branch name" className="cx" value=${x.name} onChange=${e => upd(i, {name: e.target.value})}/><input aria-label="Code" className="cx" maxLength="6" value=${x.code} disabled=${!!x.saved} title=${x.saved ? 'A saved code is not changed: old patient numbers use it.' : ''} onChange=${e => upd(i, {code: e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '')})}/><span className="cap">${String(i + 1).padStart(2, '0')}</span><//>`)}</div>
      <button className="btn" type="button" style=${{marginTop: 8}} onClick=${() => setList([...list, {name: '', code: ''}])}><${Ic} n="pc" s=${14}/> Add a branch</button></div>
    <${Fld} l="This computer works for (used when nobody picks a branch, and for HL7 files from other programs)" v=${b.code || ''} on=${k('code')} o=${list.filter(x => x.code).map(x => [x.code, x.name + ' (' + x.code + ')'])} full=${true}/>
    <${Fld} l="Role" v=${b.role} on=${k('role')} o=${[['standalone', 'Standalone (this PC only)'], ['branch', 'Branch (sends to the main PC)'], ['central', 'Main PC (receives the branches)']]}/>
    <${Fld} l="Main PC address" v=${b.central_url} on=${k('central_url')} ph="http://100.64.0.1:8765" hint="Tailscale, VPN or LAN address of the main PC."/><${Fld} l=${'Shared token' + (cfg.branch.token ? ' (set - type to change)' : '')} t="password" v=${b.token} on=${k('token')}/>
    <${Fld} l="Sync every (minutes)" t="number" v=${b.sync_minutes} on=${k('sync_minutes')}/><${Fld} l="Sync ON" t="check" v=${b.sync_enabled} on=${k('sync_enabled')} full=${true}/>
    <${Fld} l="Let other computers in the office open this app (needs a restart; they sign in with the password)" t="check" v=${lan} on=${setLan} full=${true}/>
    <div className="full" style=${{display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center'}}><button className="btn fill" type="submit">Save</button>
    <button className="btn" type="button" onClick=${async () => { try { const r = await API.call('/api/sync/now', {}); notify(r.message, !r.ok); load(); } catch (e) { notify(e.message, 1); } }}><${Ic} n="refresh" s=${14}/> Sync now</button>
    <span className="cap">${st ? st.message + (st.last ? ' · ' + ft(st.last) : '') : ''}</span></div></form></div>`;
}

// ---------------------------------------------------------------- Code 39 barcode (SVG) - for supply labels
const C39 = {'0': 'nnnwwnwnn', '1': 'wnnwnnnnw', '2': 'nnwwnnnnw', '3': 'wnwwnnnnn', '4': 'nnnwwnnnw', '5': 'wnnwwnnnn', '6': 'nnwwwnnnn', '7': 'nnnwnnwnw', '8': 'wnnwnnwnn', '9': 'nnwwnnwnn',
  A: 'wnnnnwnnw', B: 'nnwnnwnnw', C: 'wnwnnwnnn', D: 'nnnnwwnnw', E: 'wnnnwwnnn', F: 'nnwnwwnnn', G: 'nnnnnwwnw', H: 'wnnnnwwnn', I: 'nnwnnwwnn', J: 'nnnnwwwnn', K: 'wnnnnnnww', L: 'nnwnnnnww',
  M: 'wnwnnnnwn', N: 'nnnnwnnww', O: 'wnnnwnnwn', P: 'nnwnwnnwn', Q: 'nnnnnnwww', R: 'wnnnnnwwn', S: 'nnwnnnwwn', T: 'nnnnwnwwn', U: 'wwnnnnnnw', V: 'nwwnnnnnw', W: 'wwwnnnnnn', X: 'nwnnwnnnw',
  Y: 'wwnnwnnnn', Z: 'nwwnwnnnn', '-': 'nwnnnnwnw', '.': 'wwnnnnwnn', ' ': 'nwwnnnwnn', '*': 'nwnnwnwnn'};
function Barcode({text, h = 40, narrow = 1.6}) {
  const t = '*' + String(text || '').toUpperCase().replace(/[^0-9A-Z\-. ]/g, '-') + '*', wide = narrow * 2.5; let x = 0; const bars = [];
  for (const ch of t) { C39[ch].split('').forEach((e, i) => { const w = e === 'w' ? wide : narrow; if (i % 2 === 0) bars.push(html`<rect key=${x} x=${x} y="0" width=${w} height=${h} fill="#000"/>`); x += w; }); x += narrow; }
  return html`<svg width=${x} height=${h} viewBox=${'0 0 ' + x + ' ' + h} role="img" aria-label=${'Barcode ' + text}>${bars}</svg>`;
}
window.Barcode = Barcode; window.C39 = C39;

// ---------------------------------------------------------------- Users & access
const PRESETS = {'Cashier': ['Home', 'Inbox', 'Patient', 'Charging', 'Payment'], 'Laboratory staff': ['Home', 'Inbox', 'dept:LAB', 'Supply Inventory'], 'X-ray staff': ['Home', 'Inbox', 'dept:XRAY', 'Supply Inventory'],
  'Ultrasound staff': ['Home', 'Inbox', 'dept:US', 'Supply Inventory'], 'ECG / Echo staff': ['Home', 'Inbox', 'dept:ECG', 'dept:ECHO', 'Supply Inventory'], 'Front desk': ['Home', 'Inbox', 'Doctor', 'Patient', 'Appointment', 'Charging'],
  'HR officer': ['Home', 'Inbox', 'Human Resources', 'Departments'], 'Accounting': ['Home', 'Inbox', 'Report', 'Payment']};
function UserModal({u, info, onClose, onSaved, notify}) {
  const nw = !u.id, [f, setF] = useState({username: '', name: '', password: '', role: 'user', perms: [], location: '', position: '', license: '', phone: '', email: '', birthday: '', branches: [], active: true, ...u, password: ''}), s = k => v => setF({...f, [k]: v});
  const togB = c => setF({...f, branches: f.branches.includes(c) ? f.branches.filter(x => x !== c) : [...f.branches, c]});
  const toggle = p => setF({...f, perms: f.perms.includes(p) ? f.perms.filter(x => x !== p) : [...f.perms, p]});
  const pages = (info.pages || []).filter(p => p !== 'Settings'), depts = Object.entries(info.depts || {}).filter(x => x[0] !== 'OTHER');
  const save = async () => { await API.call(nw ? '/api/users' : '/api/users/' + u.id, {...f, perms: f.role === 'admin' ? [] : f.role === 'supply' || f.role === 'supply_admin' ? ['Supply Inventory'] : f.perms}); notify(nw ? 'Account created.' : 'Account saved.'); onSaved(); };
  return html`<${AModal} title=${nw ? 'New account' : 'Edit account · ' + u.username} wide=${true} onClose=${onClose} onSave=${save}>
    <${Fld} l="Username (for sign-in)" v=${f.username} on=${s('username')} dis=${!nw}/><${Fld} l="Full name" v=${f.name} on=${s('name')}/>
    <${Fld} l=${nw ? 'Password (at least 6 letters)' : 'New password (leave empty to keep)'} t="password" v=${f.password} on=${s('password')}/><${Fld} l="Account type" v=${f.role} on=${s('role')} o=${[['user', 'Staff (only what is ticked below)'], ['admin', 'Admin (everything, all settings)'], ['supply_admin', 'Admin supply (the whole Supply store only)'], ['supply', 'Supply (Supply of one place only)']]}/>
    <${Fld} l="Position (printed under the e-signature)" v=${f.position} on=${s('position')} ph="Medical Technologist"/><${Fld} l="License no." v=${f.license} on=${s('license')}/>
    <${Fld} l="Mobile number (for Forgot password)" t="tel" v=${f.phone} on=${s('phone')} ph="09171234567"/><${Fld} l="E-mail (for Forgot password)" t="email" v=${f.email} on=${s('email')}/>
    <${Fld} l="Birthday (everybody is told to greet this person)" t="date" v=${f.birthday} on=${s('birthday')}/>
    <div className="full"><span style=${{fontSize: 12.5, color: 'var(--muted)'}}>Branches this account may sign in to (none ticked = all branches)</span><div style=${{display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(210px,1fr))', gap: 4, marginTop: 6}}>${(info.branches || []).map(b => html`<label key=${b.code} className="tg2"><input type="checkbox" checked=${f.branches.includes(b.code)} onChange=${() => togB(b.code)}/>${b.name} <span className="cap">${b.code}</span></label>`)}</div></div>
    <${Fld} l="Supply place (where this person uses / requests supplies)" v=${f.location} on=${s('location')} o=${[['', 'None'], ...(info.places || []).map(p => [p.code, p.name])]}/><${Fld} l="Account is active" t="check" v=${f.active} on=${s('active')}/>
    ${f.role === 'admin' ? html`<p className="cap full">An admin can open every section and every setting.</p>` : f.role === 'supply_admin' ? html`<p className="cap full"><b>Admin supply</b> opens only Supply Inventory: all items and stock, stock in, requests from every place, locations. Nothing else in the program.</p>` : f.role === 'supply' ? html`<p className="cap full"><b>Supply</b> opens only Supply Inventory, and only the stock of the place chosen above: use stock, request supplies, receive what was sent. Choose the supply place.</p>` : html`<div className="full"><p className="cap" style=${{margin: '0 0 8px'}}>What this person can open (the menu shows only these):</p>
      <div style=${{display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 10}}>${Object.entries(PRESETS).map(([n, p]) => html`<button key=${n} type="button" className="btn" onClick=${() => setF({...f, perms: p})}>${n}</button>`)}<button type="button" className="btn" onClick=${() => setF({...f, perms: []})}>Clear</button></div>
      <div style=${{display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(190px,1fr))', gap: 6}}>${pages.map(p => html`<label key=${p} className="tg"><input type="checkbox" checked=${f.perms.includes(p)} onChange=${() => toggle(p)}/>${p}</label>`)}
      ${depts.map(([c, n]) => html`<label key=${c} className="tg"><input type="checkbox" checked=${f.perms.includes('dept:' + c)} onChange=${() => toggle('dept:' + c)}/>${n} (department)</label>`)}</div>
      <p className="cap" style=${{marginTop: 8}}>A department box lets the person open that department's worklist, results, notices and chat - and nobody else's.</p></div>`}<//>`;
}
function UsersPanel({notify}) {
  const [rows, load] = usePoll(() => API.call('/api/users'), 10000, []), [info] = usePoll(() => API.call('/api/pages'), 60000, []), [m, setM] = useState(null), [del, setDel] = useState(null);
  return html`<div><div className="hd"><h2 style=${{fontSize: 15, margin: 0}}>Accounts</h2><button className="btn fill" type="button" onClick=${() => setM({})}><${Ic} n="pc" s=${16}/> New account</button></div>
    <div className="tw"><table><thead><tr><th>Name</th><th>Username</th><th>Role</th><th>Can open</th><th>Supply place</th><th>Last sign-in</th><th>Actions</th></tr></thead><tbody>
    ${(rows || []).map(u => html`<tr key=${u.id}><td><b>${u.name}</b><small>${u.position}</small></td><td>${u.username}</td><td>${Pl(u.role)}${!u.active && html`<small>switched off</small>`}</td>
      <td style=${{maxWidth: 340}}>${u.role === 'admin' ? 'Everything' : u.role === 'supply_admin' ? 'Supply (admin)' : u.role === 'supply' ? 'Supply (own place)' : (u.perms.length ? u.perms.map(p => p.replace('dept:', '')).join(', ') : 'Nothing yet')}</td><td>${u.location || '—'}</td><td>${u.last_login ? ft(u.last_login) : 'never'}</td>
      <td><div className="act">${IB('pen', 'Edit', () => setM(u))}${IB('trash', 'Delete', () => setDel(u))}</div></td></tr>`)}</tbody></table></div>
    ${m && info && html`<${UserModal} u=${m} info=${info} notify=${notify} onClose=${() => setM(null)} onSaved=${() => { setM(null); load(); }}/>`}
    ${del && html`<${Confirm} msg=${'Delete the account of ' + del.name + '?'} yes="Delete" onNo=${() => setDel(null)} onYes=${async () => { const u = del; setDel(null); try { await API.call('/api/users/' + u.id, undefined, 'DELETE'); notify('Account deleted.'); load(); } catch (e) { notify(e.message, 1); } }}/>`}</div>`;
}

// ---------------------------------------------------------------- Tests and packages
const plain = h => String(h || '').replace(/<\/(div|p|li|h\d)>/g, '\n').replace(/<br\s*\/?>/g, '\n').replace(/<[^>]+>/g, '').replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').trim();
const toHtml = t => String(t || '').split('\n').map(l => '<div>' + (l.trim() ? l.replace(/&/g, '&amp;').replace(/</g, '&lt;') : '<br>') + '</div>').join('');
function TestModal({t, onClose, onSaved}) {
  const isNew = !t.name, rows0 = (() => { try { const r = JSON.parse(t.template || '[]'); return Array.isArray(r) ? r : []; } catch (e) { return []; } })();
  const [sup, setSup] = useState([]), [stock, setStock] = useState([]), [f, setF] = useState({...t, price: t.price}), [rows, setRows] = useState(rows0.length ? rows0 : [{name: '', unit: '', range: ''}]), [txt, setTxt] = useState(f.dept === 'LAB' ? '' : plain(t.template)), s = k => v => setF({...f, [k]: v});
  useEffect(() => { API.call('/api/supply/overview').then(r => setStock(r.items || [])).catch(() => {}); if (t.code) API.call('/api/supply/recipe?service=' + encodeURIComponent(t.code)).then(r => setSup(r.map(x => ({code: x.code, qty: x.qty, kind: x.kind})))).catch(() => {}); }, []);
  const save = async () => {
    const template = f.dept === 'LAB' ? JSON.stringify(rows.filter(r => r.name.trim())) : (txt.trim() ? toHtml(txt) : '');
    await API.call('/api/services', {code: f.code, name: f.name, dept: f.dept, price: Number(f.price) || 0, active: f.active ? 1 : 0, template});
    await API.call('/api/supply/recipe', {service: f.code, lines: sup.filter(x => x.code && Number(x.qty) > 0).map(x => ({code: x.code, qty: Number(x.qty), kind: x.kind || 'reagent'}))}); onSaved();
  };
  return html`<${AModal} title=${isNew ? 'Add test' : 'Edit test'} wide=${true} onClose=${onClose} onSave=${save}>
    <${Fld} l="Code" v=${f.code} on=${s('code')} dis=${!isNew} hint="Short, no spaces. Used on HL7 and the machines."/><${Fld} l="Test name" v=${f.name} on=${s('name')}/>
    <${Fld} l="Goes to" v=${f.dept} on=${s('dept')} o=${Object.entries(DN).filter(x => x[0] !== 'OTHER')}/><${Fld} l="Price" t="number" v=${f.price} on=${s('price')}/><${Fld} l="Active (can be charged)" t="check" v=${!!f.active} on=${s('active')} full=${true}/>
    ${f.dept === 'LAB' ? html`<div className="full"><p className="cap" style=${{margin: '0 0 6px'}}>Result lines the technologist fills in for this test:</p>${rows.map((r, i) => html`<div key=${i} className="cr" style=${{gridTemplateColumns: '1.5fr 1fr 1fr 34px'}}>
      <input className="cx" placeholder="Name (WBC)" value=${r.name} onChange=${e => setRows(rows.map((x, j) => j === i ? {...x, name: e.target.value} : x))}/><input className="cx" placeholder="Unit" value=${r.unit} onChange=${e => setRows(rows.map((x, j) => j === i ? {...x, unit: e.target.value} : x))}/>
      <input className="cx" placeholder="Reference" value=${r.range} onChange=${e => setRows(rows.map((x, j) => j === i ? {...x, range: e.target.value} : x))}/><button type="button" className="ib" aria-label="Remove line" onClick=${() => setRows(rows.filter((_, j) => j !== i))}>×</button></div>`)}
      <button className="btn" type="button" style=${{marginTop: 8}} onClick=${() => setRows([...rows, {name: '', unit: '', range: ''}])}><${Ic} n="plus" s=${14}/> Add line</button></div>`
      : html`<${Fld} l="Starting text of the report (the doctor edits it)" t="area" v=${txt} on=${setTxt} full=${true} ph=${'FINDINGS:\n\nIMPRESSION:'}/>`}
    <div className="full"><p className="cap" style=${{margin: '10px 0 6px'}}><b>Supplies used by this test</b> - taken out of the stock of the department by themselves when the test is charged (and put back if it is cancelled). Quantities are in the smallest unit (pieces, ml).</p>
      ${sup.map((x, i) => { const it = stock.find(z => z.code === x.code) || {}; return html`<div key=${i} className="cr" style=${{gridTemplateColumns: '2fr 90px 1.3fr 34px'}}>
        <select aria-label="Supply item" className="cx" value=${x.code} onChange=${e => setSup(sup.map((y, j) => j === i ? {...y, code: e.target.value} : y))}><option value="">Choose a supply…</option>${stock.map(z => html`<option key=${z.code} value=${z.code}>${z.name} · ${z.code}</option>`)}</select>
        <input aria-label=${'Quantity' + (it.unit ? ' in ' + it.unit : '')} className="cx" type="number" min="0" step="any" placeholder=${it.unit || 'qty'} value=${x.qty} onChange=${e => setSup(sup.map((y, j) => j === i ? {...y, qty: e.target.value} : y))}/>
        <select aria-label="What it is" className="cx" value=${x.kind || 'reagent'} onChange=${e => setSup(sup.map((y, j) => j === i ? {...y, kind: e.target.value} : y))}><option value="sample">Sample taking (cotton, syringe…)</option><option value="reagent">Reagent / test kit</option></select>
        <button type="button" className="ib" aria-label="Remove supply" onClick=${() => setSup(sup.filter((_, j) => j !== i))}>×</button></div>`; })}
      <button className="btn" type="button" style=${{marginTop: 8}} onClick=${() => setSup([...sup, {code: '', qty: '', kind: 'sample'}])}><${Ic} n="plus" s=${14}/> Add a supply</button>
      ${sup.some(x => x.kind === 'reagent') && html`<p className="cap" style=${{margin: '6px 0 0'}}>A reagent is used by the laboratory that RUNS the test: when the test is sent out to another branch, the other branch's stock goes down instead.</p>`}</div><//>`;
}
window.TestModal = TestModal;
function PackageModal({p, tests, onClose, onSaved}) {
  const isNew = !p.name, [f, setF] = useState({code: '', name: '', description: '', price: 0, active: 1, ...p}), [sel, setSel] = useState((p.items || []).map(i => i.code)), [q, setQ] = useState(''), s = k => v => setF({...f, [k]: v});
  const list = tests.filter(t => t.active && (!q || (t.name + t.code).toLowerCase().includes(q.toLowerCase()))), total = tests.filter(t => sel.includes(t.code)).reduce((a, t) => a + t.price, 0);
  const save = async () => { await API.call('/api/packages', {code: f.code, name: f.name, description: f.description, price: Number(f.price) || 0, active: f.active ? 1 : 0, items: sel}); onSaved(); };
  return html`<${AModal} title=${isNew ? 'Add package' : 'Edit package'} wide=${true} onClose=${onClose} onSave=${save}>
    <${Fld} l="Package code" v=${f.code} on=${s('code')} dis=${!isNew}/><${Fld} l="Package name" v=${f.name} on=${s('name')}/><${Fld} l="Package price" t="number" v=${f.price} on=${s('price')} hint=${'The tests ticked below cost ' + peso(total) + ' separately.'}/>
    <${Fld} l="Active (can be charged)" t="check" v=${!!f.active} on=${s('active')}/><${Fld} l="Description (what the patient sees)" v=${f.description} on=${s('description')} full=${true}/>
    <div className="full"><label className="se" style=${{width: '100%', marginBottom: 8}}><${Ic} n="search" s=${16}/><input placeholder="Search tests to put in the package" value=${q} onChange=${e => setQ(e.target.value)}/></label>
      <div style=${{display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(230px,1fr))', gap: 6, maxHeight: 260, overflow: 'auto'}}>${list.map(t => html`<label key=${t.code} className="tg"><input type="checkbox" checked=${sel.includes(t.code)} onChange=${() => setSel(sel.includes(t.code) ? sel.filter(x => x !== t.code) : [...sel, t.code])}/>${t.name} <small style=${{display: 'inline'}}>${DN[t.dept]} · ${peso(t.price)}</small></label>`)}</div>
      <p className="cap">${sel.length} test(s) in this package.</p></div><//>`;
}
function TestsPanel({notify}) {
  const [tests, lt] = usePoll(() => API.call('/api/services?all=1'), 15000, []), [pk, lp] = usePoll(() => API.call('/api/packages?all=1'), 15000, []), [d, setD] = useState(''), [m, setM] = useState(null), [pm, setPm] = useState(null);
  const L = (tests || []).filter(t => !d || t.dept === d);
  return html`<div><div className="hd"><h2 style=${{fontSize: 15, margin: 0}}>Tests</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap'}}>${Seg([['', 'All'], ...Object.entries(DN).filter(x => x[0] !== 'OTHER')], d, setD)}<button className="btn fill" type="button" onClick=${() => setM({code: '', name: '', dept: d || (window.RIS ? 'XRAY' : 'LAB'), price: 0, active: 1, template: ''})}><${Ic} n="pc" s=${16}/> Add test</button></div></div>
    <div className="tw" style=${{maxHeight: 360, overflow: 'auto'}}><table><thead><tr><th>Code</th><th>Test</th><th>Department</th><th>Price</th><th>Active</th><th></th></tr></thead><tbody>${L.map(x => html`<tr key=${x.code}><td><b>${x.code}</b></td><td>${x.name}</td><td>${DN[x.dept]}</td><td>${peso(x.price)}</td><td>${x.active ? 'Yes' : 'No'}</td>
      <td><div className="act">${IB('pen', 'Edit', () => setM(x))}${x.active ? IB('trash', 'Switch off', async () => { await API.call('/api/services', {code: x.code}, 'DELETE'); lt(); }) : null}</div></td></tr>`)}</tbody></table></div>
    <div className="hd" style=${{marginTop: 22}}><h2 style=${{fontSize: 15, margin: 0}}>Packages</h2><button className="btn fill" type="button" onClick=${() => setPm({})}><${Ic} n="pc" s=${16}/> Add package</button></div>
    <div className="tw"><table><thead><tr><th>Package</th><th>What is inside</th><th>Price</th><th>Active</th><th></th></tr></thead><tbody>${(pk || []).length ? pk.map(p => html`<tr key=${p.code}><td><b>${p.name}</b><small>${p.code}</small></td>
      <td style=${{maxWidth: 380}}>${p.items.map(i => i.name).join(', ')}<small>${p.items.length} tests · separately ${peso(p.list_total)}</small></td><td>${peso(p.price)}</td><td>${p.active ? 'Yes' : 'No'}</td>
      <td><div className="act">${IB('pen', 'Edit', () => setPm(p))}${p.active ? IB('trash', 'Switch off', async () => { await API.call('/api/packages', {code: p.code}, 'DELETE'); lp(); }) : null}</div></td></tr>`) : Empty(5, 'No package yet.')}</tbody></table></div>
    ${m && html`<${TestModal} t=${m} onClose=${() => setM(null)} onSaved=${() => { setM(null); lt(); notify('Test saved.'); }}/>`}
    ${pm && tests && html`<${PackageModal} p=${pm} tests=${tests} onClose=${() => setPm(null)} onSaved=${() => { setPm(null); lp(); notify('Package saved.'); }}/>`}</div>`;
}

// ---------------------------------------------------------------- Charging receipt and supply barcode label
function LogoPick({id, onChange, max = 600}) {
  const [busy, setBusy] = useState(false), [er, setEr] = useState('');
  return html`<div style=${{display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap'}}>${id ? html`<img src=${'/asset/' + id} alt="Logo" style=${{height: 56, background: '#fff', border: '1px solid var(--line)', borderRadius: 8}}/>` : html`<span className="cap">No logo</span>`}
    <button className="btn" type="button" disabled=${busy} onClick=${async () => { setBusy(true); setEr(''); try { const r = await pickImage(max); if (r) onChange(r.id); } catch (e) { setEr(e.message); } setBusy(false); }}>${id ? 'Change logo' : 'Upload logo'}</button>${id && html`<button className="btn" type="button" onClick=${() => onChange('')}>Remove</button>`}${er && html`<span className="er">${er}</span>`}</div>`;
}
function ReceiptPanel({cfg, save}) {
  const [r, setR] = useState({...cfg.receipt, lines: [...(cfg.receipt.lines || []), '', ''].slice(0, 2)}), s = k => v => setR({...r, [k]: v});
  return html`<div style=${{display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 300px', gap: 20, alignItems: 'start'}}><form className="fm" onSubmit=${e => { e.preventDefault(); save({receipt: {...r, logo_w: Number(r.logo_w), width_mm: Number(r.width_mm)}}, 'Receipt saved.'); }}>
    <div className="full"><p className="cap" style=${{margin: '0 0 6px'}}>Logo</p><${LogoPick} id=${r.logo} onChange=${s('logo')}/></div>
    <${Fld} l="Hospital / clinic name on the receipt" v=${r.title} on=${s('title')} full=${true} ph=${cfg.branch.name}/><${Fld} l="Line 1 (address)" v=${r.lines[0]} on=${v => setR({...r, lines: [v, r.lines[1]]})} full=${true}/><${Fld} l="Line 2 (phone, TIN ...)" v=${r.lines[1]} on=${v => setR({...r, lines: [r.lines[0], v]})} full=${true}/>
    <${Fld} l="Footer message" v=${r.footer} on=${s('footer')} full=${true}/><${Fld} l="Paper width" v=${r.width_mm} on=${s('width_mm')} o=${[['58', '58 mm roll'], ['80', '80 mm roll'], ['105', 'A6 slip (105 mm)'], ['148', 'A5 (148 mm)']]}/><${Fld} l="Logo width (mm)" t="number" v=${r.logo_w} on=${s('logo_w')}/>
    <${Fld} l="Show the cashier name" t="check" v=${r.show_cashier} on=${s('show_cashier')} full=${true}/><${Fld} l="Show the OBR number of each test" t="check" v=${r.show_obr} on=${s('show_obr')} full=${true}/>
    <div className="full"><button className="btn fill" type="submit">Save receipt</button></div></form>
    <div style=${{background: '#fff', color: '#111', border: '1px solid var(--line)', borderRadius: 10, padding: 14, font: '12px Arial', width: Math.min(300, (Number(r.width_mm) || 80) * 3.2), maxWidth: '100%'}}>${r.logo && html`<div style=${{textAlign: 'center'}}><img src=${'/asset/' + r.logo} alt="" style=${{width: (Number(r.logo_w) || 60) * 3.2 * 0.5, maxWidth: '100%'}}/></div>`}
      <div style=${{textAlign: 'center'}}><b style=${{fontSize: 14}}>${r.title || cfg.branch.name}</b>${r.lines.filter(Boolean).map((l, i) => html`<div key=${i}>${l}</div>`)}</div><hr/><div>INV-261119-0001</div><div><b>Juan Dela Cruz</b></div>${r.show_cashier && html`<div>Cashier: ${(window.ME || {}).name}</div>`}<hr/>
      <div style=${{display: 'flex', justifyContent: 'space-between'}}><span>Basic Check-up <small>(package)</small></span><span>₱1,200.00</span></div>${r.show_obr && html`<div style=${{fontSize: 11}}>CBC: <b>012611190001</b></div>`}<hr/><b>Total: ₱1,200.00</b><hr/><div style=${{textAlign: 'center'}}>${r.footer}</div></div></div>`;
}
function BarcodePanel({cfg, save}) {
  const [b, setB] = useState({...cfg.barcode}), s = k => v => setB({...b, [k]: v});
  return html`<div style=${{display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 300px', gap: 20, alignItems: 'start'}}><form className="fm" onSubmit=${e => { e.preventDefault(); save({barcode: {...b, width_mm: Number(b.width_mm), height_mm: Number(b.height_mm), bar_height: Number(b.bar_height)}}, 'Barcode label saved.'); }}>
    <div className="full"><p className="cap" style=${{margin: '0 0 6px'}}>Logo on the label</p><${LogoPick} id=${b.logo} onChange=${s('logo')} max=${300}/></div>
    <${Fld} l="Label width (mm)" t="number" v=${b.width_mm} on=${s('width_mm')}/><${Fld} l="Label height (mm)" t="number" v=${b.height_mm} on=${s('height_mm')}/><${Fld} l="Barcode height" t="number" v=${b.bar_height} on=${s('bar_height')}/><${Fld} l="Title line (hospital name)" v=${b.title} on=${s('title')}/>
    <${Fld} l="Show the logo" t="check" v=${b.show_logo} on=${s('show_logo')}/><${Fld} l="Show the item name" t="check" v=${b.show_name} on=${s('show_name')}/><${Fld} l="Show the code under the bars" t="check" v=${b.show_code} on=${s('show_code')}/>
    <div className="full"><button className="btn fill" type="submit">Save label</button></div></form>
    <div style=${{background: '#fff', color: '#111', border: '1px dashed #888', borderRadius: 6, padding: 6, font: '10px Arial', width: (Number(b.width_mm) || 50) * 3.4, minHeight: (Number(b.height_mm) || 25) * 3.4, textAlign: 'center', overflow: 'hidden'}}>
      ${b.show_logo && b.logo && html`<img src=${'/asset/' + b.logo} alt="" style=${{height: 20}}/>`}<div><b>${b.title || cfg.branch.name}</b></div>${b.show_name && html`<div>Disposable Gloves (M)</div>`}<${Barcode} text="GLV-M" h=${(Number(b.bar_height) || 40) * 0.8} narrow=${1.2}/>${b.show_code && html`<div>GLV-M</div>`}</div></div>`;
}

// ---------------------------------------------------------------- Result paper designer (one per department type)
const SIZES = {A4: [595, 842], Letter: [612, 792], Legal: [612, 1008], A5: [420, 595], 'Half Letter': [396, 612]};
const PAPER0 = {size: 'A4', margin: 40, body_size: 10, image_cols: 2, image_height: 190, repeat_header: false, show_patient_block: true, layout: 'classic', doc_title: 'DIAGNOSTIC IMAGING RESULT', body_indent: 26, photo: {show: false}, certify: 'I certify that I am the person medically examined whose name and picture appear on this result', verified_label: 'Verified By:',
  header: {show: true, title: '', subtitle: '', lines: [], right_lines: [], title_size: 18, height: 84, show_line: true, logo: {asset: '', x: 40, y: 18, w: 56}, title_pos: {x: 104, y: 26}},
  background: {asset: '', opacity: 0.10, x: 97, y: 271, w: 400}, signature: {asset: '', x: 390, y: 700, w: 140}, signer: {name: '', title: '', license: ''}, footer: ''};
const mergeDeep = (a, b) => { const o = {...a}; for (const k in (b || {})) o[k] = (b[k] && typeof b[k] === 'object' && !Array.isArray(b[k]) && a[k] && typeof a[k] === 'object') ? mergeDeep(a[k], b[k]) : b[k]; return o; };
function PaperPanel({kind, dept, cfg, save, notify, saveLabel}) {
  const [p, setP] = useState(() => mergeDeep(PAPER0, cfg.paper[kind] || {})), [busy, setBusy] = useState(false), [sel, setSel] = useState('');
  const [PW, PH] = SIZES[p.size] || SIZES.A4, SC_ = 380 / PW, H = p.header;
  const set = (path, v) => setP(o => { const n = JSON.parse(JSON.stringify(o)); let c = n; const ks = path.split('.'); ks.slice(0, -1).forEach(k => { c = c[k]; }); c[ks[ks.length - 1]] = v; return n; });
  const drag = (path, e, resizable) => {                      // path = 'header.logo' ...
    e.preventDefault(); e.stopPropagation(); setSel(path);
    const get = () => path.split('.').reduce((a, k) => a[k], p), o = get(), sx = e.clientX, sy = e.clientY, ox = o.x, oy = o.y, ow = o.w;
    const mv = ev => { const dx = (ev.clientX - sx) / SC_, dy = (ev.clientY - sy) / SC_;
      if (resizable) set(path + '.w', Math.max(24, Math.round(ow + dx))); else { set(path + '.x', Math.max(0, Math.min(PW - 20, Math.round(ox + dx)))); set(path + '.y', Math.max(0, Math.min(PH - 10, Math.round(oy + dy)))); } };
    const up = () => { window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up); };
    window.addEventListener('pointermove', mv); window.addEventListener('pointerup', up);
  };
  const box = (path, o, child, resizable = true, label) => html`<div key=${path} onPointerDown=${e => drag(path, e, false)} title=${label + ' - drag to move'} style=${{position: 'absolute', left: o.x * SC_, top: o.y * SC_, width: o.w ? o.w * SC_ : 'auto', cursor: 'move', touchAction: 'none',
    outline: sel === path ? '2px solid #4FB3A9' : '1px dashed rgba(80,120,115,.55)', background: 'rgba(255,255,255,.01)'}}>${child}${resizable && html`<span onPointerDown=${e => drag(path, e, true)} title="Drag to resize" style=${{position: 'absolute', right: -5, bottom: -5, width: 11, height: 11, background: '#4FB3A9', borderRadius: 3, cursor: 'nwse-resize'}}></span>`}</div>`;
  const img = (id, alt, ph) => id ? html`<img src=${'/asset/' + id} alt=${alt} draggable="false" style=${{width: '100%', display: 'block', pointerEvents: 'none'}}/>` : html`<div style=${{height: 36, display: 'grid', placeItems: 'center', fontSize: 10, color: '#678'}}>${ph}</div>`;
  const up = async (path, max) => { setBusy(true); try { const r = await pickImage(max); if (r) set(path, r.id); } catch (e) { notify(e.message, 1); } setBusy(false); };
  const preview = async () => { setBusy(true); try { const r = await API.call('/api/paper/preview', {dept, paper: p}); const bin = atob(r.pdf), a = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i); window.open(URL.createObjectURL(new Blob([a], {type: 'application/pdf'})), '_blank'); } catch (e) { notify(e.message, 1); } setBusy(false); };
  const sg = p.signature, bg = p.background;
  return html`<div style=${{display: 'grid', gridTemplateColumns: (PW * SC_ + 4) + 'px minmax(0,1fr)', gap: 22, alignItems: 'start'}}>
    <div><div onPointerDown=${() => setSel('')} style=${{position: 'relative', width: PW * SC_, height: PH * SC_, background: '#fff', border: '1px solid var(--line)', boxShadow: '0 4px 18px rgba(0,0,0,.12)', overflow: 'hidden', userSelect: 'none'}}>
      ${bg.asset && html`<div style=${{opacity: bg.opacity}}>${box('background', bg, img(bg.asset, 'Background', ''), true, 'Background')}</div>`}
      <div style=${{position: 'absolute', left: p.margin * SC_, right: p.margin * SC_, top: (H.show ? H.height : p.margin) * SC_ + 2, bottom: 24 * SC_, border: '1px dashed #ddd', pointerEvents: 'none'}}></div>
      ${H.show && html`<div style=${{position: 'absolute', left: 0, right: 0, top: H.height * SC_, borderTop: H.show_line ? '1px solid #999' : '1px dotted #ddd', pointerEvents: 'none'}}></div>`}
      ${H.show && box('header.logo', H.logo, img(H.logo.asset, 'Logo', 'LOGO'), true, 'Logo')}
      ${H.show && box('header.title_pos', {x: H.title_pos.x, y: H.title_pos.y}, html`<div style=${{whiteSpace: 'nowrap', pointerEvents: 'none'}}><div style=${{font: 'bold ' + H.title_size * SC_ + 'px Arial'}}>${H.title || cfg.branch.name || 'Hospital name'}</div>${[H.subtitle, ...(H.lines || [])].filter(Boolean).map((l, i) => html`<div key=${i} style=${{font: 9 * SC_ + 'px Arial', color: '#555'}}>${l}</div>`)}</div>`, false, 'Header text')}
      ${H.show && html`<div style=${{position: 'absolute', right: p.margin * SC_, top: 28 * SC_, textAlign: 'right', font: 'bold ' + 14 * SC_ + 'px Arial', pointerEvents: 'none'}}>OBR No.<br/>012611190001</div>`}
      <div style=${{position: 'absolute', left: (p.margin) * SC_, top: (H.show ? H.height + 8 : p.margin + 6) * SC_, right: p.margin * SC_, font: 9 * SC_ + 'px Arial', color: '#444', pointerEvents: 'none'}}>${p.show_patient_block ? 'Patient: Juan S Dela Cruz · Age/Sex 46 / M · Test ...' : ''}<div style=${{height: 8}}></div><div style=${{background: '#eee', height: 60 * SC_, marginTop: 6}}></div><div style=${{background: '#f3f3f3', height: 8 * SC_, marginTop: 6, width: '70%'}}></div></div>
      ${box('signature', sg, html`<div>${img(sg.asset, 'E-signature', 'E-SIGN')}<div style=${{borderTop: '1px solid #666', font: 'bold ' + 9 * SC_ + 'px Arial', paddingTop: 2, pointerEvents: 'none'}}>${p.signer.name || 'Signer name'}</div><div style=${{font: 8 * SC_ + 'px Arial', color: '#555'}}>${p.signer.title}${p.signer.license ? ' · Lic. ' + p.signer.license : ''}</div></div>`, true, 'E-signature')}
      <div style=${{position: 'absolute', left: p.margin * SC_, bottom: 8 * SC_, font: 8 * SC_ + 'px Arial', color: '#777', pointerEvents: 'none'}}>${p.footer}</div></div>
      <p className="cap" style=${{marginTop: 8}}>Drag the logo, header text, background and e-signature to move them. Drag the green corner to resize.</p></div>
    <div><div className="fm" style=${{gridTemplateColumns: 'repeat(2,minmax(0,1fr))'}}>
      <${Fld} l="Paper size" v=${p.size} on=${v => set('size', v)} o=${Object.keys(SIZES)}/><${Fld} l="Margin (pt)" t="number" v=${p.margin} on=${v => set('margin', Number(v))}/>
      <${Fld} l="Header: show it" t="check" v=${H.show} on=${v => set('header.show', v)}/><${Fld} l="Header line" t="check" v=${H.show_line} on=${v => set('header.show_line', v)}/>
      <${Fld} l="Hospital name in the header" v=${H.title} on=${v => set('header.title', v)} full=${true} ph=${cfg.branch.name}/><${Fld} l="Sub-title (department / address)" v=${H.subtitle} on=${v => set('header.subtitle', v)} full=${true}/>
      <${Fld} l="More header lines (one per line)" t="area" v=${(H.lines || []).join('\n')} on=${v => set('header.lines', v.split('\n'))} full=${true}/><${Fld} l="Right box in the header (branch name, address, hours - one per line)" t="area" v=${(H.right_lines || []).join('\n')} on=${v => set('header.right_lines', v.split('\n'))} full=${true}/>
      ${kind !== 'lab' && kind !== 'ecg' && html`<${Fld} l="Sheet style" v=${p.layout} on=${v => set('layout', v)} o=${[['imaging', 'Imaging sheet (patient table, photo, verified by, radiologist)'], ['classic', 'Classic (simple header + patient block)']]} full=${true}/>
      ${p.layout === 'imaging' && html`<${Fld} l="Title under the patient table" v=${p.doc_title} on=${v => set('doc_title', v)}/><${Fld} l="Text indent (pt)" t="number" v=${p.body_indent} on=${v => set('body_indent', Number(v))}/><${Fld} l="Print the patient photo" t="check" v=${(p.photo || {}).show} on=${v => set('photo.show', v)}/><${Fld} l="Line under the photo" v=${p.certify} on=${v => set('certify', v)} full=${true}/>`}`}
      <${Fld} l="Header text size" t="number" v=${H.title_size} on=${v => set('header.title_size', Number(v))}/><${Fld} l="Header height (pt)" t="number" v=${H.height} on=${v => set('header.height', Number(v))}/>
      <div className="full" style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}><button className="btn" type="button" disabled=${busy} onClick=${() => up('header.logo.asset', 500)}>${H.logo.asset ? 'Change logo' : 'Upload logo'}</button>${H.logo.asset && html`<button className="btn" type="button" onClick=${() => set('header.logo.asset', '')}>Remove logo</button>`}</div>
      <div className="full" style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}><button className="btn" type="button" disabled=${busy} onClick=${() => up('background.asset', 1000)}>${bg.asset ? 'Change background' : 'Upload background branding'}</button>${bg.asset && html`<button className="btn" type="button" onClick=${() => set('background.asset', '')}>Remove</button>`}</div>
      ${bg.asset && html`<label className="full">Background strength ${Math.round(bg.opacity * 100)}%<input type="range" min="2" max="40" value=${Math.round(bg.opacity * 100)} onChange=${e => set('background.opacity', e.target.value / 100)}/></label>`}
      <div className="full" style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}><button className="btn" type="button" disabled=${busy} onClick=${() => up('signature.asset', 500)}>${sg.asset ? 'Change e-signature' : 'Upload default e-signature'}</button>${sg.asset && html`<button className="btn" type="button" onClick=${() => set('signature.asset', '')}>Remove</button>`}
        <span className="cap">Each person can also add their own e-signature in Security; it is used when they sign.</span></div>
      <${Fld} l="Default signer name" v=${p.signer.name} on=${v => set('signer.name', v)}/><${Fld} l="Title" v=${p.signer.title} on=${v => set('signer.title', v)}/><${Fld} l="License no." v=${p.signer.license} on=${v => set('signer.license', v)}/>
      <${Fld} l="Footer text" v=${p.footer} on=${v => set('footer', v)} full=${true}/><${Fld} l="Text size" t="number" v=${p.body_size} on=${v => set('body_size', Number(v))}/><${Fld} l="Pictures per row" v=${String(p.image_cols)} on=${v => set('image_cols', Number(v))} o=${['1', '2', '3', '4']}/>
      <${Fld} l="Picture height (pt)" t="number" v=${p.image_height} on=${v => set('image_height', Number(v))}/><${Fld} l="Show the patient block" t="check" v=${p.show_patient_block} on=${v => set('show_patient_block', v)}/><${Fld} l="Repeat the header on every page" t="check" v=${p.repeat_header} on=${v => set('repeat_header', v)} full=${true}/></div>
      <div style=${{display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap'}}><button className="btn fill" type="button" onClick=${() => save({paper: {[kind]: p}}, 'Result paper saved.')}>${saveLabel || 'Save paper'}</button><button className="btn" type="button" disabled=${busy} onClick=${preview}><${Ic} n="file" s=${14}/> Preview PDF</button><button className="btn" type="button" onClick=${() => setP(PAPER0)}>Reset to default</button></div></div></div>`;
}

window.PaperPanel = PaperPanel; window.mergePaper = mergeDeep;       // the report window reuses the designer
// ---------------------------------------------------------------- Settings screen: one button per setting
const GRID_ALL = [['profile', 'user', 'Profile & notifications', 'Your name, email and notice choices'], ['users', 'users', 'Users & access', 'Create accounts; choose what each person can open'], ['tests', 'flask', 'Tests & packages', 'Add tests and packages for charging'],
  ['receipt', 'card', 'Charging receipt', 'Logo, header and footer of the receipt'], ['barcode', 'box', 'Supply barcode label', 'Barcode label size and logo'],
  ['paper:lab', 'flask', 'Result paper: Laboratory', 'Header, logo, background, e-signature'], ['paper:xray', 'xray', 'Result paper: X-ray', 'Header, logo, background, e-signature'], ['paper:us', 'wave', 'Result paper: Ultrasound', 'Header, logo, background, e-signature'],
  ['paper:ecg', 'heart', 'Result paper: ECG / Echo', 'Header, logo, background, e-signature'], ['folders', 'folder', 'HL7 & PDF folders', 'Where files are read and saved, extra HL7 / PDF paths'], ['sendout', 'send', 'Send Out', 'Receiving, folder and first branch for send out'], ['machines', 'pulse', 'Machines & HCLAB', 'Sysmex, HCLAB, X-ray, ultrasound, ECG'],
  ['monitor', 'pulse', 'HL7 monitor', 'Live folders and messages'], ['hl7', 'file', 'HL7 & foreign formats', 'WEBCIMS and other systems'], ['sms', 'msg', 'SMS settings', 'Modem and automatic texts'], ['smslog', 'msg', 'SMS monitor', 'Sent and waiting messages'], ['branches', 'users', 'Branches', 'Branch list (CALA, INFA ...), sync'], ['charging', 'card', 'Charging lists', 'Discount types, Hmo / Company, Guarantors'], ['email', 'msg', 'E-mail', 'Used to send the forgot-password code']];
// the RIS edition: no laboratory / ECG paper, no send out, no supply barcode; the MWL server button is added after Machines
const RIS_HIDE = ['barcode', 'paper:lab', 'paper:ecg', 'sendout'];
const GRID = window.RIS ? GRID_ALL.filter(x => !RIS_HIDE.includes(x[0])).flatMap(x => x[0] === 'machines'
  ? [['mwl', 'pulse', 'MWL server', 'Worklist server: gives the X-ray / ultrasound machines their patient list'], ['machines', 'pulse', 'Machines', 'X-ray and ultrasound machines (DICOM, folder)']] : [x]) : GRID_ALL;
function MwlTab({cfg, save, notify}) {
  const m0 = cfg.mwl || {}, [m, setM] = useState({enabled: !!m0.enabled, url: m0.url || 'http://127.0.0.1:8770', token: '', sync_days: m0.sync_days || 3}), [busy, setBusy] = useState(false),
    [st, loadSt] = usePoll(() => API.call('/api/mwl/status'), 4000, []), k = x => v => setM({...m, [x]: v});
  const patch = () => ({mwl: {enabled: !!m.enabled, url: String(m.url || '').trim(), token: m.token || '••••', sync_days: Number(m.sync_days) || 3}});
  const run = async (path, body, okMsg) => { setBusy(true); try { await API.call('/api/settings', patch()); const r = await API.call(path, body || {}); notify(r.message || okMsg, r.ok === false); } catch (e) { notify(e.message, 1); } setBusy(false); loadSt(); };
  return html`<div><form className="fm" onSubmit=${e => { e.preventDefault(); save(patch(), 'MWL settings saved.').then(loadSt); }}>
    <p className="cap full" style=${{margin: 0}}>The <b>MWL server</b> (Evergreen MWL Server) is a small program that gives the X-ray and ultrasound machines their list of patients (DICOM Modality Worklist). When you charge an X-ray or ultrasound test, this RIS sends the exam to it; when the machine starts or finishes the exam, the MWL server tells us.
      On the machine, set: worklist server = the IP of the computer that runs the MWL server, port 11112, AE title EVERGREENMWL (as shown on the MWL server's screen).</p>
    <${Fld} l="Use the MWL server (switch on after the MWL server is running)" t="check" v=${m.enabled} on=${k('enabled')} full=${true}/>
    <${Fld} l="MWL server address" v=${m.url} on=${k('url')} ph="http://127.0.0.1:8770" hint="Same computer: http://127.0.0.1:8770. Another computer: http://192.168.x.x:8770 (set its api host to 0.0.0.0 in config.json)."/>
    <${Fld} l=${'Token' + (m0.token ? ' (saved - type to change)' : '')} t="password" v=${m.token} on=${k('token')} hint="Copy it from the MWL server screen: Settings > Shared token. The same word is used both ways."/>
    <${Fld} l="Send the open exams of the last (days), every minute" t="number" v=${m.sync_days} on=${k('sync_days')}/>
    <div className="full" style=${{display: 'flex', gap: 8, flexWrap: 'wrap'}}><button className="btn fill" type="submit">Save</button>
      <button className="btn" type="button" disabled=${busy} onClick=${() => run('/api/mwl/test')}>Save and test connection</button>
      <button className="btn" type="button" disabled=${busy} onClick=${() => run('/api/mwl/sync', {days: 7})}>Send all open exams now</button>
      <button className="btn" type="button" disabled=${busy} onClick=${() => run('/api/mwl/sync', {days: 30, everything: true})}>Resend the last 30 days (also finished)</button></div></form>
    <h3 style=${{margin: '18px 0 6px', fontSize: 14}}>State</h3>
    <div className="tw"><table><tbody>
      <tr><td>Link</td><td>${st && st.enabled ? Pl('OK') : Pl('off')}${st && st.last_error ? html`<small style=${{color: 'var(--red, #c0392b)'}}>${st.last_error}</small>` : null}</td></tr>
      <tr><td>Last answer from the MWL server</td><td>${st && st.last_ok ? ft(st.last_ok) : 'none yet'}</td></tr>
      <tr><td>Exams sent (since the program started)</td><td>${st ? st.pushed : 0}</td></tr></tbody></table></div></div>`;
}
function ChargingTab({cfg, save}) {
  const c = cfg.charging || {}, [dis, setDis] = useState((c.discounts || []).map(x => ({...x}))), [hmo, setHmo] = useState((c.hmo || []).join('\n')), [gua, setGua] = useState((c.guarantors || []).join('\n')), [exc, setExc] = useState((c.expense_categories || []).join('\n')), [later, setLater] = useState(c.allow_pay_later !== false);
  const upd = (i, o) => setDis(dis.map((x, j) => j === i ? {...x, ...o} : x)), lines = t => [...new Set(t.split('\n').map(x => x.trim()).filter(Boolean))];
  return html`<form className="fm" onSubmit=${e => { e.preventDefault(); save({charging: {discounts: dis.filter(x => x.name.trim()).map(x => ({name: x.name.trim(), pct: Number(x.pct) || 0, id_required: !!x.id_required, min_age: Number(x.min_age) || 0})), hmo: lines(hmo), guarantors: lines(gua), expense_categories: lines(exc), allow_pay_later: later}}, 'Charging lists saved.'); }}>
    <div className="full"><b>Discount types</b><p className="cap" style=${{margin: '2px 0 8px'}}>Shown in the Discount Type drop-down of the cashier. Tick "ID needed" when the cashier must type the card number. "Age from" blocks the discount for a younger patient (Senior Citizen = 60).</p>
      <div style=${{display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 90px 90px 90px 40px', gap: 6, alignItems: 'center'}}><span className="cap">Name</span><span className="cap">Percent</span><span className="cap">Age from</span><span className="cap">ID needed</span><span></span>
      ${dis.map((x, i) => html`<${React.Fragment} key=${i}><input aria-label="Discount name" className="cx" value=${x.name} onChange=${e => upd(i, {name: e.target.value})}/><input aria-label="Percent" className="cx" type="number" min="0" max="100" value=${x.pct} onChange=${e => upd(i, {pct: e.target.value})}/><input aria-label="Age from (0 = any age)" className="cx" type="number" min="0" max="120" placeholder="any" value=${x.min_age || ''} onChange=${e => upd(i, {min_age: e.target.value})}/><label className="tg2"><input type="checkbox" checked=${!!x.id_required} onChange=${e => upd(i, {id_required: e.target.checked})}/></label>${IB('trash', 'Remove', () => setDis(dis.filter((_, j) => j !== i)))}<//>`)}</div>
      <button className="btn" type="button" style=${{marginTop: 8}} onClick=${() => setDis([...dis, {name: '', pct: 0, id_required: false}])}><${Ic} n="pc" s=${14}/> Add a discount</button></div>
    <${Fld} l="Hmo / Company (one per line)" t="area" v=${hmo} on=${setHmo} full=${true}/>
    <${Fld} l="Kinds of expense (one per line) - shown in Charging > Expenses" t="area" v=${exc} on=${setExc} full=${true}/>
    <${Fld} l="Allow 'Pay later' in the cashier (the balance is collected in Charging > Unpaid)" t="check" v=${later} on=${setLater} full=${true}/>
    <${Fld} l="Guarantor (one per line). A charge with a guarantor needs no payment now: the amount is counted as 'charged to guarantor' in the day report." t="area" v=${gua} on=${setGua} full=${true}/>
    <div className="full"><button className="btn fill" type="submit">Save lists</button></div></form>`;
}
const MAIL_PRESETS = {gmail: {host: 'smtp.gmail.com', port: 587, security: 'starttls'}, outlook: {host: 'smtp.office365.com', port: 587, security: 'starttls'}, yahoo: {host: 'smtp.mail.yahoo.com', port: 465, security: 'ssl'}};
function EmailTab({cfg, save, notify}) {
  const [m, setM] = useState({...cfg.smtp, password: '', security: cfg.smtp.security || (cfg.smtp.tls === false ? 'none' : 'starttls'), verify: cfg.smtp.verify !== false}), [to, setTo] = useState(''), [busy, setBusy] = useState(false), [log, loadLog] = usePoll(() => API.call('/api/email/log'), 8000, []), k = x => v => setM({...m, [x]: v});
  const patch = () => { const o = {...m, port: Number(m.port) || 587, tls: m.security === 'starttls'}; if (!o.password) o.password = '••••'; return {smtp: o}; };
  const test = async () => { setBusy(true); try { await API.call('/api/settings', patch()); await API.call('/api/email/test', {to}); notify('Test e-mail sent to ' + to + '. Check the inbox (and spam).'); } catch (e) { notify(e.message, 1); } setBusy(false); loadLog(); };
  return html`<div><form className="fm" onSubmit=${e => { e.preventDefault(); save(patch(), 'E-mail settings saved. Press Send test to check them.'); }}>
    <p className="cap full" style=${{margin: 0}}>The 'Forgot password' code goes by SMS (when the account has a mobile number and SMS is really on, not Demo) and by e-mail (when the account has an e-mail address). Choose your mail service, type the account and its <b>app password</b>, then press Send test.</p>
    <div className="full" style=${{display: 'flex', gap: 8, flexWrap: 'wrap'}}>${[['gmail', 'Gmail'], ['outlook', 'Outlook / Microsoft 365'], ['yahoo', 'Yahoo']].map(([id, t]) => html`<button key=${id} className="btn" type="button" onClick=${() => setM({...m, ...MAIL_PRESETS[id]})}>${t}</button>`)}<span className="cap" style=${{alignSelf: 'center'}}>fills the server and port</span></div>
    <${Fld} l="SMTP server" v=${m.host} on=${k('host')} ph="smtp.gmail.com"/><${Fld} l="Port" t="number" v=${m.port} on=${k('port')}/>
    <${Fld} l="Secure connection" v=${m.security} on=${k('security')} o=${[['starttls', 'STARTTLS (port 587)'], ['ssl', 'SSL (port 465)'], ['none', 'None (port 25, a mail server inside the hospital)']]}/>
    <${Fld} l="User name (the e-mail address)" v=${m.user} on=${k('user')}/><${Fld} l=${'App password' + (cfg.smtp.password ? ' (saved - type to change)' : '')} t="password" v=${m.password} on=${k('password')} hint="Not your normal password. Gmail: Google Account > Security > 2-Step Verification > App passwords."/>
    <${Fld} l="Send from (leave empty = the user name)" v=${m.from} on=${k('from')}/><${Fld} l="Check the server certificate (untick only for a mail server inside the hospital)" t="check" v=${m.verify} on=${k('verify')}/>
    <div className="full" style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}><button className="btn fill" type="submit">Save</button><input aria-label="Send a test to" className="cx" placeholder="send a test to: name@mail.com" value=${to} onChange=${e => setTo(e.target.value)} style=${{minWidth: 240}}/>
      <button className="btn" type="button" disabled=${busy || !to.trim()} onClick=${test}>${busy ? 'Sending…' : 'Save and send test'}</button></div></form>
    <h3 style=${{margin: '18px 0 6px', fontSize: 14}}>Recent messages (forgot-password codes and tests)</h3>
    <div className="tw"><table><thead><tr><th>Time</th><th>What</th><th>To</th><th>Result</th></tr></thead><tbody>${(log || []).length ? log.map((x, i) => html`<tr key=${i}><td>${ft(x.ts)}</td><td>${x.kind}</td><td>${x.target}</td><td>${x.ok ? html`<span className="pill gr">sent</span>` : html`<span className="pill rd">failed</span>`}<small>${x.detail}</small></td></tr>`) : html`<tr><td colSpan="4" className="cap" style=${{textAlign: 'center'}}>Nothing yet.</td></tr>`}</tbody></table></div></div>`;
}
const OrigSettings = EX.Settings;
function SettingsHome(props) {
  const {notify} = props, [pn_, setPn] = useState(''), [cfg, setCfg] = useState(null), [err, setErr] = useState('');
  useEffect(() => { API.call('/api/settings').then(setCfg).catch(e => setErr(e.message)); }, []);
  const save = async (patch, msg) => { try { setCfg(await API.call('/api/settings', patch)); notify(msg || 'Settings saved.'); } catch (e) { notify(e.message, 1); } };
  if (!pn_) return html`<div className="g">${GRID.map(([k, ic, t, c]) => html`<section key=${k} className="card s3" role="button" tabIndex="0" onClick=${() => setPn(k)} onKeyDown=${e => e.key === 'Enter' && setPn(k)} style=${{cursor: 'pointer'}}><div className="ct"><span className="ci"><${Ic} n=${ic}/></span>${t}</div><p className="cap">${c}</p></section>`)}</div>`;
  const item = GRID.find(x => x[0] === pn_), body = (() => {
    if (pn_ === 'profile') return html`<${OrigSettings} ...${props}/>`;
    if (!cfg) return html`<p className="cap">${err || 'Loading…'}</p>`;
    if (pn_ === 'users') return html`<${UsersPanel} notify=${notify}/>`; if (pn_ === 'tests') return html`<${TestsPanel} notify=${notify}/>`;
    if (pn_ === 'receipt') return html`<${ReceiptPanel} cfg=${cfg} save=${save}/>`; if (pn_ === 'barcode') return html`<${BarcodePanel} cfg=${cfg} save=${save}/>`;
    if (pn_.startsWith('paper:')) { const k = pn_.slice(6); return html`<${PaperPanel} key=${k} kind=${k} dept=${{lab: 'LAB', xray: 'XRAY', us: 'US', ecg: 'ECG'}[k]} cfg=${cfg} save=${save} notify=${notify}/>`; }
    if (pn_ === 'folders') return html`<${FoldersTab} cfg=${cfg} save=${save}/>`; if (pn_ === 'sendout') return html`<${SendOutTab} cfg=${cfg} save=${save}/>`; if (pn_ === 'machines') return html`<${MachinesTab} cfg=${cfg} save=${save} notify=${notify}/>`; if (pn_ === 'mwl') return html`<${MwlTab} cfg=${cfg} save=${save} notify=${notify}/>`;
    if (pn_ === 'monitor') return html`<${Hl7Monitor} notify=${notify}/>`; if (pn_ === 'hl7') return html`<${Hl7Tab} cfg=${cfg} save=${save} notify=${notify}/>`;
    if (pn_ === 'sms') return html`<${SmsTab} cfg=${cfg} save=${save}/>`; if (pn_ === 'smslog') return html`<${SmsPage} notify=${notify}/>`; if (pn_ === 'branches') return html`<${BranchTab} cfg=${cfg} save=${save} notify=${notify}/>`; if (pn_ === 'charging') return html`<${ChargingTab} cfg=${cfg} save=${save}/>`; if (pn_ === 'email') return html`<${EmailTab} cfg=${cfg} save=${save} notify=${notify}/>`;
    return null; })();
  return html`<section className="card"><div className="hd"><h2><button className="ib" type="button" aria-label="Back to settings" onClick=${() => setPn('')} style=${{marginRight: 8}}><${Ic} n="back" s=${16}/></button>${item[2]}</h2></div>${body}</section>`;
}

// ---------------------------------------------------------------- Security (own password + e-signature) and Log Out
function Security({notify}) {
  const me = window.ME || {}, [er, setEr] = useState(''), [ok, setOk] = useState(false), [pr, setPr] = useState({position: me.position || '', license: me.license || '', sig: me.sig_asset || ''});
  return html`<div className="g"><section className="card s6"><div className="hd"><h2>Security</h2></div>${me.must_change && html`<p className="er" role="alert">Please change the first password now.</p>`}<form className="fm" onSubmit=${async e => { e.preventDefault(); const d = Object.fromEntries(new FormData(e.target)); setOk(false);
    if (!d.cur || !d.nw || !d.cf) return setEr('Fill in all password fields.'); if (d.nw.length < 6) return setEr('The new password must be at least 6 characters.'); if (d.nw !== d.cf) return setEr('The new password and confirmation do not match.');
    try { await API.call('/api/auth/password', {current: d.cur, new: d.nw}); setEr(''); setOk(true); e.target.reset(); } catch (x) { setEr(x.message); } }}>
    <label className="full">Current password<input name="cur" type="password" autoComplete="current-password"/></label><label>New password<input name="nw" type="password" autoComplete="new-password"/></label><label>Confirm new password<input name="cf" type="password" autoComplete="new-password"/></label>
    <div className="full"><button className="btn" type="submit">Update password</button>${ok && html`<span className="cap" style=${{marginLeft: 10}}>Password updated.</span>`}${er && html`<span className="er" role="alert" style=${{marginLeft: 10}}>${er}</span>`}</div></form></section>
  <section className="card s6"><div className="hd"><h2>My e-signature</h2></div><p className="cap" style=${{marginTop: 0}}>Used on the results you sign. Sign on white paper, take a photo, upload it.</p>
    <div className="fm"><${Fld} l="Position" v=${pr.position} on=${v => setPr({...pr, position: v})} ph="Radiologic Technologist"/><${Fld} l="License no." v=${pr.license} on=${v => setPr({...pr, license: v})}/></div>
    <div style=${{margin: '12px 0'}}><${LogoPick} id=${pr.sig} onChange=${v => setPr({...pr, sig: v})} max=${500}/></div>
    <button className="btn fill" type="button" onClick=${async () => { try { const r = await API.call('/api/me/profile', {position: pr.position, license: pr.license, sig_asset: pr.sig}); Object.assign(window.ME, r); notify('Saved.'); } catch (e) { notify(e.message, 1); } }}>Save</button></section></div>`;
}
function LogOut() {
  useEffect(() => { API.call('/api/auth/logout', {}).catch(() => {}).then(() => { window.__ACT = 'Home'; location.reload(); }); }, []);
  return html`<section className="card" style=${{textAlign: 'center', padding: 40}}><p className="cap">Signing out…</p></section>`;
}
Object.assign(EX, {Settings: SettingsHome, Security, 'Log Out': LogOut});
})();
