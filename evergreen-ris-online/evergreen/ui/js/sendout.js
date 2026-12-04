// SEND OUT: the laboratory sends patients' tests to the laboratory of another branch (machine broken / test not available there).
//   Batches   make a batch: sending branch = the branch you signed in with, pick the receiving branch, pick the day, tick patients, Submit.
//   Incoming  batches other branches sent to YOUR laboratory (they go into HCLAB by themselves; "Receive" if your lab turned that off).
//   Results   results that came back for the batches YOU sent (the PDF also sits in Laboratory > Results as usual).
(function () {
const {useState, useEffect, useRef} = React;
const {ft, Pl, Empty, usePoll, Seg, Fld, AModal, IB, printPdf, todayISO} = window.UI;
Object.assign(P, {
  table: '<path d="M3 5h18v14H3zM3 10h18M9 5v14"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>'
});
Object.assign(PILL, {Draft: 'gy', Sent: 'lm2', 'In progress': 'lm2', Received: 'tl', Done: 'gr', Resulted: 'gr', Pending: 'yl'});

const bd = s => { const d = String(s || '').replace(/\D/g, ''); return d.length === 8 ? d.slice(4, 6) + '-' + d.slice(6, 8) + '-' + d.slice(0, 4) : '—'; };
const sx = s => ({M: 'MALE', F: 'FEMALE'})[s] || '—';
const nm = p => { const l = (p.last || '').trim(), r = [p.first, p.middle, p.suffix].filter(Boolean).join(' '); return [l, r].filter(Boolean).join(', ') || '—'; };
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'})[c]);
const hm = ts => { if (!ts) return ''; const d = new Date(ts * 1000); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };

async function download(id) {                                    // "Generate Excel": a .csv that Excel opens
  const r = await API.call('/api/sendout/csv/' + encodeURIComponent(id));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([r.text], {type: 'text/csv;charset=utf-8'})); a.download = r.filename;
  document.body.appendChild(a); a.click(); a.remove();
}
function printBatch(b) {                                         // the paper that travels with the specimens
  const w = window.open('', '_blank'); if (!w) return false;
  const rows = (b.items || []).filter(i => i.status !== 'Cancelled').map((i, k) => '<tr><td>' + (k + 1) + '</td><td>' + esc(i.src_obr) + '</td><td>' + esc(i.patient_id) + '</td><td>' + esc(nm(i.patient)) + '</td><td>' + bd(i.patient.birth) + '</td><td>' + sx(i.patient.sex) + '</td><td>' + esc(i.grp) + '</td><td>' + esc(i.name) + '</td></tr>').join('');
  w.document.write('<!doctype html><title>' + esc(b.batch_no) + '</title><style>body{font:13px Arial,sans-serif;margin:24px}h2{margin:0 0 4px}table{border-collapse:collapse;width:100%;margin-top:12px}td,th{border:1px solid #888;padding:4px 6px;text-align:left}th{background:#eee}.sg{display:flex;gap:60px;margin-top:48px}.sg div{border-top:1px solid #000;padding-top:4px;width:240px}</style>' +
    '<h2>SEND OUT  ' + esc(b.batch_no) + '</h2><div>From <b>' + esc(b.from_name) + '</b> to <b>' + esc(b.to_name) + '</b> · ' + esc(ft(b.submitted || b.created)) + ' · ' + b.patients + ' patient(s), ' + b.tests + ' test(s)</div>' + (b.note ? '<div>Note: ' + esc(b.note) + '</div>' : '') +
    '<table><thead><tr><th>#</th><th>Order No</th><th>Patient No</th><th>Patient Name</th><th>Birthdate</th><th>Gender</th><th>Group</th><th>Examination</th></tr></thead><tbody>' + rows + '</tbody></table>' +
    '<div class="sg"><div>Sent by (name / signature)</div><div>Received by (name / signature)</div></div>');
  w.document.close(); w.focus(); setTimeout(() => w.print(), 300); return true;
}

// ---------------------------------------------------------------- the "Add patient" window: pick a day, tick patients / tests
function AddPatients({cur, onClose, onPick}) {
  const [day, setDay] = useState(todayISO()), [q, setQ] = useState(''), [grp, setGrp] = useState(''), [sel, setSel] = useState({});
  const [rows, , err] = usePoll(() => API.call('/api/sendout/candidates?day=' + day + '&q=' + encodeURIComponent(q)), 5000, [day, q]);
  const all = rows || [];
  const groups = [...new Set(all.map(r => r.group))].sort();
  const shown = all.filter(r => !grp || r.group === grp);
  const free = r => r.ok;                                         // still pending and in no batch
  const pats = []; shown.forEach(r => { let p = pats.find(x => x.id === r.patient_id); if (!p) { p = {id: r.patient_id, name: r.name, birth: r.birth, sex: r.sex, tests: []}; pats.push(p); } p.tests.push(r); });
  const can = shown.filter(free), allOn = can.length > 0 && can.every(r => sel[r.obr]);
  const n = Object.keys(sel).filter(k => sel[k]).length;
  const setMany = (list, on) => setSel(s => { const c = {...s}; list.forEach(r => { if (on) c[r.obr] = true; else delete c[r.obr]; }); return c; });
  const badge = r => r.in_batch === cur ? html`<span className="pill gr">in this batch</span>` : r.in_batch ? html`<span className="pill gy" title="This test is already in another batch">${r.in_batch}</span>` : null;
  return html`<${AModal} title="Add patient" wide="xl" onClose=${onClose} label=${n ? 'Add ' + n + ' test(s) to the batch' : 'Add'} onSave=${async () => { if (!n) throw new Error('Tick at least one patient or test.'); await onPick(Object.keys(sel).filter(k => sel[k])); onClose(); }}>
    <div className="full so-bar">
      <label className="se" style=${{width: 160}}><input type="date" aria-label="Order date" value=${day} max=${todayISO()} onChange=${e => e.target.value && (setDay(e.target.value), setSel({}))}/></label>
      <button className="btn" type="button" onClick=${() => { setDay(todayISO()); setSel({}); }}>Today</button>
      <label className="se" style=${{width: 230}}><${Ic} n="search" s=${16}/><input placeholder="Patient name, number or test" value=${q} onChange=${e => setQ(e.target.value)}/></label>
      <label className="so-all"><input type="checkbox" checked=${allOn} disabled=${!can.length} onChange=${e => setMany(can, e.target.checked)}/>Select all shown</label>
      <button className="btn" type="button" disabled=${!n} onClick=${() => setSel({})}>Clear</button>
      <span className="cap">${can.length} test(s) can be sent · ${n} ticked</span></div>
    ${groups.length > 1 && html`<div className="full">${Seg([['', 'All groups'], ...groups.map(g => [g, g])], grp, setGrp)}</div>`}
    ${err && html`<p className="er full">${err}</p>`}
    <div className="full tw" style=${{maxHeight: '52vh', overflow: 'auto'}}><table><thead><tr><th className="so-tick"><input type="checkbox" aria-label="Select all shown" checked=${allOn} disabled=${!can.length} onChange=${e => setMany(can, e.target.checked)}/></th><th>Order No.</th><th>Time</th><th>Patient</th><th>Birthdate</th><th>Gender</th><th>Group</th><th>Examination</th></tr></thead><tbody>
    ${pats.length ? pats.map(p => { const f = p.tests.filter(free), on = f.length > 0 && f.every(r => sel[r.obr]);
      return html`<${React.Fragment} key=${p.id}><tr style=${{background: 'var(--sel)'}}><td className="so-tick"><input type="checkbox" aria-label=${'Select all tests of ' + p.name} checked=${on} disabled=${!f.length} onChange=${e => setMany(f, e.target.checked)}/></td>
        <td colSpan="3"><b>${p.name}</b><small>${p.id} · ${p.tests.length} test(s)</small></td><td>${bd(p.birth)}</td><td>${sx(p.sex)}</td><td colSpan="2"></td></tr>
      ${p.tests.map(r => html`<tr key=${r.obr} style=${{opacity: free(r) ? 1 : .55}}><td className="so-tick"><input type="checkbox" aria-label=${'Select ' + r.test} checked=${!!sel[r.obr]} disabled=${!free(r)} onChange=${e => setMany([r], e.target.checked)}/></td>
        <td>${r.obr}</td><td>${hm(r.time)}</td><td>${r.priority === 'STAT' ? html`<span className="pill rd">STAT</span>` : ''}</td><td colSpan="2"></td><td>${r.group}</td><td>${r.test} ${badge(r)}</td></tr>`)}<//>`; })
      : Empty(8, rows ? 'No paid laboratory test for this day that can still be sent out.' : 'Loading…')}</tbody></table></div>
    <p className="cap full">Only paid (or guarantor) laboratory tests of <b>your branch</b> that are still pending are listed. Tests already in a batch are greyed out.</p><//>`;
}

