"""Web UI for LanX v3."""

WEB_UI = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LanX - Connected File Sharing</title>
<style>
  :root {
    --bg:#0d1117; --panel:#161b22; --panel2:#1c2128; --line:#30363d;
    --text:#e6edf3; --muted:#8b949e; --accent:#2f81f7; --ok:#3fb950;
    --danger:#f85149; --warn:#d29922;
  }
  body.light {
    --bg:#f6f8fa; --panel:#fff; --panel2:#f6f8fa; --line:#d0d7de;
    --text:#1f2328; --muted:#656d76; --accent:#0969da; --ok:#1a7f37;
    --danger:#cf222e; --warn:#9a6700;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--text);
    font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
  header{padding:16px 24px;border-bottom:1px solid var(--line);
    display:flex;align-items:center;gap:16px;flex-wrap:wrap}
  .logo{font-size:22px;font-weight:800;letter-spacing:-.5px}
  .logo span{color:var(--accent)}
  .tagline{color:var(--muted);font-size:12px}
  .who{margin-left:auto;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
  .chip{background:var(--panel2);border:1px solid var(--line);border-radius:999px;
    padding:4px 10px;font-size:12px;color:var(--muted)}
  .chip b{color:var(--text)}
  main{max-width:1200px;margin:0 auto;padding:22px 20px 70px;
    display:grid;grid-template-columns:1fr 1fr;gap:18px}
  .panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:18px}
  .panel.full{grid-column:1/-1}
  h2{margin:0;font-size:15px;display:flex;align-items:center;gap:8px}
  h2 .count{font-size:11px;color:var(--muted);font-weight:400}
  .hint{color:var(--muted);font-size:12px;margin:2px 0 14px}
  .row{display:flex;align-items:center;gap:10px;padding:9px 0;border-bottom:1px solid var(--line)}
  .row:last-child{border-bottom:0}
  .row .info{flex:1;min-width:0}
  .row .info b{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .row .info small{color:var(--muted)}
  .dot{width:9px;height:9px;border-radius:50%;background:var(--ok);flex:none}
  .dot.off{background:var(--muted)}
  button{background:var(--accent);color:#fff;border:0;border-radius:6px;
    padding:7px 11px;font-weight:600;cursor:pointer;font-size:12px;white-space:nowrap}
  button:hover{filter:brightness(1.12)}
  button:disabled{background:var(--line);color:var(--muted);cursor:not-allowed}
  button.ghost{background:transparent;border:1px solid var(--line);color:var(--text)}
  button.tiny{padding:3px 8px;background:transparent;border:1px solid var(--line);color:var(--muted)}
  button.ok{background:var(--ok)}
  button.danger{background:var(--danger)}
  input,select{background:var(--panel2);border:1px solid var(--line);color:var(--text);
    border-radius:6px;padding:6px 9px;font-size:12px}
  .drop{border:2px dashed var(--line);border-radius:8px;padding:20px;text-align:center;
    color:var(--muted);cursor:pointer;transition:.15s}
  .drop:hover,.drop.drag{border-color:var(--accent);background:rgba(47,129,247,.1);color:var(--text)}
  .actions{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}
  .bar{height:5px;background:var(--panel2);border:1px solid var(--line);
    border-radius:4px;overflow:hidden;margin-top:5px}
  .bar>i{display:block;height:100%;background:var(--accent);width:0;transition:width .25s}
  .bar.done>i{background:var(--ok)}
  .badge{font-size:10px;border-radius:4px;padding:1px 6px;border:1px solid var(--line)}
  .badge.public{color:var(--ok);border-color:var(--ok)}
  .badge.selected{color:var(--warn);border-color:var(--warn)}
  .badge.private{color:var(--muted)}
  .users{display:flex;flex-wrap:wrap;gap:6px;margin:7px 0 3px}
  .users label{font-size:11px;color:var(--muted);border:1px solid var(--line);
    border-radius:999px;padding:3px 8px;cursor:pointer}
  .empty{color:var(--muted);text-align:center;padding:16px 0;font-size:13px}
  .toast{position:fixed;bottom:18px;right:18px;background:var(--panel2);
    border:1px solid var(--line);border-radius:8px;padding:10px 14px;
    box-shadow:0 8px 24px #0007;display:none;z-index:20;max-width:340px}
  .modal{position:fixed;inset:0;background:#000a;display:none;align-items:center;
    justify-content:center;z-index:30;padding:20px}
  .modal .box{background:var(--panel);border:1px solid var(--line);border-radius:12px;
    padding:22px;max-width:420px;text-align:center;width:100%}
  .modal .box.left{text-align:left;max-width:480px}
  .modal img,.modal svg{width:230px;height:230px;display:block;margin:0 auto 12px;border-radius:6px;image-rendering:pixelated}
  .field{margin:10px 0}
  .field label{display:block;font-size:12px;color:var(--muted);margin-bottom:4px}
  .field .rowline{display:flex;gap:8px;align-items:center}
  .field input{width:100%;flex:1}
  .pathbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:12px;
    padding:8px 10px;background:var(--panel2);border:1px solid var(--line);border-radius:8px;font-size:12px}
  .pathbar code{flex:1;min-width:140px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--text)}
  .dirlist{max-height:220px;overflow:auto;background:var(--panel2);border:1px solid var(--line);border-radius:8px;margin:8px 0}
  .diritem{display:flex;align-items:center;gap:8px;padding:7px 10px;border-bottom:1px solid var(--line);cursor:pointer;font-size:13px}
  .diritem:last-child{border-bottom:0}
  .diritem:hover{background:rgba(47,129,247,.12)}
  .chips{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0}
  .link{font-size:11px;color:var(--muted);word-break:break-all;background:var(--panel2);
    border:1px solid var(--line);border-radius:6px;padding:8px;margin:10px 0}
  .setting{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:8px}
  .chatlog{max-height:180px;overflow:auto;background:var(--panel2);
    border:1px solid var(--line);border-radius:8px;padding:10px}
  .msg{padding:3px 0;font-size:13px}
  .msg .tag{color:var(--accent);font-weight:600}
  .msg.mine .tag{color:var(--ok)}
  .chatbar{display:flex;gap:8px;margin-top:8px}
  .chatbar input{flex:1}
  @media(max-width:760px){main{grid-template-columns:1fr}.who{margin-left:0}}
</style>
</head>
<body>
<header>
  <div><div class="logo">Lan<span>X</span> <small style="font-size:11px;color:var(--muted)">v3</small></div>
    <div class="tagline">Your connected network, your files</div></div>
  <div class="who">
    <span class="chip" id="meinfo">connecting...</span>
    <button class="ghost" id="qrbtn">QR connect</button>
    <button class="ghost" id="theme">Theme</button>
  </div>
</header>
<main>
  <section class="panel">
    <h2>Connections <span class="count" id="netcount"></span></h2>
    <p class="hint">Nearby devices appear here. Send a connect request; either side can accept.</p>
    <div id="nearby"><div class="empty">Looking for devices...</div></div>
    <h2 style="margin-top:18px">Network members</h2>
    <p class="hint">Connected devices share public files with everyone in the network.</p>
    <div id="network"><div class="empty">No connections yet</div></div>
  </section>

  <section class="panel">
    <h2>My library <span class="count" id="mycount"></span></h2>
    <p class="hint">Uploaded files are private until you make them public or share with selected users.</p>
    <div class="drop" id="drop">Drop files here or click to upload</div>
    <div class="actions">
      <button class="ghost" id="pickfiles">Choose files</button>
      <button class="ghost" id="pickfolder">Choose folder</button>
    </div>
    <input type="file" id="fileinput" multiple hidden>
    <input type="file" id="folderinput" webkitdirectory directory multiple hidden>
    <div id="myfiles" style="margin-top:8px"><div class="empty">No files yet</div></div>
  </section>

  <section class="panel full">
    <h2>Network files <span class="count" id="netfilecount"></span></h2>
    <p class="hint">Files others shared with you. Nothing is saved until you press Download and choose a path.</p>
    <div class="pathbar">
      <span style="color:var(--muted)">Default save folder:</span>
      <code id="savepath">...</code>
      <button class="tiny" id="pickdldir">Choose folder</button>
    </div>
    <div id="netfiles"><div class="empty">No files available yet</div></div>
  </section>

  <section class="panel">
    <h2>Downloads</h2>
    <p class="hint">Saved on this device. Share any download into your library to pass it on.</p>
    <div id="downloads"><div class="empty">Nothing downloaded yet</div></div>
  </section>

  <section class="panel">
    <h2>Chat</h2>
    <p class="hint">Messages to everyone in the connected network.</p>
    <div class="chatlog" id="chatlog"><div class="empty">No messages yet</div></div>
    <div class="chatbar">
      <input id="chattext" placeholder="Type a message..." maxlength="500">
      <button id="chatsend">Send</button>
    </div>
  </section>

  <section class="panel full">
    <h2>Settings</h2>
    <p class="hint">All devices in one network must use the same passcode.</p>
    <div class="setting">
      <label>Device name</label><input id="myname" maxlength="60">
      <button class="ghost" id="savename">Save</button>
    </div>
    <div class="setting">
      <label>Passcode</label><input id="passcode" maxlength="128">
      <button class="ghost" id="savepass">Save passcode</button>
    </div>
    <div class="setting">
      <label>Download folder</label><input id="dldir" style="min-width:240px;flex:1;max-width:460px">
      <button class="ghost" id="browsedldir">Browse</button>
      <button class="ghost" id="savedldir">Save folder</button>
    </div>
  </section>
</main>

<div class="toast" id="toast"></div>
<div class="modal" id="qrmodal">
  <div class="box">
    <h2>Connect a phone</h2>
    <p class="hint">Scan this with your phone camera. It opens LanX and connects automatically.</p>
    <div id="qrwrap"></div>
    <div class="link" id="qrlink">Generating...</div>
    <div class="actions" style="justify-content:center">
      <button class="ghost" id="qrcopy">Copy link</button>
      <button class="ghost" id="qrclose">Close</button>
    </div>
  </div>
</div>

<div class="modal" id="dlmodal">
  <div class="box left">
    <h2>Save file</h2>
    <p class="hint" id="dlfileinfo" style="margin-bottom:10px"></p>
    <div class="field">
      <label>Save to folder</label>
      <div class="rowline">
        <input id="dlfolder" placeholder="/path/to/folder">
        <button class="ghost" id="dlbrowse">Browse</button>
      </div>
    </div>
    <div class="field">
      <label>File name</label>
      <input id="dlfilename">
    </div>
    <div class="actions" style="margin-top:14px">
      <button id="dlconfirm">Save to path</button>
      <button class="ghost" id="dlbrowser">Download in browser</button>
      <button class="ghost" id="dlcancel">Cancel</button>
    </div>
  </div>
</div>

<div class="modal" id="dirmodal">
  <div class="box left">
    <h2>Choose folder</h2>
    <div class="chips" id="dirshortcuts"></div>
    <div class="pathbar" style="margin:6px 0">
      <button class="tiny" id="dirup">Up</button>
      <code id="dircurrent"></code>
    </div>
    <div class="dirlist" id="dirlist"></div>
    <div class="field">
      <div class="rowline">
        <input id="newdirname" placeholder="New folder name...">
        <button class="ghost" id="newdirbtn">Create</button>
      </div>
    </div>
    <div class="actions" style="margin-top:12px">
      <button id="dirselect">Use this folder</button>
      <button class="ghost" id="dircancel">Cancel</button>
    </div>
  </div>
</div>

<script>
const $ = id => document.getElementById(id);
let S = null, nameEdited = false, passEdited = false, dirEdited = false, qrUrl = '';
let selectedUsers = {}, lastDlKey = '', lastChatKey = '', firstPoll = true;
let cache = {}, pendingDlId = '', dirBrowserPath = '', dirBrowserCb = null;

function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,c=>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function fmt(n){if(!n)return '0 B';const u=['B','KB','MB','GB','TB'];let i=0,x=n;
  while(x>=1024&&i<4){x/=1024;i++;}return (i===0?Math.round(x):x.toFixed(1))+' '+u[i];}
function toast(m){const t=$('toast');t.textContent=m;t.style.display='block';
  clearTimeout(t._timer);t._timer=setTimeout(()=>t.style.display='none',2800);}
async function api(path, body){
  const opt = body===undefined ? {} : {method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body)};
  const r = await fetch(path,opt);
  return r.json().catch(()=>({}));
}
function changed(key, val){
  const s = JSON.stringify(val);
  if(cache[key] === s) return false;
  cache[key] = s;
  return true;
}
if(localStorage.getItem('lanx-theme')==='light') document.body.classList.add('light');
$('theme').onclick=()=>{const on=document.body.classList.toggle('light');
  localStorage.setItem('lanx-theme',on?'light':'dark');};

