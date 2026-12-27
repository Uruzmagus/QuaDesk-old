# -*- coding: utf-8 -*-
"""Страница пульта для телефона."""

PAGE = r"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="theme-color" content="#0d1117">
<link rel="icon" href="data:,"><title>QuaDesk</title><style>
[hidden]{display:none!important}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;height:100%;overflow:hidden;background:#070a0e;color:#e6edf3;font:15px system-ui,sans-serif;
touch-action:none;overscroll-behavior:none;-webkit-user-select:none;user-select:none}
body{display:flex;flex-direction:column;height:100dvh;padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)}
#top{display:flex;gap:8px;align-items:center;padding:6px 10px;background:#161b22;min-height:40px}
#dot{width:10px;height:10px;border-radius:50%;background:#f85149;flex:none}#dot.on{background:#3fb950}
#name{font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1}
#info{color:#8b949e;font-size:12px;white-space:nowrap}
#stage{flex:1;position:relative;overflow:hidden;min-height:0}
canvas{position:absolute;left:0;top:0;transform-origin:0 0}
#cur{position:absolute;width:14px;height:20px;pointer-events:none;display:none}
#msg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;padding:24px;color:#8b949e;pointer-events:none}
#bar{display:flex;gap:6px;overflow-x:auto;padding:8px;background:#161b22;touch-action:pan-x;scrollbar-width:none}
#bar::-webkit-scrollbar{display:none}
button,select{flex:none;min-height:42px;min-width:44px;padding:0 13px;border:1px solid #30363d;border-radius:9px;background:#21262d;color:#e6edf3;font:600 14px system-ui}
button:active,button.on{background:#1f6feb;border-color:#388bfd}
#kb{position:absolute;left:0;bottom:0;width:1px;height:1px;opacity:0;font-size:16px;border:0;padding:0}
#login{position:absolute;inset:0;display:flex;flex-direction:column;gap:12px;align-items:center;justify-content:center;background:#070a0e;padding:24px;touch-action:auto}
#login input[type=password]{width:min(320px,90%);min-height:46px;padding:0 12px;border:1px solid #30363d;border-radius:9px;background:#0d1117;color:#e6edf3;font-size:16px;user-select:text;-webkit-user-select:text}
</style></head><body>
<div id="top"><span id="dot"></span><span id="name"></span><span id="info"></span></div>
<div id="stage"><canvas id="c"></canvas>
<svg id="cur" viewBox="0 0 14 23"><path d="M0 0v18l4-4 5 8 3-1-5-8h6z" fill="#fff" stroke="#000"/></svg>
<div id="msg">Подключение…</div><textarea id="kb" autocapitalize="off" autocorrect="off" autocomplete="off" spellcheck="false" aria-label="Ввод текста"></textarea>
<form id="login" hidden><b id="ltext">Введите пароль этого компьютера</b><input id="pw" type="password" autocomplete="current-password" aria-label="Пароль">
<label><input id="keep" type="checkbox"> Запомнить на этом телефоне</label><button>Войти</button></form></div>
<div id="bar">
<button id="bkb" aria-label="Клавиатура">⌨</button><button id="bdrag">Тянуть</button><button id="bright">Правая</button>
<button data-k="escape">Esc</button><button data-k="enter">Enter</button><button data-k="tab">Tab</button>
<button data-c="win">Win</button><button data-c="win,d">Стол</button><button data-c="alt,tab">Alt+Tab</button>
<button data-c="ctrl,c">Копир.</button><button data-c="ctrl,v">Встав.</button><button data-c="ctrl,z">Отмена</button>
<button data-k="up">↑</button><button data-k="down">↓</button><button data-k="left">←</button><button data-k="right">→</button>
<button data-c="alt,f4">Alt+F4</button><button data-c="ctrl,shift,escape">Диспетчер</button><button data-c="ctrl,alt,delete">C+A+Del</button>
<select id="mon" aria-label="Монитор" hidden></select>
<select id="q" aria-label="Качество"><option value="12,55,960">Эконом</option><option value="20,70,1280" selected>Обычное</option><option value="20,82,1920">Чёткое</option></select>
</div><script>
"use strict";
// Язык телефона: русский или английский
const EN={"Подключение…":"Connecting…","Ввод текста":"Text input","Введите пароль этого компьютера":"Enter this computer’s password","Пароль":"Password","Запомнить на этом телефоне":"Remember on this phone","Войти":"Sign in","Клавиатура":"Keyboard","Тянуть":"Drag","Правая":"Right","Стол":"Desktop","Копир.":"Copy","Встав.":"Paste","Отмена":"Undo","Диспетчер":"Tasks","Монитор":"Monitor","Качество":"Quality","Эконом":"Low","Обычное":"Normal","Чёткое":"Sharp","Слишком много неверных паролей. Повторите через 10 минут":"Too many wrong passwords. Try again in 10 minutes","На этом компьютере ещё не задан пароль":"No password is set on this computer yet","Неверный пароль":"Wrong password","Нет связи, переподключаюсь…":"No connection, reconnecting…","Экран":"Screen","к/с":"fps"};
const T=/^(ru|be)/i.test(navigator.language)?s=>s:s=>EN[s]||s;
document.documentElement.lang=T("Экран")==="Экран"?"ru":"en";
{const w=document.createTreeWalker(document.body,4),l=[];while(w.nextNode())l.push(w.currentNode);
l.forEach(n=>{const s=n.data.trim();if(EN[s]&&n.parentNode.tagName!=="SCRIPT")n.data=n.data.replace(s,T(s))});
document.querySelectorAll("[aria-label]").forEach(e=>e.setAttribute("aria-label",T(e.getAttribute("aria-label"))))}
const HOST={{HOST}},$=i=>document.getElementById(i),c=$("c"),g=c.getContext("2d"),st=$("stage"),kb=$("kb"),cur=$("cur");
$("name").textContent=HOST;document.title=HOST+" — QuaDesk";
let ws,rw=1920,rh=1080,sw=0,sh=0,z=1,px=0,py=0,base=1,cx=-1,cy=-1,right=false,drag=false,frames=0,mons=1,chain=Promise.resolve();
const dec=new TextDecoder();
function tx(o){if(ws&&ws.readyState===1)ws.send(JSON.stringify(o))}
function quality(){const[a,b,d]=$("q").value.split(",").map(Number);return{fps:a,quality:b,max_width:d,monitor_index:+$("mon").value||1}}
function connect(){
  ws=new WebSocket("ws://"+location.host+"/ws");ws.binaryType="arraybuffer";
  ws.onopen=()=>{tx({type:"ping"})};
  ws.onmessage=e=>{const v=new DataView(e.data),n=v.getUint32(0),h=JSON.parse(dec.decode(new Uint8Array(e.data,8,n)));
    if(h.type==="pong"){if(!h.auth)start();else{const p=pass||localStorage.getItem("qd_pass");if(p){pass=p;tx({type:"auth_plain",password:p})}else ask(T("Введите пароль этого компьютера"))}}
    else if(h.type==="auth_ok"){if($("keep").checked)localStorage.setItem("qd_pass",pass);start()}
    else if(h.type==="auth_fail"){pass="";localStorage.removeItem("qd_pass");ask(h.reason==="blocked"?T("Слишком много неверных паролей. Повторите через 10 минут"):h.reason==="unset"?T("На этом компьютере ещё не задан пароль"):T("Неверный пароль"))}
    else if(h.type==="frame"){const b=new Blob([new Uint8Array(e.data,8+n)],{type:"image/jpeg"});chain=chain.then(()=>draw(h,b)).catch(()=>tx({type:"request_keyframe"}))}
    else if(h.type==="cursor"){cx=h.x;cy=h.y;place()}
    else if(h.type==="error"){note(h.message)}};
  ws.onclose=()=>{$("dot").classList.remove("on");$("msg").textContent=T("Нет связи, переподключаюсь…");$("msg").hidden=false;setTimeout(connect,1500)};
}
let pass="",asking=false;
function start(){asking=false;$("login").hidden=true;$("dot").classList.add("on");tx({type:"start_stream",client_cursor:true,...quality()})}
function ask(t){asking=true;$("ltext").textContent=t;$("login").hidden=false;$("pw").value="";$("pw").focus()}
$("login").onsubmit=e=>{e.preventDefault();pass=$("pw").value;if(!pass)return;if(ws.readyState===1)tx({type:"auth_plain",password:pass})};
["touchstart","touchmove","touchend","mousedown","mouseup","mousemove","wheel"].forEach(n=>$("login").addEventListener(n,e=>e.stopPropagation()));
function pic(b){if(window.createImageBitmap)return createImageBitmap(b);
  return new Promise((ok,no)=>{const i=new Image,u=URL.createObjectURL(b);i.onload=()=>{URL.revokeObjectURL(u);ok(i)};i.onerror=no;i.src=u})}
async function draw(h,b){
  try{const i=await pic(b);
    if(sw!==h.scaled_w||sh!==h.scaled_h){c.width=sw=h.scaled_w;c.height=sh=h.scaled_h;rw=h.width;rh=h.height;fit()}
    g.drawImage(i,h.px||0,h.py||0);if(i.close)i.close();frames++;$("msg").hidden=true;
    if(h.monitors_count!==mons){mons=h.monitors_count;const m=$("mon");m.innerHTML="";for(let k=1;k<=mons;k++)m.add(new Option(T("Экран")+" "+k,k));m.hidden=mons<2}
  }finally{tx({type:"frame_ack",seq:h.seq})}}
function fit(){base=Math.min(st.clientWidth/sw,st.clientHeight/sh)||1;place()}
function place(){if(!sw)return;const s=base*z,w=sw*s,h=sh*s,W=st.clientWidth,H=st.clientHeight;
  px=w<=W?(W-w)/2:Math.min(0,Math.max(W-w,px));py=h<=H?(H-h)/2:Math.min(0,Math.max(H-h,py));
  c.style.transform=`translate(${px}px,${py}px) scale(${s})`;
  cur.style.display=cx<0?"none":"block";cur.style.transform=`translate(${px+cx*w/rw}px,${py+cy*h/rh}px)`}
function pos(x,y){const r=st.getBoundingClientRect(),s=base*z;
  return{x:Math.round(Math.max(0,Math.min(rw-1,(x-r.left-px)/(sw*s)*rw))),y:Math.round(Math.max(0,Math.min(rh-1,(y-r.top-py)/(sh*s)*rh)))}}
const mouse=(action,p,o)=>tx({type:"mouse",action,...p,...o});
function click(p,button){mouse("down",p,{button});mouse("up",p,{button})}
let noteT;function note(t){$("info").textContent=t;clearTimeout(noteT);noteT=setTimeout(()=>$("info").textContent="",5000)}
// Жесты: касание - клик, долгое касание - правая кнопка, два пальца - прокрутка и масштаб
let t0=null,two=null,hold=0,moved=false,held=false;
function mid(t){return{x:(t[0].clientX+t[1].clientX)/2,y:(t[0].clientY+t[1].clientY)/2,d:Math.hypot(t[0].clientX-t[1].clientX,t[0].clientY-t[1].clientY)}}
st.addEventListener("touchstart",e=>{e.preventDefault();clearTimeout(hold);
  if(e.touches.length===1){const t=e.touches[0];t0={x:t.clientX,y:t.clientY,px,py};moved=held=false;two=null;
    if(drag){mouse("down",pos(t.clientX,t.clientY),{button:"left"});held=true}
    else hold=setTimeout(()=>{if(!moved&&t0){held=true;if(navigator.vibrate)navigator.vibrate(25);click(pos(t0.x,t0.y),"right")}},550)}
  else if(e.touches.length===2){if(drag&&held)mouse("up",pos(t0.x,t0.y),{button:"left"});two={...mid(e.touches),z,mode:""};moved=true}},{passive:false});
st.addEventListener("touchmove",e=>{e.preventDefault();
  if(two&&e.touches.length===2){const m=mid(e.touches);
    if(!two.mode){if(Math.abs(m.d-two.d)>28)two.mode="zoom";else if(Math.hypot(m.x-two.x,m.y-two.y)>12)two.mode="scroll";else return}
    if(two.mode==="zoom"){const r=st.getBoundingClientRect(),n=Math.max(1,Math.min(8,two.z*m.d/two.d)),k=n/z,x=m.x-r.left,y=m.y-r.top;px=x-(x-px)*k;py=y-(y-py)*k;z=n;place()}
    else{const dy=m.y-two.y,dx=m.x-two.x;if(Math.abs(dy)>6||Math.abs(dx)>6){mouse("wheel",pos(m.x,m.y),{delta:Math.round(dy*4),hdelta:Math.round(-dx*4)});two.x=m.x;two.y=m.y}}}
  else if(t0&&e.touches.length===1&&!two){const t=e.touches[0],dx=t.clientX-t0.x,dy=t.clientY-t0.y;if(!moved&&Math.hypot(dx,dy)<9)return;
    moved=true;clearTimeout(hold);if(drag)mouse("move",pos(t.clientX,t.clientY));
    else if(z>1.01&&!held){px=t0.px+dx;py=t0.py+dy;place()}else if(!held)mouse("move",pos(t.clientX,t.clientY))}},{passive:false});
st.addEventListener("touchend",e=>{e.preventDefault();clearTimeout(hold);if(e.touches.length)return;const t=e.changedTouches[0];
  if(drag&&held&&!two)mouse("up",pos(t.clientX,t.clientY),{button:"left"});
  else if(t0&&!moved&&!held){click(pos(t0.x,t0.y),right?"right":"left");if(right){right=false;$("bright").classList.remove("on")}}
  t0=two=null},{passive:false});
st.addEventListener("touchcancel",()=>{clearTimeout(hold);if(drag&&held&&t0)mouse("up",pos(t0.x,t0.y),{button:"left"});t0=two=null});
// Мышь, если страницу открыли на компьютере
const B=["left","middle","right"];
st.addEventListener("mousedown",e=>{e.preventDefault();mouse("down",pos(e.clientX,e.clientY),{button:B[e.button]||"left"})});
st.addEventListener("mouseup",e=>mouse("up",pos(e.clientX,e.clientY),{button:B[e.button]||"left"}));
let mv=0;st.addEventListener("mousemove",e=>{const n=performance.now();if(n-mv>16){mv=n;mouse("move",pos(e.clientX,e.clientY))}});
st.addEventListener("wheel",e=>{e.preventDefault();mouse("wheel",pos(e.clientX,e.clientY),{delta:e.deltaY<0?120:-120})},{passive:false});
st.addEventListener("contextmenu",e=>e.preventDefault());
// Клавиатура: сравниваем поле до и после, поэтому подсказки и автозамена телефона не мешают
let old="";function reset(){kb.value=old="  "}
$("bkb").onclick=()=>{if(document.activeElement===kb)kb.blur();else{reset();kb.focus()}};
kb.onfocus=()=>$("bkb").classList.add("on");kb.onblur=()=>$("bkb").classList.remove("on");
kb.addEventListener("input",e=>{const v=kb.value;let i=0;while(i<v.length&&i<old.length&&v[i]===old[i])i++;
  for(let k=i;k<old.length;k++)tx({type:"key",key:"backspace"});
  v.slice(i).split(/(\n)/).forEach(s=>{if(s==="\n")tx({type:"key",key:"enter"});else if(s)tx({type:"key",text:s})});
  old=v;if(!e.isComposing&&(v.length>60||v.length<2||v.includes("\n")))reset()});
const KEYS={Escape:"escape",Tab:"tab",ArrowUp:"up",ArrowDown:"down",ArrowLeft:"left",ArrowRight:"right",Delete:"delete",Home:"home",End:"end",PageUp:"pageup",PageDown:"pagedown"};
kb.addEventListener("keydown",e=>{if(KEYS[e.key]){e.preventDefault();tx({type:"key",key:KEYS[e.key]})}});
document.querySelectorAll("[data-k]").forEach(b=>b.onclick=()=>tx({type:"key",key:b.dataset.k}));
document.querySelectorAll("[data-c]").forEach(b=>b.onclick=()=>tx({type:"key",combo:b.dataset.c.split(",")}));
document.querySelectorAll("#bar button").forEach(b=>b.addEventListener("mousedown",e=>e.preventDefault()));
$("bright").onclick=e=>{right=!right;e.target.classList.toggle("on",right)};
$("bdrag").onclick=e=>{drag=!drag;e.target.classList.toggle("on",drag)};
$("q").onchange=$("mon").onchange=()=>tx({type:"update_stream",...quality()});
addEventListener("resize",()=>sw&&fit());
setInterval(()=>{$("info").textContent.match(/(к\/с|fps)$|^$/)&&($("info").textContent=frames?frames+" "+T("к/с"):"");frames=0;if(!asking)tx({type:"hb"})},1000);
connect();
</script></body></html>
"""
