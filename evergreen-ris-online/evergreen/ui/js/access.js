// Menu, permissions, sign-in. Runs after core.js. The admin decides per account which sections can be opened.
(function () {
  const {useState} = React;
  const ME = window.ME;
  const DEPT_PAGES = {Laboratory: 'LAB', 'X-ray': 'XRAY', Ultrasound: 'US', ECG: 'ECG', '2D Echo': 'ECHO'};
  window.DEPT_PAGES = DEPT_PAGES;
  const ALWAYS = ['Security', 'Log Out', 'Help', 'Widgets'];
  const has = (p) => !!ME && (ME.role === 'admin' || ME.perms.includes(p));
  const allowed = (nm) => {
    if (!ME) return nm === 'Log Out';
    if (ALWAYS.includes(nm)) return true;
    if (nm === 'Settings') return ME.role === 'admin';
    if (DEPT_PAGES[nm]) return has('dept:' + DEPT_PAGES[nm]);
    if (nm === 'Send Out') return has('dept:LAB') || has('Send Out');
    if (nm === 'Results') return ME.role === 'admin' || ME.perms.some(p => p.startsWith('dept:'));
    return has(nm);
  };
  window.CAN = {has, allowed, admin: !!ME && ME.role === 'admin', supplyAdmin: !!ME && ME.role === 'supply_admin', supplyOnly: !!ME && (ME.role === 'supply' || ME.role === 'supply_admin')};
  NAV.length = 0;
  if (window.RIS) NAV.push([null, [['home', 'Home'], ['inbox', 'Inbox']]],
    ['APPLICATIONS', [['steth', 'Doctor'], ['user', 'Patient'], ['calc', 'Appointment'], ['file', 'Report']]],
    ['RIS', [['card', 'Charging'], ['xray', 'X-ray'], ['wave', 'Ultrasound'], ['file', 'Results']]],
    ['OTHERS', [['card', 'Payment'], ['grid', 'Widgets'], ['pal', 'Appearance']]],
    ['SUPPORT', [['set', 'Settings'], ['shield', 'Security'], ['help', 'Help'], ['out', 'Log Out']]]);
  else NAV.push([null, [['home', 'Home'], ['inbox', 'Inbox']]],
    ['APPLICATIONS', [['steth', 'Doctor'], ['user', 'Patient'], ['bld', 'Departments'], ['calc', 'Appointment'], ['file', 'Report'], ['users', 'Human Resources']]],
    ['RIS / LAB', [['card', 'Charging'], ['flask', 'Laboratory'], ['send', 'Send Out'], ['xray', 'X-ray'], ['wave', 'Ultrasound'], ['heart', 'ECG'], ['heart', '2D Echo'], ['file', 'Results']]],
    ['OTHERS', [['card', 'Payment'], ['box', 'Supply Inventory'], ['grid', 'Widgets'], ['pal', 'Appearance']]],
    ['SUPPORT', [['set', 'Settings'], ['shield', 'Security'], ['help', 'Help'], ['out', 'Log Out']]]);
  window.__navFilter = (nav) => nav.map(([t, items]) => [t, items.filter(([, nm]) => allowed(nm))]).filter(([, items]) => items.length);
  const first = NAV.flatMap(g => g[1]).map(i => i[1]).find(nm => allowed(nm) && nm !== 'Log Out' && nm !== 'Help' && nm !== 'Widgets');
  if (ME && !allowed('Home')) window.__ACT = (window.__ACT && allowed(window.__ACT)) ? window.__ACT : (first || 'Security');
  if (ME && ME.must_change) window.__ACT = 'Security';
})();