// QR deep link: connect this browser as a phone client, then clean the URL.
const params = new URLSearchParams(location.search);
if(params.has('connect') && params.has('token')){
  api('/api/qr-connect',{device:params.get('connect'),token:params.get('token'),
    name:params.get('name')||'Phone'}).then(r=>{
    if(r.ok) toast('Connected to '+(params.get('name')||'device'));
    else toast(r.error||'Could not connect');
    history.replaceState({},'',location.pathname);
    poll();
  });
}

async function poll(){
  try{
    S = await api('/api/state');
    const dl0 = S.downloads[0];
    const dlKey = dl0 ? (dl0.path||dl0.name)+'|'+dl0.time : '';
    const chLast = S.chat[S.chat.length-1];
    const chatKey = chLast ? chLast.from+'|'+chLast.time+'|'+chLast.text : '';
    if(!firstPoll){
      if(dlKey && dlKey !== lastDlKey) toast('Download complete: '+dl0.name);
      if(chatKey && chatKey !== lastChatKey && chLast && !chLast.mine)
        toast('Message from '+chLast.from);
    }
    lastDlKey = dlKey; lastChatKey = chatKey; firstPoll = false;
    render();
  }catch(e){}
}
setInterval(poll,500);

function render(){
  if(!S) return;
  if(!nameEdited && $('myname').value!==S.settings.name) $('myname').value=S.settings.name;
  if(!passEdited && $('passcode').value!==S.settings.passcode) $('passcode').value=S.settings.passcode;
  if(!dirEdited && $('dldir').value!==S.settings.downloads_dir) $('dldir').value=S.settings.downloads_dir;
  $('savepath').textContent=S.settings.downloads_dir;
  $('savepath').title=S.settings.downloads_dir;
  $('meinfo').innerHTML='<b>'+esc(S.me.name)+'</b> · '+esc(S.me.ip)+':'+S.me.port;
  $('netcount').textContent=S.network.length+' connected';

  // nearby devices / connection requests
  if(changed('nearby', S.nearby)){
    $('nearby').innerHTML = S.nearby.length ? S.nearby.map(d=>{
      let button='';
      if(d.status==='connected') button='<button class="ghost" disabled>Connected</button>';
      else if(d.status==='outgoing') button='<button class="ghost" disabled>Request sent</button>';
      else if(d.status==='incoming') button='<button data-accept="'+esc(d.id)+'">Accept</button> <button class="tiny" data-reject="'+esc(d.id)+'">Reject</button>';
      else button='<button data-connect="'+esc(d.id)+'">Connect</button>';
      return '<div class="row"><span class="dot '+(d.online?'':'off')+'"></span>'+
        '<div class="info"><b>'+esc(d.name)+'</b><small>'+esc(d.ip)+':'+d.port+
        (d.online?'':' · offline')+'</small></div>'+button+'</div>';
    }).join('') : '<div class="empty">No devices found yet</div>';
    $('nearby').querySelectorAll('[data-connect]').forEach(b=>b.onclick=()=>api('/connect',{id:b.dataset.connect}).then(r=>toast(r.ok?'Request sent':(r.error||'Failed'))));
    $('nearby').querySelectorAll('[data-accept]').forEach(b=>b.onclick=()=>api('/connection/accept',{id:b.dataset.accept}).then(()=>{toast('Connected');poll();}));
    $('nearby').querySelectorAll('[data-reject]').forEach(b=>b.onclick=()=>api('/connection/reject',{id:b.dataset.reject}).then(()=>poll()));
  }

  // connected network
  if(changed('network', S.network)){
    $('network').innerHTML = S.network.length ? S.network.map(u=>
      '<div class="row"><span class="dot"></span><div class="info"><b>'+esc(u.name)+'</b>'+
      '<small>'+esc(u.kind)+'</small></div>'+
      (u.id===S.me.user_id?'<span class="chip">you</span>':
        '<button class="tiny" data-disconnect="'+esc(u.id)+'">Disconnect</button>')+'</div>').join('')
      : '<div class="empty">No connections yet</div>';
    $('network').querySelectorAll('[data-disconnect]').forEach(b=>b.onclick=()=>api('/connection/remove',{id:b.dataset.disconnect}).then(()=>{toast('Disconnected');poll();}));
  }

  // my library
  $('mycount').textContent=S.my_files.length?S.my_files.length+' files':'';
  if(changed('myfiles', [S.my_files, S.network])){
    $('myfiles').innerHTML = S.my_files.length ? S.my_files.map(f=>{
      const sel=(selectedUsers[f.id]||f.selected||[]);
      const users=S.network.filter(u=>u.id!==S.me.user_id);
      return '<div style="padding:10px 0;border-bottom:1px solid var(--line)">'+
        '<div class="row" style="border:0;padding:0"><div class="info"><b>'+esc(f.name)+'</b>'+
        '<small>'+fmt(f.size)+' · <span class="badge '+f.visibility+'">'+f.visibility+'</span></small></div>'+
        '<button class="tiny" data-delfile="'+esc(f.id)+'">Delete</button></div>'+
        '<div class="actions" style="margin-top:6px">'+
        '<button class="tiny" data-vis="'+esc(f.id)+'" data-v="private">Private</button>'+
        '<button class="tiny" data-vis="'+esc(f.id)+'" data-v="public">Public</button>'+
        '<button class="tiny" data-vis="'+esc(f.id)+'" data-v="selected">Selected users</button></div>'+
        (f.visibility==='selected' ? '<div class="users">'+(users.length?users.map(u=>
          '<label><input type="checkbox" data-sel="'+esc(f.id)+'" value="'+esc(u.id)+'" '+
          (sel.includes(u.id)?'checked':'')+'> '+esc(u.name)+'</label>').join(''):
          '<small>Connect users first</small>')+'</div>' : '')+'</div>';
    }).join('') : '<div class="empty">No files yet</div>';
    $('myfiles').querySelectorAll('[data-delfile]').forEach(b=>b.onclick=()=>api('/api/file/delete',{id:b.dataset.delfile}).then(()=>{toast('File deleted');poll();}));
    $('myfiles').querySelectorAll('[data-vis]').forEach(b=>b.onclick=()=>{
      const id=b.dataset.vis, v=b.dataset.v;
      api('/api/file/visibility',{id:id,visibility:v,selected:selectedUsers[id]||[]}).then(()=>poll());
    });
    $('myfiles').querySelectorAll('[data-sel]').forEach(c=>c.onchange=()=>{
      const id=c.dataset.sel;
      selectedUsers[id]=Array.from($('myfiles').querySelectorAll('[data-sel="'+CSS.escape(id)+'"]:checked')).map(x=>x.value);
      api('/api/file/visibility',{id:id,visibility:'selected',selected:selectedUsers[id]});
    });
  }

  // network files
  $('netfilecount').textContent=S.network_files.length?S.network_files.length+' files':'';
  if(changed('netfiles', S.network_files)){
    $('netfiles').innerHTML = S.network_files.length ? S.network_files.map(f=>{
      const d=f.download;
      const pct=d&&d.size?Math.min(100,Math.round(d.done/d.size*100)):0;
      const err=d&&d.status==='failed'&&d.error?' · <span style="color:var(--danger)">'+esc(d.error)+'</span>':'';
      return '<div class="row"><div class="info"><b>'+esc(f.name)+'</b><small>'+fmt(f.size)+
        ' · from '+esc(f.owner_name)+' · <span class="badge '+f.visibility+'">'+f.visibility+'</span>'+err+'</small>'+
        (d&&d.status==='downloading'?'<div class="bar"><i style="width:'+pct+'%"></i></div>':'')+'</div>'+
        '<button data-dl="'+esc(f.id)+'" '+(d&&d.status==='downloading'?'disabled':'')+'>Download</button>'+
        '<button class="tiny" data-hide="'+esc(f.id)+'">Hide</button></div>';
    }).join('') : '<div class="empty">No files available yet</div>';
    $('netfiles').querySelectorAll('[data-dl]').forEach(b=>b.onclick=()=>openDownloadModal(b.dataset.dl));
    $('netfiles').querySelectorAll('[data-hide]').forEach(b=>b.onclick=()=>api('/api/file/hide',{id:b.dataset.hide}).then(()=>{toast('Hidden');poll();}));
  }

  // downloads
  if(changed('downloads', S.downloads)){
    $('downloads').innerHTML = S.downloads.length ? S.downloads.map(d=>
      '<div class="row"><div class="info"><b>'+esc(d.name)+'</b><small>'+fmt(d.size)+
      ' · from '+esc(d.from)+(d.path?' · '+esc(d.path):'')+'</small></div>'+
      '<button class="tiny" data-share="'+esc(d.name)+'" data-path="'+esc(d.path||'')+'">Share</button>'+
      '<button class="tiny" data-deldl="'+esc(d.name)+'" data-path="'+esc(d.path||'')+'">Delete</button></div>').join('')
      : '<div class="empty">Nothing downloaded yet</div>';
    $('downloads').querySelectorAll('[data-share]').forEach(b=>b.onclick=()=>api('/api/library/add',{name:b.dataset.share,path:b.dataset.path}).then(r=>{toast(r.ok?'Added to your library as private':(r.error||'Failed'));poll();}));
    $('downloads').querySelectorAll('[data-deldl]').forEach(b=>b.onclick=()=>api('/api/download/delete',{name:b.dataset.deldl,path:b.dataset.path}).then(r=>{toast(r.ok?'Deleted':(r.error||'Failed'));poll();}));
  }

  if(changed('chat', S.chat)){
    const log=$('chatlog');
    const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 24;
    log.innerHTML = S.chat.length ? S.chat.map(m=>
      '<div class="msg '+(m.mine?'mine':'')+'"><span class="tag">'+esc(m.from)+':</span> '+esc(m.text)+'</div>').join('')
      : '<div class="empty">No messages yet</div>';
    if(atBottom) log.scrollTop = log.scrollHeight;
  }
}

