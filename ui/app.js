const $ = id => document.getElementById(id);

let S = null, nameEdited = false, dirEdited = false, qrUrl = '';
let selectedUsers = {}, lastDlKey = '', lastChatKey = '', firstPoll = true;
let cache = {}, pendingDlId = '', dirBrowserPath = '', dirBrowserCb = null;
let dirParentPath = null, polling = false;

const ESC_MAP = {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'};
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ESC_MAP[c]);
const safeVis = v => (v === 'public' || v === 'selected' || v === 'private') ? v : 'private';

function fmt(n){
  if(!n) return '0 B';
  const u = ['B','KB','MB','GB','TB'];
  let i = 0, x = n;
  while(x >= 1024 && i < 4){ x /= 1024; i++; }
  return (i === 0 ? Math.round(x) : x.toFixed(1)) + ' ' + u[i];
}

function toast(m){
  const t = $('toast');
  t.textContent = m;
  t.style.display = 'block';
  clearTimeout(t._timer);
  t._timer = setTimeout(() => { t.style.display = 'none'; }, 2800);
}

async function api(path, body){
  const opt = body === undefined ? {} : {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body),
  };
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  data._status = r.status;
  return data;
}

function changed(key, val){
  const s = JSON.stringify(val);
  if(cache[key] === s) return false;
  cache[key] = s;
  return true;
}

function bindModalClose(modalId, closeId){
  $(closeId).onclick = () => { $(modalId).style.display = 'none'; };
  $(modalId).onclick = e => { if(e.target === $(modalId)) $(modalId).style.display = 'none'; };
}

if(localStorage.getItem('lanx-theme') === 'light') document.body.classList.add('light');
$('theme').onclick = () => {
  const on = document.body.classList.toggle('light');
  localStorage.setItem('lanx-theme', on ? 'light' : 'dark');
};

// Deep links: QR connect (phone) or remote admin unlock, then clean the URL.
const params = new URLSearchParams(location.search);
if(params.has('unlock')){
  const sec = params.get('unlock');
  history.replaceState({}, '', location.pathname);
  api('/api/unlock', {secret: sec}).then(r => {
    if(r.ok){ $('authmodal').style.display = 'none'; toast('Admin session unlocked'); }
    else toast(r.error || 'Unlock failed');
    poll();
  });
}else if(params.has('connect') && params.has('token')){
  const dev = params.get('connect'), tok = params.get('token'), nm = params.get('name') || 'Phone';
  history.replaceState({}, '', location.pathname);
  api('/api/qr-connect', {device: dev, token: tok, name: nm}).then(r => {
    if(r.ok){ $('authmodal').style.display = 'none'; toast('Connected to ' + nm); }
    else toast(r.error || 'Could not connect');
    poll();
  });
}

$('unlockbtn').onclick = async () => {
  const sec = $('unlocksecret').value.trim();
  if(!sec) return;
  const r = await api('/api/unlock', {secret: sec});
  if(r.ok){
    $('unlocksecret').value = '';
    $('authmodal').style.display = 'none';
    toast('Admin session unlocked');
    poll();
  }else{
    toast(r.error || 'Unlock failed');
  }
};
$('unlocksecret').addEventListener('keydown', e => { if(e.key === 'Enter') $('unlockbtn').click(); });

async function poll(){
  if(polling) return;
  polling = true;
  try{
    const res = await api('/api/state');
    if(res._status === 401){
      $('authmodal').style.display = 'flex';
      return;
    }
    if(res._status && res._status >= 400) return;
    $('authmodal').style.display = 'none';
    S = res;
    const dl0 = S.downloads[0];
    const dlKey = dl0 ? (dl0.path || dl0.name) + '|' + dl0.time : '';
    const chLast = S.chat[S.chat.length - 1];
    const chatKey = chLast ? chLast.from + '|' + chLast.time + '|' + chLast.text : '';
    if(!firstPoll){
      if(dlKey && dlKey !== lastDlKey) toast('Download complete: ' + dl0.name);
      if(chatKey && chatKey !== lastChatKey && chLast && !chLast.mine)
        toast('Message from ' + chLast.from);
    }
    lastDlKey = dlKey;
    lastChatKey = chatKey;
    firstPoll = false;
    render();
  }catch(e){
  }finally{
    polling = false;
  }
}
setInterval(() => { if(!document.hidden) poll(); }, 500);
document.addEventListener('visibilitychange', () => { if(!document.hidden) poll(); });

