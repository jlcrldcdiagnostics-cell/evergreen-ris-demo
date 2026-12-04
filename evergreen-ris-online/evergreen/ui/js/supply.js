// Supply inventory. ADMIN SUPPLY holds all the stock. Departments / branches request, the admin sends, and every use is recorded (their stock goes down).
(function () {
const {useState} = React;
const {Pl, Fld, AModal, IB, Empty, Seg, usePoll, ft, todayISO} = window.UI;
const SPILL = {'In Stock': 'gr', Low: 'lm2', 'Out of Stock': 'rd'};
const MOVE = {in: 'Stock in', send: 'Sent out', receive: 'Received', use: 'Used', adjust: 'Adjusted', auto_sample: 'Used by a test (sample taking)', auto_reagent: 'Used by a test (reagent)', ret_sample: 'Returned (test cancelled / sent out)', ret_reagent: 'Returned (test cancelled / sent out)'};
const g2 = n => Math.round(n * 100) / 100;
// stock is counted in pieces; an item bought by the box shows as  "2 box + 5 pc"
const fq = (it, q) => { q = Number(q) || 0; const pq = Number(it.pack_qty) || 0; if (pq > 0 && q >= pq) { const b = Math.floor(q / pq + 1e-9), r = g2(q - b * pq); return b + ' ' + (it.pack_unit || 'box') + (r ? ' + ' + r + ' ' + it.unit : ''); } return g2(q) + ' ' + (it.unit || ''); };
const esc = x => String(x == null ? '' : x).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'})[c]);
const COLS = ['A', 'B', 'C', 'D', 'E', 'F', 'G'];
// the request form, drawn like an Excel sheet (grid, column letters, row numbers) so it can be printed and signed
function sheetHtml(r, place) {
  const ls = r.lines, rows = ls.map((l, i) => '<tr><th class="rn">' + (i + 4) + '</th><td>' + (i + 1) + '</td><td>' + esc(l.code) + '</td><td>' + esc(l.name) + '</td><td>' + esc(l.unit) + (l.pack_qty > 0 ? ' (' + esc(l.pack_unit || 'box') + ' = ' + l.pack_qty + ')' : '') + '</td><td class="q">' + (l.qty_req ? esc(fq(l, l.qty_req)) : '') + '</td><td class="q">' + (l.qty_sent ? esc(fq(l, l.qty_sent)) : '') + '</td><td></td></tr>').join('');
  const blank = Array.from({length: Math.max(0, 12 - ls.length)}, (_, i) => '<tr><th class="rn">' + (ls.length + i + 4) + '</th><td>' + (ls.length + i + 1) + '</td><td></td><td></td><td></td><td></td><td></td><td></td></tr>').join('');
  return '<!doctype html><title>Supply request ' + esc(r.id) + '</title><style>@page{size:A4 landscape;margin:10mm}body{font:12px Calibri,Arial,sans-serif;margin:0;color:#000}table{border-collapse:collapse;width:100%}td,th{border:1px solid #9a9a9a;padding:3px 6px;height:20px;text-align:left}th{background:#e6e6e6;font-weight:600;text-align:center}.rn{width:26px;color:#555;background:#e6e6e6;font-weight:400}.q{text-align:right}.hd td{border:0;font-weight:700;font-size:14px;height:auto}.cap td{background:#d9e8d9;font-weight:700}.sg{display:flex;gap:40px;margin-top:34px}.sg div{flex:1;border-top:1px solid #000;padding-top:3px}</style>' +
    '<table><tr><th class="rn"></th>' + COLS.concat(['H']).slice(0, 7).map(c => '<th>' + c + '</th>').join('') + '</tr>' +
    '<tr class="hd"><th class="rn">1</th><td colspan="7">SUPPLY REQUEST FORM - ' + esc(place) + '</td></tr>' +
    '<tr><th class="rn">2</th><td colspan="2">Request no.: <b>' + esc(r.id) + '</b></td><td colspan="2">Requested by: <b>' + esc(r.requested_by || '') + '</b></td><td colspan="3">Date: <b>' + esc(r.date || '') + '</b></td></tr>' +
    '<tr class="cap"><th class="rn">3</th><td>No.</td><td>Item code</td><td>Item</td><td>Unit</td><td>Quantity requested</td><td>Approved / sent</td><td>Remarks</td></tr>' + rows + blank +
    (r.note ? '<tr><th class="rn"></th><td colspan="7">Note: ' + esc(r.note) + '</td></tr>' : '') + '</table>' +
    '<div class="sg"><div>Requested by (name / signature)</div><div>Approved by (admin supply)</div><div>Released by</div><div>Received by</div></div>';
}
function printSheet(r, place) { const w = window.open('', '_blank'); if (!w) return false; w.document.write(sheetHtml(r, place) + '<script>setTimeout(function(){window.print()},300)<\/script>'); w.document.close(); return true; }
function downloadSheet(r, place) {         // a .csv: opens in Excel with the same columns
  const q = v => '"' + String(v == null ? '' : v).replace(/"/g, '""') + '"';
  const head = [['SUPPLY REQUEST FORM', place], ['Request no.', r.id], ['Requested by', r.requested_by || ''], ['Date', r.date || ''], ['Note', r.note || ''], [], ['No.', 'Item code', 'Item', 'Unit', 'Quantity requested', 'Requested (pieces)', 'Approved / sent (pieces)', 'Remarks']];
  const rows = r.lines.map((l, i) => [i + 1, l.code, l.name, l.unit + (l.pack_qty > 0 ? ' (' + (l.pack_unit || 'box') + ' = ' + l.pack_qty + ')' : ''), l.qty_req ? fq(l, l.qty_req) : '', l.qty_req || '', l.qty_sent || '', '']);
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['\ufeff' + head.concat(rows).map(x => x.map(q).join(',')).join('\r\n')], {type: 'text/csv;charset=utf-8'})); a.download = 'supply-request-' + r.id + '.csv';
  document.body.appendChild(a); a.click(); a.remove();
}
// Excel files travel as base64 (the program makes / reads the .xlsx itself, nothing to install)
const saveB64 = (name, b64) => { const bin = atob(b64), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([u], {type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'})); a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); };
const readB64 = f => new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1] || ''); r.onerror = () => rej(new Error('The file could not be read.')); r.readAsDataURL(f); });
window.saveB64 = saveB64;
const fdate = ts => { const d = new Date((ts || Date.now() / 1000) * 1000); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };

