// Departments (add / edit / delete) and Human Resources (staff per department, schedule, attendance status, dashboard).
(function () {
const {useState} = React;
const {Pl, Fld, AModal, IB, Empty, Seg, todayISO} = window.UI;
const read = (k, d) => { try { const v = JSON.parse(KV.getItem(k) || 'null'); return Array.isArray(v) ? v : d; } catch (e) { return d; } };
const DEFAULT_DEPTS = ['Laboratory', 'X-ray', 'Ultrasound', 'ECG / 2D Echo', 'Front Desk / Cashier', 'Administration', 'Nursing', 'Pharmacy', 'Emergency', 'Pediatrics', 'Human Resources'];
const getDepts = () => { let d = read('eg-departments', null); if (!d) { d = DEFAULT_DEPTS.map((n, i) => ({id: 'DEP-' + String(i + 1).padStart(3, '0'), name: n, head: '', note: '', active: true})); KV.setItem('eg-departments', JSON.stringify(d)); } return d; };
const STATUS = ['Present', 'Absent', 'Sick Leave', 'Vacation Leave', 'Late', 'Day Off', 'Others'], WD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

function Departments({notify, docs, pats}) {
  const [rows, setRows] = useState(getDepts), [emps] = useState(() => read('eg-employees', [])), [m, setM] = useState(null), [del, setDel] = useState(null), [q, setQ] = useState('');
  const store = v => { KV.setItem('eg-departments', JSON.stringify(v)); setRows(v); };
  const L = rows.filter(d => !q || d.name.toLowerCase().includes(q.toLowerCase()));
  const staff = n => emps.filter(e => e.dept === n && e.active !== false).length, patients = n => pats.filter(p => p.department === n && p.status !== 'Discharged').length;
  function Modal() {
    const [f, setF] = useState({name: '', head: '', note: '', active: true, ...m}), s = k => v => setF({...f, [k]: v});
    const save = async () => {
      const name = f.name.trim(); if (!name) throw new Error('Type the department name.');
      if (rows.some(d => d.name.toLowerCase() === name.toLowerCase() && d.id !== f.id)) throw new Error('A department with this name already exists.');
      const rec = {...f, name};
      if (f.id) { const old = rows.find(d => d.id === f.id); if (old && old.name !== name) KV.setItem('eg-employees', JSON.stringify(read('eg-employees', []).map(e => e.dept === old.name ? {...e, dept: name} : e))); store(rows.map(d => d.id === f.id ? rec : d)); }
      else store([...rows, {...rec, id: 'DEP-' + String(rows.reduce((a, d) => Math.max(a, +String(d.id).slice(4) || 0), 0) + 1).padStart(3, '0')}]);
      notify('Department saved.'); setM(null);
    };
    return html`<${AModal} title=${f.id ? 'Edit department' : 'Add department'} onClose=${() => setM(null)} onSave=${save}><${Fld} l="Department name" v=${f.name} on=${s('name')} full=${true}/>
      <${Fld} l="Head doctor" v=${f.head} on=${s('head')} o=${[['', 'None'], ...docs.map(d => [d.name, d.name])]}/><${Fld} l="Active" t="check" v=${f.active} on=${s('active')}/><${Fld} l="Note" v=${f.note} on=${s('note')} full=${true}/><//>`;
  }
  return html`<section className="card"><div className="hd"><h2>Departments</h2><div style=${{display: 'flex', gap: 8}}><label className="se" style=${{width: 200}}><${Ic} n="search" s=${16}/><input placeholder="Search department" value=${q} onChange=${e => setQ(e.target.value)}/></label>
    <button className="btn fill" type="button" onClick=${() => setM({})}><${Ic} n="pc" s=${16}/> Add department</button></div></div>
    <div className="tw"><table><thead><tr><th>Department</th><th>Head doctor</th><th>Staff</th><th>Patients now</th><th>Status</th><th>Actions</th></tr></thead><tbody>${L.length ? L.map(d => html`<tr key=${d.id}><td><b>${d.name}</b><small>${d.note}</small></td><td>${d.head || '—'}</td><td>${staff(d.name)}</td><td>${patients(d.name)}</td>
      <td><span className=${'pill ' + (d.active !== false ? 'gr' : 'gy')}>${d.active !== false ? 'Active' : 'Inactive'}</span></td><td><div className="act">${IB('pen', 'Edit', () => setM(d))}${IB('trash', 'Delete', () => setDel(d))}</div></td></tr>`) : Empty(6, 'No department.')}</tbody></table></div>
    ${m && html`<${Modal}/>`}${del && html`<${Confirm} msg=${staff(del.name) ? del.name + ' still has ' + staff(del.name) + ' staff. Move them to another department first.' : 'Delete the department ' + del.name + '?'} yes=${staff(del.name) ? 'OK' : 'Delete'} onNo=${() => setDel(null)} onYes=${() => { const d = del; setDel(null); if (!staff(d.name)) { store(rows.filter(x => x.id !== d.id)); notify('Department deleted.'); } }}/>`}</section>`;
}

function HR({notify}) {
  const [emps, setEmps] = useState(() => read('eg-employees', [])), [att, setAtt] = useState(() => read('eg-attendance', [])), [depts] = useState(getDepts), [day, setDay] = useState(todayISO()), [dep, setDep] = useState(''), [view, setView] = useState('Daily'), [q, setQ] = useState(''), [m, setM] = useState(null), [del, setDel] = useState(null);
  const saveE = v => { KV.setItem('eg-employees', JSON.stringify(v)); setEmps(v); }, saveA = v => { KV.setItem('eg-attendance', JSON.stringify(v)); setAtt(v); };
  const wd = apDate(day).getDay(), act = emps.filter(e => e.active !== false), L = act.filter(e => (!dep || e.dept === dep) && (!q || (e.name + e.position).toLowerCase().includes(q.toLowerCase())));
  const mark = (e) => (att.find(a => a.id === day + '|' + e.id) || {}).status || '';
  const eff = e => mark(e) || ((e.days || []).includes(wd) ? '' : 'Day Off');
  const count = s => L.filter(e => eff(e) === s).length, others = L.filter(e => ['Late', 'Vacation Leave', 'Day Off', 'Others'].includes(eff(e))).length;
  const setStatus = (e, st) => { const id = day + '|' + e.id, rest = att.filter(a => a.id !== id); saveA(st ? [...rest, {id, day, emp: e.id, status: st, note: (att.find(a => a.id === id) || {}).note || ''}] : rest); };
  const setNote = (e, note) => { const id = day + '|' + e.id, cur = att.find(a => a.id === id); saveA(cur ? att.map(a => a.id === id ? {...a, note} : a) : [...att, {id, day, emp: e.id, status: '', note}]); };
  const shiftTxt = e => (e.days || []).length ? e.shift_start + '–' + e.shift_end + ' · ' + (e.days || []).slice().sort().map(d => WD[d]).join(' ') : 'No schedule';
  function Modal() {
    const [f, setF] = useState({name: '', position: '', dept: dep || (depts[0] || {}).name || '', phone: '', email: '', shift_start: '08:00', shift_end: '17:00', days: [1, 2, 3, 4, 5], notes: '', active: true, ...m}), s = k => v => setF({...f, [k]: v});
    const save = async () => {
      if (!f.name.trim()) throw new Error('Type the employee name.'); if (!f.dept) throw new Error('Choose the department.'); if (f.shift_end <= f.shift_start) throw new Error('The shift must end after it starts.');
      if (f.email && !/^\S+@\S+\.\S+$/.test(f.email)) throw new Error('The email is not valid.');
      const rec = {...f, name: f.name.trim()};
      if (f.id) saveE(emps.map(e => e.id === f.id ? rec : e)); else saveE([...emps, {...rec, id: 'EMP-' + String(emps.reduce((a, e) => Math.max(a, +String(e.id).slice(4) || 0), 0) + 1).padStart(4, '0')}]);
      notify('Employee saved.'); setM(null);
    };
    return html`<${AModal} title=${f.id ? 'Edit employee' : 'Add employee'} wide=${true} onClose=${() => setM(null)} onSave=${save}><${Fld} l="Full name" v=${f.name} on=${s('name')}/><${Fld} l="Position" v=${f.position} on=${s('position')}/>
      <${Fld} l="Department" v=${f.dept} on=${s('dept')} o=${depts.filter(d => d.active !== false).map(d => d.name)}/><${Fld} l="Phone" v=${f.phone} on=${s('phone')}/><${Fld} l="Email" t="email" v=${f.email} on=${s('email')}/>
      <${Fld} l="Shift starts" t="time" v=${f.shift_start} on=${s('shift_start')}/><${Fld} l="Shift ends" t="time" v=${f.shift_end} on=${s('shift_end')}/>
      <div className="full"><p className="cap" style=${{margin: '0 0 6px'}}>Working days</p><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap'}}>${WD.map((d, i) => html`<label key=${d} className="tg" style=${{border: 0, padding: 0}}><input type="checkbox" checked=${f.days.includes(i)} onChange=${() => s('days')(f.days.includes(i) ? f.days.filter(x => x !== i) : [...f.days, i])}/>${d}</label>`)}</div></div>
      <${Fld} l="Notes" v=${f.notes} on=${s('notes')} full=${true}/><${Fld} l="Still working here" t="check" v=${f.active !== false} on=${s('active')}/><//>`;
  }
  const card = (icon, t, v, cap, pill) => html`<section className="card s3"><div className="ct"><span className="ci"><${Ic} n=${icon}/></span>${t}</div><div className="big"><b>${v}</b>${pill && html`<span className=${'pill ' + pill}>${t}</span>`}</div><p className="cap">${cap}</p></section>`;
  const marked = L.filter(e => eff(e)).length;
  return html`<div><div className="g">${card('users', 'Total staff', L.length, dep || 'All departments')}${card('pulse', 'Present', count('Present'), 'Marked present', 'gr')}${card('bell', 'Absent', count('Absent'), 'Marked absent', 'rd')}${card('pulse', 'Sick leave', count('Sick Leave'), 'On sick leave', 'yl')}
    ${card('file', 'Others', others, 'Late, vacation, day off, others')}${card('file', 'Not marked', L.length - marked, 'Still to tag today')}</div>
  <section className="card"><div className="hd"><h2>Human Resources</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}>${Seg(['Daily', 'Weekly schedule'], view, setView)}
    <label className="se" style=${{width: 150}}><input type="date" aria-label="Date" value=${day} onChange=${e => e.target.value && setDay(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}/></label>
    <label className="se" style=${{width: 170}}><${Ic} n="search" s=${16}/><input placeholder="Search staff" value=${q} onChange=${e => setQ(e.target.value)}/></label><button className="btn fill" type="button" onClick=${() => setM({})}><${Ic} n="pc" s=${16}/> Add employee</button></div></div>
    <div style=${{marginBottom: 10}}>${Seg([['', 'All (' + act.length + ')'], ...depts.filter(d => d.active !== false && act.some(e => e.dept === d.name)).map(d => [d.name, d.name + ' (' + act.filter(e => e.dept === d.name).length + ')'])], dep, setDep)}</div>
    ${view === 'Daily' ? html`<div className="tw"><table><thead><tr><th>Employee</th><th>Department</th><th>Schedule</th><th>Status on ${fd(apDate(day))}</th><th>Note</th><th>Actions</th></tr></thead><tbody>
      ${L.length ? L.map(e => html`<tr key=${e.id}><td><b>${e.name}</b><small>${e.position}</small></td><td>${e.dept}</td><td>${(e.days || []).includes(wd) ? e.shift_start + '–' + e.shift_end : 'Day off'}<small>${shiftTxt(e)}</small></td>
        <td><div style=${{display: 'flex', gap: 6, alignItems: 'center'}}>${eff(e) && Pl(eff(e))}<select aria-label=${'Status of ' + e.name} value=${mark(e)} onChange=${ev => setStatus(e, ev.target.value)} style=${{border: '1px solid var(--line)', background: 'var(--card)', borderRadius: 8, padding: '4px 8px', color: 'inherit'}}><option value="">Tag…</option>${STATUS.map(s => html`<option key=${s}>${s}</option>`)}</select></div></td>
        <td><input className="cx" aria-label=${'Note for ' + e.name} placeholder="Note" value=${(att.find(a => a.id === day + '|' + e.id) || {}).note || ''} onChange=${ev => setNote(e, ev.target.value)} style=${{width: 140}}/></td><td><div className="act">${IB('pen', 'Edit', () => setM(e))}${IB('trash', 'Delete', () => setDel(e))}</div></td></tr>`) : Empty(6, 'No employee here yet. Add the first one.')}</tbody></table></div>`
    : html`<div className="tw"><table><thead><tr><th>Employee</th>${WD.map((d, i) => html`<th key=${d}>${d}${i === wd ? ' •' : ''}</th>`)}</tr></thead><tbody>${L.length ? (dep ? [dep] : [...new Set(L.map(e => e.dept))]).flatMap(dn => [html`<tr key=${'h' + dn}><td colSpan="8" style=${{background: 'var(--line)', fontWeight: 700}}>${dn}</td></tr>`, ...L.filter(e => e.dept === dn).map(e => html`<tr key=${e.id}><td><b>${e.name}</b><small>${e.position}</small></td>${WD.map((d, i) => html`<td key=${d}>${(e.days || []).includes(i) ? e.shift_start + '–' + e.shift_end : html`<span className="cap">off</span>`}</td>`)}</tr>`)]) : Empty(8, 'No employee.')}</tbody></table></div>`}</section>
  ${m && html`<${Modal}/>`}${del && html`<${Confirm} msg=${'Remove ' + del.name + ' from the list?'} yes="Remove" onNo=${() => setDel(null)} onYes=${() => { const e = del; setDel(null); saveE(emps.filter(x => x.id !== e.id)); notify('Employee removed.'); }}/>`}</div>`;
}
Object.assign(EX, {Departments, 'Human Resources': HR});
})();