function render(){
  if(!S) return;
  const isHost = S.me.role === 'host';
  $('panel-connections').style.display = isHost ? '' : 'none';
  $('panel-downloads').style.display = isHost ? '' : 'none';
  $('panel-settings').style.display = isHost ? '' : 'none';
  $('net-pathbar').style.display = isHost ? '' : 'none';
  $('qrbtn').style.display = isHost ? '' : 'none';
  $('secwarn').style.display = (isHost && !S.settings.has_passcode) ? '' : 'none';

  if(isHost){
    if(!nameEdited && $('myname').value !== S.settings.name) $('myname').value = S.settings.name;
    $('passstatus').textContent = S.settings.has_passcode ? 'Passcode active' : 'No passcode set (open LAN)';
    if(!dirEdited && $('dldir').value !== S.settings.downloads_dir) $('dldir').value = S.settings.downloads_dir;
    $('savepath').textContent = S.settings.downloads_dir;
    $('savepath').title = S.settings.downloads_dir;
  }
  $('meinfo').innerHTML = '<b>' + esc(S.me.name) + '</b> · ' + esc(S.me.ip) + ':' + esc(S.me.port);
  $('netcount').textContent = S.network.length + ' connected';

  if(isHost && changed('nearby', S.nearby)){
    $('nearby').innerHTML = S.nearby.length ? S.nearby.map(d => {
      let button = '';
      if(d.status === 'connected') button = '<button class="ghost" disabled>Connected</button>';
      else if(d.status === 'outgoing') button = '<button class="ghost" disabled>Request sent</button>';
      else if(d.status === 'incoming') button = '<button data-accept="' + esc(d.id) + '">Accept</button> <button class="tiny" data-reject="' + esc(d.id) + '">Reject</button>';
      else button = '<button data-connect="' + esc(d.id) + '">Connect</button>';
      return '<div class="row"><span class="dot ' + (d.online ? '' : 'off') + '"></span>' +
        '<div class="info"><b>' + esc(d.name) + '</b><small>' + esc(d.ip) + ':' + esc(d.port) +
        (d.online ? '' : ' · offline') + '</small></div>' + button + '</div>';
    }).join('') : '<div class="empty">No devices found yet</div>';
  }

  if(isHost && changed('network', S.network)){
    $('network').innerHTML = S.network.length ? S.network.map(u =>
      '<div class="row"><span class="dot"></span><div class="info"><b>' + esc(u.name) + '</b>' +
      '<small>' + esc(u.kind) + '</small></div>' +
      (u.id === S.me.user_id ? '<span class="chip">you</span>' :
        '<button class="tiny" data-disconnect="' + esc(u.id) + '">Disconnect</button>') + '</div>').join('')
      : '<div class="empty">No connections yet</div>';
  }

  $('mycount').textContent = S.my_files.length ? S.my_files.length + ' files' : '';
  if(changed('myfiles', [S.my_files, S.network])){
    const users = S.network.filter(u => u.id !== S.me.user_id);
    $('myfiles').innerHTML = S.my_files.length ? S.my_files.map(f => {
      const vis = safeVis(f.visibility);
      const sel = selectedUsers[f.id] || f.selected || [];
      return '<div style="padding:10px 0;border-bottom:1px solid var(--line)">' +
        '<div class="row" style="border:0;padding:0"><div class="info"><b>' + esc(f.name) + '</b>' +
        '<small>' + fmt(f.size) + ' · <span class="badge ' + vis + '">' + esc(vis) + '</span></small></div>' +
        '<button class="tiny" data-delfile="' + esc(f.id) + '">Delete</button></div>' +
        '<div class="actions" style="margin-top:6px">' +
        '<button class="tiny" data-vis="' + esc(f.id) + '" data-v="private">Private</button>' +
        '<button class="tiny" data-vis="' + esc(f.id) + '" data-v="public">Public</button>' +
        '<button class="tiny" data-vis="' + esc(f.id) + '" data-v="selected">Selected users</button></div>' +
        (vis === 'selected' ? '<div class="users">' + (users.length ? users.map(u =>
          '<label><input type="checkbox" data-sel="' + esc(f.id) + '" value="' + esc(u.id) + '" ' +
          (sel.includes(u.id) ? 'checked' : '') + '> ' + esc(u.name) + '</label>').join('') :
          '<small>Connect users first</small>') + '</div>' : '') + '</div>';
    }).join('') : '<div class="empty">No files yet</div>';
  }

  $('netfilecount').textContent = S.network_files.length ? S.network_files.length + ' files' : '';
  if(changed('netfiles', S.network_files)){
    $('netfiles').innerHTML = S.network_files.length ? S.network_files.map(f => {
      const vis = safeVis(f.visibility);
      const d = f.download;
      const pct = d && d.size ? Math.min(100, Math.round(d.done / d.size * 100)) : 0;
      const err = d && d.status === 'failed' && d.error ? ' · <span style="color:var(--danger)">' + esc(d.error) + '</span>' : '';
      return '<div class="row"><div class="info"><b>' + esc(f.name) + '</b><small>' + fmt(f.size) +
        ' · from ' + esc(f.owner_name) + ' · <span class="badge ' + vis + '">' + esc(vis) + '</span>' + err + '</small>' +
        (d && d.status === 'downloading' ? '<div class="bar"><i style="width:' + pct + '%"></i></div>' : '') + '</div>' +
        '<button data-dl="' + esc(f.id) + '" ' + (d && d.status === 'downloading' ? 'disabled' : '') + '>Download</button>' +
        '<button class="tiny" data-hide="' + esc(f.id) + '">Hide</button></div>';
    }).join('') : '<div class="empty">No files available yet</div>';
  }

  if(isHost && changed('downloads', S.downloads)){
    $('downloads').innerHTML = S.downloads.length ? S.downloads.map(d =>
      '<div class="row"><div class="info"><b>' + esc(d.name) + '</b><small>' + fmt(d.size) +
      ' · from ' + esc(d.from) + (d.path ? ' · ' + esc(d.path) : '') + '</small></div>' +
      '<button class="tiny" data-share="' + esc(d.name) + '" data-path="' + esc(d.path || '') + '">Share</button>' +
      '<button class="tiny" data-deldl="' + esc(d.name) + '" data-path="' + esc(d.path || '') + '">Delete</button></div>').join('')
      : '<div class="empty">Nothing downloaded yet</div>';
  }

  if(changed('chat', S.chat)){
    const log = $('chatlog');
    const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 24;
    log.innerHTML = S.chat.length ? S.chat.map(m =>
      '<div class="msg ' + (m.mine ? 'mine' : '') + '"><span class="tag">' + esc(m.from) + ':</span> ' + esc(m.text) + '</div>').join('')
      : '<div class="empty">No messages yet</div>';
    if(atBottom) log.scrollTop = log.scrollHeight;
  }
}