// ---------------------------------------------------------------- one batch (new, draft or already sent)
function Batch({startId, info, notify, onBack}) {
  const [b, setB] = useState(null), [to, setTo] = useState(startId ? '' : (info.default_receiver || '')), [note, setNote] = useState('');
  const [add, setAdd] = useState(false), [ask, setAsk] = useState(''), [busy, setBusy] = useState(false), init = useRef(!startId);
  const refresh = async id => { try { const r = await API.call('/api/sendout/batch/' + encodeURIComponent(id)); setB(r); if (!init.current) { init.current = true; setTo(r.to_code); setNote(r.note || ''); } } catch (e) { notify(e.message, 1); } };
  useEffect(() => { if (startId) refresh(startId); }, []);
  useEffect(() => { if (!b || !b.id || b.state === 'Draft') return; const t = setInterval(() => refresh(b.id), 3000); return () => clearInterval(t); }, [b && b.id, b && b.state]);
  const draft = !b || b.state === 'Draft', items = (b && b.items || []).filter(i => i.status !== 'Cancelled');
  const others = info.branches.filter(x => x.code !== info.from.code);
  const act = async fn => { setBusy(true); try { return await fn(); } catch (e) { notify(e.message, 1); } finally { setBusy(false); } };
  const save = (obrs, over = {}) => API.call('/api/sendout/save', {id: b ? b.id : undefined, to_code: over.to !== undefined ? over.to : to, note: over.note !== undefined ? over.note : note, obrs});
  const have = () => items.map(i => i.src_obr);
  const pick = async obrs => { if (!to) throw new Error('Choose the receiving branch first.'); setB(await save([...have(), ...obrs])); };
  const changeTo = v => { setTo(v); if (b && draft) act(async () => setB(await save(have(), {to: v}))); };
  const remove = obr => act(async () => setB(await save(have().filter(x => x !== obr))));
  const submit = () => act(async () => { const r = await API.call('/api/sendout/submit', {id: b.id}); setB(r); notify('Batch ' + r.batch_no + ' sent to ' + r.to_name + '. ' + r.tests + ' test(s).'); });
  const doCancel = () => act(async () => { const r = await API.call('/api/sendout/cancel', {id: b.id}); setB(r); notify('Batch cancelled.'); });
  const canCancel = b && (b.state === 'Draft' || (b.state === 'Sent' && b.received_n === 0));
  const Btn = (icon, label, fn, dis, fill) => html`<button className=${'btn' + (fill ? ' fill' : '')} type="button" disabled=${dis || busy} onClick=${fn}><${Ic} n=${icon} s=${14}/> ${label}</button>`;
  return html`<section className="card"><div className="hd"><h2>${b ? b.batch_no : 'New send out batch'} ${b && Pl(b.state)}</h2>
      <div style=${{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
      ${Btn('back', 'Back', onBack)}
      ${draft && Btn('plus', 'Add patient', () => to ? setAdd(true) : notify('Choose the receiving branch first.', 1))}
      ${draft && Btn('refresh', 'Clear', () => b && items.length && act(async () => setB(await save([]))), !items.length)}
      ${draft && Btn('send', 'Submit', () => b && items.length ? setAsk('submit') : notify('Add at least one patient test first.', 1), !items.length, true)}
      ${canCancel && Btn('x', 'Cancel batch', () => setAsk('cancel'))}
      ${b && Btn('print', 'Print', () => printBatch(b) || notify('Allow pop-ups to print.', 1), !items.length)}
      ${b && Btn('table', 'Generate Excel', () => act(() => download(b.id)), !items.length)}</div></div>
    <div className="fm" style=${{marginBottom: 12}}>
      <${Fld} l="Batch No." v=${b ? b.batch_no : 'Made when you add the first patient'} dis on=${() => {}}/>
      <${Fld} l="Sending branch" v=${(b ? b.from_name : info.from.name)} dis on=${() => {}} hint="The branch you signed in with."/>
      <${Fld} l="Receiving branch" v=${to} o=${[['', 'Choose…'], ...others.map(x => [x.code, x.name])]} dis=${!draft} on=${changeTo}/>
      <${Fld} l="Note" v=${note} full dis=${!draft} ph="Why it is sent out (analyzer down, test not available ...)" on=${setNote}/></div>
    ${b && b.state !== 'Draft' && html`<p className="cap" style=${{marginBottom: 8}}>${b.received_n}/${b.tests} received by ${b.to_name} · ${b.resulted_n}/${b.tests} resulted</p>`}
    <div className="tw"><table><thead><tr><th>#</th><th>Order No.</th><th>Patient No.</th><th>Patient Name</th><th>Birthdate</th><th>Gender</th><th>Group</th><th>Examination</th>${b && !draft && html`<th>Status</th>`}<th>Actions</th></tr></thead><tbody>
    ${items.length ? items.map((i, k) => html`<tr key=${i.id}><td>${k + 1}</td><td><b>${i.src_obr}</b>${i.dest_obr && html`<small>at ${b.to_name}: ${i.dest_obr}</small>`}</td><td>${i.patient_id}</td><td><b>${nm(i.patient)}</b></td><td>${bd(i.patient.birth)}</td><td>${sx(i.patient.sex)}</td><td>${i.grp}</td><td>${i.name}</td>
      ${b && !draft && html`<td>${Pl(i.status === 'Pending' ? 'Sent' : i.status)}</td>`}
      <td><div className="act">${draft ? IB('trash', 'Remove from the batch', () => remove(i.src_obr)) : (i.status === 'Resulted' ? [IB('file', 'Open result PDF', () => window.open('/pdf/' + i.src_obr + '.pdf', '_blank')), IB('print', 'Print result', () => printPdf(i.src_obr))] : null)}</div></td></tr>`)
      : Empty(b && !draft ? 10 : 9, draft ? 'No patient yet. Choose the receiving branch, then press Add patient.' : 'Nothing in this batch.')}</tbody></table></div>
    ${add && html`<${AddPatients} cur=${b ? b.batch_no : ''} onClose=${() => setAdd(false)} onPick=${pick}/>`}
    ${ask === 'submit' && html`<${Confirm} msg=${'Send ' + items.length + ' test(s) of ' + new Set(items.map(i => i.patient_id)).size + ' patient(s) to ' + (b ? b.to_name : '') + '? ' + (info.auto_receive ? 'Their laboratory gets it in HCLAB right away.' : 'Their laboratory must press Receive.') + ' You cannot change the batch afterwards.'} yes="Send now" onNo=${() => setAsk('')} onYes=${() => { setAsk(''); submit(); }}/>`}
    ${ask === 'cancel' && html`<${Confirm} msg=${'Cancel batch ' + (b ? b.batch_no : '') + '? Its tests go back to pending in your laboratory.'} yes="Cancel batch" onNo=${() => setAsk('')} onYes=${() => { setAsk(''); doCancel(); }}/>`}
  </section>`;
}

