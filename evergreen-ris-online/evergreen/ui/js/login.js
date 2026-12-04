// Sign-in screen: branch (searchable list), username, password, and "Forgot password?" (a 6-digit code by SMS or e-mail)
(function () {
const {useState, useEffect, useRef} = React;
const BUILD = '3.9';             // must be the same as the program's build (config.BUILD)
const LS = {get: k => { try { return localStorage.getItem(k) || ''; } catch (e) { return ''; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} }};

function BranchPick({list, value, onChange}) {
  const sel = list.find(b => b.code === value), [q, setQ] = useState(''), [open, setOpen] = useState(false), [hi, setHi] = useState(0), box = useRef();
  const shown = list.filter(b => !q || (b.name + ' ' + b.code).toLowerCase().includes(q.toLowerCase()));
  useEffect(() => { const f = e => { if (box.current && !box.current.contains(e.target)) setOpen(false); }; document.addEventListener('mousedown', f); return () => document.removeEventListener('mousedown', f); }, []);
  const pick = b => { onChange(b.code); setQ(''); setOpen(false); };
  return html`<div ref=${box} style=${{position: 'relative'}}><input role="combobox" aria-expanded=${open} aria-label="Branch" autoComplete="off" placeholder="Search the branch" value=${open ? q : (sel ? sel.name : '')}
      onFocus=${() => { setOpen(true); setQ(''); }} onChange=${e => { setQ(e.target.value); setOpen(true); setHi(0); }}
      onKeyDown=${e => { if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setHi(h => Math.min(h + 1, shown.length - 1)); } else if (e.key === 'ArrowUp') { e.preventDefault(); setHi(h => Math.max(h - 1, 0)); } else if (e.key === 'Enter' && open && shown[hi]) { e.preventDefault(); pick(shown[hi]); } else if (e.key === 'Escape') setOpen(false); }}/>
    ${open && html`<ul role="listbox" style=${{position: 'absolute', zIndex: 20, left: 0, right: 0, top: '100%', margin: '4px 0 0', padding: 4, listStyle: 'none', maxHeight: 230, overflow: 'auto', background: 'var(--card,#fff)', border: '1px solid var(--line)', borderRadius: 10, boxShadow: '0 10px 30px rgba(0,0,0,.18)'}}>
      ${shown.length ? shown.map((b, i) => html`<li key=${b.code} role="option" aria-selected=${b.code === value} onMouseDown=${e => { e.preventDefault(); pick(b); }} onMouseEnter=${() => setHi(i)}
        style=${{padding: '8px 10px', borderRadius: 8, cursor: 'pointer', color: 'var(--text)', background: i === hi ? 'var(--sel,#eef6f5)' : 'transparent', fontWeight: b.code === value ? 700 : 400}}>${b.name} <span className="cap">${b.code}</span></li>`) : html`<li className="cap" style=${{padding: 8}}>${list.length ? 'No branch matches what you typed. Clear the box to see all ' + list.length + '.' : 'The branch list is empty or could not be loaded.'}</li>`}</ul>`}</div>`;
}

function LoginScreen() {
  const [mode, setMode] = useState('in'), [u, setU] = useState(LS.get('eg-user')), [p, setP] = useState(''), [er, setEr] = useState(''), [info, setInfo] = useState(''), [busy, setBusy] = useState(false),
    [brs, setBrs] = useState([]), [demo, setDemo] = useState(null), [brErr, setBrErr] = useState(''), [br, setBr] = useState(LS.get('eg-branch')), [code, setCode] = useState(''), [n1, setN1] = useState(''), [n2, setN2] = useState('');
  const loadBr = () => { setBrErr(''); API.call('/api/branches').then(r => { setDemo(r.demo || null); setBrs(r.branches); setBr(b => r.branches.some(x => x.code === b) ? b : r.default); if (r.build !== BUILD) setBrErr(parseFloat(r.build || 0) < parseFloat(BUILD) ? 'The program running on this PC (build ' + (r.build || 'old') + ') is older than this screen (build ' + BUILD + '). Close Evergreen completely (Stop-Evergreen.bat) and open it again, then reload this page.' : 'This screen (build ' + BUILD + ') is older than the program (build ' + r.build + '). Reload this page with Ctrl+F5 to clear the old screen files.'); }).catch(e => setBrErr('Cannot load the branch list: ' + e.message + '. If you just updated, close Evergreen completely (Stop-Evergreen.bat) and open it again.')); };
  useEffect(loadBr, []);
  const run = async fn => { setBusy(true); setEr(''); try { await fn(); } catch (x) { setEr(x.message); } setBusy(false); };
  const go = e => { e.preventDefault(); run(async () => { await API.call('/api/auth/login', {username: u, password: p, branch: br}); LS.set('eg-branch', br); LS.set('eg-user', u); window.__locked = false; location.reload(); }); };
  const ask = e => { e.preventDefault(); run(async () => { if (!u.trim()) throw new Error('Type your username first.'); const r = await API.call('/api/auth/forgot', {username: u}); setInfo(r.message); setMode('reset'); }); };
  const reset = e => { e.preventDefault(); run(async () => { if (n1 !== n2) throw new Error('The two passwords are not the same.'); await API.call('/api/auth/reset', {username: u, code, new: n1}); setInfo('Password changed. Sign in with the new password.'); setP(''); setCode(''); setN1(''); setN2(''); setMode('in'); }); };
  const Title = (t, s) => html`<div><h2 style=${{margin: '0 0 4px', fontSize: 16}}>${t}</h2><p className="cap" style=${{marginTop: 0}}>${s}</p></div>`;
  const link = (t, m, fn) => html`<button type="button" className="lnk" style=${{background: 'none', border: 0, padding: 0, color: 'var(--a,#2E8B83)', cursor: 'pointer', font: 'inherit', textAlign: 'left'}} onClick=${() => { if (fn) fn(); else { setMode(m); setEr(''); } }}>${t}</button>`;
  return html`<div style=${{minHeight: '100vh', display: 'grid', placeItems: 'center', padding: 16}}><section className="card" style=${{width: 'min(420px,100%)', padding: 30}}>
    <div style=${{display: 'flex', alignItems: 'center', gap: 10, marginBottom: 18}}><span className="lm"><${Ic} n="plus" s=${20}/></span><b style=${{fontSize: 18}}>Evergreen Hospital</b></div>
    ${demo && mode === 'in' && html`<div style=${{background: '#FFF7E0', border: '1px solid #F1D38A', color: '#5B4300', borderRadius: 10, padding: '10px 12px', marginBottom: 14, fontSize: 13}}><b>Online demo</b> - sample data only, never type real patient details. Tap an account to fill it in:<div style=${{display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8}}>${demo.accounts.map(a => html`<button type="button" className="btn" key=${a.username} onClick=${() => { setU(a.username); setP(a.password); }}>${a.username} <span className="cap">(${a.note})</span></button>`)}</div></div>`}
    ${mode === 'in' && html`${Title('Sign in', 'Choose your branch, then use your own account. The admin gives you one.')}${info && html`<p className="cap" role="status" style=${{color: 'var(--a,#2E8B83)'}}>${info}</p>`}
      <form className="fm" style=${{gridTemplateColumns: '1fr'}} onSubmit=${go}><label>Branch<${BranchPick} list=${brs} value=${br} onChange=${setBr}/></label>${brErr && html`<p className="er" role="alert" style=${{margin: 0}}>${brErr} ${link('Try again', 'in', loadBr)}</p>`}
      <label>Username<input autoFocus autoComplete="username" value=${u} onChange=${e => setU(e.target.value)}/></label>
      <label>Password<input type="password" autoComplete="current-password" value=${p} onChange=${e => setP(e.target.value)}/></label>
      ${er && html`<p className="er" role="alert" style=${{margin: 0}}>${er}</p>`}<button className="btn fill" type="submit" disabled=${busy} style=${{justifyContent: 'center'}}>${busy ? 'Signing in…' : 'Sign in'}</button>
      ${link('Forgot password?', 'forgot')}</form>
      <p className="cap" style=${{marginBottom: 0}}>First time on this PC? Username <b>admin</b>, password <b>evergreen</b>. Change it in Security.</p>`}
    ${mode === 'forgot' && html`${Title('Forgot password', 'Type your username. A 6-digit code is sent to the mobile number or e-mail the admin saved for you.')}
      <form className="fm" style=${{gridTemplateColumns: '1fr'}} onSubmit=${ask}><label>Username<input autoFocus autoComplete="username" value=${u} onChange=${e => setU(e.target.value)}/></label>
      ${er && html`<p className="er" role="alert" style=${{margin: 0}}>${er}</p>`}<button className="btn fill" type="submit" disabled=${busy} style=${{justifyContent: 'center'}}>${busy ? 'Sending…' : 'Send me a code'}</button>${link('Back to sign in', 'in')}</form>
      <p className="cap" style=${{marginBottom: 0}}>No mobile number or e-mail saved for you? Ask the admin to reset your password.</p>`}
    ${mode === 'reset' && html`${Title('Enter the code', info)}
      <form className="fm" style=${{gridTemplateColumns: '1fr'}} onSubmit=${reset}><label>6-digit code<input autoFocus inputMode="numeric" maxLength="6" autoComplete="one-time-code" value=${code} onChange=${e => setCode(e.target.value.replace(/\D/g, ''))}/></label>
      <label>New password (6 or more characters)<input type="password" autoComplete="new-password" value=${n1} onChange=${e => setN1(e.target.value)}/></label>
      <label>Type it again<input type="password" autoComplete="new-password" value=${n2} onChange=${e => setN2(e.target.value)}/></label>
      ${er && html`<p className="er" role="alert" style=${{margin: 0}}>${er}</p>`}<button className="btn fill" type="submit" disabled=${busy || code.length !== 6} style=${{justifyContent: 'center'}}>${busy ? 'Saving…' : 'Change password'}</button>
      ${link('Send a new code', 'forgot')}${link('Back to sign in', 'in')}</form>`}</section></div>`;
}
window.LoginScreen = LoginScreen;
})();