// Event delegation for dynamic panels
$('nearby').onclick = e => {
  const b = e.target.closest('button');
  if(!b) return;
  if(b.dataset.connect) api('/connect', {id: b.dataset.connect}).then(r => toast(r.ok ? 'Request sent' : (r.error || 'Failed')));
  else if(b.dataset.accept) api('/connection/accept', {id: b.dataset.accept}).then(r => { toast(r.ok ? 'Connected' : (r.error || 'Failed')); poll(); });
  else if(b.dataset.reject) api('/connection/reject', {id: b.dataset.reject}).then(() => poll());
};

$('network').onclick = e => {
  const b = e.target.closest('[data-disconnect]');
  if(b) api('/connection/remove', {id: b.dataset.disconnect}).then(() => { toast('Disconnected'); poll(); });
};

$('myfiles').onclick = e => {
  const del = e.target.closest('[data-delfile]');
  if(del){ api('/api/file/delete', {id: del.dataset.delfile}).then(() => { toast('File deleted'); poll(); }); return; }
  const vis = e.target.closest('[data-vis]');
  if(vis){
    const id = vis.dataset.vis;
    api('/api/file/visibility', {id, visibility: vis.dataset.v, selected: selectedUsers[id] || []}).then(() => poll());
  }
};

$('myfiles').onchange = e => {
  const c = e.target.closest('[data-sel]');
  if(!c) return;
  const id = c.dataset.sel;
  selectedUsers[id] = Array.from($('myfiles').querySelectorAll('[data-sel="' + CSS.escape(id) + '"]:checked')).map(x => x.value);
  api('/api/file/visibility', {id, visibility: 'selected', selected: selectedUsers[id]});
};

