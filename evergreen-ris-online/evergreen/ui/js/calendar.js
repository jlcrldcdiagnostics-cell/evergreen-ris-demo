// Appointment + Schedule as ONE month calendar. A doctor's time that is already taken (by an appointment OR a schedule) cannot be booked again.
(function () {
const {useState} = React;
const {Pl, Fld, AModal, IB, todayISO} = window.UI;
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'], DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const mins = t => { const [h, m] = String(t || '0:0').split(':').map(Number); return h * 60 + (m || 0); };
const hhmm = m => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
const SLOTS = Array.from({length: 32}, (_, i) => hhmm(6 * 60 + i * 30));            // 06:00 ... 21:30
const DUR = [['15', '15 min'], ['30', '30 min'], ['45', '45 min'], ['60', '1 hour'], ['90', '1.5 hours'], ['120', '2 hours'], ['180', '3 hours']];

function CalendarPage({pats, docs, appts, setAppts, sched, setSched, notify}) {
  const now = new Date(), [cur, setCur] = useState({y: now.getFullYear(), m: now.getMonth()}), [day, setDay] = useState(todayISO()), [doc, setDoc] = useState(''), [kind, setKind] = useState(''), [md, setMd] = useState(null), [del, setDel] = useState(null);
  const dn = id => (docs.find(d => d.id === +id) || {name: 'Unknown doctor'}).name, pm = Object.fromEntries(pats.map(p => [p.id, p.name]));
  const all = [...appts.map(a => ({k: 'Appointment', id: a.id, date: a.appointment_date, time: a.appointment_time, dur: a.duration || 30, doc: a.doctor_id, title: pm[a.patient_id] || a.patient_id, sub: a.status, st: a.status, raw: a})),
    ...sched.map(s => ({k: 'Schedule', id: s.id, date: s.date, time: s.time, dur: s.duration || 30, doc: s.doctor_id, title: s.activity, sub: s.room, st: '', raw: s}))]
    .filter(e => e.st !== 'Cancelled' || true);
  const vis = all.filter(e => (!doc || String(e.doc) === doc) && (!kind || e.k === kind));
  const byDate = {}; vis.forEach(e => { (byDate[e.date] = byDate[e.date] || []).push(e); }); Object.values(byDate).forEach(l => l.sort((a, b) => mins(a.time) - mins(b.time)));
  const first = new Date(cur.y, cur.m, 1), start = -first.getDay(), total = Math.ceil((first.getDay() + new Date(cur.y, cur.m + 1, 0).getDate()) / 7) * 7;
  const cells = Array.from({length: total}, (_, i) => new Date(cur.y, cur.m, 1 + start + i));
  const inMonth = all.filter(e => e.date && e.date.startsWith(cur.y + '-' + String(cur.m + 1).padStart(2, '0')));
  const go = n => setCur(c => { const d = new Date(c.y, c.m + n, 1); return {y: d.getFullYear(), m: d.getMonth()}; });
  const busy = (date, docId, exceptId) => all.filter(e => e.date === date && String(e.doc) === String(docId) && e.id !== exceptId && e.st !== 'Cancelled').map(e => [mins(e.time), mins(e.time) + e.dur]);
  const clash = (date, docId, time, dur, exceptId) => busy(date, docId, exceptId).some(([a, b]) => mins(time) < b && mins(time) + dur > a);
  const dayList = (byDate[day] || []);

  function Entry({e0, pre}) {
    const e = e0 || {}, raw = e.raw || {}, isNew = !e0;
    const [f, setF] = useState({k: e.k || pre.k || 'Appointment', date: e.date || pre.date || todayISO(), doc: String(e.doc || doc || (docs[0] || {}).id || ''), time: e.time || '', dur: String(e.dur || 30), patient: raw.patient_id || '', status: raw.status || 'Confirmed', activity: raw.activity || '', room: raw.room || ''}), s = k => v => setF({...f, [k]: v});
    const taken = t => f.doc && clash(f.date, f.doc, t, Number(f.dur), e.id), pastNow = t => f.date === todayISO() && mins(t) < now.getHours() * 60 + now.getMinutes();
    const save = async () => {
      if (!f.doc) throw new Error('Choose a doctor. Register doctors first in the Doctor page.');
      if (!f.date || f.date < todayISO()) throw new Error('Choose today or a later date.');
      if (!f.time) throw new Error('Choose a time.');
      if (pastNow(f.time)) throw new Error('That time has already passed today.');
      if (clash(f.date, f.doc, f.time, Number(f.dur), e.id)) throw new Error('This doctor already has an appointment or schedule at that time. Choose another time.');
      const t = new Date().toISOString();
      if (f.k === 'Appointment') {
        if (!f.patient) throw new Error('Choose the patient.');
        const rec = {patient_id: f.patient, doctor_id: +f.doc, appointment_date: f.date, appointment_time: f.time, duration: Number(f.dur), status: f.status, updated_at: t};
        const arr = isNew ? [...appts, {id: 'APT-' + String(appts.reduce((m, a) => Math.max(m, +a.id.slice(4) || 0), 0) + 1).padStart(6, '0'), ...rec, created_at: t}] : appts.map(a => a.id === e.id ? {...a, ...rec} : a);
        if (!setAppts(arr)) throw new Error('Could not save.');
      } else {
        if (!f.activity.trim()) throw new Error('Type the activity (for example Clinic hours, Surgery, Ward round).');
        const rec = {date: f.date, time: f.time, duration: Number(f.dur), doctor_id: +f.doc, activity: f.activity.trim(), room: f.room.trim(), updated_at: t};
        const arr = isNew ? [...sched, {id: 'SCH-' + String(sched.reduce((m, a) => Math.max(m, +a.id.slice(4) || 0), 0) + 1).padStart(6, '0'), ...rec, created_at: t}] : sched.map(a => a.id === e.id ? {...a, ...rec} : a);
        if (!setSched(arr)) throw new Error('Could not save.');
      }
      notify((f.k === 'Appointment' ? 'Appointment' : 'Schedule') + ' saved.'); setMd(null); setDay(f.date);
      const d = apDate(f.date); setCur({y: d.getFullYear(), m: d.getMonth()});
    };
    return html`<${AModal} title=${(isNew ? 'New ' : 'Edit ') + f.k.toLowerCase()} onClose=${() => setMd(null)} onSave=${save}>
      ${isNew && html`<${Fld} l="Type" v=${f.k} on=${s('k')} o=${['Appointment', 'Schedule']} full=${true}/>`}
      <${Fld} l="Date" t="date" v=${f.date} on=${s('date')} min=${todayISO()}/><${Fld} l="Doctor" v=${f.doc} on=${s('doc')} o=${docs.length ? docs.map(d => [String(d.id), d.name + ' · ' + d.specialty]) : [['', 'No doctors yet']]}/>
      <${Fld} l="Duration" v=${f.dur} on=${s('dur')} o=${DUR}/>
      <label>Time<select value=${f.time} onChange=${ev => s('time')(ev.target.value)}><option value="">Choose a time…</option>${SLOTS.map(t => html`<option key=${t} value=${t} disabled=${!!taken(t) || pastNow(t)}>${t}${taken(t) ? ' - taken' : pastNow(t) ? ' - passed' : ''}</option>`)}</select><span className="cap">Times already used by this doctor are switched off.</span></label>
      ${f.k === 'Appointment' ? html`<${Fld} l="Patient" v=${f.patient} on=${s('patient')} o=${[['', 'Choose patient…'], ...pats.map(p => [p.id, p.name + ' · ' + p.id])]}/><${Fld} l="Status" v=${f.status} on=${s('status')} o=${['Confirmed', 'Pending', 'Cancelled']}/>`
        : html`<${Fld} l="Activity" v=${f.activity} on=${s('activity')} ph="Clinic hours, surgery, ward round"/><${Fld} l="Room / place" v=${f.room} on=${s('room')}/>`}<//>`;
  }
  const open = (d) => setMd({pre: {date: d, k: 'Appointment'}});
  return html`<div className="g"><section className="card s8"><div className="hd"><h2>${MONTHS[cur.m]} ${cur.y}</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}>
      <button className="ib" type="button" aria-label="Previous month" onClick=${() => go(-1)}><${Ic} n="back" s=${16}/></button><button className="btn" type="button" onClick=${() => { setCur({y: now.getFullYear(), m: now.getMonth()}); setDay(todayISO()); }}>Today</button><button className="ib" type="button" aria-label="Next month" onClick=${() => go(1)}><${Ic} n="chevr" s=${16}/></button>
      <label className="se" style=${{width: 190}}><select aria-label="Doctor" value=${doc} onChange=${e => setDoc(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}><option value="">All doctors</option>${docs.map(d => html`<option key=${d.id} value=${String(d.id)}>${d.name}</option>`)}</select></label></div></div>
    <div style=${{display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginBottom: 10}}>${Seg2(['', 'Appointment', 'Schedule'], kind, setKind)}<span className="cap">${inMonth.filter(e => e.k === 'Appointment').length} appointment(s) · ${inMonth.filter(e => e.k === 'Schedule').length} schedule(s) this month</span></div>
    <div role="grid" aria-label="Month calendar" style=${{display: 'grid', gridTemplateColumns: 'repeat(7,minmax(0,1fr))', gap: 4}}>${DAYS.map(d => html`<div key=${d} style=${{textAlign: 'center', fontSize: 12, color: 'var(--muted)', padding: '4px 0'}}>${d}</div>`)}
      ${cells.map(d => { const k = iso(d), l = byDate[k] || [], out = d.getMonth() !== cur.m, sel = k === day;
        return html`<div key=${k} role="gridcell" tabIndex="0" onClick=${() => setDay(k)} onDoubleClick=${() => k >= todayISO() && open(k)} onKeyDown=${ev => ev.key === 'Enter' && setDay(k)} style=${{minHeight: 92, border: '1px solid ' + (sel ? 'var(--a,#4FB3A9)' : 'var(--line)'), borderRadius: 10, padding: 5, cursor: 'pointer', opacity: out ? .45 : 1, background: k === todayISO() ? 'rgba(79,179,169,.10)' : 'transparent', overflow: 'hidden'}}>
          <div style=${{fontSize: 12, fontWeight: k === todayISO() ? 700 : 500, marginBottom: 3}}>${d.getDate()}</div>
          ${l.slice(0, 3).map(e => html`<div key=${e.k + e.id} title=${e.time + ' ' + dn(e.doc) + ' · ' + e.title} style=${{fontSize: 10.5, lineHeight: 1.25, padding: '1px 4px', borderRadius: 5, marginBottom: 2, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', background: e.k === 'Appointment' ? 'rgba(79,179,169,.22)' : 'rgba(170,200,90,.30)', textDecoration: e.st === 'Cancelled' ? 'line-through' : 'none'}}>${e.time} ${e.title}</div>`)}
          ${l.length > 3 && html`<div style=${{fontSize: 10.5, color: 'var(--muted)'}}>+${l.length - 3} more</div>`}</div>`; })}</div></section>
  <section className="card s4"><div className="hd"><h2>${fd(apDate(day))}</h2><button className="btn fill" type="button" disabled=${day < todayISO()} onClick=${() => open(day)}><${Ic} n="plus" s=${14}/> Add</button></div>
    ${day < todayISO() && html`<p className="cap">Past days cannot be booked.</p>`}${!dayList.length && html`<p className="cap">Nothing on this day. Free to book.</p>`}
    ${dayList.map(e => html`<div className="faq" key=${e.k + e.id} style=${{opacity: e.st === 'Cancelled' ? .55 : 1}}><div style=${{display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center'}}><b style=${{display: 'inline'}}>${e.time}–${hhmm(mins(e.time) + e.dur)} · ${e.title}</b>
      <span style=${{display: 'flex', gap: 4}}>${IB('pen', 'Edit', () => setMd({e}))}${IB('trash', 'Delete', () => setDel(e))}</span></div><span className="cap">${Pl(e.k)} ${dn(e.doc)}${e.sub ? ' · ' + e.sub : ''}</span></div>`)}</section>
  ${md && html`<${Entry} e0=${md.e} pre=${md.pre || {}}/>`}
  ${del && html`<${Confirm} msg=${'Delete this ' + del.k.toLowerCase() + ' (' + del.time + ', ' + del.title + ')? The time becomes free again.'} yes="Delete" onNo=${() => setDel(null)} onYes=${() => { const e = del; setDel(null); if (e.k === 'Appointment' ? setAppts(appts.filter(a => a.id !== e.id)) : setSched(sched.filter(a => a.id !== e.id))) notify('Deleted.'); }}/>`}</div>`;
}
function Seg2(list, v, fn) { return html`<div className="seg">${list.map(k => html`<button key=${k} type="button" className=${v === k ? 'on' : ''} onClick=${() => fn(k)}>${k || 'All'}${k === '' ? '' : 's'}</button>`)}</div>`; }
Object.assign(EX, {Appointment: CalendarPage, Schedule: CalendarPage});
})();
