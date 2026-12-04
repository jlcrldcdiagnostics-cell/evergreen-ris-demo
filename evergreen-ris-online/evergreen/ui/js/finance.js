// Financial dashboard (Report page) and Payment (history of charging, test counts, packages).
(function () {
const {useState, useEffect, useRef} = React;
const {DN, peso, ft, pn, Pl, Empty, usePoll, Seg, Fld, IB, todayISO} = window.UI;
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const shift = (s, mode, n) => { const d = apDate(s); if (mode === 'day') d.setDate(d.getDate() + n); else if (mode === 'month') d.setMonth(d.getMonth() + n, 1); else d.setFullYear(d.getFullYear() + n, 0, 1); return iso(d); };
const range = (s, mode) => { const d = apDate(s); if (mode === 'day') return [s, s]; if (mode === 'month') return [iso(new Date(d.getFullYear(), d.getMonth(), 1)), iso(new Date(d.getFullYear(), d.getMonth() + 1, 0))]; return [d.getFullYear() + '-01-01', d.getFullYear() + '-12-31']; };
const label = (s, mode) => { const d = apDate(s); return mode === 'day' ? fd(d) : mode === 'month' ? MON[d.getMonth()] + ' ' + d.getFullYear() : String(d.getFullYear()); };
const delta = (a, b) => b ? Math.round((a - b) / b * 100) : (a ? 100 : 0);

// grouped bars (this period vs the one before)
function Bars({data, h = 220, aName = 'This period', bName = 'Before', fmt = peso}) {
  const max = Math.max(1, ...data.map(d => Math.max(d.a, d.b || 0))), nice = (() => { const p = Math.pow(10, Math.floor(Math.log10(max))); return Math.ceil(max / p) * p; })();
  const W = Math.max(520, data.length * 34), pad = {l: 56, r: 8, t: 10, b: 26}, iw = W - pad.l - pad.r, ih = h - pad.t - pad.b, bw = iw / data.length;
  const y = v => pad.t + ih - v / nice * ih;
  return html`<div style=${{overflowX: 'auto'}}><svg width=${W} height=${h} role="img" aria-label="Earnings chart" style=${{display: 'block', minWidth: '100%'}}>
    ${[0, 1, 2, 3, 4].map(i => html`<g key=${i}><line x1=${pad.l} x2=${W - pad.r} y1=${y(nice * i / 4)} y2=${y(nice * i / 4)} stroke="var(--line)"/><text x=${pad.l - 6} y=${y(nice * i / 4) + 4} textAnchor="end" fontSize="10" fill="var(--muted)">${nice * i / 4 >= 1000 ? Math.round(nice * i / 4 / 1000) + 'k' : Math.round(nice * i / 4)}</text></g>`)}
    ${data.map((d, i) => html`<g key=${i}>${d.b != null && html`<rect x=${pad.l + i * bw + bw * 0.12} y=${y(d.b)} width=${bw * 0.36} height=${ih - (y(d.b) - pad.t)} fill="var(--line)" rx="2"><title>${d.label} · ${bName}: ${fmt(d.b)}</title></rect>`}
      <rect x=${pad.l + i * bw + (d.b != null ? bw * 0.5 : bw * 0.22)} y=${y(d.a)} width=${d.b != null ? bw * 0.36 : bw * 0.56} height=${ih - (y(d.a) - pad.t)} fill="var(--a,#4FB3A9)" rx="2"><title>${d.label} · ${aName}: ${fmt(d.a)}</title></rect>
      ${(data.length <= 16 || i % Math.ceil(data.length / 16) === 0) && html`<text x=${pad.l + i * bw + bw / 2} y=${h - 8} textAnchor="middle" fontSize="10" fill="var(--muted)">${d.label}</text>`}</g>`)}</svg></div>`;
}
const HBars = ({items, fmt = peso}) => { const max = Math.max(1, ...items.map(i => i.value)); return html`<div>${items.length ? items.map(i => html`<div key=${i.label} style=${{marginBottom: 10}}><div style=${{display: 'flex', justifyContent: 'space-between', fontSize: 13}}><span>${i.label}</span><b>${fmt(i.value)}</b></div>
  <div style=${{height: 8, background: 'var(--line)', borderRadius: 4, overflow: 'hidden'}}><div style=${{width: (i.value / max * 100) + '%', height: '100%', background: 'var(--a,#4FB3A9)'}}></div></div></div>`) : html`<p className="cap">No data for this period.</p>`}</div>`; };

function Period({mode, setMode, anchor, setAnchor, hideSeg}) {
  return html`<div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}>${hideSeg ? null : Seg([['day', 'Day'], ['month', 'Month'], ['year', 'Year']], mode, setMode)}
    <button className="ib" type="button" aria-label="Earlier" onClick=${() => setAnchor(shift(anchor, mode, -1))}><${Ic} n="back" s=${16}/></button><b style=${{minWidth: 110, textAlign: 'center'}}>${label(anchor, mode)}</b>
    <button className="ib" type="button" aria-label="Later" onClick=${() => setAnchor(shift(anchor, mode, 1))} disabled=${anchor >= todayISO() && mode === 'day'}><${Ic} n="chevr" s=${16}/></button>
    <label className="se" style=${{width: 150}}><input type="date" aria-label="Go to date" value=${anchor} max=${todayISO()} onChange=${e => e.target.value && setAnchor(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}/></label>
    <button className="btn" type="button" onClick=${() => setAnchor(todayISO())}>Today</button></div>`;
}
function useFinance(mode, anchor) {
  const [a, b] = range(anchor, mode), br = window.__rb || '';          // br: the branch picked on the Report page ('' = all branches for the admin, the own branch for everybody else)
  const [f, , err] = usePoll(() => API.call('/api/finance?from=' + a + '&to=' + b + '&branch=' + encodeURIComponent(br)), 5000, [a, b, br]);
  return [f, err, a, b];
}
const KPI = ({icon, title, value, cap, d}) => html`<section className="card s3"><div className="ct"><span className="ci"><${Ic} n=${icon}/></span>${title}</div><div className="big"><b>${value}</b>${d != null && html`<span className=${'pill ' + (d >= 0 ? 'gr' : 'rd')}>${d >= 0 ? '+' : ''}${d}%</span>`}</div><p className="cap">${cap}</p></section>`;

// ---------------------------------------------------------------- Report page: income dashboard
function Finance() {
  const [mode, setMode] = useState('month'), [anchor, setAnchor] = useState(todayISO()), [f, err, a, b] = useFinance(mode, anchor);
  const t = f && f.totals, p = f && f.previous;
  const series = !f ? [] : mode === 'year' ? f.monthly.map((v, i) => ({label: MON[i], a: v})) : f.daily.map((d, i) => ({label: mode === 'day' ? d.day : d.day.slice(8), a: d.earned, b: (f.previous_daily[i] || {}).earned || 0}));
  const pl = f && f.previous_range ? label(f.previous_range[0], mode) : '';
  return html`<div><div className="hd" style=${{marginBottom: 14}}><h2 style=${{margin: 0}}>Income and finance</h2><${Period} mode=${mode} setMode=${setMode} anchor=${anchor} setAnchor=${setAnchor}/></div>${err && html`<p className="er">${err}</p>`}
    <div className="g"><${KPI} icon="card" title="Total earnings" value=${t ? peso(t.earned) : '…'} d=${t ? delta(t.earned, p.earned) : null} cap=${'Paid charges · before: ' + (p ? peso(p.earned) : '…')}/>
      <${KPI} icon="file" title="Charges" value=${t ? t.charges : '…'} d=${t ? delta(t.charges, p.charges) : null} cap=${p ? 'Before: ' + p.charges : ''}/><${KPI} icon="users" title="Patients" value=${t ? t.patients : '…'} d=${t ? delta(t.patients, p.patients) : null} cap=${p ? 'Before: ' + p.patients : ''}/>
      <${KPI} icon="card" title="Expenses" value=${t ? peso(t.expenses) : '…'} cap=${t ? 'Net after expenses: ' + peso(t.net) + ' · discounts given: ' + peso(t.discount) : ''}/>
      <section className="card s12"><div className="hd"><h2>${mode === 'year' ? 'Earnings per month, ' + (f ? f.year : '') : 'Earnings per day'}</h2>${mode !== 'year' && html`<span className="cap"><span style=${{display: 'inline-block', width: 10, height: 10, background: 'var(--a,#4FB3A9)', borderRadius: 2}}></span> ${label(anchor, mode)} <span style=${{display: 'inline-block', width: 10, height: 10, background: 'var(--line)', borderRadius: 2, marginLeft: 10}}></span> ${pl}</span>`}</div>
        ${f ? html`<${Bars} data=${series} aName=${label(anchor, mode)} bName=${pl}/>` : html`<p className="cap">Loading…</p>`}</section>
      <section className="card s6"><div className="hd"><h2>Earnings by department</h2></div><${HBars} items=${(f ? f.by_dept : []).map(d => ({label: d.name, value: d.earned}))}/></section>
      <section className="card s6"><div className="hd"><h2>Earnings by cashier</h2></div><${HBars} items=${(f ? f.by_cashier : []).map(d => ({label: d.cashier + ' (' + d.charges + ')', value: d.earned}))}/></section>
      <section className="card s12"><div className="hd"><h2>Tests done (each test counted)</h2><span className="cap">${a === b ? a : a + ' to ' + b}</span></div><${TestsTable} f=${f}/></section>
      <section className="card s12"><div className="hd"><h2>Packages sold</h2></div><${PackagesTable} f=${f}/></section></div></div>`;
}
function TestsTable({f}) {
  const [d, setD] = useState('');
  const L = (f ? f.tests : []).filter(t => !d || t.dept === d);
  return html`<div><div style=${{marginBottom: 8}}>${Seg([['', 'All'], ...Object.entries(DN).filter(x => x[0] !== 'OTHER')], d, setD)}</div><div className="tw"><table><thead><tr><th>Test</th><th>Department</th><th>Times done</th><th>Inside a package</th><th>Earned</th></tr></thead><tbody>
    ${L.length ? L.map(t => html`<tr key=${t.code + t.dept}><td><b>${t.name}</b><small>${t.code}</small></td><td>${t.dept_name}</td><td><b>${t.count}</b></td><td>${t.in_package}</td><td>${peso(t.earned)}</td></tr>`) : Empty(5, 'No test in this period.')}</tbody>
    ${L.length > 0 && html`<tfoot><tr><td colSpan="2"><b>Total</b></td><td><b>${L.reduce((s, t) => s + t.count, 0)}</b></td><td>${L.reduce((s, t) => s + t.in_package, 0)}</td><td><b>${peso(L.reduce((s, t) => s + t.earned, 0))}</b></td></tr></tfoot>`}</table></div></div>`;
}
function PackagesTable({f}) {
  const L = f ? f.packages : [];
  return html`<div className="tw"><table><thead><tr><th>Package</th><th>Times sold</th><th>Earned</th><th>What is inside</th></tr></thead><tbody>${L.length ? L.map(p => html`<tr key=${p.code}><td><b>${p.name}</b><small>${p.code}</small></td><td><b>${p.count}</b></td><td>${peso(p.earned)}</td>
    <td style=${{maxWidth: 420}}>${p.items.map(i => i.name + ' (' + (DN[i.dept] || i.dept) + ')').join(', ') || '—'}</td></tr>`) : Empty(4, 'No package sold in this period.')}</tbody></table></div>`;
}

// ---------------------------------------------------------------- Payment: history of charging (who charged), tests, packages
function Payment({notify, q}) {
  const [tab, setTab] = useState('History'), [mode, setMode] = useState('day'), [anchor, setAnchor] = useState(todayISO()), [cash, setCash] = useState(''), [open, setOpen] = useState(''), [sq, setSq] = useState('');
  const [a, b] = range(anchor, mode), text = (sq || q || '');
  const [rows, , e1] = usePoll(() => tab === 'History' ? API.call('/api/history?from=' + a + '&to=' + b + '&q=' + encodeURIComponent(text) + '&cashier=' + encodeURIComponent(cash)) : Promise.resolve([]), 4000, [a, b, text, cash, tab]);
  const [f] = useFinance(mode, anchor);
  const cashiers = f ? f.by_cashier.map(c => c.cashier) : [];
  const t = f && f.totals;
  return html`<div><div className="g"><${KPI} icon="card" title="Earned" value=${t ? peso(t.earned) : '…'} cap=${label(anchor, mode)}/><${KPI} icon="file" title="Charges" value=${t ? t.charges : '…'} cap="Number of charges"/>
    <${KPI} icon="bell" title="Not yet paid" value=${t ? peso(t.unpaid) : '…'} cap="Unpaid charges"/><${KPI} icon="users" title="Patients" value=${t ? t.patients : '…'} cap="Different patients"/></div>
  <section className="card"><div className="hd"><h2>Payment</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}>${Seg(['History', 'Tests', 'Packages'], tab, setTab)}</div></div>
    <div style=${{display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', marginBottom: 12}}><${Period} mode=${mode} setMode=${setMode} anchor=${anchor} setAnchor=${setAnchor}/>
      ${tab === 'History' && html`<label className="se" style=${{width: 200}}><${Ic} n="search" s=${16}/><input placeholder="Invoice, patient, OBR" value=${sq} onChange=${e => setSq(e.target.value)}/></label><label className="se" style=${{width: 170}}><select aria-label="Charged by" value=${cash} onChange=${e => setCash(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}><option value="">All cashiers</option>${cashiers.map(c => html`<option key=${c}>${c}</option>`)}</select></label>`}</div>
    ${e1 && html`<p className="er">${e1}</p>`}
    ${tab === 'History' && html`<div className="tw"><table><thead><tr><th>Invoice</th><th>Date</th><th>Patient</th><th>Charged by</th><th>What was charged</th><th>Amount</th><th>Status</th><th></th></tr></thead><tbody>
      ${(rows || []).length ? rows.map(c => html`<tr key=${c.id}><td><b>${c.number}</b></td><td>${ft(c.created)}</td><td>${c.patient_name}<small>${c.patient_id}</small></td><td><b>${c.cashier || '—'}</b><small>${c.source}</small></td>
        <td style=${{maxWidth: 360}}>${c.lines.map((l, i) => html`<div key=${i}>${l.kind === 'package' ? html`<b>Package: ${l.name}</b>` : l.name}${l.kind === 'package' && open === c.id && html`<div className="cap">${(() => { try { return JSON.parse(l.detail).map(x => x.name).join(', '); } catch (e) { return ''; } })()}</div>`}</div>`)}
          ${c.lines.some(l => l.kind === 'package') && html`<button className="btn" type="button" style=${{marginTop: 4, padding: '2px 8px'}} onClick=${() => setOpen(open === c.id ? '' : c.id)}>${open === c.id ? 'Hide' : 'Show'} package details</button>`}
          <small>OBR: ${c.orders.map(o => o.obr).join(', ')}</small></td><td>${peso(c.total)}${c.discount ? html`<small>discount ${peso(c.discount)}</small>` : null}</td><td>${Pl(c.status)}</td>
        <td>${IB('print', 'Print receipt', () => window.printReceipt({...c, patient: {id: c.patient_id, first: c.patient_name, last: ''}, lines: c.lines, orders: c.orders.map(o => ({...o, name: o.name}))}))}</td></tr>`) : Empty(8, 'No charges in this period.')}</tbody></table></div>`}
    ${tab === 'Tests' && html`<${TestsTable} f=${f}/>`}${tab === 'Packages' && html`<${PackagesTable} f=${f}/>`}</section></div>`;
}
window.FIN = {Period, range, shift, label, KPI, Finance, MON};
Object.assign(EX, {Report: Finance, Payment});
})();