$('netfiles').onclick = e => {
  const dl = e.target.closest('[data-dl]');
  if(dl){ openDownloadModal(dl.dataset.dl); return; }
  const hide = e.target.closest('[data-hide]');
  if(hide) api('/api/file/hide', {id: hide.dataset.hide}).then(() => { toast('Hidden'); poll(); });
};

$('downloads').onclick = e => {
  const share = e.target.closest('[data-share]');
  if(share){
    api('/api/library/add', {name: share.dataset.share, path: share.dataset.path}).then(r => {
      toast(r.ok ? 'Added to your library as private' : (r.error || 'Failed'));
      poll();
    });
    return;
  }
  const del = e.target.closest('[data-deldl]');
  if(del){
    api('/api/download/delete', {name: del.dataset.deldl, path: del.dataset.path}).then(r => {
      toast(r.ok ? 'Deleted' : (r.error || 'Failed'));
      poll();
    });
  }
};

function openDownloadModal(fid){
  const f = (S.network_files || []).find(x => x.id === fid);
  if(!f) return;
  const isHost = S.me.role === 'host';
  pendingDlId = fid;
  $('dlfileinfo').textContent = f.name + ' (' + fmt(f.size) + ') from ' + f.owner_name;
  $('dlfolder-field').style.display = isHost ? '' : 'none';
  $('dlconfirm').style.display = isHost ? '' : 'none';
  $('dlfolder').value = S.settings.downloads_dir || '';
  $('dlfilename').value = f.name;
  $('dlmodal').style.display = 'flex';
}

bindModalClose('dlmodal', 'dlcancel');
$('dlbrowse').onclick = () => openDirBrowser($('dlfolder').value, p => { $('dlfolder').value = p; });
$('dlconfirm').onclick = async () => {
  if(!pendingDlId) return;
  const dir = $('dlfolder').value.trim();
  const name = $('dlfilename').value.trim();
  const r = await api('/api/download', {id: pendingDlId, dir, name});
  if(r.ok){ $('dlmodal').style.display = 'none'; toast('Saving to ' + (r.dir || dir)); poll(); }
  else toast(r.error || 'Could not start download');
};
$('dlbrowser').onclick = () => {
  if(!pendingDlId) return;
  $('dlmodal').style.display = 'none';
  const a = document.createElement('a');
  a.href = '/api/file/stream?id=' + encodeURIComponent(pendingDlId);
  a.download = $('dlfilename').value.trim() || '';
  document.body.appendChild(a);
  a.click();
  a.remove();
};

async function loadDir(path){
  const r = await api('/api/fs/list?path=' + encodeURIComponent(path || ''));
  if(r.error){ toast(r.error); return; }
  dirBrowserPath = r.path;
  dirParentPath = r.parent || null;
  $('dircurrent').textContent = r.path;
  $('dircurrent').title = r.path;
  $('dirup').disabled = !dirParentPath;
  $('dirshortcuts').innerHTML = (r.shortcuts || []).map(s =>
    '<button class="tiny" data-sc="' + esc(s.path) + '">' + esc(s.label) + '</button>').join('');
  $('dirlist').innerHTML = (r.dirs && r.dirs.length) ? r.dirs.map(d =>
    '<div class="diritem" data-dir="' + esc(d.path) + '"><span>📁</span><span>' + esc(d.name) + '</span></div>').join('')
    : '<div class="empty" style="padding:14px">No subfolders</div>';
}

$('dirup').onclick = () => { if(dirParentPath) loadDir(dirParentPath); };
$('dirshortcuts').onclick = e => { const b = e.target.closest('[data-sc]'); if(b) loadDir(b.dataset.sc); };
$('dirlist').onclick = e => { const el = e.target.closest('[data-dir]'); if(el) loadDir(el.dataset.dir); };