// ---------------------------------------------------------------- lists
function Batches({scope, notify, onOpen, info}) {
  const [day, setDay] = useState(''), [sq, setSq] = useState('');
  const [rows, load, err] = usePoll(() => API.call('/api/sendout/batches?scope=' + scope + '&day=' + day + '&q=' + encodeURIComponent(sq)), 4000, [scope, day, sq]);
  const recv = async b => { try { const r = await API.call('/api/sendout/receive', {id: b.id}); notify(r.received + ' test(s) put into HCLAB.'); load(); } catch (e) { notify(e.message, 1); } };
  const inc = scope === 'in';
  return html`<div><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 10}}>
      <label className="se" style=${{width: 150}}><input type="date" aria-label="Date" value=${day} onChange=${e => setDay(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}/></label>
      ${day && html`<button className="btn" type="button" onClick=${() => setDay('')}>All dates</button>`}
      <label className="se" style=${{width: 230}}><${Ic} n="search" s=${16}/><input placeholder="Batch no., patient or OBR" value=${sq} onChange=${e => setSq(e.target.value)}/></label>
      ${!inc && html`<button className="btn fill" type="button" onClick=${() => onOpen('')}><${Ic} n="plus" s=${14}/> New batch</button>`}</div>
    ${err && html`<p className="er">${err}</p>`}
    <div className="tw"><table><thead><tr><th>Batch No.</th><th>${inc ? 'From' : 'To'}</th><th>Patients</th><th>Tests</th><th>Received</th><th>Resulted</th><th>Status</th><th>${inc ? 'Sent' : 'Created'}</th><th>Actions</th></tr></thead><tbody>
    ${(rows || []).length ? rows.map(b => html`<tr key=${b.id}><td><button type="button" className="lnk" style=${{background: 'none', border: 0, padding: 0, font: 'inherit', cursor: 'pointer', color: 'inherit'}} onClick=${() => onOpen(b.id)}><b>${b.batch_no}</b></button>${b.note && html`<small>${b.note}</small>`}</td>
      <td>${inc ? b.from_name : b.to_name}</td><td>${b.patients}</td><td>${b.tests}</td><td>${b.state === 'Draft' ? '—' : b.received_n + '/' + b.tests}</td><td>${b.state === 'Draft' ? '—' : b.resulted_n + '/' + b.tests}</td><td>${Pl(b.state)}</td><td>${ft(inc ? b.submitted : b.created)}</td>
      <td><div className="act">${IB('file', 'Open', () => onOpen(b.id))}${inc && b.received_n < b.tests && b.state === 'Sent' && html`<button className="btn fill" type="button" title="Put these tests into HCLAB now" onClick=${() => recv(b)}>Receive</button>`}</div></td></tr>`)
      : Empty(9, rows ? (inc ? 'No batch has been sent to your laboratory.' : 'No batch yet. Press New batch.') : 'Loading…')}</tbody></table></div>
    ${inc && info && !info.auto_receive && html`<p className="cap">Automatic receiving is off (Settings): press <b>Receive</b> when the specimens arrive.</p>`}</div>`;
}

