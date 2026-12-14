"""Archived mothership administration dashboard."""
MOTHERSHIP_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>小北无人机母座</title>
<style>
:root{color-scheme:dark;--bg:#07111c;--card:#101f2e;--line:#254157;--text:#e8f2fa;
--muted:#8ca8bd;--ok:#4bd49b;--warn:#ffc75a;--bad:#ff7188;--accent:#62b7ff}
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:radial-gradient(circle at top,#12304a,var(--bg) 48%);
font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--text)}
main{width:min(920px,calc(100% - 32px));margin:42px auto}.top{display:flex;align-items:end;
justify-content:space-between;gap:20px;margin-bottom:24px}h1{font-size:30px;margin:0}
p{color:var(--muted)}button{font:inherit;border:1px solid var(--line);border-radius:12px;
padding:11px 18px;background:#14283a;color:var(--text);cursor:pointer}button:disabled{opacity:.4;
cursor:not-allowed}button.primary{background:var(--accent);color:#03121f;border-color:var(--accent);
font-weight:700}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.card{background:color-mix(in srgb,var(--card) 92%,transparent);border:1px solid var(--line);
border-radius:18px;padding:18px}.label{font-size:12px;letter-spacing:.08em;text-transform:uppercase;
color:var(--muted)}.value{font-size:24px;font-weight:750;margin-top:6px}.ok{color:var(--ok)}
.warn{color:var(--warn)}.bad{color:var(--bad)}.actions{display:flex;gap:12px;margin-top:18px}
.message{margin-top:16px;min-height:24px;color:var(--warn)}.login{max-width:420px;margin:12vh auto}
input{width:100%;padding:12px 14px;border-radius:12px;border:1px solid var(--line);
background:#091725;color:var(--text);font:inherit}.hidden{display:none}
@media(max-width:680px){.grid{grid-template-columns:1fr 1fr}.top{align-items:start;flex-direction:column}}
</style>
</head>
<body><main>
<section id="login" class="card login hidden">
<h1>母座管理</h1><p>管理员密码只用于本页面，不会写入设备。</p>
<input id="password" type="password" autocomplete="current-password" placeholder="管理员密码">
<div class="actions"><button class="primary" id="loginButton">登录</button></div>
<div id="loginMessage" class="message"></div>
</section>
<section id="app" class="hidden">
<div class="top"><div><h1>小北无人机母座</h1><p id="updated">等待设备状态</p></div>
<button id="logoutButton">退出</button></div>
<div class="grid">
<div class="card"><div class="label">云端连接</div><div class="value" id="online">未知</div></div>
<div class="card"><div class="label">左门</div><div class="value" id="left">未知</div></div>
<div class="card"><div class="label">右门</div><div class="value" id="right">未知</div></div>
<div class="card"><div class="label">ESP-NOW</div><div class="value" id="espnow">未知</div></div>
<div class="card"><div class="label">起降任务</div><div class="value" id="mission">未知</div></div>
<div class="card"><div class="label">故障 / 急停</div><div class="value" id="fault">未知</div></div>
</div>
<div class="actions"><button class="primary" id="openButton">开盖</button>
<button id="closeButton">长按 3 秒关盖</button></div>
<div id="message" class="message"></div>
</section>
</main>
<script>
let csrf="";let poll=null;let closeTimer=null;
const $=id=>document.getElementById(id);
function setText(id,text,tone=""){const el=$(id);el.textContent=text;el.className="value "+tone}
async function request(path,options={}){const response=await fetch(path,{credentials:"same-origin",...options});
if(response.status===401){showLogin();throw new Error("unauthorized")}const data=await response.json().catch(()=>({}));
if(!response.ok)throw new Error(data.detail||data.code||"请求失败");return data}
function showLogin(){$("login").classList.remove("hidden");$("app").classList.add("hidden");if(poll)clearInterval(poll)}
function showApp(){$("login").classList.add("hidden");$("app").classList.remove("hidden");
if(!poll)poll=setInterval(refresh,1000)}
function tone(value){if(["open","armed","true"].includes(value))return "ok";if(["fault","false"].includes(value))return "bad";return "warn"}
async function refresh(){try{const data=await request("/v1/mothership/status");csrf=data.csrf_token;showApp();
setText("online",data.online?"在线":"离线",data.online?"ok":"bad");
setText("left",data.left,tone(data.left));setText("right",data.right,tone(data.right));
setText("espnow",data.espnow_online?"已连接":"未连接",data.espnow_online?"ok":"warn");
setText("mission",data.mission,"warn");
setText("fault",data.emergency?"急停":data.fault||"正常",data.emergency||data.fault?"bad":"ok");
$("updated").textContent=data.last_seen?`最后通信 ${new Date(data.last_seen).toLocaleString()}`:"等待设备状态";
const locked=["takeoff_request","opening","ready","armed","landing","closing"].includes(data.mission);
$("openButton").disabled=!data.online||locked;$("closeButton").disabled=!data.online||locked;
}catch(error){if(error.message!=="unauthorized")$("message").textContent=error.message}}
async function login(){try{const data=await request("/mothership/login",{method:"POST",
headers:{"Content-Type":"application/json"},body:JSON.stringify({password:$("password").value})});
csrf=data.csrf_token;$("loginMessage").textContent="";refresh()}catch(error){$("loginMessage").textContent=error.message}}
async function command(action){try{$("message").textContent="命令发送中…";
const data=await request("/v1/mothership/command",{method:"POST",
headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},body:JSON.stringify({action})});
$("message").textContent=`已发送 ${data.command_id}`;refresh()}catch(error){$("message").textContent=error.message}}
$("loginButton").onclick=login;$("password").onkeydown=e=>{if(e.key==="Enter")login()};
$("openButton").onclick=()=>command("open");
$("closeButton").addEventListener("pointerdown",()=>{closeTimer=setTimeout(()=>command("close"),3000)});
["pointerup","pointerleave","pointercancel"].forEach(name=>$("closeButton").addEventListener(name,
()=>{if(closeTimer)clearTimeout(closeTimer)}));
$("logoutButton").onclick=async()=>{await fetch("/mothership/logout",{method:"POST",credentials:"same-origin",
headers:{"X-CSRF-Token":csrf}});showLogin()};
refresh();
</script></body></html>"""
