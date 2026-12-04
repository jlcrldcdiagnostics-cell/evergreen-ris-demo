const root=document.getElementById('root');
class EB extends React.Component{constructor(p){super(p);this.state={e:null}}static getDerivedStateFromError(e){return{e}}render(){return this.state.e?h('div',{style:{padding:24,maxWidth:520,margin:'40px auto'}},h('h2',null,'Something went wrong'),h('p',null,'The page hit an unexpected error. Reload to try again. Your data is safe: it is saved by the program, not by this page.'),h('div',{style:{display:'flex',gap:10,flexWrap:'wrap'}},h('button',{className:'btn',onClick:()=>location.reload()},'Reload'))):this.props.children}}
// Other people or HL7 files may change data: reload the screens when somebody ELSE changed something (never while a window is open).
function Root(){const [k,setK]=useState(0),[lk,setLk]=useState(!window.ME);
useEffect(()=>{const f=()=>setLk(true);window.addEventListener('eg-locked',f);return()=>window.removeEventListener('eg-locked',f)},[]);
useEffect(()=>{if(lk)return;let last=null,stop=false;const t=setInterval(async()=>{if(stop)return;try{const r=await API.call('/api/rev');const by=String(r.rev).split(':')[1]||'';
const u=window.__unread||{};const ch=!u||u.notices!==r.unread.notices||u.messages!==r.unread.messages;window.__unread=r.unread;if(ch&&window.__rerender)window.__rerender();
if(last===null){last=r.rev;return}
if(r.rev!==last){last=r.rev;if(by!==window.CLIENT&&!KV.busy()&&!document.querySelector('.mdl')){await KV.reload();setK(x=>x+1)}}}catch(e){}},3000);return()=>{stop=true;clearInterval(t)}},[lk]);
if(lk)return h(window.LoginScreen,null);
return h(App,{key:k})}
if(R)ReactDOM.createRoot(root).render(h(EB,null,h(Root)));else root.textContent='Charts library failed to load.';