function Results({notify}) {
  const [day, setDay] = useState(''), [sq, setSq] = useState(''), [open, setOpen] = useState(null);
  const [rows, , err] = usePoll(() => API.call('/api/sendout/results?day=' + day + '&q=' + encodeURIComponent(sq)), 5000, [day, sq]);
  return html`<div><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 10}}>
      <label className="se" style=${{width: 150}}><input type="date" aria-label="Date resulted" value=${day} onChange=${e => setDay(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}/></label>
      ${day && html`<button className="btn" type="button" onClick=${() => setDay('')}>All dates</button>`}
      <label className="se" style=${{width: 230}}><${Ic} n="search" s=${16}/><input placeholder="Patient, test, OBR or batch" value=${sq} onChange=${e => setSq(e.target.value)}/></label>
      <span className="cap">Results that came back from the other laboratories. The same PDF is in Laboratory &gt; Results.</span></div>
    ${err && html`<p className="er">${err}</p>`}
    <div className="tw"><table><thead><tr><th>Patient</th><th>Test</th><th>Batch</th><th>Done by</th><th>Resulted</th><th>OBR (ours / theirs)</th><th>Actions</th></tr></thead><tbody>
    ${(rows || []).length ? rows.map(r => html`<${React.Fragment} key=${r.id}><tr><td><b>${r.name}</b><small>${r.patient_id}</small></td><td>${r.test}<small>${r.group}</small></td><td>${r.batch_no}</td><td>${r.lab}</td><td>${ft(r.resulted)}</td><td>${r.src_obr}<small>${r.dest_obr}</small></td>
      <td><div className="act">${r.has_pdf ? [IB('print', 'Print result', () => printPdf(r.src_obr)), IB('file', 'Open PDF', () => window.open('/pdf/' + r.src_obr + '.pdf', '_blank'))] : html`<span className="pill gy">${r.applied ? 'no PDF' : 'applying…'}</span>`}${r.obs.length > 0 && IB('chevr', 'Show the values', () => setOpen(open === r.id ? null : r.id))}</div></td></tr>
      ${open === r.id && html`<tr><td colSpan="7"><table><thead><tr><th>Test</th><th>Result</th><th>Unit</th><th>Reference</th><th>Flag</th></tr></thead><tbody>${r.obs.map((o, k) => html`<tr key=${k}><td>${o.name || o.code}</td><td><b>${o.value}</b></td><td>${o.units || ''}</td><td>${o.range || ''}</td><td>${o.flag || ''}</td></tr>`)}</tbody></table></td></tr>`}<//>`)
      : Empty(7, rows ? 'No result has come back yet.' : 'Loading…')}</tbody></table></div></div>`;
}

function SendOut({notify}) {
  const [tab, setTab] = useState('Batches'), [open, setOpen] = useState(null);
  const [info, loadInfo, err] = usePoll(() => API.call('/api/sendout/info'), 5000, []);
  if (err && !info) return html`<section className="card"><p className="er">${err}</p></section>`;
  if (!info) return html`<section className="card"><p className="cap">Loading…</p></section>`;
  if (open !== null) return html`<${Batch} key=${open || 'new'} startId=${open} info=${info} notify=${notify} onBack=${() => { setOpen(null); loadInfo(); }}/>`;
  const c = info.counts || {};
  return html`<div><div className="g">
      <${SC2} icon="send" title="Waiting for results" val=${c.waiting} cap="Batches you sent that are still being run"/>
      <${SC2} icon="flask" title="Incoming" val=${c.incoming} cap=${'Batches sent to ' + info.from.name} on=${() => setTab('Incoming')}/></div>
    <section className="card"><div className="hd"><h2>Send Out · ${info.from.name}</h2>${Seg(['Batches', 'Incoming', 'Results'], tab, setTab)}</div>
      ${tab === 'Batches' && html`<${Batches} scope="out" notify=${notify} onOpen=${id => setOpen(id)} info=${info}/>`}
      ${tab === 'Incoming' && html`<${Batches} scope="in" notify=${notify} onOpen=${id => setOpen(id)} info=${info}/>`}
      ${tab === 'Results' && html`<${Results} notify=${notify}/>`}</section></div>`;
}
const SC2 = ({icon, title, val, cap, on}) => html`<section className="card s3" onClick=${on} style=${{cursor: on ? 'pointer' : 'default'}}><div className="ct"><span className="ci"><${Ic} n=${icon}/></span>${title}</div><div className="big"><b>${val == null ? '…' : val}</b></div><p className="cap">${cap}</p></section>`;
Object.assign(EX, {'Send Out': SendOut});
})();