function svgBarcode(text, h, narrow) {
  const t = '*' + String(text).toUpperCase().replace(/[^0-9A-Z\-. ]/g, '-') + '*', wide = narrow * 2.5; let x = 0, r = '';
  for (const ch of t) { window.C39[ch].split('').forEach((e, i) => { const w = e === 'w' ? wide : narrow; if (i % 2 === 0) r += `<rect x="${x}" y="0" width="${w}" height="${h}"/>`; x += w; }); x += narrow; }
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${x}" height="${h}" viewBox="0 0 ${x} ${h}">${r}</svg>`;
}
async function printLabels(items, copies = 1) {
  const s = await API.call('/api/settings'), b = s.barcode || {}, w = window.open('', '_blank', 'width=700,height=600'); if (!w) return;
  const lab = it => `<div class="l">${b.show_logo && b.logo ? `<img src="/asset/${b.logo}" style="height:${Math.max(6, (b.height_mm || 25) * 0.22)}mm">` : ''}<div class="t">${b.title || s.branch.name || ''}</div>${b.show_name ? `<div class="n">${it.name}</div>` : ''}${svgBarcode(it.code, b.bar_height || 40, 1.5)}${b.show_code ? `<div class="c">${it.code}</div>` : ''}</div>`;
  w.document.write(`<html><head><title>Barcode labels</title><style>@page{margin:3mm}body{margin:0;font-family:Arial}.l{display:inline-block;width:${b.width_mm || 50}mm;height:${b.height_mm || 25}mm;text-align:center;overflow:hidden;border:.2mm dashed #bbb;box-sizing:border-box;padding:1mm;page-break-inside:avoid;vertical-align:top}
  .t{font-size:7pt;font-weight:bold}.n{font-size:7pt}.c{font-size:7pt;letter-spacing:1px}svg{max-width:100%;height:auto}</style></head><body>${items.flatMap(it => Array(copies).fill(it)).map(lab).join('')}<script>setTimeout(()=>window.print(),300)<\/script></body></html>`);
  w.document.close();
}