function openDownloadModal(fid){
  const f = (S.network_files||[]).find(x=>x.id===fid);
  if(!f) return;
  pendingDlId = fid;
  $('dlfileinfo').textContent = f.name + ' (' + fmt(f.size) + ') from ' + f.owner_name;
  $('dlfolder').value = S.settings.downloads_dir;
  $('dlfilename').value = f.name;
  $('dlmodal').style.display = 'flex';
}
$('dlcancel').onclick = ()=>$('dlmodal').style.display='none';
$('dlmodal').onclick = e=>{if(e.target===$('dlmodal'))$('dlmodal').style.display='none';};
$('dlbrowse').onclick = ()=>openDirBrowser($('dlfolder').value, p=>{$('dlfolder').value=p;});
$('dlconfirm').onclick = async()=>{
  if(!pendingDlId) return;
  const dir = $('dlfolder').value.trim();
  const name = $('dlfilename').value.trim();
  const r = await api('/api/download', {id:pendingDlId, dir:dir, name:name});
  if(r.ok){
    $('dlmodal').style.display='none';
    toast('Saving to '+(r.dir||dir));
    poll();
  }else{
    toast(r.error||'Could not start download');
  }
};
$('dlbrowser').onclick = ()=>{
  if(!pendingDlId) return;
  $('dlmodal').style.display='none';
  const a = document.createElement('a');
  a.href = '/api/file/stream?id='+encodeURIComponent(pendingDlId);
  a.download = $('dlfilename').value.trim() || '';
  document.body.appendChild(a);
  a.click();
  a.remove();
};

