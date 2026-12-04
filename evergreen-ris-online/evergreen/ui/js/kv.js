// The design saves its data with localStorage calls. Here they go to the Python backend (SQLite) instead, so the design is untouched.
// Saving sends only the rows that changed (by id), so two people editing different rows at the same time never overwrite each other.
window.CLIENT = Math.random().toString(36).slice(2, 10);
window.API = {
  async call(path, body, method) {
    const o = {method: method || (body === undefined ? 'GET' : 'POST'), headers: {'Content-Type': 'application/json', 'X-Client': window.CLIENT}};
    if (body !== undefined) o.body = JSON.stringify(body);
    const r = await fetch(path, o), j = await r.json().catch(() => ({}));
    if (r.status === 401 && !path.startsWith('/api/auth/')) { window.__locked = true; window.dispatchEvent(new Event('eg-locked')); }
    if (!r.ok) throw new Error(j.error || ('Error ' + r.status));
    return j;
  }
};
(function () {
  const sync = (u) => { const x = new XMLHttpRequest(); x.open('GET', u, false); x.setRequestHeader('X-Client', window.CLIENT); try { x.send(); } catch (e) {} return x; };
  const me = sync('/api/me');
  try { window.ME = me.status === 200 ? (JSON.parse(me.responseText).user || null) : null; } catch (e) { window.ME = null; }
  try { window.EDITION = me.status === 200 ? (JSON.parse(me.responseText).edition || 'full') : (localStorage.getItem('eg-edition') || 'ris'); if (me.status === 200) localStorage.setItem('eg-edition', window.EDITION); } catch (e) { window.EDITION = 'ris'; }
  window.RIS = window.EDITION === 'ris';               // the RIS edition: X-ray and ultrasound only
  window.__unread = {notices: 0, messages: 0};
})();
window.KV = (function () {
  let M = {}, chain = Promise.resolve(), pending = 0;
  if (window.ME) { try { const x = new XMLHttpRequest(); x.open('GET', '/api/kv', false); x.send(); if (x.status === 200) M = JSON.parse(x.responseText); } catch (e) {} }
  const idOf = (it) => (it && typeof it === 'object') ? (it.id != null && it.id !== '' ? String(it.id) : (it.bc != null && it.bc !== '' ? String(it.bc) : null)) : null;
  const rows = (txt) => { try { const v = JSON.parse(txt); if (!Array.isArray(v)) return null; const m = new Map(); for (const it of v) { const k = idOf(it); if (k === null || m.has(k)) return null; m.set(k, JSON.stringify(it)); } return {m, v}; } catch (e) { return null; } };
  const push = (key, newTxt, oldTxt) => {
    pending++;
    chain = chain.then(async () => {
      const a = oldTxt == null ? null : rows(oldTxt), b = rows(newTxt);
      const H = {'Content-Type': 'application/json', 'X-Client': window.CLIENT};
      if (a && b) {                                        // list of rows: send only what changed
        const upsert = [], del = [];
        b.v.forEach(it => { const k = idOf(it); if (a.m.get(k) !== b.m.get(k)) upsert.push(it); });
        a.m.forEach((_, k) => { if (!b.m.has(k)) del.push(k); });
        if (!upsert.length && !del.length) return;
        return fetch('/api/kv/patch', {method: 'POST', headers: H, body: JSON.stringify({key, upsert, delete: del})});
      }
      return fetch('/api/kv', {method: newTxt === null ? 'DELETE' : 'POST', headers: H, body: JSON.stringify({key, value: newTxt})});
    }).catch(() => {}).then(() => { pending--; });
  };
  return {
    getItem: k => Object.prototype.hasOwnProperty.call(M, k) ? M[k] : null,
    setItem: (k, v) => { const old = M[k]; M[k] = String(v); push(k, String(v), old); },
    removeItem: k => { delete M[k]; push(k, null, null); },
    keys: () => Object.keys(M),
    reload: async () => { M = await API.call('/api/kv'); },
    busy: () => pending > 0
  };
})();
