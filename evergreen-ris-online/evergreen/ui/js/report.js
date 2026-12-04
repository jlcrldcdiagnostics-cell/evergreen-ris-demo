// Report page: every test and how many were done, per day / month / year / any range, per branch.
// A normal account sees ONLY the branch it works for (the server enforces it). The admin sees every branch side by side + the total of all branches,
// or picks one branch. Print the report, print the charging list, print any receipt again, or save it all as an Excel file.
(function () {
const {useState} = React;
const {DN, peso, ft, Pl, Empty, usePoll, Seg} = window.UI;
const {Period, range, label, KPI, Finance} = window.FIN;
const E = x => String(x == null ? '' : x).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const n0 = v => Number(v || 0).toLocaleString();
const dayOf = ts => { const d = new Date((ts || 0) * 1000); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
const perLabel = (k, g) => g === 'day' ? k : g === 'month' ? window.FIN.MON[Number(k.slice(5, 7)) - 1] + ' ' + k.slice(0, 4) : k;
const GROUPS = [['day', 'Per day'], ['month', 'Per month'], ['year', 'Per year']];

// ---------------------------------------------------------------- printing (A4, through a hidden frame)
function printReport(r, scope, what) {
  const bs = r.branches, multi = bs.length > 1, per = r.from === r.to ? r.from : r.from + ' to ' + r.to, me = window.ME || {};
  const th = (t, right) => `<th${right ? ' class="r"' : ''}>${E(t)}</th>`, td = (t, right, b) => `<td${right ? ' class="r"' : ''}>${b ? '<b>' + t + '</b>' : t}</td>`;
  const sum = `<h3>Summary${multi ? ' per branch' : ''}</h3><table><tr>${th('Branch')}${['Tests done', 'Charges', 'Patients'].map(t => th(t, 1)).join('')}${['Gross', 'Discounts', 'Earned (paid)', 'Expenses', 'Net'].map(t => th(t, 1)).join('')}</tr>`
    + bs.map(b => { const d = r.by_branch[b.id]; return `<tr>${td(E(b.name))}${td(n0(d.tests), 1)}${td(n0(d.charges), 1)}${td(n0(d.patients), 1)}${td(peso(d.gross), 1)}${td(peso(d.discount), 1)}${td(peso(d.earned), 1)}${td(peso(d.expenses), 1)}${td(peso(d.net), 1)}</tr>`; }).join('')
    + (multi ? `<tr class="t">${td('TOTAL, ALL BRANCHES', 0, 1)}${td(n0(r.total.tests), 1, 1)}${td(n0(r.total.charges), 1, 1)}${td(n0(r.total.patients), 1, 1)}${td(peso(r.total.gross), 1, 1)}${td(peso(r.total.discount), 1, 1)}${td(peso(r.total.earned), 1, 1)}${td(peso(r.total.expenses), 1, 1)}${td(peso(r.total.net), 1, 1)}</tr>` : '') + '</table>';
  const cols = 2 + (multi ? bs.length : 0), gsum = (g, id) => g.tests.reduce((a, t) => a + (t.by_branch[id] || 0), 0);
  const tests = `<h3>Examinations by category (each test counted)</h3><table><tr>${th('Examination')}${multi ? bs.map(b => th(b.name, 1)).join('') : ''}${th(multi ? 'Total' : 'No. of tests', 1)}</tr>`
    + r.groups.map(g => `<tr class="g"><td colspan="${cols}"><b>${E(g.name)}</b></td></tr>` + g.tests.map(t => `<tr>${td(E(t.name))}${multi ? bs.map(b => td(n0(t.by_branch[b.id]), 1)).join('') : ''}${td(n0(t.total), 1, 1)}</tr>`).join('')
      + `<tr class="s">${td(E(g.name) + ' subtotal', 0, 1)}${multi ? bs.map(b => td(n0(gsum(g, b.id)), 1, 1)).join('') : ''}${td(n0(g.total), 1, 1)}</tr>`).join('')
    + `<tr class="t">${td('GRAND TOTAL', 0, 1)}${multi ? bs.map(b => td(n0(r.groups.reduce((a, g) => a + gsum(g, b.id), 0)), 1, 1)).join('') : ''}${td(n0(r.groups.reduce((a, g) => a + g.total, 0)), 1, 1)}</tr></table>`;
  const pers = `<h3>${{day: 'Per day', month: 'Per month', year: 'Per year'}[r.group]}</h3><table><tr>${th({day: 'Day', month: 'Month', year: 'Year'}[r.group])}${th('Tests', 1)}${th('Charges', 1)}${th('Earned (paid)', 1)}${th('Expenses', 1)}${th('Net', 1)}${multi ? bs.map(b => th(b.name + ' tests', 1)).join('') : ''}</tr>`
    + r.periods.map(p => `<tr>${td(E(perLabel(p.key, r.group)))}${td(n0(p.tests), 1)}${td(n0(p.charges), 1)}${td(peso(p.earned), 1)}${td(peso(p.expenses), 1)}${td(peso(p.net), 1)}${multi ? bs.map(b => td(n0((p.by_branch[b.id] || {}).tests), 1)).join('') : ''}</tr>`).join('')
    + `<tr class="t">${td('TOTAL', 0, 1)}${td(n0(r.total.tests), 1, 1)}${td(n0(r.total.charges), 1, 1)}${td(peso(r.total.earned), 1, 1)}${td(peso(r.total.expenses), 1, 1)}${td(peso(r.total.net), 1, 1)}${multi ? bs.map(b => td(n0(r.by_branch[b.id].tests), 1, 1)).join('') : ''}</tr></table>`;
  const bn = Object.fromEntries(bs.map(b => [b.id, b.name]));
  const chg = `<h3>Charging${r.charges_cut ? ' (the latest ' + r.charges.length + ')' : ''}</h3><table><tr>${th('Charge no.')}${th('Date')}${multi ? th('Branch') : ''}${th('Patient')}${th('Tests')}${th('Total', 1)}${th('Status')}${th('Charged by')}</tr>`
    + r.charges.map(c => `<tr>${td(E(c.number))}${td(E(new Date(c.created * 1000).toLocaleString([], {dateStyle: 'short', timeStyle: 'short'})))}${multi ? td(E(bn[c.branch] || c.branch)) : ''}${td(E(c.patient_name))}${td(E(c.tests || ''))}${td(peso(c.total), 1)}${td(E(c.status))}${td(E(c.cashier || ''))}</tr>`).join('')
    + `<tr class="t">${td('TOTAL', 0, 1)}${td('')}${multi ? td('') : ''}${td('')}${td('')}${td(peso(r.charges.reduce((a, c) => a + (c.total || 0), 0)), 1, 1)}${td('')}${td('')}</tr></table>`;
  const body = what === 'charging' ? chg : sum + tests + pers;
  window.printHtml(`<html><head><meta charset="utf-8"><title>${E(what === 'charging' ? 'Charging report' : 'Test report')} ${E(per)}</title><style>@page{size:A4 ${multi && bs.length > 4 && what !== 'charging' ? 'landscape' : 'portrait'};margin:10mm}body{font:11px Arial,sans-serif;margin:0;color:#000}h2,h3{margin:6px 0}h3{margin-top:14px;font-size:12px}
    table{border-collapse:collapse;width:100%;margin-bottom:8px}th,td{padding:3px 6px;border-bottom:1px solid #ccc;text-align:left;vertical-align:top}th{background:#f0f0f0}.r{text-align:right}.t td{border-top:2px solid #000;background:#fafafa}.g td{background:#dff1ee;font-size:12px}.s td{background:#f4f4f4;border-top:1px solid #888}tr{page-break-inside:avoid}</style></head><body>
    <h2>${E(scope)}</h2><div><b>${what === 'charging' ? 'Charging report' : 'Test report'}</b> · ${E(per)}</div><div>Printed ${E(new Date().toLocaleString())} by ${E(me.name || '')}</div>${body}
    <br><div style="display:flex;justify-content:space-between"><span>Prepared by: ______________________</span><span>Checked by: ______________________</span></div></body></html>`);
}

// ---------------------------------------------------------------- the page
function TestReport({notify, branch, scope, a, b, group, setGroup, isRange, branchName}) {
  const [dept, setDept] = useState(''), [q, setQ] = useState(''), [view, setView] = useState('Tests');
  const [r, , err] = usePoll(() => API.call('/api/report?from=' + a + '&to=' + b + '&group=' + group + '&branch=' + encodeURIComponent(branch)), 10000, [a, b, group, branch]);
  const bs = r ? r.branches : [], multi = bs.length > 1, bn = Object.fromEntries(bs.map(x => [x.id, x.name]));
  const gsum = (g, id) => g.tests.reduce((a, t) => a + (t.by_branch[id] || 0), 0);
  const G = r ? r.groups.filter(g => !dept || g.dept === dept).map(g => { const tt = g.tests.filter(t => !q || (t.name + ' ' + t.code).toLowerCase().includes(q.toLowerCase())); return {...g, tests: tt, total: tt.reduce((a, t) => a + t.total, 0)}; }).filter(g => g.tests.length) : [], cols = 2 + (multi ? bs.length : 0);
  const exportXlsx = async () => { try { const x = await API.call('/api/report/export?from=' + a + '&to=' + b + '&group=' + group + '&branch=' + encodeURIComponent(branch)); window.saveB64(x.filename, x.b64); notify('Excel file saved: ' + x.filename); } catch (e) { notify(e.message, 1); } };
  const reprint = async c => {
    try { const rows = await API.call('/api/history?from=' + dayOf(c.created) + '&to=' + dayOf(c.created) + '&q=' + encodeURIComponent(c.number)), h = rows.find(x => x.id === c.id);
      if (!h) return notify('This charge could not be found.', 1);
      const br = bs.find(x => x.id === c.branch); window.printReceipt({...h, branch: br ? {name: br.name, code: br.code} : undefined, patient: {id: h.patient_id, first: h.patient_name, last: ''}}); } catch (e) { notify(e.message, 1); }
  };
  const t = r && r.total, deptOf = r ? r.by_dept : [];
  return html`<div>${err && html`<p className="er">${err}</p>`}
    <div className="g"><${KPI} icon="flask" title="Tests done" value=${t ? n0(t.tests) : '…'} cap=${r ? (multi ? 'All ' + bs.length + ' branches' : branchName) : ''}/><${KPI} icon="file" title="Charges" value=${t ? n0(t.charges) : '…'} cap="Charging made in this period"/>
      <${KPI} icon="users" title="Patients" value=${t ? n0(t.patients) : '…'} cap="Different patients charged"/><${KPI} icon="card" title="Earned (paid)" value=${t ? peso(t.earned) : '…'} cap="Paid charges"/><${KPI} icon="bell" title="Expenses" value=${t ? peso(t.expenses) : '…'} cap=${t ? 'Net after expenses: ' + peso(t.net) : ''}/></div>
    ${multi && html`<section className="card" style=${{marginTop: 14}}><div className="hd"><h2>Every branch and the total</h2><span className="cap">Only the admin sees all branches</span></div>
      <div className="tw"><table><thead><tr><th>Branch</th><th>Tests done</th><th>Charges</th><th>Patients</th><th>Gross</th><th>Discounts</th><th>Earned (paid)</th><th>Expenses</th><th>Net</th></tr></thead><tbody>
        ${bs.map(x => { const d = r.by_branch[x.id]; return html`<tr key=${x.id}><td><b>${x.name}</b><small>${x.code}</small></td><td><b>${n0(d.tests)}</b></td><td>${n0(d.charges)}</td><td>${n0(d.patients)}</td><td>${peso(d.gross)}</td><td>${peso(d.discount)}</td><td>${peso(d.earned)}</td><td>${peso(d.expenses)}</td><td><b>${peso(d.net)}</b></td></tr>`; })}</tbody>
        <tfoot><tr><td><b>TOTAL, ALL BRANCHES</b></td><td><b>${n0(t.tests)}</b></td><td><b>${n0(t.charges)}</b></td><td><b>${n0(t.patients)}</b></td><td><b>${peso(t.gross)}</b></td><td><b>${peso(t.discount)}</b></td><td><b>${peso(t.earned)}</b></td><td><b>${peso(t.expenses)}</b></td><td><b>${peso(t.net)}</b></td></tr></tfoot></table></div></section>`}
    <section className="card" style=${{marginTop: 14}}><div className="hd"><h2>${a === b ? a : a + ' to ' + b}</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}>${Seg(['Tests', 'Per period', 'Charging'], view, setView)}
      <button className="btn" type="button" disabled=${!r} onClick=${() => printReport(r, scope, view === 'Charging' ? 'charging' : 'report')}><${Ic} n="print" s=${14}/> Print ${view === 'Charging' ? 'charging' : 'report'}</button><button className="btn" type="button" disabled=${!r} onClick=${exportXlsx}><${Ic} n="table" s=${14}/> Export Excel</button></div></div>
    ${view === 'Tests' && html`<div><div style=${{display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', marginBottom: 8}}>${Seg([['', 'All'], ...Object.entries(DN).filter(x => x[0] !== 'OTHER' && deptOf.some(d => d.dept === x[0]))], dept, setDept)}
        <label className="se" style=${{width: 220}}><${Ic} n="search" s=${16}/><input placeholder="Search a test" value=${q} onChange=${e => setQ(e.target.value)}/></label></div>
      <div className="tw"><table><thead><tr><th>Examination</th>${multi && bs.map(x => html`<th key=${x.id}>${x.name}</th>`)}<th>${multi ? 'Total' : 'No. of tests'}</th></tr></thead><tbody>
        ${G.length ? G.map(g => html`<${React.Fragment} key=${g.dept}><tr><td colSpan=${cols} style=${{background: 'rgba(79,179,169,.16)'}}><b>${g.name}</b> <span className="cap">· ${n0(g.total)} tests</span></td></tr>
          ${g.tests.map(x => html`<tr key=${x.code + x.dept}><td><b>${x.name}</b><small>${x.code}</small></td>${multi && bs.map(y => html`<td key=${y.id}>${n0(x.by_branch[y.id])}</td>`)}<td><b>${n0(x.total)}</b></td></tr>`)}
          <tr style=${{background: 'rgba(255,255,255,.05)'}}><td><b>${g.name} subtotal</b></td>${multi && bs.map(y => html`<td key=${y.id}><b>${n0(gsum(g, y.id))}</b></td>`)}<td><b>${n0(g.total)}</b></td></tr><//>`) : Empty(cols, r ? 'No test was done in this period.' : 'Loading…')}</tbody>
        ${G.length > 0 && html`<tfoot><tr><td><b>Grand total</b></td>${multi && bs.map(y => html`<td key=${y.id}><b>${n0(G.reduce((s, g) => s + gsum(g, y.id), 0))}</b></td>`)}<td><b>${n0(G.reduce((s, g) => s + g.total, 0))}</b></td></tr></tfoot>`}</table></div></div>`}
    ${view === 'Per period' && html`<div><div style=${{marginBottom: 8}}>${isRange ? Seg(GROUPS, group, setGroup) : html`<span className="cap">${{day: 'Each day of the period', month: 'Each month of the year'}[group] || ''}</span>`}</div>
      <div className="tw" style=${{maxHeight: 520, overflow: 'auto'}}><table><thead><tr><th>${{day: 'Day', month: 'Month', year: 'Year'}[group]}</th><th>Tests</th><th>Charges</th><th>Earned (paid)</th><th>Expenses</th><th>Net</th>${multi && bs.map(x => html`<th key=${x.id}>${x.name} (tests)</th>`)}</tr></thead><tbody>
        ${r && r.periods.length ? r.periods.map(p => html`<tr key=${p.key} style=${p.tests || p.charges ? null : {opacity: .45}}><td><b>${perLabel(p.key, r.group)}</b></td><td><b>${n0(p.tests)}</b></td><td>${n0(p.charges)}</td><td>${peso(p.earned)}</td><td>${p.expenses ? peso(p.expenses) : '—'}</td><td>${peso(p.net)}</td>${multi && bs.map(y => html`<td key=${y.id}>${n0((p.by_branch[y.id] || {}).tests)}</td>`)}</tr>`) : Empty(6, 'Loading…')}</tbody>
        ${r && html`<tfoot><tr><td><b>Total</b></td><td><b>${n0(t.tests)}</b></td><td><b>${n0(t.charges)}</b></td><td><b>${peso(t.earned)}</b></td><td><b>${peso(t.expenses)}</b></td><td><b>${peso(t.net)}</b></td>${multi && bs.map(y => html`<td key=${y.id}><b>${n0(r.by_branch[y.id].tests)}</b></td>`)}</tr></tfoot>`}</table></div></div>`}
    ${view === 'Charging' && html`<div><p className="cap" style=${{marginTop: 0}}>${multi ? 'Everything the branches charged' : 'Everything ' + branchName + ' charged'} in this period${r && r.charges_cut ? ' (the latest ' + r.charges.length + ' are shown; Export Excel has the same list)' : ''}.</p>
      <div className="tw" style=${{maxHeight: 520, overflow: 'auto'}}><table><thead><tr><th>Charge no.</th><th>Date</th>${multi && html`<th>Branch</th>`}<th>Patient</th><th>Tests</th><th>Total</th><th>Status</th><th>Charged by</th><th></th></tr></thead><tbody>
        ${r && r.charges.length ? r.charges.map(c => html`<tr key=${c.id}><td><b>${c.number}</b></td><td>${ft(c.created)}</td>${multi && html`<td>${bn[c.branch] || c.branch}</td>`}<td>${c.patient_name}<small>${c.patient_id}</small></td><td style=${{maxWidth: 320}}>${c.tests || '—'}</td>
          <td>${peso(c.total)}${c.discount ? html`<small>discount ${peso(c.discount)}</small>` : null}</td><td>${Pl(c.status)}</td><td>${c.cashier || '—'}</td><td><button className="ib" type="button" aria-label="Print receipt" title="Print the receipt" onClick=${() => reprint(c)}><${Ic} n="print" s=${16}/></button></td></tr>`) : Empty(multi ? 9 : 8, r ? 'No charging in this period.' : 'Loading…')}</tbody>
        ${r && r.charges.length > 0 && html`<tfoot><tr><td colSpan=${multi ? 5 : 4}><b>Total</b></td><td><b>${peso(r.charges.reduce((s, c) => s + (c.total || 0), 0))}</b></td><td colSpan="3"></td></tr></tfoot>`}</table></div></div>`}
    </section></div>`;
}

function ReportPage({notify}) {
  const admin = !!(window.CAN && window.CAN.admin), me = window.ME || {};
  const [tab, setTab] = useState('Tests'), [mode, setMode] = useState('month'), [anchor, setAnchor] = useState(window.UI.todayISO()), [from, setFrom] = useState(window.UI.todayISO().slice(0, 8) + '01'), [to, setTo] = useState(window.UI.todayISO()),
    [grp, setGrp] = useState('day'), [branch, setBranch] = useState(''), [brs, setBrs] = useState([]);
  React.useEffect(() => { API.call('/api/branches').then(r => setBrs(r.branches || [])).catch(() => {}); }, []);
  window.__rb = admin ? branch : '';
  const isRange = mode === 'range', [a, b] = isRange ? (from <= to ? [from, to] : [to, from]) : range(anchor, mode);
  const days = Math.round((new Date(b) - new Date(a)) / 86400000) + 1;
  const group = isRange ? (grp === 'day' && days > 400 ? 'month' : grp) : mode === 'year' ? 'month' : 'day';
  const own = me.branch || {}, picked = brs.find(x => x.id === branch);
  const branchName = admin ? (picked ? picked.name : 'All branches') : (own.name || 'Your branch');
  const scope = admin ? (picked ? picked.name : 'ALL BRANCHES') : (own.name || '') + (own.code ? ' (' + own.code + ')' : '');
  const box = {border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'};
  return html`<div><div className="hd" style=${{marginBottom: 12}}><h2 style=${{margin: 0}}>Report</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}>${Seg(['Tests', 'Income'], tab, setTab)}</div></div>
    <div style=${{display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', marginBottom: 14}}>
      ${admin ? html`<label className="se" style=${{width: 250}}><${Ic} n="bld" s=${16}/><select aria-label="Branch" value=${branch} onChange=${e => setBranch(e.target.value)} style=${box}><option value="">All branches (each one + total)</option>${brs.map(x => html`<option key=${x.id || x.code} value=${x.id || x.code}>${x.name}</option>`)}</select></label>`
        : html`<span className="pill gr" title="A report shows the branch you work for. Only the admin sees every branch.">${branchName}</span>`}
      ${tab === 'Tests' ? html`${Seg([['day', 'Day'], ['month', 'Month'], ['year', 'Year'], ['range', 'Range']], mode, setMode)}
        ${isRange ? html`<label className="se" style=${{width: 160}}><span className="cap" style=${{marginRight: 4}}>From</span><input type="date" aria-label="From" value=${from} max=${to} onChange=${e => e.target.value && setFrom(e.target.value)} style=${box}/></label><label className="se" style=${{width: 160}}><span className="cap" style=${{marginRight: 4}}>To</span><input type="date" aria-label="To" value=${to} min=${from} onChange=${e => e.target.value && setTo(e.target.value)} style=${box}/></label>
          <button className="btn" type="button" onClick=${() => { const t = window.UI.todayISO(); setFrom(t.slice(0, 4) + '-01-01'); setTo(t); }}>This year so far</button>`
        : html`<${Period} mode=${mode} setMode=${setMode} anchor=${anchor} setAnchor=${setAnchor} hideSeg=${true}/>`}` : null}</div>
    ${tab === 'Tests' ? html`<${TestReport} key=${mode} notify=${notify} branch=${admin ? branch : ''} scope=${scope} a=${a} b=${b} group=${group} setGroup=${setGrp} isRange=${isRange} branchName=${branchName}/>` : html`<${Finance}/>`}</div>`;
}
Object.assign(EX, {Report: ReportPage});
})();