async function loadDir(path){
  const r = await api('/api/fs/list?path='+encodeURIComponent(path||''));
  if(r.error){toast(r.error);return;}
  dirBrowserPath = r.path;
  $('dircurrent').textContent = r.path;
  $('dircurrent').title = r.path;
  $('dirup').disabled = !r.parent;
  $('dirup').onclick = ()=>{if(r.parent) loadDir(r.parent);};
  $('dirshortcuts').innerHTML = (r.shortcuts||[]).map(s=>
    '<button class="tiny" data-sc="'+esc(s.path)+'">'+esc(s.label)+'</button>').join('');
  $('dirshortcuts').querySelectorAll('[data-sc]').forEach(b=>b.onclick=()=>loadDir(b.dataset.sc));
  $('dirlist').innerHTML = (r.dirs&&r.dirs.length) ? r.dirs.map(d=>
    '<div class="diritem" data-dir="'+esc(d.path)+'"><span>📁</span><span>'+esc(d.name)+'</span></div>').join('')
    : '<div class="empty" style="padding:14px">No subfolders</div>';
  $('dirlist').querySelectorAll('[data-dir]').forEach(el=>el.onclick=()=>loadDir(el.dataset.dir));
}
function openDirBrowser(startPath, onSelect){
  dirBrowserCb = onSelect;
  $('newdirname').value = '';
  $('dirmodal').style.display = 'flex';
  loadDir(startPath || S.settings.downloads_dir);
}
$('dircancel').onclick = ()=>$('dirmodal').style.display='none';
$('dirmodal').onclick = e=>{if(e.target===$('dirmodal'))$('dirmodal').style.display='none';};
$('dirselect').onclick = ()=>{
  $('dirmodal').style.display='none';
  if(dirBrowserCb && dirBrowserPath) dirBrowserCb(dirBrowserPath);
};
$('newdirbtn').onclick = async()=>{
  const name = $('newdirname').value.trim();
  if(!name) return;
  const r = await api('/api/fs/mkdir', {parent:dirBrowserPath, name:name});
  if(r.ok){$('newdirname').value=''; loadDir(r.path);}
  else toast(r.error||'Could not create folder');
};

