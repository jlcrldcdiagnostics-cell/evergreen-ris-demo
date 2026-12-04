// My profile (click the round picture in the top bar): name, birthday, mobile, e-mail, photo.  Birthday greetings.
(function () {
const {useState} = React;
const {Fld, AModal} = window.UI;
const dmWith = u => 'dm:' + Math.min(window.ME.id, u.id) + '-' + Math.max(window.ME.id, u.id);
window.__greetText = n => 'Happy birthday, ' + String(n || '').split(' ')[0] + '! \uD83C\uDF82 Wishing you a wonderful day from all of us.';
window.__greet = async u => { await API.call('/api/chat/send', {channel: dmWith(u), text: window.__greetText(u.name)}); };

function ProfileModal({onClose}) {
  const me = window.ME || {}, notify = window.__notify || (() => {});
  const [f, setF] = useState({name: me.name || '', birthday: me.birthday || '', phone: me.phone || '', email: me.email || '', position: me.position || '', license: me.license || ''}), [photo, setPhoto] = useState(me.photo ? '/asset/' + me.photo : '');
  const s = k => v => setF({...f, [k]: v});
  const save = async () => {
    let pid = me.photo || '';
    if (photo && photo.startsWith('data:')) pid = (await API.call('/api/asset', {data: photo})).id; else if (!photo) pid = '';
    const r = await API.call('/api/me/profile', {...f, photo: pid});
    Object.assign(window.ME, r); notify('Profile saved.'); onClose(); if (window.__rerender) window.__rerender();
  };
  return html`<${AModal} title="My profile" wide=${true} onClose=${onClose} onSave=${save}>
    <div className="full" style=${{display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap'}}><${PhotoField} value=${photo} onChange=${setPhoto}/>
      <div><b>${me.username}</b><div className="cap">${me.role === 'admin' ? 'Admin' : me.role === 'supply_admin' ? 'Admin supply' : me.role === 'supply' ? 'Supply' : 'Staff'} · ${(me.branch || {}).name || ''}</div></div></div>
    <${Fld} l="Full name" v=${f.name} on=${s('name')}/><${Fld} l="Birthday (your team is told to greet you)" t="date" v=${f.birthday} on=${s('birthday')} max=${new Date().toISOString().slice(0, 10)}/>
    <${Fld} l="Mobile number (for Forgot password)" t="tel" v=${f.phone} on=${s('phone')} ph="09171234567"/><${Fld} l="E-mail (for Forgot password)" t="email" v=${f.email} on=${s('email')}/>
    <${Fld} l="Position" v=${f.position} on=${s('position')} ph="Medical Technologist"/><${Fld} l="License no." v=${f.license} on=${s('license')}/>
    <div className="full"><button className="btn" type="button" onClick=${() => { onClose(); if (window.__go) window.__go('Security'); }}>Change password / e-signature…</button></div><//>`;
}
window.__profile = () => {
  const host = document.createElement('div'); document.body.appendChild(host); const root = ReactDOM.createRoot(host);
  const close = () => { setTimeout(() => { root.unmount(); host.remove(); }, 0); };
  root.render(html`<${ProfileModal} onClose=${close}/>`);
};
})();
