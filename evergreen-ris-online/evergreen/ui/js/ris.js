// RIS: Charging (tests + packages), department dashboards, result entry (lab table, Word-like report with pictures), results, receipts.
(function () {
const {useState, useEffect, useRef} = React;
const {DN, peso, ft, pn, Pl, Empty, usePoll, Seg, Fld, AModal, IB, printPdf, printUrl, pickImage, todayISO} = window.UI;
const SC = ({icon, title, cap, on, active, children}) => html`<section className="card s3" onClick=${on} style=${{cursor: on ? 'pointer' : 'default', outline: active ? '2px solid var(--a,#4FB3A9)' : 'none'}}><div className="ct"><span className="ci"><${Ic} n=${icon}/></span>${title}</div>${children}${cap && html`<p className="cap">${cap}</p>`}</section>`;

const outPill = o => String(o.sent_machine || '').startsWith('SEND OUT') ? html`<span className="pill tl" title="This test was sent to another branch (Send Out)">${o.sent_machine}</span>` : (o.source === 'SENDOUT' ? html`<span className="pill lm2" title="Sent to this laboratory by another branch (Send Out). The result goes back to them.">Send out</span>` : null);
// ---------------------------------------------------------------- receipt (settings: Settings > Charging receipt)
// Prints ONE small document through a hidden frame: no pop-up window, and never the screens of the program behind it.
function printHtml(doc) {
  const f = document.createElement('iframe'); f.setAttribute('aria-hidden', 'true'); f.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden';
  document.body.appendChild(f);
  const d = f.contentWindow.document; d.open(); d.write(doc); d.close();
  const imgs = [...d.images].filter(i => !i.complete);
  const go = () => { try { f.contentWindow.focus(); f.contentWindow.print(); } catch (e) {} setTimeout(() => f.remove(), 120000); };
  if (!imgs.length) return setTimeout(go, 150);
  let left = imgs.length, done = false; const one = () => { if (!done && --left <= 0) { done = true; go(); } };
  imgs.forEach(i => { i.onload = one; i.onerror = one; }); setTimeout(() => { if (!done) { done = true; go(); } }, 2500);
}
window.printHtml = printHtml;
// the receipt is a SMALL slip (paper width from Settings > Charging receipt, 80 mm by default), not a full page
async function printReceipt(c) {
  const s = (await API.call('/api/settings')), r = s.receipt || {};
  const br = c.branch || (window.ME || {}).branch || s.branch || {}, E = x => String(x == null ? '' : x).replace(/&/g, '&amp;').replace(/</g, '&lt;');
  const W = Math.min(Math.max(Number(r.width_mm) || 80, 40), 110), logo = r.logo ? `<div style="text-align:center"><img src="/asset/${r.logo}" style="width:${Math.min(Number(r.logo_w) || 40, W - 8)}mm;max-width:100%"></div>` : '';
  const items = (c.lines || []).map(l => `<tr><td>${E(l.name)}${l.kind === 'package' ? ' <small>(package)</small>' : ''}</td><td style="text-align:right">${peso(l.price)}</td></tr>`).join('');
  const obrs = r.show_obr === false ? '' : '<div style="margin-top:6px;font-size:11px">' + (c.orders || []).map(o => `${E(o.name)}: <b>${o.obr}</b>`).join('<br>') + '</div>';
  const pay = c.guarantor ? `<div>Guarantor: <b>${E(c.guarantor)}</b>${c.received ? ' · paid now ' + peso(c.received) + (c.method ? ' (' + E(c.method) + ')' : '') : ''}</div>` : (c.received ? `<div>Paid by: <b>${E(c.method || 'Cash')}</b>${c.reference ? ' ref ' + E(c.reference) : ''} · received ${peso(c.received)}${c.change ? ' · change ' + peso(c.change) : ''}</div>` : '');
  printHtml(`<html><head><meta charset="utf-8"><title>${E(c.number)}</title><style>@page{size:${W}mm auto;margin:0}html,body{margin:0;padding:0;background:#fff}body{font:10px/1.35 Arial,sans-serif;color:#000;width:${W}mm;padding:3mm 4mm;box-sizing:border-box}table{border-collapse:collapse}td{padding:1px 0;vertical-align:top}small{font-size:9px}hr{border:0;border-top:1px dashed #777;margin:4px 0}img{display:block;margin:0 auto 3px}</style></head><body>${logo}
  <div style="text-align:center">${r.title ? '<b style="font-size:12px">' + E(r.title) + '</b>' : ''}<div style="font-size:${r.title ? 10 : 12}px"><b>${E(br.name || '')}</b>${br.code ? ' (' + E(br.code) + ')' : ''}</div>${(r.lines || []).filter(Boolean).map(x => '<div>' + E(x) + '</div>').join('')}</div><hr>
  <div>Charge no. <b>${E(c.number)}</b><br>${new Date((c.created || Date.now() / 1000) * 1000).toLocaleString()}</div><div><b>${E(pn(c.patient))}</b><br>Patient no. ${E(c.patient.id || '')}</div>
  ${c.doctor ? '<div>Requested by: ' + E(c.doctor) + '</div>' : ''}${c.hmo ? '<div>Hmo/Company: ' + E(c.hmo) + '</div>' : ''}${c.pre_emp ? '<div><b>Pre-employment</b></div>' : ''}
  ${r.show_cashier === false ? '' : '<div>Cashier: ' + E(c.cashier || '') + '</div>'}<hr><table style="width:100%">${items}</table><hr>
  <div>Subtotal: ${peso(c.subtotal)}</div>${c.discount ? '<div>Discount' + (c.discount_type ? ' (' + E(c.discount_type) + ')' : '') + ': -' + peso(c.discount) + '</div>' : ''}<div style="font-size:12px"><b>Total: ${peso(c.total)}</b></div>${pay}<div>Status: ${E(c.status)}</div>${obrs}
  <hr><div style="text-align:center">${E(r.footer || '')}</div></body></html>`);
}
window.printReceipt = printReceipt;
function printDay(d, who) {
  const E = x => String(x == null ? '' : x).replace(/&/g, '&amp;').replace(/</g, '&lt;'), t = d.totals, br = d.branch || (window.ME || {}).branch || {}, per = d.from === d.to ? d.from : d.from + ' to ' + d.to;
  const row = (a, b, c) => `<tr><td>${a}</td><td style="text-align:right">${b}</td><td style="text-align:right">${c == null ? '' : c}</td></tr>`, tm = x => new Date(x * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
  const lines = d.lines.map(l => `<tr><td>${new Date(l.time * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})}</td><td>${E(l.number)}</td><td>${E(l.patient)}</td><td style="text-align:right">${peso(l.subtotal)}</td><td style="text-align:right">${l.discount ? '-' + peso(l.discount) : ''}</td><td style="text-align:right">${peso(l.total)}</td><td>${E(l.guarantor ? 'Guarantor: ' + l.guarantor : (l.method || '') + (l.reference ? ' ' + l.reference : ''))}</td><td>${E(l.cashier)}</td></tr>`).join('');
  printHtml(`<html><head><meta charset="utf-8"><title>Day report ${E(per)}</title><style>@page{margin:10mm}body{font:12px Arial;margin:0}h2,h3{margin:6px 0}table{border-collapse:collapse;width:100%;margin-bottom:10px}td,th{padding:3px 6px;border-bottom:1px solid #ccc;text-align:left}th{background:#f2f2f2}.s td{font-size:13px}</style></head><body>
  <h2>${E(br.name || '')}${br.code ? ' (' + E(br.code) + ')' : ''}</h2><h3>Cashier day report · ${E(per)}${who ? ' · Cashier: ' + E(who) : ' · All cashiers'}</h3><div>Printed ${new Date().toLocaleString()} by ${E((window.ME || {}).name)}</div><br>
  <table class="s"><tr><th>Summary</th><th style="text-align:right">Amount</th><th style="text-align:right">Charges</th></tr>${row('Gross (before discount)', peso(t.gross), t.count)}${row('Discounts', '-' + peso(t.discount))}${row('<b>Total earnings (after discount)</b>', '<b>' + peso(t.net) + '</b>')}
  ${Object.entries(d.methods).map(([k, v]) => row('Paid in ' + E(k), peso(v.amount), v.count)).join('')}${row('<b>Total collected</b>', '<b>' + peso(t.collected) + '</b>')}${t.collected_earlier ? row('(of which paid for earlier charges)', peso(t.collected_earlier)) : ''}${t.guarantor ? row('Charged to guarantors', peso(t.guarantor)) : ''}${t.unpaid ? row('Not paid yet', peso(t.unpaid)) : ''}
  ${row('Total expenses', '-' + peso(t.expenses), d.expenses.length)}${row('<b>Net after expenses (collected - expenses)</b>', '<b>' + peso(t.net_after_expenses) + '</b>')}${row('Cash in the drawer (cash collected - cash expenses)', peso(t.cash_in_drawer))}</table>
  ${d.expenses.length ? '<table><tr><th>Time</th><th>Kind</th><th>For</th><th>Paid from</th><th style="text-align:right">Amount</th></tr>' + d.expenses.map(x => `<tr><td>${tm(x.time)}</td><td>${E(x.category)}</td><td>${E(x.description)}</td><td>${E(x.method)}${x.reference ? ' ' + E(x.reference) : ''}</td><td style="text-align:right">${peso(x.amount)}</td></tr>`).join('') + '</table>' : ''}
  ${d.earlier.length ? '<table><tr><th>Time</th><th>Payment for earlier charge</th><th>Patient</th><th>Paid by</th><th style="text-align:right">Amount</th></tr>' + d.earlier.map(x => `<tr><td>${tm(x.time)}</td><td>${E(x.number)}</td><td>${E(x.patient)}</td><td>${E(x.method)}${x.reference ? ' ' + E(x.reference) : ''}</td><td style="text-align:right">${peso(x.amount)}</td></tr>`).join('') + '</table>' : ''}
  ${Object.keys(d.discounts).length ? '<table><tr><th>Discount type</th><th style="text-align:right">Amount</th><th style="text-align:right">Charges</th></tr>' + Object.entries(d.discounts).map(([k, v]) => row(E(k), '-' + peso(v.amount), v.count)).join('') + '</table>' : ''}
  ${Object.keys(d.guarantors).length ? '<table><tr><th>Guarantor</th><th style="text-align:right">To collect</th><th style="text-align:right">Charges</th></tr>' + Object.entries(d.guarantors).map(([k, v]) => row(E(k), peso(v.amount), v.count)).join('') + '</table>' : ''}
  <table><tr><th>Time</th><th>Charge no.</th><th>Patient</th><th style="text-align:right">Gross</th><th style="text-align:right">Disc.</th><th style="text-align:right">Total</th><th>Paid by</th><th>Cashier</th></tr>${lines}</table>
  <br><br><div style="display:flex;justify-content:space-between"><span>Prepared by: ______________________</span><span>Checked by: ______________________</span></div></body></html>`);
}
const ageOf = s => { if (!s || !s.birth_year) return null; const t = new Date(); let a = t.getFullYear() - Number(s.birth_year); if (t.getMonth() + 1 < Number(s.birth_month) || (t.getMonth() + 1 === Number(s.birth_month) && t.getDate() < Number(s.birth_day))) a--; return a; };
const minAgeOf = d => d ? (Number(d.min_age) || (/senior/i.test(d.name) ? 60 : 0)) : 0;
// charges that still have a balance (the patient pays later, or a guarantor owes it): collect it here
function Unpaid({onClose, notify}) {
  const [q, setQ] = useState(''), [rows, load, err] = usePoll(() => API.call('/api/cashier/balances?q=' + encodeURIComponent(q)), 8000, [q]), [pick, setPick] = useState(null), [lists, setLists] = useState({});
  const [amt, setAmt] = useState(''), [meth, setMeth] = useState('Cash'), [ref, setRef] = useState(''), [er, setEr] = useState(''), [busy, setBusy] = useState(false), [done, setDone] = useState(null);
  useEffect(() => { API.call('/api/settings').then(s => setLists(s.charging || {})).catch(() => {}); }, []);
  const methods = lists.methods || ['Cash', 'GCash', 'Bank'];
  const choose = r => { setPick(r); setAmt(String(r.balance)); setEr(''); setDone(null); };
  const pay = async () => { setBusy(true); setEr(''); try { const r = await API.call('/api/cashier/pay', {id: pick.id, amount: Number(amt), method: meth, reference: ref}); setDone(r); setPick(null); setRef(''); load(); notify('Payment saved for ' + r.number + (r.balance ? '. Balance ' + peso(r.balance) : '. Fully paid.')); } catch (e) { setEr(e.message); } setBusy(false); };
  return html`<${AModal} title="Unpaid charges - collect the balance" wide="xl" hideSave=${true} onClose=${onClose}><div className="full">
    <label className="se" style=${{width: 280, marginBottom: 10}}><input aria-label="Search" placeholder="Search name, patient no. or charge no." value=${q} onChange=${e => setQ(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}/></label>
    ${err && html`<p className="er">${err}</p>`}${done && html`<p className="cap" role="status" style=${{color: 'var(--a,#2E8B83)'}}>Saved: ${done.number} · paid now ${peso(done.paid_now)}${done.change ? ' · change ' + peso(done.change) : ''} · ${done.balance ? 'balance ' + peso(done.balance) : 'fully paid'}</p>`}
    <div className="tw"><table><thead><tr><th>Charge no.</th><th>Patient</th><th>Total</th><th>Paid</th><th>Balance</th><th>Who pays</th><th></th></tr></thead><tbody>${(rows || []).length ? rows.map(r => html`<tr key=${r.id} style=${{background: pick && pick.id === r.id ? 'var(--sel)' : ''}}><td><b>${r.number}</b><small>${ft(r.created)}</small></td><td>${r.patient_name}<small>${r.patient_id}</small></td><td>${peso(r.total)}</td><td>${peso(r.paid)}</td><td><b>${peso(r.balance)}</b></td><td>${r.guarantor ? 'Guarantor: ' + r.guarantor : 'Patient'}</td><td><button className="btn fill" type="button" onClick=${() => choose(r)}>Collect</button></td></tr>`) : Empty(7, rows ? 'Nothing to collect. Every charge is paid.' : 'Loading…')}</tbody></table></div>
    ${pick && html`<section className="card" style=${{marginTop: 12, boxShadow: 'none', border: '1px solid var(--line)'}}><b>${pick.number} · ${pick.patient_name}</b> <span className="cap">balance ${peso(pick.balance)}</span>
      <div style=${{margin: '8px 0'}}>${Seg(methods.map(m => [m, m]), meth, setMeth)}</div>
      <div className="fm"><${Fld} l="Amount received" t="number" v=${amt} on=${setAmt}/>${meth !== 'Cash' && html`<${Fld} l=${meth + ' reference no. (optional)'} v=${ref} on=${setRef}/>`}</div>
      ${er && html`<p className="er" role="alert">${er}</p>`}<div style=${{display: 'flex', gap: 8, marginTop: 8}}><button className="btn fill" type="button" disabled=${busy || !(Number(amt) > 0)} onClick=${pay}>${busy ? 'Saving…' : 'Save payment'}</button><button className="btn" type="button" onClick=${() => setPick(null)}>Cancel</button></div></section>`}</div><//>`;
}
// money that went out of the cashier today
function Expenses({onClose, notify}) {
  const [data, load] = usePoll(() => API.call('/api/expenses'), 6000, []), cats = (data && data.categories) || [], methods = (data && data.methods) || ['Cash', 'GCash', 'Bank'];
  const [cat, setCat] = useState(''), [desc, setDesc] = useState(''), [amt, setAmt] = useState(''), [meth, setMeth] = useState('Cash'), [ref, setRef] = useState(''), [er, setEr] = useState(''), [busy, setBusy] = useState(false);
  const add = async e => { e.preventDefault(); setBusy(true); setEr(''); try { await API.call('/api/expenses', {category: cat || cats[0] || 'Other', description: desc, amount: Number(amt), method: meth, reference: ref}); setDesc(''); setAmt(''); setRef(''); notify('Expense saved.'); load(); } catch (x) { setEr(x.message); } setBusy(false); };
  const del = async x => { try { await API.call('/api/expenses', {id: x.id}, 'DELETE'); load(); } catch (e) { notify(e.message, 1); } };
  const total = ((data && data.items) || []).reduce((a, x) => a + x.amount, 0);
  return html`<${AModal} title="Expenses of today" wide="xl" hideSave=${true} onClose=${onClose}><div className="full">
    <div className="fm" onKeyDown=${e => { if (e.key === 'Enter') add(e); }}><${Fld} l="Kind of expense" v=${cat || cats[0] || ''} on=${setCat} o=${cats.length ? cats : ['Other']}/><${Fld} l="What was it for?" v=${desc} on=${setDesc} ph="Printer paper, lunch, tricycle fare ..."/>
      <${Fld} l="Amount" t="number" v=${amt} on=${setAmt}/><${Fld} l="Paid from" v=${meth} on=${setMeth} o=${methods}/>${meth !== 'Cash' && html`<${Fld} l="Reference no. (optional)" v=${ref} on=${setRef}/>`}
      ${er && html`<p className="er full" role="alert">${er}</p>`}<div className="full"><button className="btn fill" type="button" disabled=${busy} onClick=${add}>${busy ? 'Saving…' : 'Save expense'}</button></div></div>
    <div className="tw" style=${{marginTop: 12}}><table><thead><tr><th>Time</th><th>Kind</th><th>For</th><th>Paid from</th><th style=${{textAlign: 'right'}}>Amount</th><th></th></tr></thead><tbody>${((data && data.items) || []).length ? data.items.map(x => html`<tr key=${x.id}><td>${ft(x.created)}</td><td>${x.category}</td><td>${x.description}<small>${x.cashier}</small></td><td>${x.method}${x.reference ? ' · ' + x.reference : ''}</td><td style=${{textAlign: 'right'}}>${peso(x.amount)}</td><td>${IB('trash', 'Remove this expense', () => del(x))}</td></tr>`) : Empty(6, data ? 'No expense today.' : 'Loading…')}</tbody></table></div>
    <p style=${{textAlign: 'right', margin: '8px 0 0'}}><b>Total expenses: ${peso(total)}</b></p></div><//>`;
}
function DayReport({onClose, notify}) {
  const wide = window.CAN.admin || window.CAN.has('Report') || window.CAN.has('Payment');
  const [day, setDay] = useState(todayISO()), [who, setWho] = useState(wide ? '' : (window.ME || {}).name), [d, setD] = useState(null), [err, setErr] = useState('');
  useEffect(() => { setD(null); API.call('/api/cashier/day?date=' + day + (wide && who ? '&cashier=' + encodeURIComponent(who) : '')).then(x => { setD(x); setErr(''); }).catch(e => setErr(e.message)); }, [day, who]);
  const t = d && d.totals;
  return html`<${AModal} title="Cashier day report" wide="xl" hideSave=${true} onClose=${onClose}><div className="full">
    <div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 12}}><label className="se" style=${{width: 170}}><input type="date" aria-label="Date" value=${day} max=${todayISO()} onChange=${e => e.target.value && setDay(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}/></label>
      ${wide && d && html`<label className="se" style=${{width: 200}}><select aria-label="Cashier" value=${who} onChange=${e => setWho(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}><option value="">All cashiers</option>${Object.keys(d.cashiers).map(c => html`<option key=${c} value=${c}>${c}</option>`)}</select></label>`}
      <button className="btn fill" type="button" disabled=${!d || !t.count} onClick=${() => printDay(d, who)}><${Ic} n="print" s=${14}/> Print the whole day</button></div>
    ${err && html`<p className="er">${err}</p>`}${!d && !err && html`<p className="cap">Loading…</p>`}
    ${d && html`<div><div style=${{display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: 10, marginBottom: 12}}>
      ${[['Total earnings', t.net, t.count + ' charge(s)'], ['Discounts', t.discount, ''], ...Object.entries(d.methods).map(([k, v]) => ['In ' + k, v.amount, v.count + ' payment(s)']), ['Total collected', t.collected, t.collected_earlier ? peso(t.collected_earlier) + ' for earlier charges' : ''], ...(t.guarantor ? [['Charged to guarantors', t.guarantor, '']] : []), ...(t.unpaid ? [['Not paid yet', t.unpaid, '']] : []), ['Total expenses', t.expenses, d.expenses.length + ' expense(s)'], ['Net after expenses', t.net_after_expenses, 'collected - expenses'], ['Cash in the drawer', t.cash_in_drawer, 'cash - cash expenses']].map(([a, b, c]) => html`<div key=${a} className="faq"><span className="cap">${a}</span><b style=${{fontSize: 20}}>${peso(b)}</b><span className="cap">${c}</span></div>`)}</div>
      <div className="tw"><table><thead><tr><th>Time</th><th>Charge no.</th><th>Patient</th><th>Gross</th><th>Discount</th><th>Total</th><th>Paid by</th><th>Cashier</th></tr></thead><tbody>${d.lines.length ? d.lines.map(l => html`<tr key=${l.number}><td>${new Date(l.time * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})}</td><td><b>${l.number}</b></td><td>${l.patient}</td><td>${peso(l.subtotal)}</td><td>${l.discount ? '-' + peso(l.discount) + (l.discount_type ? ' ' + l.discount_type : '') : ''}</td><td>${peso(l.total)}</td><td>${l.guarantor ? 'Guarantor: ' + l.guarantor : (l.method || '') + (l.reference ? ' · ' + l.reference : '')}</td><td>${l.cashier}</td></tr>`) : Empty(8, 'No charge on this day.')}</tbody></table></div></div>`}</div><//>`;
}


// ---------------------------------------------------------------- ONE charge for everything: tests and packages
function Charging({pats, setPats, docs, notify}) {
  const [pid, setPid] = useState(''), [ps, setPs] = useState(''), [svc, setSvc] = useState([]), [pkgs, setPkgs] = useState([]), [tab, setTab] = useState('All'), [sq, setSq] = useState(''),
    [cart, setCart] = useState([]), [pcart, setPcart] = useState([]), [pri, setPri] = useState('Routine'), [doc, setDoc] = useState(''), [dt, setDt] = useState(''), [did, setDid] = useState(''),
    [rec, setRec] = useState(''), [conf, setConf] = useState(false), [meth, setMeth] = useState('Cash'), [ref, setRef] = useState(''), [later, setLater] = useState(false), [unp, setUnp] = useState(false), [exp, setExp] = useState(false), [hmo, setHmo] = useState(''), [gua, setGua] = useState(''), [pe, setPe] = useState(false), [preg, setPreg] = useState(false), [lists, setLists] = useState({}), [dayR, setDayR] = useState(false), [busy, setBusy] = useState(false), [done, setDone] = useState(null), [np, setNp] = useState(false), [err, setErr] = useState(''), [open, setOpen] = useState('');
  useEffect(() => { API.call('/api/services').then(setSvc).catch(e => setErr(e.message)); API.call('/api/packages').then(setPkgs).catch(() => {}); API.call('/api/settings').then(s => setLists(s.charging || {})).catch(() => {});
    if (window.__chargePatient) { setPid(window.__chargePatient); window.__chargePatient = null; } }, []);        // 'Save and charge' on the Patient screen
  const toP = r => ({id: r.id, last: r.lastname || '', first: r.firstname || '', middle: r.middlename || '', suffix: r.suffix || '', sex: r.sex === 'Female' ? 'F' : 'M',
    birth: r.birth_year ? String(r.birth_year) + String(r.birth_month).padStart(2, '0') + String(r.birth_day).padStart(2, '0') : '', mobile: r.mobile ? '0' + String(r.mobile).replace(/^0/, '') : '', email: r.email || '', address: r.street || ''});
  const sel = pats.find(x => x.id === pid), qq = ps.trim().toLowerCase();
  const hits = qq ? pats.filter(x => [x.name, x.id, x.mobile].join(' ').toLowerCase().includes(qq)).slice(0, 6) : [];
  const list = tab === 'Package' ? [] : svc.filter(s => (tab === 'All' || s.dept === tab) && (!sq || (s.name + ' ' + s.code).toLowerCase().includes(sq.toLowerCase())));
  const plist = pkgs.filter(p => !sq || (p.name + ' ' + p.code + ' ' + (p.items || []).map(i => i.name + ' ' + i.code).join(' ')).toLowerCase().includes(sq.toLowerCase())), packHits = tab === 'All' && sq.trim() ? plist : [];
  const items = cart.map(c => svc.find(s => s.code === c)).filter(Boolean), pitems = pcart.map(c => pkgs.find(p => p.code === c)).filter(Boolean);
  const sub = items.reduce((a, s) => a + s.price, 0) + pitems.reduce((a, p) => a + p.price, 0), dr = (lists.discounts || []).find(x => x.name === dt), pct = dr ? Number(dr.pct) || 0 : 0, disc = Math.round(sub * pct) / 100, tot = sub - disc;
  const methods = lists.methods || ['Cash', 'GCash', 'Bank'], canLater = lists.allow_pay_later !== false, isLater = later && canLater, paid = !!gua || isLater || (Number(rec) > 0 && Number(rec) + 0.005 >= tot), idOk = !dr || !dr.id_required || did.trim(),
    minAge = minAgeOf(dr), age = ageOf(sel), ageBad = !!(dr && minAge && (age == null || age < minAge)), ready = !!sel && (cart.length > 0 || pcart.length > 0) && paid && idOk && !ageBad;
  const tog = (arr, set, c) => set(arr.includes(c) ? arr.filter(x => x !== c) : [...arr, c]);
  const reset = () => { setCart([]); setPcart([]); setPid(''); setPs(''); setDt(''); setDid(''); setRec(''); setDoc(''); setHmo(''); setGua(''); setPe(false); setPreg(false); setRef(''); setMeth('Cash'); setLater(false); setPri('Routine'); setDone(null); setErr(''); };
  const charge = async () => {
    setErr(''); if (!sel) return setErr('Choose the patient first.'); if (!cart.length && !pcart.length) return setErr('Add at least one test or package.'); if (!paid) return setErr('Enter the amount received first (at least ' + peso(tot) + ') or choose a guarantor.'); if (dr && dr.id_required && !did.trim()) return setErr('Enter the ' + dt + ' ID number.'); if (ageBad) return setErr(age == null ? 'This patient has no birth date, so the ' + dt + ' discount cannot be checked.' : 'The ' + dt + ' discount is for age ' + minAge + ' and up. The patient is ' + age + '.');
    setBusy(true);
    try { const r = await API.call('/api/charge', {patient: toP(sel), items: cart, packages: pcart, priority: pri, doctor: doc, discount_type: dt, discount_id: did, received: Number(rec) || 0, method: Number(rec) > 0 ? meth : '', reference: ref, hmo, guarantor: gua, pay_later: isLater, pre_emp: pe, pregnant: preg});
      setDone(r); notify('Charged ' + r.number + ': ' + r.orders.length + ' order(s) sent to ' + [...new Set(r.orders.map(o => DN[o.dept]))].join(', ') + '.'); } catch (e) { setErr(e.message); }
    setBusy(false);
  };
  const addP = async f => {
    const t = new Date().toISOString(), id = nextPid(pats);
    if (!f.last.trim() || !f.first.trim()) throw new Error('Last name and first name are required.');
    if (f.mobile && !/^09\d{9}$/.test(f.mobile.replace(/[\s-]/g, ''))) throw new Error('Mobile number: 11 digits, for example 09171234567.');
    const b = f.birth ? f.birth.split('-').map(Number) : [null, null, null], age = b[0] ? Math.max(0, T0.getFullYear() - b[0] - ((T0.getMonth() + 1 < b[1] || (T0.getMonth() + 1 === b[1] && T0.getDate() < b[2])) ? 1 : 0)) : 0;
    const rec = {id, name: [f.first.trim(), f.middle.trim(), f.last.trim()].filter(Boolean).join(' '), lastname: f.last.trim(), firstname: f.first.trim(), middlename: f.middle.trim(), suffix: '',
      age, sex: f.sex, civil_status: 'Single', birth_month: b[1], birth_day: b[2], birth_year: b[0], photo: '', admitted: iso(T0), discharged: iso(T0), diagnosis: 'Outpatient (RIS)',
      department: 'Imaging', status: 'Discharged', room: 'Outpatient', email: f.email.trim(), mobile: f.mobile.replace(/[\s-]/g, '').replace(/^0/, ''), telephone: '', senior_id: '', pwd_id: '', pagibig_id: '',
      phil_membership: '', street: '', province: '', city: '', barangay: '', created_at: t, updated_at: t};
    if (b[0] && pats.some(x => x.birth_year === b[0] && x.birth_month === b[1] && x.birth_day === b[2] && String(x.lastname).toLowerCase() === f.last.trim().toLowerCase() && String(x.firstname).toLowerCase() === f.first.trim().toLowerCase())) throw new Error('This patient is already registered. Search the name above.');
    if (!setPats([...pats, rec])) throw new Error('Could not save the patient.');
    setPid(id); setNp(false); notify(rec.name + ' registered as ' + id + '.');
  };
  const NP = () => { const [f, setF] = useState({last: '', first: '', middle: '', sex: 'Male', birth: '', mobile: '', email: ''}), s = k => v => setF({...f, [k]: v});
    return html`<${AModal} title="New patient" label="Save patient" onClose=${() => setNp(false)} onSave=${() => addP(f)}>
      <${Fld} l="Last name" v=${f.last} on=${s('last')}/><${Fld} l="First name" v=${f.first} on=${s('first')}/><${Fld} l="Middle name" v=${f.middle} on=${s('middle')}/>
      <${Fld} l="Gender" v=${f.sex} on=${s('sex')} o=${['Male', 'Female']}/><${Fld} l="Date of birth" t="date" v=${f.birth} on=${s('birth')}/>
      <${Fld} l="Mobile (for the result SMS)" v=${f.mobile} on=${s('mobile')} ph="09171234567"/><${Fld} l="Email" t="email" v=${f.email} on=${s('email')} full=${true}/><//>`; };
  if (done) return html`<section className="card"><div className="hd"><h2>Charged: ${done.number}</h2><div style=${{display: 'flex', gap: 8}}><button className="btn" type="button" onClick=${() => printReceipt(done)}><${Ic} n="print" s=${14}/> Print receipt</button><button className="btn fill" type="button" onClick=${reset}><${Ic} n="pc" s=${16}/> New charge</button></div></div>
    <p className="cap" style=${{marginBottom: 12}}>${pn(done.patient)} (${done.patient.id}) · ${Pl(done.status)} · Total ${peso(done.total)}${done.method ? ' · ' + done.method : ''}${done.guarantor ? ' · Guarantor: ' + done.guarantor : ''}${done.change ? ' · Change ' + peso(done.change) : ''} · Charged by ${done.cashier}. One charge made ${done.orders.length} order(s); each has its own OBR number.</p>
    <div className="tw"><table><thead><tr><th>OBR No.</th><th>Test</th><th>Goes to</th><th>Price</th></tr></thead><tbody>${done.orders.map(o => html`<tr key=${o.obr}><td><b>${o.obr}</b></td><td>${o.name} ${outPill(o)}${o.package_name ? html`<small>in package ${o.package_name}</small>` : null}</td><td>${DN[o.dept]}</td><td>${peso(o.price)}</td></tr>`)}</tbody></table></div></section>`;
  const pkgRow = p => html`<tr key=${p.code} className=${pcart.includes(p.code) ? 'sel' : ''}><td><b>${p.name}</b><small>${p.code}</small></td>
        <td><button className="btn" type="button" onClick=${() => setOpen(open === p.code ? '' : p.code)}>${p.items.length} tests ${open === p.code ? '▲' : '▼'}</button>${open === p.code && html`<div className="cap" style=${{marginTop: 6}}>${p.items.map(i => html`<div key=${i.code}>• ${i.name} <small style=${{display: 'inline'}}>(${DN[i.dept]})</small></div>`)}</div>`}</td>
        <td>${peso(p.price)}${p.list_total > p.price ? html`<small>separately ${peso(p.list_total)}</small>` : null}</td><td><button className=${'btn' + (pcart.includes(p.code) ? '' : ' fill')} type="button" onClick=${() => tog(pcart, setPcart, p.code)}>${pcart.includes(p.code) ? 'Remove' : 'Add'}</button></td></tr>`;
  const TABS = window.RIS ? [['All', 'All'], ['XRAY', 'X-ray'], ['US', 'Ultrasound'], ['Package', 'Package']] : [['All', 'All'], ['LAB', 'Laboratory'], ['XRAY', 'X-ray'], ['US', 'Ultrasound'], ['ECG', 'ECG'], ['ECHO', '2D Echo'], ['Package', 'Package']];
  return html`<div className="g"><section className="card s8"><div className="hd"><h2>Patient and services</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap'}}><button className="btn" type="button" onClick=${() => setUnp(true)}><${Ic} n="card" s=${14}/> Unpaid</button><button className="btn" type="button" onClick=${() => setExp(true)}><${Ic} n="pc" s=${14}/> Expenses</button><button className="btn" type="button" onClick=${() => setDayR(true)}><${Ic} n="print" s=${14}/> Day report</button><button className="btn" type="button" onClick=${() => setNp(true)}><${Ic} n="plus" s=${14}/> New patient</button></div></div>
    <label className="se" style=${{width: '100%', marginBottom: 10}}><${Ic} n="search" s=${16}/><input placeholder="Find patient: name, patient no. or mobile" value=${ps} onChange=${e => setPs(e.target.value)}/></label>
    ${hits.length > 0 && html`<div className="tw" style=${{marginBottom: 10}}><table><tbody>${hits.map(x => html`<tr key=${x.id} style=${{cursor: 'pointer'}} onClick=${() => { setPid(x.id); setPs(''); }}><td><b>${x.name}</b><small>${x.id}</small></td><td>${x.sex}, ${x.age}</td><td>${x.mobile ? '0' + String(x.mobile).replace(/^0/, '') : 'no mobile'}</td></tr>`)}</tbody></table></div>`}
    ${qq && !hits.length && html`<p className="cap" style=${{marginBottom: 10}}>No patient found. Use New patient.</p>`}
    <div className="faq"><b>${sel ? sel.name : 'No patient chosen'}</b><span className="cap">${sel ? sel.id + ' · ' + sel.sex + ', ' + sel.age + ' · ' + (sel.mobile ? '0' + String(sel.mobile).replace(/^0/, '') : 'no mobile number: no SMS can be sent') : 'Search above or register a new patient.'}</span></div>
    <div className="hd" style=${{marginTop: 14}}>${Seg(TABS, tab, setTab)}<label className="se" style=${{width: 220}}><${Ic} n="search" s=${16}/><input placeholder="Search tests and packages" value=${sq} onChange=${e => setSq(e.target.value)}/></label></div>
    <div className="tw" style=${{maxHeight: 380, overflow: 'auto'}}><table><thead><tr><th>${tab === 'Package' ? 'Package' : 'Test'}</th><th>${tab === 'Package' ? 'What is inside' : 'Department'}</th><th>Price</th><th></th></tr></thead><tbody>
      ${tab === 'Package' ? (plist.length ? plist.map(p => pkgRow(p)) : Empty(4, 'No package yet. The admin adds packages in Settings > Tests & Packages.'))
      : (list.length || packHits.length ? [...packHits.map(pkgRow), ...list.map(s => html`<tr key=${s.code} className=${cart.includes(s.code) ? 'sel' : ''}><td><b>${s.name}</b><small>${s.code}</small></td><td>${DN[s.dept]}</td><td>${peso(s.price)}</td>
        <td><button className=${'btn' + (cart.includes(s.code) ? '' : ' fill')} type="button" onClick=${() => tog(cart, setCart, s.code)}>${cart.includes(s.code) ? 'Remove' : 'Add'}</button></td></tr>`)] : Empty(4, 'No test or package found. The admin adds tests and packages in Settings > Tests & Packages.'))}</tbody></table></div></section>
  <section className="card s4 stick"><div className="hd"><h2>One charge</h2></div>
    ${items.map(s => html`<div className="faq" key=${s.code} style=${{display: 'flex', justifyContent: 'space-between', gap: 8}}><span><b style=${{display: 'inline'}}>${s.name}</b><br/><span className="cap">${DN[s.dept]}</span></span><span style=${{display: 'flex', alignItems: 'center', gap: 6}}>${peso(s.price)}<button className="ib" type="button" aria-label=${'Remove ' + s.name} title="Remove this line" onClick=${() => tog(cart, setCart, s.code)}>✕</button></span></div>`)}
    ${pitems.map(p => html`<div className="faq" key=${p.code} style=${{display: 'flex', justifyContent: 'space-between', gap: 8}}><span><b style=${{display: 'inline'}}>${p.name}</b><br/><span className="cap">Package · ${p.items.length} tests</span></span><span style=${{display: 'flex', alignItems: 'center', gap: 6}}>${peso(p.price)}<button className="ib" type="button" aria-label=${'Remove ' + p.name} title="Remove this package" onClick=${() => tog(pcart, setPcart, p.code)}>✕</button></span></div>`)}
    ${(items.length + pitems.length) > 1 && html`<button className="btn" type="button" style=${{margin: '4px 0 8px'}} onClick=${() => { setCart([]); setPcart([]); }}>✕ Remove all</button>`}
    ${!items.length && !pitems.length && html`<p className="cap">Add tests and packages. They all go in this one charge.</p>`}
    <div className="fm" style=${{marginTop: 12, gridTemplateColumns: '1fr'}}><${Fld} l="Priority" v=${pri} on=${setPri} o=${['Routine', 'STAT']}/>
    <${Fld} l="Req. Dr. / Ref. By" v=${doc} on=${setDoc} o=${[['', 'None / walk-in'], ...docs.map(d => [d.name, d.name])]}/>
    <${Fld} l="Discount Type" v=${dt} on=${v => { setDt(v); setDid(''); }} o=${[['', 'None'], ...(lists.discounts || []).map(x => [x.name, x.name + ' (' + x.pct + '%)' + (minAgeOf(x) ? ' - age ' + minAgeOf(x) + '+' : '')])]}/>
    ${ageBad && html`<p className="er" role="alert" style=${{margin: 0}}>⚠ ${age == null ? 'This patient has no birth date, so the ' + dt + ' discount cannot be checked.' : 'The patient is ' + age + ' year' + (age === 1 ? '' : 's') + ' old. ' + dt + ' is for age ' + minAge + ' and up: NOT allowed.'}</p>`}${dr && minAge > 0 && !ageBad && html`<p className="cap" style=${{margin: 0, color: 'var(--a,#2E8B83)'}}>✓ The patient is ${age}: the ${dt} discount is allowed.</p>`}
    ${dr && dr.id_required && html`<${Fld} l=${dt + ' ID number'} v=${did} on=${setDid}/>`}
    <${Fld} l="Hmo / Company" v=${hmo} on=${setHmo} o=${[['', 'None'], ...(lists.hmo || []).map(x => [x, x])]}/>
    <${Fld} l="Guarantor" v=${gua} on=${setGua} o=${[['', 'None (the patient pays)'], ...(lists.guarantors || []).map(x => [x, x])]} hint=${gua ? 'Needs no payment now. The amount goes to the guarantor in the day report.' : ''}/>
    <div style=${{display: 'flex', gap: 18, flexWrap: 'wrap'}}><label className="tg2"><input type="checkbox" checked=${pe} onChange=${e => setPe(e.target.checked)}/>Pre-Emp. Trans.</label>${canLater && html`<label className="tg2" title="The patient pays now or later: the balance stays in Charging > Unpaid until it is collected."><input type="checkbox" checked=${later} onChange=${e => setLater(e.target.checked)}/>Pay later (not paid yet)</label>`}${(!sel || sel.sex === 'Female') && html`<label className="tg2"><input type="checkbox" checked=${preg} onChange=${e => setPreg(e.target.checked)}/>Patient is pregnant?</label>`}</div></div>
    <div className="faq"><span className="cap">Subtotal ${peso(sub)}${disc ? ' · Discount -' + peso(disc) : ''} · Cashier: ${(window.ME || {}).name}</span><b style=${{fontSize: 22}}>${peso(tot)}</b></div>
    <div style=${{margin: '8px 0 4px'}}><span className="cap">Paid by</span><div style=${{marginTop: 4}}>${Seg(methods.map(m => [m, m]), meth, setMeth)}</div></div>
    <div className="fm" style=${{gridTemplateColumns: '1fr'}}><${Fld} l=${gua || isLater ? 'Amount received now (optional)' : 'Amount received'} t="number" v=${rec} on=${setRec} ph=${String(tot || '')}/>${meth !== 'Cash' && Number(rec) > 0 && html`<${Fld} l=${meth + ' reference no. (optional)'} v=${ref} on=${setRef}/>`}</div>
    <div style=${{display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap'}}>${tot > 0 && html`<button className="btn" type="button" onClick=${() => setRec(String(tot))}>Exact ${peso(tot)}</button>`}${paid && Number(rec) > tot && html`<span className="cap">Change ${peso(Number(rec) - tot)}</span>`}</div>
    ${err && html`<p className="er" role="alert" style=${{margin: '8px 0 0'}}>${err}</p>`}
    <button className="btn fill" type="button" disabled=${busy || !ready} style=${{marginTop: 12, width: '100%', justifyContent: 'center'}} onClick=${() => setConf(true)}>${busy ? 'Charging…' : 'Charge ' + peso(tot)}</button>
    ${(cart.length || pcart.length) && !paid ? html`<p className="cap" style=${{margin: '8px 0 0'}}>Enter the amount received (at least ${peso(tot)}), choose a guarantor, or tick Pay later. Nothing is charged without one of these.</p>` : null}</section>${np && html`<${NP}/>`}${dayR && html`<${DayReport} notify=${notify} onClose=${() => setDayR(false)}/>`}${unp && html`<${Unpaid} notify=${notify} onClose=${() => setUnp(false)}/>`}${exp && html`<${Expenses} notify=${notify} onClose=${() => setExp(false)}/>`}
    ${conf && html`<${Confirm} msg=${'Charge ' + peso(tot) + ' to ' + (sel ? sel.name : '') + '? ' + (items.length + pitems.length) + ' line(s): ' + [...items, ...pitems].map(x => x.name).join(', ') + '. ' + (isLater ? 'NOT PAID YET: the balance of ' + peso(Math.max(0, tot - (Number(rec) || 0))) + ' is collected later (Charging > Unpaid). ' : '') + (gua ? 'Guarantor: ' + gua + '. ' : '') + 'Received ' + peso(Number(rec) || 0) + (Number(rec) > 0 ? ' by ' + meth : '') + '.'} yes="Yes, charge" onNo=${() => setConf(false)} onYes=${() => { setConf(false); charge(); }}/>`}</div>`;
}

// ---------------------------------------------------------------- Lab result entry (table)
function LabModal({o, svc, onClose, onDone, notify}) {
  const tpl = (() => { try { const t = JSON.parse((svc || {}).template || '[]'); return Array.isArray(t) && t.length ? t : null; } catch (e) { return null; } })() || [{name: o.name, unit: '', range: ''}];
  const [obs, setObs] = useState(o.result && o.result.obs && o.result.obs.length ? o.result.obs : tpl.map(t => ({name: t.name, value: '', unit: t.unit || '', range: t.range || '', flag: ''}))), [remarks, setRemarks] = useState((o.result || {}).text || '');
  const setO = (i, k, v) => setObs(obs.map((x, j) => j === i ? {...x, [k]: v} : x));
  const save = async print => {
    const body = {kind: 'lab', obs: obs.filter(x => String(x.value).trim()), text: remarks};
    if (!body.obs.length) throw new Error('Type at least one result value.');
    await API.call('/api/order/' + o.obr + '/result', {result: body}); notify('Result saved. ' + o.obr + '.pdf is ready.'); if (print) printPdf(o.obr); onDone();
  };
  return html`<${AModal} title=${'Result · ' + o.name + ' · ' + o.obr} wide=${true} label="Save and make PDF" onClose=${onClose} onSave=${() => save(false)}
    extra=${html`<button className="btn" type="button" onClick=${async () => { try { await save(true); } catch (e) { notify(e.message, 1); } }}><${Ic} n="print" s=${14}/> Save and print</button>`}>
    <p className="cap full"><b>${pn(o.patient)}</b> · ${o.patient.id}</p><div className="full">${obs.map((x, i) => html`<div key=${i} className="cr" style=${{gridTemplateColumns: '1.4fr 1fr 1fr 1fr 70px 34px'}}>
      <input className="cx" placeholder="Test" value=${x.name} onChange=${e => setO(i, 'name', e.target.value)}/><input className="cx" placeholder="Result" value=${x.value} onChange=${e => setO(i, 'value', e.target.value)}/>
      <input className="cx" placeholder="Unit" value=${x.unit} onChange=${e => setO(i, 'unit', e.target.value)}/><input className="cx" placeholder="Reference" value=${x.range} onChange=${e => setO(i, 'range', e.target.value)}/>
      <select className="cx" value=${x.flag} onChange=${e => setO(i, 'flag', e.target.value)}><option value="">N</option><option>H</option><option>L</option><option>A</option></select>
      <button type="button" className="ib" aria-label="Remove row" onClick=${() => setObs(obs.filter((_, j) => j !== i))}>×</button></div>`)}
      <button className="btn" type="button" style=${{marginTop: 8}} onClick=${() => setObs([...obs, {name: '', value: '', unit: '', range: '', flag: ''}])}><${Ic} n="plus" s=${14}/> Add row</button></div>
    <${Fld} l="Remarks" t="area" v=${remarks} on=${setRemarks} full=${true}/>
    <p className="cap full">Signed by ${(window.ME || {}).name}${(window.ME || {}).sig_asset ? ' (e-signature on file)' : ''}. The paper layout is set in Settings > Result paper.</p><//>`;
}

// ---------------------------------------------------------------- Word-like report (X-ray, ultrasound, ECG, echo): typed text + tables + pictures
function RichEditor({value, onChange}) {
  const ref = useRef(); useEffect(() => { ref.current.innerHTML = value || ''; }, []);
  const cmd = (c, v) => { ref.current.focus(); document.execCommand(c, false, v); onChange(ref.current.innerHTML); };
  const B = (t, c, v, title) => html`<button type="button" className="btn" style=${{padding: '4px 10px', minWidth: 34}} title=${title} onMouseDown=${e => e.preventDefault()} onClick=${() => cmd(c, v)}>${t}</button>`;
  const rowOp = add => {                                      // add / remove the table row the cursor is in
    const sel = window.getSelection(); let n = sel && sel.anchorNode;
    while (n && n !== ref.current && n.nodeName !== 'TR') n = n.parentNode;
    if (!n || n === ref.current) return;
    if (add) { const c = n.cloneNode(true); c.querySelectorAll('td,th').forEach(td => { td.innerHTML = '<br>'; }); n.parentNode.insertBefore(c, n.nextSibling); }
    else { const t = n.closest('table'); if (t.rows.length > 1) n.remove(); else t.remove(); }
    onChange(ref.current.innerHTML);
  };
  const Bt = (t, fn, title) => html`<button type="button" className="btn" style=${{padding: '4px 10px'}} title=${title} onMouseDown=${e => e.preventDefault()} onClick=${fn}>${t}</button>`;
  return html`<div><div style=${{display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8}}>${B(html`<b>B</b>`, 'bold', null, 'Bold')}${B(html`<i>I</i>`, 'italic', null, 'Italic')}${B('• List', 'insertUnorderedList', null, 'Bullets')}${B('1. List', 'insertOrderedList', null, 'Numbers')}
    ${B('Left', 'justifyLeft', null, 'Align left')}${B('Center', 'justifyCenter', null, 'Center')}${B('Right', 'justifyRight', null, 'Align right')}${B('Heading', 'formatBlock', 'h3', 'Heading')}${B('Normal', 'formatBlock', 'div', 'Normal text')}
    ${Bt('Table', () => cmd('insertHTML', '<table style="width:100%;border-collapse:collapse"><tr><td style="padding:1px 6px">Label:</td><td style="padding:1px 6px"><br></td></tr></table><div><br></div>'), 'Insert a table')}${Bt('+ Row', () => rowOp(true), 'Add a row under the row where the cursor is')}${Bt('− Row', () => rowOp(false), 'Delete the row where the cursor is')}</div>
    <div ref=${ref} contentEditable="true" suppressContentEditableWarning=${true} role="textbox" aria-multiline="true" aria-label="Result text" onInput=${() => onChange(ref.current.innerHTML)}
      style=${{minHeight: 380, background: '#fff', color: '#111', border: '1px solid var(--line)', borderRadius: 8, padding: '28px 34px', font: '14px/1.55 Arial, sans-serif', boxShadow: 'inset 0 0 0 1px rgba(0,0,0,.02)', outline: 0}}></div></div>`;
}
function ReportModal({o, svc, onClose, onDone, notify}) {
  const R = o.result || {}, TPL = o.dept === 'US' || o.dept === 'XRAY';
  const start = R.html ? R.html : ((R.findings || R.impression) ? `<div><b>FINDINGS:</b></div><div>${R.findings || ''}</div><div><b>IMPRESSION:</b></div><div>${R.impression || ''}</div>`
    : ((svc || {}).template && !String((svc || {}).template).startsWith('[') ? svc.template : '<div><b>FINDINGS:</b></div><div><br></div><div><b>IMPRESSION:</b></div><div><br></div>'));
  const me = window.ME || {};
  const [html_, setHtml] = useState(start), [tk, setTk] = useState(0), [imgs, setImgs] = useState(R.images || []), [cols, setCols] = useState(String(R.cols || 2)), [busyImg, setBusyImg] = useState(false);
  const [tpls, setTpls] = useState([]), [pick, setPick] = useState(''), [ask, setAsk] = useState(null), [saveAs, setSaveAs] = useState(null);
  const [photo, setPhoto] = useState(R.photo ? '/asset/' + R.photo : ''), [photoOn, setPhotoOn] = useState(R.paper && R.paper.photo ? !!R.paper.photo.show : o.dept === 'XRAY');
  const [reader, setReader] = useState(R.reader || {name: '', title: '', license: ''}), [mine, setMine] = useState(!!(R.reader && R.reader.sig_asset));
  const [ovr, setOvr] = useState(R.paper || null), [hdr, setHdr] = useState(!(R.paper && R.paper.header && R.paper.header.show === false)), [bgOn, setBgOn] = useState(!(R.paper && R.paper.background && R.paper.background.opacity === 0)), [lh, setLh] = useState(null), [cfg, setCfg] = useState(null);
  useEffect(() => { if (TPL) API.call('/api/templates?dept=' + o.dept).then(setTpls).catch(() => {}); }, []);
  const dirty = html_ !== start && html_.replace(/<[^>]*>|&nbsp;|\s/g, '') !== '';
  const load = t => { setHtml(t.html); setTk(k => k + 1); setPick(t.id); setAsk(null); };
  const choose = id => { const t = tpls.find(x => x.id === id); if (!t) { setPick(''); return; } if (dirty) setAsk(t); else load(t); };
  const add = async () => { setBusyImg(true); try { const r = await pickImage(); if (r) setImgs(x => [...x, {id: r.id, caption: ''}]); } catch (e) { notify(e.message, 1); } setBusyImg(false); };
  const openLh = async () => { try { const s = cfg || await API.call('/api/settings'); setCfg(s); setLh(s); } catch (e) { notify(e.message, 1); } };
  const save = async print => {
    let pid = R.photo || '';
    if (photo && photo.startsWith('data:')) pid = (await API.call('/api/asset', {data: photo})).id;
    if (!photo) pid = '';
    const paper = JSON.parse(JSON.stringify(ovr || {}));
    if (!hdr) { paper.header = {...(paper.header || {}), show: false}; }
    if (!bgOn) { paper.background = {...(paper.background || {}), opacity: 0}; }
    paper.photo = {...(paper.photo || {}), show: !!photoOn};
    const rd = {...reader}; if (mine) { rd.name = me.name || ''; rd.title = me.position || ''; rd.license = me.license || ''; rd.sig_asset = me.sig_asset || ''; } else delete rd.sig_asset;
    await API.call('/api/order/' + o.obr + '/result', {result: {kind: 'report', html: html_, images: imgs, cols: Number(cols), photo: pid, reader: rd, paper}});
    notify('Report saved. ' + o.obr + '.pdf is ready.'); if (print) printPdf(o.obr); onDone();
  };
  const saveTpl = async () => { await API.call('/api/templates', {dept: o.dept, name: saveAs, html: html_}); setSaveAs(null); notify('Template saved.'); setTpls(await API.call('/api/templates?dept=' + o.dept)); };
  const delTpl = async () => { const t = tpls.find(x => x.id === pick); if (!t || t.builtin) return; await API.call('/api/templates', {dept: o.dept, id: t.id}, 'DELETE'); setPick(''); setTpls(await API.call('/api/templates?dept=' + o.dept)); notify('Template deleted.'); };
  const cur = tpls.find(x => x.id === pick);
  const kind = {XRAY: 'xray', US: 'us', ECG: 'ecg', ECHO: 'ecg'}[o.dept] || 'us';
  return html`<${React.Fragment}><${AModal} title=${o.name + ' · ' + o.obr} wide="xl" label="Save and make PDF" onClose=${onClose} onSave=${() => save(false)}
    extra=${html`<button className="btn" type="button" onClick=${async () => { try { await save(true); } catch (e) { notify(e.message, 1); } }}><${Ic} n="print" s=${14}/> Save and print</button>`}>
    <div className="full" style=${{display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 300px', gap: 18, alignItems: 'start'}}>
      <div>${TPL && html`<div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 10}}><label className="se" style=${{flex: '1 1 260px'}}><select aria-label="Template" value=${pick} onChange=${e => choose(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}><option value="">Choose a template…</option>${tpls.map(t => html`<option key=${t.id} value=${t.id}>${t.name}${t.builtin ? '' : ' (mine)'}</option>`)}</select></label>
        <button className="btn" type="button" onClick=${() => setSaveAs(cur && !cur.builtin ? cur.name : '')}>Save as template</button>${cur && !cur.builtin && html`<button className="btn" type="button" onClick=${delTpl}>Delete template</button>`}</div>`}
        <${RichEditor} key=${tk} value=${html_} onChange=${setHtml}/>
        <div className="hd" style=${{marginTop: 16}}><h2 style=${{fontSize: 15}}>Pictures (${DN[o.dept]} images)</h2><button className="btn" type="button" disabled=${busyImg} onClick=${add}><${Ic} n="img" s=${14}/> ${busyImg ? 'Adding…' : 'Add picture'}</button></div>
        ${!imgs.length && html`<p className="cap">No picture yet. Choose a JPG or PNG file of the ${DN[o.dept]} image. It prints in the PDF under the text.</p>`}
        <div style=${{display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(170px,1fr))', gap: 12}}>${imgs.map((im, i) => html`<div key=${im.id + i} style=${{border: '1px solid var(--line)', borderRadius: 10, padding: 8}}>
          <img src=${'/asset/' + im.id} alt="" style=${{width: '100%', height: 130, objectFit: 'contain', background: '#111', borderRadius: 6}}/>
          <input className="cx" placeholder="Caption (optional)" value=${im.caption} style=${{width: '100%', marginTop: 6}} onChange=${e => setImgs(imgs.map((x, j) => j === i ? {...x, caption: e.target.value} : x))}/>
          <div style=${{display: 'flex', justifyContent: 'space-between', marginTop: 4}}>${IB('up', 'Move up', () => i && setImgs(imgs.map((x, j) => j === i - 1 ? imgs[i] : j === i ? imgs[i - 1] : x)), !i)}${IB('trash', 'Remove', () => setImgs(imgs.filter((_, j) => j !== i)))}</div></div>`)}</div></div>
      <div><section className="card" style=${{boxShadow: 'none', border: '1px solid var(--line)'}}><div className="faq"><b>${pn(o.patient)}</b><span className="cap">${o.patient.id} · ${o.patient.sex || ''}</span></div>
        <div className="faq"><b>${o.name}</b><span className="cap">OBR ${o.obr} · ${DN[o.dept]} · ${o.priority}${o.doctor ? ' · by ' + o.doctor : ''}</span></div>
        <div className="fm" style=${{gridTemplateColumns: '1fr', marginTop: 8}}><${Fld} l="Pictures per row in the PDF" v=${cols} on=${setCols} o=${['1', '2', '3']}/></div>
        <div className="faq"><b>Letterhead of this report</b>
          <label className="tg2"><input type="checkbox" checked=${hdr} onChange=${e => setHdr(e.target.checked)}/>Print the header (logo, name, address)</label>
          <label className="tg2"><input type="checkbox" checked=${bgOn} onChange=${e => setBgOn(e.target.checked)}/>Print the background logo</label>
          <button className="btn" type="button" style=${{marginTop: 6}} onClick=${openLh}>Move / change the header and background…</button>
          <span className="cap">Only this report changes. The default paper is in Settings > Result paper.</span></div>
        ${(o.dept === 'XRAY' || o.dept === 'US') && html`<div className="faq"><b>Patient photo</b>
          <label className="tg2"><input type="checkbox" checked=${photoOn} onChange=${e => setPhotoOn(e.target.checked)}/>Print the photo and the "I certify..." line</label>
          ${photoOn && html`<${PhotoField} value=${photo} onChange=${setPhoto}/>`}${photoOn && !photo && html`<span className="cap">No photo taken: the photo saved on the Patient screen is used, if there is one.</span>`}</div>`}
        <div className="faq"><b>Verified by</b><span className="cap">${me.name}${me.position ? ', ' + me.position : ''}${me.license ? ' · Lic. ' + me.license : ''}</span></div>
        <div className="faq"><b>Radiologist / reader (signature)</b>
          <label className="tg2"><input type="checkbox" checked=${mine} onChange=${e => setMine(e.target.checked)}/>That is me: use my name and e-signature</label>
          ${!mine && html`<div className="fm" style=${{gridTemplateColumns: '1fr', marginTop: 6}}><${Fld} l="Name" v=${reader.name || ''} on=${v => setReader({...reader, name: v})} ph="blank = the default in Result paper"/><${Fld} l="Title" v=${reader.title || ''} on=${v => setReader({...reader, title: v})}/><${Fld} l="License no." v=${reader.license || ''} on=${v => setReader({...reader, license: v})}/></div>`}
          ${mine && (me.sig_asset ? html`<img src=${'/asset/' + me.sig_asset} alt="e-signature" style=${{maxWidth: 160, marginTop: 6, background: '#fff', border: '1px solid var(--line)', borderRadius: 6}}/>` : html`<span className="cap">No e-signature yet. Add it in Security > My e-signature.</span>`)}</div></section></div></div>
<//>
    ${ask && html`<${Confirm} msg=${'Replace what you typed with the template "' + ask.name + '"?'} yes="Replace" onNo=${() => { setAsk(null); setPick(''); }} onYes=${() => load(ask)}/>`}
    ${saveAs !== null && html`<${AModal} title="Save as template" label="Save template" onClose=${() => setSaveAs(null)} onSave=${saveTpl}><${Fld} l="Template name" v=${saveAs} on=${setSaveAs} full=${true}/><p className="cap full">The text above is saved as a template for ${DN[o.dept]}. Everybody who reports ${DN[o.dept]} can choose it.</p><//>`}
    ${lh && window.PaperPanel && html`<${AModal} title="Letterhead and background (this report only)" wide="xl" hideSave=${true} onClose=${() => setLh(null)} onSave=${async () => {}}><div className="full"><${window.PaperPanel} kind=${kind} dept=${o.dept} cfg=${{...lh, paper: {...(lh.paper || {}), [kind]: ovr ? window.mergePaper(lh.paper[kind] || {}, ovr) : (lh.paper || {})[kind] || {}}}} notify=${notify} saveLabel="Use for this report" save=${(patch) => { setOvr(patch.paper[kind]); setHdr(patch.paper[kind].header ? patch.paper[kind].header.show !== false : true); setLh(null); notify('Done. Press Save and make PDF to print it.'); }}/></div><//>`}<//>`;
}

// ---------------------------------------------------------------- one department: live dashboard + worklist + its own results
// where HCLAB leaves its result PDFs: this PC (C:\hcini\PDF) and other branches over Tailscale
function LabPathsModal({onClose, notify, onSaved}) {
  const [rows, setRows] = useState(null), [busy, setBusy] = useState(false), [er, setEr] = useState(''), admin = window.CAN.admin;
  useEffect(() => { API.call('/api/lab/paths').then(x => setRows(x.length ? x : [{name: 'HCLAB (this PC)', path: 'C:\\hcini\\PDF', enabled: true}])).catch(e => setEr(e.message)); }, []);
  const upd = (i, o) => setRows(rows.map((x, j) => j === i ? {...x, ...o, ok: undefined} : x));
  const test = async i => { try { const r = await API.call('/api/lab/paths/test', {path: rows[i].path}); setRows(rows.map((x, j) => j === i ? {...x, ...r} : x)); } catch (e) { setEr(e.message); } };
  const save = async () => { setBusy(true); setEr(''); try { await API.call('/api/lab/paths', {paths: rows.map(x => ({name: x.name, path: x.path, enabled: x.enabled !== false}))}); notify('PDF paths saved.'); if (onSaved) onSaved(); onClose(); } catch (e) { setEr(e.message); } setBusy(false); };
  return html`<${AModal} title="HCLAB result PDF paths" wide="xl" hideSave=${true} onClose=${onClose}><div className="full">
    <p className="cap" style=${{marginTop: 0}}>Evergreen reads the result PDFs from these folders (the file name is the OBR number, for example <b>80005506.pdf</b>). Add one path for each place where results are made. You can have as many as you need and switch one off without deleting it.</p>
    <ul className="cap" style=${{margin: '0 0 10px 18px', padding: 0}}><li>This PC or the HCLAB PC: <b>C:\\hcini\\PDF</b></li><li>Another branch over Tailscale (send-out tests): share its hcini\\PDF folder, then type <b>\\\\100.x.y.z\\hcini\\PDF</b> (100.x.y.z = that PC's Tailscale address). This PC must be able to open that path in Explorer.</li></ul>
    ${!rows ? html`<p className="cap">Loading…</p>` : html`<div style=${{display: 'grid', gridTemplateColumns: '24px 170px minmax(0,1fr) 150px 40px', gap: 6, alignItems: 'center'}}><span></span><span className="cap">Name</span><span className="cap">Path</span><span className="cap">Check</span><span></span>
      ${rows.map((x, i) => html`<${React.Fragment} key=${i}><input type="checkbox" aria-label="Use this path" checked=${x.enabled !== false} disabled=${!admin} onChange=${e => upd(i, {enabled: e.target.checked})}/><input aria-label="Name" className="cx" value=${x.name} disabled=${!admin} onChange=${e => upd(i, {name: e.target.value})}/><input aria-label="Path" className="cx" value=${x.path} disabled=${!admin} placeholder="C:\\hcini\\PDF" onChange=${e => upd(i, {path: e.target.value})}/>
        <span style=${{display: 'flex', gap: 6, alignItems: 'center'}}><button className="btn" type="button" onClick=${() => test(i)}>Test</button>${x.ok === true && html`<span className="cap" style=${{color: 'var(--a,#2E8B83)'}}>✓ ${x.count} PDF</span>`}${x.ok === false && html`<span className="cap er" title=${x.error}>✗ cannot open</span>`}</span>${admin ? IB('trash', 'Remove this path', () => setRows(rows.filter((_, j) => j !== i))) : html`<span></span>`}<//>`)}</div>
      ${rows.some(x => x.ok === false) && html`<p className="er" style=${{marginBottom: 0}}>${(rows.find(x => x.ok === false) || {}).error}</p>`}
      ${admin && html`<button className="btn" type="button" style=${{marginTop: 10}} onClick=${() => setRows([...rows, {name: '', path: '', enabled: true}])}><${Ic} n="pc" s=${14}/> Add a path</button>`}`}
    ${er && html`<p className="er" role="alert">${er}</p>`}${admin ? html`<div style=${{display: 'flex', gap: 8, marginTop: 14}}><button className="btn fill" type="button" disabled=${busy || !rows} onClick=${save}>${busy ? 'Saving…' : 'Save paths'}</button><button className="btn" type="button" onClick=${onClose}>Cancel</button></div>` : html`<p className="cap">Only the admin can change the paths.</p>`}</div><//>`;
}
window.LabPathsModal = LabPathsModal;
// every PDF lying in those paths with the patient, OBR and test it belongs to
function LabPdfs({notify}) {
  // The folders are NOT shown here: C:\hcini\PDF is connected by itself, more paths are added by the admin in Settings > HL7 & PDF folders.
  const [q, setQ] = useState(''), [rows, load, err] = usePoll(() => API.call('/api/lab/pdfs?q=' + encodeURIComponent(q)), 6000, [q]), [paths] = usePoll(() => API.call('/api/lab/paths'), 20000, []);
  const open = s => window.open('/pdf-src?stem=' + encodeURIComponent(s), '_blank'), prt = s => printUrl('/pdf-src?stem=' + encodeURIComponent(s));
  const collect = async () => { try { const r = await API.call('/api/lab/collect', {days: 3}); notify(r.found + ' PDF(s) attached to their orders' + (r.missing.length ? ', ' + r.missing.length + ' order(s) have no PDF yet.' : '.')); load(); } catch (e) { notify(e.message, 1); } };
  const bad = paths && paths.filter(p => p.enabled).length > 0 && paths.filter(p => p.enabled).every(p => !p.ok);
  return html`<div><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 10}}>
    <button className="btn" type="button" title="Attach each PDF to its order now" onClick=${collect}><${Ic} n="file" s=${14}/> Get all results now</button>
    <label className="se" style=${{width: 260}}><input aria-label="Search" placeholder="Search name, patient no., OBR or test" value=${q} onChange=${e => setQ(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}/></label></div>
    ${err && html`<p className="er">${err}</p>`}${bad && html`<p className="er">The HCLAB PDF folder cannot be opened from this PC. Ask the admin to check it (Settings > HL7 & PDF folders).</p>`}
    <div className="tw"><table><thead><tr><th>Date</th><th>PDF file (OBR)</th><th>Patient</th><th>Test</th><th>Actions</th></tr></thead><tbody>
    ${(rows || []).length ? rows.map(f => { const m = f.matched[0]; return html`<tr key=${f.stem + f.folder}><td>${ft(f.mtime)}</td><td><b>${f.file}</b></td>
      <td>${m ? html`<b>${m.patient_name}</b><small>${m.patient_id} · OBR ${m.obr}</small>` : html`<span className="cap">Not matched to an order</span>`}</td>
      <td>${f.matched.length ? f.matched.map(x => html`<div key=${x.obr}>${x.test}</div>`) : '-'}</td>
      <td><div className="act">${IB('print', 'Print this PDF', () => prt(f.stem))}${IB('file', 'Open this PDF', () => open(f.stem))}${m && m.charge_id && html`<button className="btn" type="button" title="Print every result PDF of this patient's charge together" onClick=${() => printAll({charge: m.charge_id, rows: []}, notify)}>Print all of patient</button>`}</div></td></tr>`; }) : Empty(5, rows ? (q ? 'Nothing found.' : 'No HCLAB PDF yet. They appear here by themselves.') : 'Loading…')}</tbody></table></div></div>`;
}
function DeptPage({dept, notify, q}) {
  const [day, setDay] = useState(todayISO()), [grp, setGrp] = useState(''), [tab, setTab] = useState('Worklist'), [sq, setSq] = useState(''), [ed, setEd] = useState(null), [del, setDel] = useState(null), [tm, setTm] = useState(null);
  const [st, , e1] = usePoll(() => API.call('/api/dept/stats?dept=' + dept + '&day=' + day), 3000, [dept, day]);
  const [rows, load, e2] = usePoll(() => tab === 'HCLAB PDFs' ? Promise.resolve([]) : tab === 'Worklist' ? API.call('/api/orders?dept=' + dept + '&day=' + day + '&limit=500') : API.call('/api/results?dept=' + dept), 3000, [dept, day, tab]);
  const [svc] = usePoll(() => API.call('/api/services?all=1'), 60000, []);
  const GR = {Pending: ['Pending'], Running: ['Sent', 'In progress'], Done: ['Resulted'], Cancelled: ['Cancelled']};
  const text = (sq || q || '').toLowerCase();
  const L = (rows || []).filter(o => (!grp || GR[grp].includes(o.status) || tab === 'Results') && (!text || [o.obr, pn(o.patient), o.name, o.patient.id].join(' ').toLowerCase().includes(text)));
  const act = async (fn, ok) => { try { const r = await fn(); notify(ok || (r && r.message) || 'Done.'); load(); } catch (e) { notify(e.message, 1); } };
  const sv = code => (svc || []).find(s => s.code === (ed || {}).code);
  const isToday = day === todayISO();
  const card = (key, icon, title, val, cap) => html`<${SC} icon=${icon} title=${title} cap=${cap} on=${() => { setGrp(grp === key ? '' : key); setTab('Worklist'); }} active=${grp === key}><div className="big"><b>${st ? val : '…'}</b></div><//>`;
  return html`<div><div className="g">
    <${SC} icon="users" title="Total patients" cap=${(isToday ? 'Today' : fd(apDate(day))) + ' · ' + (st ? st.tests : 0) + ' test(s)'} on=${() => setGrp('')} active=${!grp}><div className="big"><b>${st ? st.patients : '…'}</b>${st && st.stat > 0 && html`<span className="pill rd">${st.stat} STAT</span>`}</div><//>
    ${card('Pending', 'file', 'Pending', st && st.pending, 'Charged, not started')}${card('Running', 'send', 'Running', st && st.running, 'With the machine / tech')}${card('Done', 'pulse', 'Done', st && st.done, 'Result and PDF made')}</div>
  <section className="card"><div className="hd"><h2>${DN[dept]}</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}>${Seg(dept === 'LAB' ? ['Worklist', 'Results', 'HCLAB PDFs'] : ['Worklist', 'Results'], tab, setTab)}
    ${tab === 'Worklist' && html`<label className="se" style=${{width: 150}}><input type="date" aria-label="Date" value=${day} max=${todayISO()} onChange=${e => e.target.value && setDay(e.target.value)} style=${{border: 0, background: 'transparent', width: '100%', font: 'inherit', color: 'inherit'}}/></label><button className="btn" type="button" onClick=${() => setDay(todayISO())}>Today</button>`}
    <label className="se" style=${{width: 170}}><${Ic} n="search" s=${16}/><input placeholder="Search" value=${sq} onChange=${e => setSq(e.target.value)}/></label>
    ${tab === 'Worklist' && html`<button className="btn" type="button" onClick=${() => act(() => API.call('/api/machines/send-all', {dept}))}><${Ic} n="send" s=${14}/> Send pending to machine</button>`}
    ${dept === 'LAB' && html`<button className="btn" type="button" title="Take the HCLAB PDF of every lab order from the HCLAB PDF folder" onClick=${() => act(async () => { const r = await API.call('/api/lab/collect', {days: 3}); return {message: r.found + ' HCLAB PDF(s) attached' + (r.missing.length ? ', ' + r.missing.length + ' not found yet' : '') + (r.folders.length ? '' : '. Set the HCLAB PDF folder in Settings > HL7 & PDF folders.')}; })}><${Ic} n="file" s=${14}/> Get HCLAB PDFs</button>`}
    ${(dept === 'ECG' || dept === 'ECHO') && html`<button className="btn" type="button" title="Take the PDFs the machine saved in its folder" onClick=${() => act(async () => { const r = await API.call('/api/pickup', {}); return {message: r.taken + ' PDF(s) taken from the folder.'}; })}><${Ic} n="file" s=${14}/> Get PDFs from the folder</button>`}
    ${window.CAN.admin && html`<button className="btn" type="button" onClick=${() => setTm({code: '', name: '', dept, price: 0, active: 1, template: ''})}><${Ic} n="plus" s=${14}/> Add test</button>`}</div></div>
    ${tab === 'Worklist' && html`<div style=${{marginBottom: 10}}>${Seg([['', 'All'], 'Pending', 'Running', 'Done', 'Cancelled'], grp, setGrp)}</div>`}
    ${(e1 || e2) && html`<p className="er">${e1 || e2}</p>`}
    ${tab === 'HCLAB PDFs' ? html`<${LabPdfs} notify=${notify}/>` : html`<div className="tw"><table><thead><tr><th>OBR No.</th><th>Patient</th><th>Test</th><th>Priority</th><th>Status</th><th>${tab === 'Results' ? 'Resulted' : 'Ordered'}</th><th>Actions</th></tr></thead><tbody>
    ${L.length ? L.map(o => html`<tr key=${o.obr}><td><b>${o.obr}</b>${o.external_ref && html`<small>ref ${o.external_ref}</small>`}</td>
      <td><button type="button" className="lnk" style=${{background: 'none', border: 0, padding: 0, font: 'inherit', textAlign: 'left', cursor: 'pointer', color: 'inherit'}} onClick=${() => o.status !== 'Cancelled' && setEd(o)} title="Open the result sheet"><b>${pn(o.patient)}</b></button><small>${o.patient.id}</small>${o.pregnant ? html`<span className="pill rd" title="The patient said she is pregnant: ask before the X-ray">Pregnant</span>` : null}${o.pre_emp ? html` <span className="pill">Pre-employment</span>` : null}</td>
      <td>${o.name}${o.package_name ? html`<small>package: ${o.package_name}</small>` : html`<small>${o.source}</small>`}${dept === 'LAB' && (o.result || {}).src_pdf ? html`<span className="pill gr">HCLAB PDF</span>` : (dept === 'LAB' && o.status !== 'Resulted' && o.status !== 'Cancelled' ? html`<small>waiting for the HCLAB PDF</small>` : null)}</td><td>${Pl(o.priority)}</td><td>${Pl(o.status)}</td><td>${ft(tab === 'Results' ? o.updated : o.created)}</td>
      <td><div className="act">${IB('pen', o.status === 'Resulted' ? 'Edit result' : 'Enter result', () => setEd(o), o.status === 'Cancelled')}${o.pdf_file && IB('print', 'Print result', () => printPdf(o.obr))}${o.pdf_file && IB('file', 'Open PDF', () => window.open('/pdf/' + o.obr + '.pdf', '_blank'))}
      ${IB('send', 'Send to machine', () => act(() => API.call('/api/order/' + o.obr + '/send', {})), o.status === 'Resulted' || o.status === 'Cancelled' || String(o.sent_machine || '').startsWith('SEND OUT'))}${IB('trash', 'Cancel order', () => setDel(o), o.status === 'Resulted' || o.status === 'Cancelled')}</div></td></tr>`)
      : Empty(7, tab === 'Results' ? 'No result in this department yet.' : 'No orders for this day. Charge a patient in Charging, or drop an HL7 file in HL7_IN.')}</tbody></table></div>`}</section>
  ${st && st.by_test && st.by_test.length > 0 && tab === 'Worklist' && html`<section className="card" style=${{marginTop: 18}}><div className="hd"><h2>Tests today</h2></div><div style=${{display: 'flex', gap: 10, flexWrap: 'wrap'}}>${st.by_test.map(t => html`<span key=${t.name} className="pill tl">${t.name}: <b>${t.n}</b></span>`)}</div></section>`}
  ${ed && (dept === 'LAB' ? html`<${LabModal} o=${ed} svc=${sv()} notify=${notify} onClose=${() => setEd(null)} onDone=${() => { setEd(null); load(); }}/>` : html`<${ReportModal} o=${ed} svc=${sv()} notify=${notify} onClose=${() => setEd(null)} onDone=${() => { setEd(null); load(); }}/>`)}
  ${del && html`<${Confirm} msg=${'Cancel order ' + del.obr + ' (' + del.name + ')? The OBR number is not reused.'} yes="Cancel order" onNo=${() => setDel(null)} onYes=${() => { const o = del; setDel(null); act(() => API.call('/api/order/' + o.obr + '/cancel', {}), 'Order cancelled.'); }}/>`}
  ${tm && html`<${window.TestModal} t=${tm} onClose=${() => setTm(null)} onSaved=${() => { setTm(null); notify('Test saved.'); }}/>`}</div>`;
}
const dept = (code) => p => html`<${DeptPage} dept=${code} ...${p}/>`;

// ---------------------------------------------------------------- all results (each department only sees its own), grouped by patient / charge
async function printAll(g, notify) {
  const url = '/pdf-all?charge=' + encodeURIComponent(g.charge);
  try { const r = await fetch(url); if (r.ok) { printUrl(URL.createObjectURL(await r.blob())); return; } notify((await r.text()) || 'Could not put the PDFs together.', 1); } catch (e) { notify(e.message, 1); }
  g.rows.filter(o => o.pdf_file).forEach((o, i) => setTimeout(() => window.open('/pdf/' + o.obr + '.pdf', '_blank'), i * 500));       // fallback: one by one
}
function Results({notify, q}) {
  const [d, setD] = useState(''), [info] = usePoll(() => API.call('/api/me'), 60000, []);
  const mine = info ? Object.entries(info.depts) : [];
  const [rows, load, err] = usePoll(() => API.call('/api/results?dept=' + d + '&q=' + encodeURIComponent(q || '')), 4000, [d, q]);
  const groups = []; (rows || []).forEach(o => { const k = o.charge_id || o.obr; let g = groups.find(x => x.charge === k); if (!g) { g = {charge: k, patient: o.patient, rows: [], lab: false}; groups.push(g); } g.rows.push(o); if (o.dept === 'LAB') g.lab = true; });
  const collect = async g => { try { const r = await API.call('/api/lab/collect', {charge_id: g.charge}); notify(r.found + ' HCLAB PDF(s) attached' + (r.missing.length ? ', ' + r.missing.length + ' not found yet.' : '.') + (r.folders.length ? '' : ' Set the HCLAB PDF folder in Settings > HL7 & PDF folders.'), !r.found && !!r.missing.length); load(); } catch (e) { notify(e.message, 1); } };
  return html`<section className="card"><div className="hd"><h2>Result PDFs</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}>${mine.length > 1 && Seg([['', 'All'], ...mine.map(([c, n]) => [c, n])], d, setD)}<span className="cap">Each file is named <b>OBR number</b>.pdf · one patient = one group: print all of the patient's PDFs together</span></div></div>${err && html`<p className="er">${err}</p>`}
    <div className="tw"><table><thead><tr><th>OBR No. (file)</th><th>Test</th><th>Department</th><th>Done</th><th>SMS</th><th>Actions</th></tr></thead><tbody>
    ${groups.length ? groups.map(g => html`<${React.Fragment} key=${g.charge}><tr style=${{background: 'var(--sel)'}}><td colSpan="3"><b>${pn(g.patient)}</b><small>${g.patient.id} · ${g.rows.length} result(s) · ${g.charge}</small></td><td colSpan="3"><div className="act" style=${{justifyContent: 'flex-end', flexWrap: 'wrap'}}>
        ${g.lab && html`<button className="btn" type="button" title="Take every HCLAB PDF of this patient" onClick=${() => collect(g)}><${Ic} n="file" s=${14}/> Get all HCLAB PDFs</button>`}
        <button className="btn fill" type="button" disabled=${!g.rows.some(o => o.pdf_file)} onClick=${() => printAll(g, notify)}><${Ic} n="print" s=${14}/> Print all (${g.rows.filter(o => o.pdf_file).length})</button></div></td></tr>
      ${g.rows.map(o => html`<tr key=${o.obr}><td><b>${o.obr}.pdf</b>${o.result && o.result.src_pdf && html`<small>HCLAB PDF</small>`}</td><td>${o.name}</td><td>${DN[o.dept]}</td><td>${ft(o.updated)}</td><td>${Pl(o.sms_state || 'waiting')}</td>
        <td><div className="act">${IB('print', 'Print result', () => printPdf(o.obr))}${IB('file', 'Open PDF', () => window.open('/pdf/' + o.obr + '.pdf', '_blank'))}${window.CAN.admin && IB('msg', 'Send SMS again', async () => { try { await API.call('/api/order/' + o.obr + '/resend-sms', {}); notify('SMS will be sent again.'); load(); } catch (e) { notify(e.message, 1); } })}</div></td></tr>`)}<//>`) : Empty(6, 'No results yet.')}</tbody></table></div></section>`;
}
Object.assign(EX, {Charging, Laboratory: dept('LAB'), 'X-ray': dept('XRAY'), Ultrasound: dept('US'), ECG: dept('ECG'), '2D Echo': dept('ECHO'), Results});
})();