function Supply({notify}) {
  const ME_NAME = () => (window.ME && window.ME.name) || '', admin = window.CAN.admin || window.CAN.supplyAdmin, [tab, setTab] = useState(admin ? 'Admin supply' : 'My supply'), [sq, setSq] = useState(''), [rf, setRf] = useState('all'), [impRes, setImpRes] = useState(null), [md, setMd] = useState(null), [del, setDel] = useState(null);
  const [ov, load, e1] = usePoll(() => API.call('/api/supply/overview'), 4000, []), [rq, loadR] = usePoll(() => API.call('/api/supply/requests'), 4000, []), [mv] = usePoll(() => API.call('/api/supply/moves'), 8000, []);
  const items = (ov || {}).items || [], places = (ov || {}).locations || [], my = (ov || {}).my_loc || '';
  const low = items.filter(i => i.status !== 'In Stock').length, pend = (rq || []).filter(r => r.status === 'Pending').length;
  const L = items.filter(i => (!sq || (i.name + i.code + i.category).toLowerCase().includes(sq.toLowerCase())) && (rf === 'all' || (rf === 'reagent') === !!i.reagent)), nReag = items.filter(i => i.reagent).length;
  const exportXlsx = async () => { try { const r = await API.call('/api/supply/export?kind=' + rf); saveB64(r.filename, r.b64); notify('Excel file saved: ' + r.filename + ' (' + r.count + ' items).'); } catch (e) { notify(e.message, 1); } };
  const placeName = c => (places.find(p => p.code === c) || {}).name || c, sheetOf = r => ({...r, date: fdate(r.created)});
  const blankForm = () => printSheet({id: '____________', requested_by: '', date: '', note: '', lines: items.map(i => ({...i, qty_req: 0, qty_sent: 0}))}, placeName(my)) || notify('Allow pop-ups to print.', 1);
  const act = async (fn, ok) => { try { await fn(); notify(ok); load(); loadR(); } catch (e) { notify(e.message, 1); } };
  const scan = e => { if (e.key === 'Enter') { const it = items.find(i => i.code === sq.trim().toUpperCase()); if (it) { setMd(admin ? {t: 'in', it} : {t: 'use', it}); setSq(''); } else notify('No item with this barcode.', 1); } };

  function ItemModal({it}) {
    const [f, setF] = useState({code: '', name: '', unit: 'pc', category: '', reorder: 0, cost: 0, pack_unit: 'box', pack_qty: '', ...it, pack_qty: it.pack_qty || '', pack_unit: it.pack_unit || 'box'}), s = k => v => setF({...f, [k]: v});
    return html`<${AModal} title=${it.code ? 'Edit item' : 'Add item'} onClose=${() => setMd(null)} onSave=${async () => { await API.call('/api/supply/item', {...f, reorder: Number(f.reorder), cost: Number(f.cost), pack_qty: Number(f.pack_qty) || 0}); notify('Item saved.'); setMd(null); load(); }}>
      <${Fld} l="Code / barcode" v=${f.code} on=${s('code')} dis=${!!it.code} hint="Letters and numbers. This is what the barcode label shows."/><${Fld} l="Item name" v=${f.name} on=${s('name')}/><${Fld} l="Unit (the smallest: pc, ml)" v=${f.unit} on=${s('unit')} ph="pc, ml, bottle"/><${Fld} l="Category" v=${f.category} on=${s('category')}/><${Fld} l="Is it a reagent?" v=${f.reagent ? 'yes' : 'no'} on=${v => setF({...f, reagent: v === 'yes'})} o=${[['no', 'No (supply, not a reagent)'], ['yes', 'Yes, it is a reagent']]}/>
      <${Fld} l="Warn when stock is at or below" t="number" v=${f.reorder} on=${s('reorder')}/><${Fld} l="Cost per unit" t="number" v=${f.cost} on=${s('cost')}/>
      <${Fld} l="Pieces in one box (leave empty if it is not bought by the box)" t="number" v=${f.pack_qty} on=${s('pack_qty')} min="0" step="any" hint="Stock is counted in pieces. With this filled you can stock in, request and send by the BOX or by pieces."/><${Fld} l="Name of the pack" v=${f.pack_unit} on=${s('pack_unit')} ph="box, pack, carton"/><//>`;
  }
  function QtyModal({t, it}) {
    const [f, setF] = useState({qty: '', note: '', ref: '', unit: 'pc', code: it ? it.code : (items[0] || {}).code}), s = k => v => setF({...f, [k]: v}), cur = items.find(i => i.code === f.code) || {}, packed = Number(cur.pack_qty) > 0, byBox = packed && f.unit === 'box';
    const TITLE = {in: 'Stock in (admin supply)', adjust: 'Set the counted quantity', use: "I'm using this supply"}[t];
    const run = async () => {
      if (t === 'in') await API.call('/api/supply/in', {code: f.code, qty: Number(f.qty), unit: byBox ? 'box' : 'pc', note: f.note});
      else if (t === 'adjust') await API.call('/api/supply/adjust', {loc: 'ADMIN', code: f.code, qty: Number(f.qty) * (byBox ? cur.pack_qty : 1), note: f.note});
      else await API.call('/api/supply/use', {code: f.code, qty: Number(f.qty), unit: byBox ? 'box' : 'pc', ref: f.ref, note: f.note});
      notify(t === 'use' ? 'Recorded. Your stock went down.' : 'Saved.'); setMd(null); load();
    };
    return html`<${AModal} title=${TITLE} onClose=${() => setMd(null)} onSave=${run}><${Fld} l="Item (or scan the barcode)" v=${f.code} on=${s('code')} o=${items.map(i => [i.code, i.name + ' · ' + i.code])} full=${true}/>
      <p className="cap full">${admin && t !== 'use' ? 'Admin supply now' : 'Your stock now'}: <b>${fq(cur, cur.qty)}</b>${packed && cur.qty >= cur.pack_qty ? ' (' + g2(cur.qty) + ' ' + cur.unit + ')' : ''}</p><${Fld} l=${t === 'adjust' ? 'New quantity' : 'Quantity'} t="number" v=${f.qty} on=${s('qty')} min="0" step="any"/>
      ${packed && html`<${Fld} l="Count in" v=${f.unit} on=${s('unit')} o=${[['pc', cur.unit], ['box', cur.pack_unit || 'box']]} hint=${'1 ' + (cur.pack_unit || 'box') + ' = ' + cur.pack_qty + ' ' + cur.unit}/>`}
      ${t === 'use' && html`<${Fld} l="Patient / OBR / reason" v=${f.ref} on=${s('ref')}/>`}<${Fld} l="Note" v=${f.note} on=${s('note')} full=${t !== 'use'}/><//>`;
  }
  function RequestModal() {
    const [lines, setLines] = useState([{code: (items[0] || {}).code, qty: '', unit: 'pc'}]), [note, setNote] = useState('');
    const upd = (i, o) => setLines(lines.map((x, j) => j === i ? {...x, ...o} : x));
    const draft = () => ({id: 'DRAFT', requested_by: ME_NAME(), date: fdate(), note, lines: lines.filter(l => l.code && Number(l.qty) > 0).map(l => { const it = items.find(i => i.code === l.code) || {}; return {...it, qty_req: Number(l.qty) * (l.unit === 'box' ? it.pack_qty || 1 : 1), qty_sent: 0}; })});
    const place = (places.find(p => p.code === my) || {}).name || my;
    return html`<${AModal} title="Request supplies from the admin" wide=${true} label="Send request" onClose=${() => setMd(null)} onSave=${async () => { await API.call('/api/supply/request', {lines: lines.map(l => ({code: l.code, qty: Number(l.qty), unit: l.unit})), note}); notify('Request sent to the admin.'); setMd(null); loadR(); }}
      extra=${html`<button className="btn" type="button" onClick=${() => draft().lines.length ? printSheet(draft(), place) || notify('Allow pop-ups to print.', 1) : notify('Type a quantity first.', 1)}><${Ic} n="print" s=${14}/> Print form</button><button className="btn" type="button" onClick=${() => draft().lines.length ? downloadSheet(draft(), place) : notify('Type a quantity first.', 1)}><${Ic} n="table" s=${14}/> Excel</button>`}>
      <div className="full">${lines.map((l, i) => { const it = items.find(x => x.code === l.code) || {}, packed = Number(it.pack_qty) > 0; return html`<div key=${i} className="cr" style=${{gridTemplateColumns: '2fr 1fr 1fr 34px'}}><select className="cx" value=${l.code} onChange=${e => upd(i, {code: e.target.value, unit: 'pc'})}>${items.map(x => html`<option key=${x.code} value=${x.code}>${x.name} · ${x.code}</option>`)}</select>
        <input className="cx" type="number" min="0" step="any" placeholder="Quantity" value=${l.qty} onChange=${e => upd(i, {qty: e.target.value})}/>
        <select className="cx" aria-label="Unit" value=${packed ? l.unit : 'pc'} disabled=${!packed} onChange=${e => upd(i, {unit: e.target.value})}><option value="pc">${it.unit || 'pc'}</option>${packed && html`<option value="box">${it.pack_unit || 'box'} (${it.pack_qty} ${it.unit})</option>`}</select><button type="button" className="ib" aria-label="Remove" onClick=${() => setLines(lines.filter((_, j) => j !== i))}>×</button></div>`; })}
        <button className="btn" type="button" style=${{marginTop: 8}} onClick=${() => setLines([...lines, {code: (items[0] || {}).code, qty: '', unit: 'pc'}])}><${Ic} n="plus" s=${14}/> Add item</button></div><${Fld} l="Note for the admin" v=${note} on=${setNote} full=${true}/><//>`;
  }
  function ImportModal() {
    const [file, setFile] = useState(null), [setStock, setSetStock] = useState(true), res = impRes, setRes = setImpRes;     // the result lives in the screen: a stock refresh must not wipe it
    return html`<${AModal} title="Import stock from Excel" label="Import now" hideSave=${!!res} onClose=${() => setMd(null)} onSave=${async () => {
        if (!file) throw new Error('Choose the Excel (.xlsx) or CSV file first.');
        const r = await API.call('/api/supply/import', {filename: file.name, data: await readB64(file), set_stock: setStock}); setRes(r); load(); }}>
      <p className="cap full">Use the file from <b>Export Excel</b> as the template: change or add rows, save, then import it here. A new <b>Code</b> adds an item, a known Code updates it. Columns: Code, Item, Category, <b>Reagent (Yes/No)</b>, Unit, Pieces per box, Box name, Warn at, Cost per unit, <b>Admin stock (pieces)</b>.</p>
      <label className="full">Excel or CSV file<input type="file" accept=".xlsx,.csv,.txt" onChange=${e => { setFile(e.target.files[0] || null); setRes(null); }}/></label>
      <${Fld} l="Also set the Admin stock from the 'Admin stock (pieces)' column" t="check" v=${setStock} on=${setSetStock} full=${true}/>
      ${res && html`<div className="full"><p className="cap" role="status" style=${{color: 'var(--a,#2E8B83)'}}><b>Done.</b> ${res.added} added, ${res.updated} updated, ${res.stock_set} stock count${res.stock_set === 1 ? '' : 's'} set${res.skipped ? ', ' + res.skipped + ' row(s) without a code skipped' : ''}.</p>
        ${res.errors.length > 0 && html`<div className="er" role="alert" style=${{maxHeight: 140, overflow: 'auto'}}>${res.errors.length} row(s) not imported:${res.errors.slice(0, 30).map((x, i) => html`<div key=${i}>${x}</div>`)}</div>`}</div>`}<//>`;
  }
  function SendModal({r}) {
    const [q, setQ] = useState(Object.fromEntries(r.lines.map(l => [l.code, String(l.qty_req)]))), [note, setNote] = useState('');
    return html`<${AModal} title=${'Send ' + r.id + ' to ' + r.loc} wide=${true} label="Send now" onClose=${() => setMd(null)} onSave=${async () => { await API.call('/api/supply/request/' + r.id + '/send', {sent: Object.fromEntries(Object.entries(q).map(([k, v]) => [k, Number(v) || 0]))}); notify('Sent. The stock moved to ' + r.loc + '.'); setMd(null); load(); loadR(); }}
      extra=${html`<button className="btn" type="button" onClick=${async () => { try { await API.call('/api/supply/request/' + r.id + '/reject', {note}); notify('Request rejected.'); setMd(null); loadR(); } catch (e) { notify(e.message, 1); } }}>Reject</button>`}>
      <p className="cap full">Requested by ${r.requested_by}${r.note ? ' - "' + r.note + '"' : ''}. Change the quantity you really send.</p>
      <div className="full tw"><table><thead><tr><th>Item</th><th>Requested</th><th>Admin has</th><th>Send</th></tr></thead><tbody>${r.lines.map(l => html`<tr key=${l.code}><td>${l.name}<small>${l.code}</small></td><td>${fq(l, l.qty_req)}</td><td>${(items.find(i => i.code === l.code) || {}).by_loc ? items.find(i => i.code === l.code).by_loc.ADMIN : 0}</td>
        <td><input className="cx" type="number" min="0" value=${q[l.code]} onChange=${e => setQ({...q, [l.code]: e.target.value})} style=${{width: 90}}/></td></tr>`)}</tbody></table></div><${Fld} l="Reason (only if you reject)" v=${note} on=${setNote} full=${true}/><//>`;
  }
  function PlaceModal() {
    const [f, setF] = useState({code: '', name: '', kind: 'branch'}), s = k => v => setF({...f, [k]: v});
    return html`<${AModal} title="Add branch / department" onClose=${() => setMd(null)} onSave=${async () => { await API.call('/api/supply/location', f); notify('Saved.'); setMd(null); load(); }}><${Fld} l="Code" v=${f.code} on=${s('code')} ph="BR02"/><${Fld} l="Name" v=${f.name} on=${s('name')} ph="Branch 2"/><${Fld} l="Kind" v=${f.kind} on=${s('kind')} o=${[['branch', 'Branch'], ['department', 'Department']]}/><//>`;
  }
  const TABS = admin ? ['Admin supply', 'Requests' + (pend ? ' (' + pend + ')' : ''), 'All places', 'History'] : ['My supply', 'My requests', 'History'];
  const T = tab.split(' (')[0];
  const card = (ic, t, v, cap) => html`<section className="card s3"><div className="ct"><span className="ci"><${Ic} n=${ic}/></span>${t}</div><div className="big"><b>${ov ? v : '…'}</b></div><p className="cap">${cap}</p></section>`;
  return html`<div><div className="g">${card('box', admin ? 'Items' : 'My items', items.length, admin ? 'In the catalogue' : 'Stock at ' + my)}${card('pulse', admin ? 'Admin stock' : 'My stock', Math.round(items.reduce((a, i) => a + i.qty, 0) * 100) / 100, 'Total quantity')}
    ${card('bell', 'Low or out', low, 'Need to be filled')}${card('file', admin ? 'Requests waiting' : 'My open requests', admin ? pend : (rq || []).filter(r => r.status === 'Pending' || r.status === 'Sent').length, admin ? 'From departments and branches' : 'Pending or on the way')}</div>
  ${e1 && html`<p className="er">${e1}</p>`}
  <section className="card"><div className="hd"><h2>Supply inventory</h2><div style=${{display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}>${Seg(TABS.map(t => [t.split(' (')[0], t]), T, setTab)}
    ${(T === 'Admin supply' || T === 'My supply') && html`${Seg([['all', 'All (' + items.length + ')'], ['reagent', 'Reagents (' + nReag + ')'], ['other', 'Not reagents (' + (items.length - nReag) + ')']], rf, setRf)}<button className="btn" type="button" title=${'Download the ' + (rf === 'all' ? 'whole stock' : rf === 'reagent' ? 'reagents' : 'items that are not reagents') + ' as an Excel file'} onClick=${exportXlsx}><${Ic} n="table" s=${14}/> Export Excel</button>${admin && html`<button className="btn" type="button" title="Add or update items and stock from an Excel / CSV file" onClick=${() => { setImpRes(null); setMd({t: 'import'}); }}><${Ic} n="box" s=${14}/> Import Excel</button>`}<label className="se" style=${{width: 220}}><${Ic} n="search" s=${16}/><input placeholder="Search or scan barcode + Enter" value=${sq} onChange=${e => setSq(e.target.value)} onKeyDown=${scan}/></label>`}
    ${admin && T === 'Admin supply' && html`<button className="btn fill" type="button" onClick=${() => setMd({t: 'item', it: {}})}><${Ic} n="pc" s=${16}/> Add item</button><button className="btn" type="button" onClick=${() => printLabels(L)}><${Ic} n="print" s=${14}/> Print all barcodes</button>`}
    ${!admin && T === 'My supply' && html`<button className="btn fill" type="button" onClick=${() => setMd({t: 'use'})}>I'm using supply</button><button className="btn" type="button" onClick=${() => setMd({t: 'request'})}><${Ic} n="send" s=${14}/> Request supply</button><button className="btn" type="button" title="A blank request form with every item, to fill in by hand" onClick=${blankForm}><${Ic} n="print" s=${14}/> Blank request form</button>`}
    ${admin && T === 'All places' && html`<button className="btn fill" type="button" onClick=${() => setMd({t: 'place'})}><${Ic} n="pc" s=${16}/> Add branch / department</button>`}</div></div>
    ${(T === 'Admin supply' || T === 'My supply') && html`<div className="tw"><table><thead><tr><th>Item</th><th>Category</th><th>${admin ? 'Admin stock' : 'My stock'}</th><th>Warn at</th><th>Status</th><th>Actions</th></tr></thead><tbody>
      ${L.length ? L.map(i => html`<tr key=${i.code}><td><b>${i.name}</b>${i.reagent && html` <span className="pill tl" title="This item is a reagent">Reagent</span>`}<small>${i.code}</small></td><td>${i.category || '—'}</td><td><b>${fq(i, i.qty)}</b>${Number(i.pack_qty) > 0 && i.qty >= i.pack_qty ? html`<small>${g2(i.qty)} ${i.unit} in all</small>` : ''}</td><td>${i.reorder || '—'}</td><td><span className=${'pill ' + SPILL[i.status]}>${i.status}</span></td>
        <td><div className="act">${admin ? html`${IB('plus', 'Stock in', () => setMd({t: 'in', it: i}))}${IB('refresh', 'Set counted quantity', () => setMd({t: 'adjust', it: i}))}${IB('pen', 'Edit', () => setMd({t: 'item', it: i}))}${IB('print', 'Print barcode', () => printLabels([i]))}${IB('trash', 'Delete', () => setDel(i))}` : IB('send', "I'm using this", () => setMd({t: 'use', it: i}), i.qty <= 0)}</div></td></tr>`)
        : Empty(6, admin ? 'No item yet. Add the first supply item.' : 'Your place has no stock yet. Request supplies from the admin.')}</tbody></table></div>`}
    ${T === 'Requests' || T === 'My requests' ? html`<div className="tw"><table><thead><tr><th>Request</th><th>From</th><th>Items</th><th>Status</th><th>Date</th><th>Actions</th></tr></thead><tbody>${(rq || []).length ? rq.map(r => html`<tr key=${r.id}><td><b>${r.id}</b><small>${r.requested_by}</small></td><td>${r.loc}</td>
      <td>${r.lines.map(l => html`<div key=${l.code}>${l.name}: ${fq(l, l.qty_req)}${r.status === 'Sent' || r.status === 'Received' ? ' → sent ' + fq(l, l.qty_sent) : ''}</div>`)}${r.note && html`<small>${r.note}</small>`}</td><td>${Pl(r.status)}</td><td>${ft(r.created)}</td>
      <td><div className="act">${IB('print', 'Print the request form', () => printSheet(sheetOf(r), placeName(r.loc)) || notify('Allow pop-ups to print.', 1))}${IB('table', 'Excel (.csv)', () => downloadSheet(sheetOf(r), placeName(r.loc)))}</div>${admin && r.status === 'Pending' ? html`<button className="btn fill" type="button" onClick=${() => setMd({t: 'send', r})}>Review and send</button>` : null}${r.status === 'Sent' ? html`<button className="btn" type="button" onClick=${() => act(() => API.call('/api/supply/request/' + r.id + '/receive', {}), 'Marked received.')}>Received</button>` : null}</td></tr>`) : Empty(6, 'No requests.')}</tbody></table></div>` : null}
    ${T === 'All places' && html`<div className="tw"><table><thead><tr><th>Item</th>${places.map(p => html`<th key=${p.code}>${p.name}${p.code !== 'ADMIN' && html`<button className="ib" type="button" aria-label=${'Remove ' + p.name} title="Remove place" onClick=${() => act(() => API.call('/api/supply/location', {code: p.code}, 'DELETE'), 'Place removed.')} style=${{marginLeft: 4, width: 22, height: 22}}>×</button>`}</th>`)}<th>Total</th></tr></thead><tbody>
      ${items.length ? items.map(i => html`<tr key=${i.code}><td><b>${i.name}</b><small>${i.code}</small></td>${places.map(p => { const q = i.by_loc[p.code] || 0, lowp = i.reorder && q <= i.reorder && p.code !== 'ADMIN' && q > 0; return html`<td key=${p.code} style=${{fontWeight: p.code === 'ADMIN' ? 700 : 400, color: q <= 0 && p.code !== 'ADMIN' ? 'var(--muted)' : lowp ? '#c0392b' : 'inherit'}}>${q}</td>`; })}<td><b>${i.total}</b> ${i.unit}</td></tr>`) : Empty(places.length + 2, 'No items.')}</tbody></table></div>`}
    ${T === 'History' && html`<div className="tw"><table><thead><tr><th>Date</th><th>Place</th><th>Item</th><th>What</th><th>Qty</th><th>By</th><th>Reference</th></tr></thead><tbody>${(mv || []).length ? mv.map(m => html`<tr key=${m.id}><td>${ft(m.ts)}</td><td>${m.loc}</td><td>${m.name || m.code}</td><td>${MOVE[m.kind] || m.kind}</td><td style=${{color: m.qty < 0 ? '#c0392b' : 'inherit'}}>${m.qty > 0 ? '+' : ''}${m.qty}</td><td>${m.user}</td><td>${m.ref}${m.note ? html`<small>${m.note}</small>` : null}</td></tr>`) : Empty(7, 'No movement yet.')}</tbody></table></div>`}</section>
  ${md && md.t === 'item' && html`<${ItemModal} it=${md.it}/>`}${md && ['in', 'adjust', 'use'].includes(md.t) && html`<${QtyModal} t=${md.t} it=${md.it}/>`}${md && md.t === 'request' && html`<${RequestModal}/>`}${md && md.t === 'import' && html`<${ImportModal}/>`}${md && md.t === 'send' && html`<${SendModal} r=${md.r}/>`}${md && md.t === 'place' && html`<${PlaceModal}/>`}
  ${del && html`<${Confirm} msg=${'Delete ' + del.name + ' from the catalogue?'} yes="Delete" onNo=${() => setDel(null)} onYes=${() => { const i = del; setDel(null); act(() => API.call('/api/supply/item', {code: i.code}, 'DELETE'), 'Item deleted.'); }}/>`}</div>`;
}
Object.assign(EX, {'Supply Inventory': Supply});
})();