function saveDefaultDir(path){
  return api('/api/settings', {downloads_dir:path}).then(r=>{
    if(r.ok){dirEdited=false; toast('Download folder saved'); poll();}
    else toast(r.error||'Invalid folder');
  });
}
$('pickdldir').onclick = ()=>openDirBrowser(S.settings.downloads_dir, saveDefaultDir);
$('browsedldir').onclick = ()=>openDirBrowser($('dldir').value||S.settings.downloads_dir, p=>{$('dldir').value=p; dirEdited=true;});
$('dldir').addEventListener('input', ()=>dirEdited=true);
$('savedldir').onclick = ()=>saveDefaultDir($('dldir').value);

function upload(file){
  return new Promise((resolve,reject)=>{
    const xhr=new XMLHttpRequest();
    xhr.open('POST','/api/upload?name='+encodeURIComponent(file.name));
    xhr.onload=()=>{ if(xhr.status===200) resolve(); else reject(); };
    xhr.onerror=reject;
    xhr.send(file);
  });
}
async function addFiles(files){
  const arr=Array.from(files); if(!arr.length)return;
  try{await Promise.all(arr.map(upload));toast(arr.length+' file(s) uploaded');}
  catch(e){toast('Upload failed');}
  poll();
}
$('fileinput').onchange=e=>{addFiles(e.target.files);e.target.value='';};
$('folderinput').onchange=e=>{addFiles(e.target.files);e.target.value='';};
$('pickfiles').onclick=()=>$('fileinput').click();
$('pickfolder').onclick=()=>$('folderinput').click();
$('drop').onclick=()=>$('fileinput').click();
$('drop').addEventListener('dragover',e=>{e.preventDefault();$('drop').classList.add('drag');});
$('drop').addEventListener('dragleave',()=>$('drop').classList.remove('drag'));
$('drop').addEventListener('drop',e=>{e.preventDefault();$('drop').classList.remove('drag');addFiles(e.dataTransfer.files);});