function openDirBrowser(startPath, onSelect){
  dirBrowserCb = onSelect;
  $('newdirname').value = '';
  $('dirmodal').style.display = 'flex';
  loadDir(startPath || S.settings.downloads_dir);
}

bindModalClose('dirmodal', 'dircancel');
$('dirselect').onclick = () => {
  $('dirmodal').style.display = 'none';
  if(dirBrowserCb && dirBrowserPath) dirBrowserCb(dirBrowserPath);
};
$('newdirbtn').onclick = async () => {
  const name = $('newdirname').value.trim();
  if(!name) return;
  const r = await api('/api/fs/mkdir', {parent: dirBrowserPath, name});
  if(r.ok){ $('newdirname').value = ''; loadDir(r.path); }
  else toast(r.error || 'Could not create folder');
};

function saveDefaultDir(path){
  return api('/api/settings', {downloads_dir: path}).then(r => {
    if(r.ok){ dirEdited = false; toast('Download folder saved'); poll(); }
    else toast(r.error || 'Invalid folder');
  });
}

$('pickdldir').onclick = () => openDirBrowser(S.settings.downloads_dir, saveDefaultDir);
$('browsedldir').onclick = () => openDirBrowser($('dldir').value || S.settings.downloads_dir, p => { $('dldir').value = p; dirEdited = true; });
$('dldir').addEventListener('input', () => { dirEdited = true; });
$('savedldir').onclick = () => saveDefaultDir($('dldir').value);

function upload(file){
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/upload?name=' + encodeURIComponent(file.name));
    xhr.onload = () => { if(xhr.status === 200) resolve(); else reject(); };
    xhr.onerror = reject;
    xhr.send(file);
  });
}

async function addFiles(files){
  const arr = Array.from(files);
  if(!arr.length) return;
  try{ await Promise.all(arr.map(upload)); toast(arr.length + ' file(s) uploaded'); }
  catch(e){ toast('Upload failed'); }
  poll();
}

$('fileinput').onchange = e => { addFiles(e.target.files); e.target.value = ''; };
$('folderinput').onchange = e => { addFiles(e.target.files); e.target.value = ''; };
$('pickfiles').onclick = () => $('fileinput').click();
$('pickfolder').onclick = () => $('folderinput').click();
$('drop').onclick = () => $('fileinput').click();
$('drop').addEventListener('dragover', e => { e.preventDefault(); $('drop').classList.add('drag'); });
$('drop').addEventListener('dragleave', () => $('drop').classList.remove('drag'));
$('drop').addEventListener('drop', e => { e.preventDefault(); $('drop').classList.remove('drag'); addFiles(e.dataTransfer.files); });

$('myname').addEventListener('input', () => { nameEdited = true; });
$('savename').onclick = async () => { nameEdited = false; await api('/api/settings', {name: $('myname').value.trim()}); toast('Name saved'); poll(); };
$('savepass').onclick = async () => {
  const p = $('passcode').value;
  $('passcode').value = '';
  await api('/api/settings', {passcode: p});
  toast(p ? 'Passcode updated' : 'Passcode cleared');
  poll();
};
$('chatsend').onclick = async () => {
  const t = $('chattext').value.trim();
  if(!t) return;
  $('chattext').value = '';
  await api('/api/chat', {text: t});
  poll();
};
$('chattext').addEventListener('keydown', e => { if(e.key === 'Enter') $('chatsend').click(); });

$('qrbtn').onclick = async () => {
  const r = await api('/api/qr', {});
  if(!r.url){ toast(r.error || 'Could not create QR'); return; }
  qrUrl = r.url;
  const img = document.createElement('img');
  img.alt = 'QR code';
  img.src = r.svg ? 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(r.svg) : '/api/qr.svg?text=' + encodeURIComponent(r.url);
  img.onerror = () => toast('Could not load QR image');
  $('qrwrap').replaceChildren(img);
  $('qrlink').textContent = r.url;
  $('qrmodal').style.display = 'flex';
};
bindModalClose('qrmodal', 'qrclose');
$('qrcopy').onclick = () => { navigator.clipboard.writeText(qrUrl).then(() => toast('Link copied')); };

poll();