$('myname').addEventListener('input',()=>nameEdited=true);
$('savename').onclick=async()=>{nameEdited=false;await api('/api/settings',{name:$('myname').value.trim()});toast('Name saved');poll();};
$('passcode').addEventListener('input',()=>passEdited=true);
$('savepass').onclick=async()=>{passEdited=false;await api('/api/settings',{passcode:$('passcode').value});toast('Passcode saved');poll();};
$('chatsend').onclick=async()=>{const t=$('chattext').value.trim();if(!t)return;
  $('chattext').value='';await api('/api/chat',{text:t});poll();};
$('chattext').addEventListener('keydown',e=>{if(e.key==='Enter')$('chatsend').click();});

$('qrbtn').onclick=async()=>{
  const r=await api('/api/qr',{});
  if(!r.url){toast(r.error||'Could not create QR');return;}
  qrUrl=r.url;
  const wrap=$('qrwrap');
  if(r.svg){wrap.innerHTML=r.svg;}
  else{
    const img=document.createElement('img');
    img.alt='QR code';
    img.src='/api/qr.svg?text='+encodeURIComponent(r.url);
    img.onerror=()=>toast('Could not load QR image');
    wrap.replaceChildren(img);
  }
  $('qrlink').textContent=r.url;
  $('qrmodal').style.display='flex';
};
$('qrclose').onclick=()=>$('qrmodal').style.display='none';
$('qrmodal').onclick=e=>{if(e.target===$('qrmodal'))$('qrmodal').style.display='none';};
$('qrcopy').onclick=()=>{navigator.clipboard.writeText(qrUrl).then(()=>toast('Link copied'));};

poll();
</script>
</body>
</html>
"""
