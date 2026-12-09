const $ = id => document.getElementById(id);

let S = null, nameEdited = false, dirEdited = false, qrUrl = '';
let selectedUsers = {}, lastDlKey = '', lastChatKey = '', firstPoll = true;
let cache = {}, pendingDlId = '', dirBrowserPath = '', dirBrowserCb = null;
let dirParentPath = null, polling = false;
let uploadJobs = [], nextUploadId = 1;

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

function toast(m, isOk){
  const t = $('toast');
  t.textContent = m;
  t.className = 'toast' + (isOk ? ' ok' : '');
  t.style.display = 'block';
  clearTimeout(t._timer);
  t._timer = setTimeout(() => { t.style.display = 'none'; }, 2800);
}

async function copyText(text, btn, toastMsg){
  let copied = false;
  if(navigator.clipboard && window.isSecureContext){
    try{
      await navigator.clipboard.writeText(text);
      copied = true;
    }catch(e){}
  }
  if(!copied){
    try{
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      ta.setSelectionRange(0, text.length);
      copied = document.execCommand('copy');
      ta.remove();
    }catch(e){}
  }
  if(!copied){
    toast('Could not copy automatically — copy it manually');
    return;
  }
  if(btn){
    if(!btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent;
    btn.textContent = '✓ Copied!';
    btn.classList.add('copied');
    clearTimeout(btn._copyTimer);
    btn._copyTimer = setTimeout(() => {
      btn.textContent = btn.dataset.origLabel;
      btn.classList.remove('copied');
    }, 1800);
  }
  toast(toastMsg || 'Copied to clipboard', true);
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
  if(isHost && S.me.portal_port){
    const pUrl = 'http://' + S.me.ip + ':' + S.me.portal_port;
    const chip = $('portalchip');
    chip.style.display = '';
    const label = 'Get LanX: :' + S.me.portal_port;
    chip.dataset.origLabel = label;
    if(!chip.classList.contains('copied')) chip.textContent = label;
    chip.dataset.url = pUrl;
  }else{
    $('portalchip').style.display = 'none';
  }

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
    const pubFiles = S.my_files.filter(f => safeVis(f.visibility) !== 'private');
    const privFiles = S.my_files.filter(f => safeVis(f.visibility) === 'private');
    $('pubcount').textContent = pubFiles.length ? pubFiles.length + ' files' : '';
    $('privcount').textContent = privFiles.length ? privFiles.length + ' files' : '';

    const renderMyRow = (f, allowCopyDl) => {
      const vis = safeVis(f.visibility);
      const sel = selectedUsers[f.id] || f.selected || [];
      return '<div style="padding:8px 0;border-bottom:1px solid var(--line)">' +
        '<div class="row" style="border:0;padding:0;flex-wrap:wrap"><div class="info"><b>' + esc(f.name) + '</b>' +
        '<small>' + fmt(f.size) + ' · <span class="badge ' + vis + '">' + esc(vis) + '</span></small></div>' +
        '<div class="row-actions">' +
        '<select class="vis-select" data-vis-sel="' + esc(f.id) + '" title="Change visibility">' +
        '<option value="private"' + (vis === 'private' ? ' selected' : '') + '>Private</option>' +
        '<option value="public"' + (vis === 'public' ? ' selected' : '') + '>Public</option>' +
        '<option value="selected"' + (vis === 'selected' ? ' selected' : '') + '>Selected</option>' +
        '</select>' +
        (allowCopyDl ? '<button class="tiny" data-copyurl="' + esc(f.id) + '">Copy</button>' +
          '<button class="tiny" data-dlmy="' + esc(f.id) + '">Download</button>' : '') +
        '<button class="tiny" data-delfile="' + esc(f.id) + '">Remove</button>' +
        '</div></div>' +
        (allowCopyDl && vis === 'selected' ? '<div class="users">' + (users.length ? users.map(u =>
          '<label><input type="checkbox" data-sel="' + esc(f.id) + '" value="' + esc(u.id) + '" ' +
          (sel.includes(u.id) ? 'checked' : '') + '> ' + esc(u.name) + '</label>').join('') :
          '<small>Connect devices first</small>') + '</div>' : '') + '</div>';
    };

    $('pubfiles').innerHTML = pubFiles.length
      ? pubFiles.map(f => renderMyRow(f, true)).join('')
      : '<div class="empty">No public files</div>';
    $('privfiles').innerHTML = privFiles.length
      ? privFiles.map(f => renderMyRow(f, false)).join('')
      : '<div class="empty">No private files</div>';
  }

  $('netfilecount').textContent = S.network_files.length ? S.network_files.length + ' files' : '';
  if(changed('netfiles', S.network_files)){
    $('netfiles').innerHTML = S.network_files.length ? S.network_files.map(f => {
      const vis = safeVis(f.visibility);
      const d = f.download;
      const pct = d && d.size ? Math.min(100, Math.round(d.done / d.size * 100)) : 0;
      const err = d && d.status === 'failed' && d.error ? ' · <span style="color:var(--danger)">' + esc(d.error) + '</span>' : '';
      return '<div class="row" style="flex-wrap:wrap"><div class="info"><b>' + esc(f.name) + '</b><small>' + fmt(f.size) +
        ' · from ' + esc(f.owner_name) + ' · <span class="badge ' + vis + '">' + esc(vis) + '</span>' + err + '</small>' +
        (d && d.status === 'downloading' ? '<div class="bar"><i style="width:' + pct + '%"></i></div>' : '') + '</div>' +
        '<div class="row-actions">' +
        '<button class="tiny" data-copyurl="' + esc(f.id) + '">Copy</button>' +
        '<button data-dl="' + esc(f.id) + '" ' + (d && d.status === 'downloading' ? 'disabled' : '') + '>Download</button>' +
        '<button class="tiny" data-hide="' + esc(f.id) + '">Remove</button>' +
        '</div></div>';
    }).join('') : '<div class="empty">No received files yet</div>';
  }

  if(isHost && changed('downloads', S.downloads)){
    $('downloads').innerHTML = S.downloads.length ? S.downloads.map(d =>
      '<div class="row" style="flex-wrap:wrap"><div class="info"><b>' + esc(d.name) + '</b><small>' + fmt(d.size) +
      ' · from ' + esc(d.from) + (d.path ? ' · ' + esc(d.path) : '') + '</small></div>' +
      '<div class="row-actions">' +
      (d.path ? '<button class="tiny" data-copypath="' + esc(d.path) + '">Copy</button>' : '') +
      '<button class="tiny" data-share="' + esc(d.name) + '" data-path="' + esc(d.path || '') + '">Share</button>' +
      '<button class="tiny" data-deldl="' + esc(d.name) + '" data-path="' + esc(d.path || '') + '">Remove</button>' +
      '</div></div>').join('')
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

function fileStreamUrl(fid){
  return location.origin + '/api/file/stream?id=' + encodeURIComponent(fid);
}

$('myfiles').onclick = e => {
  const copyBtn = e.target.closest('[data-copyurl]');
  if(copyBtn){
    copyText(fileStreamUrl(copyBtn.dataset.copyurl), copyBtn, '✓ File link copied');
    return;
  }
  const dlBtn = e.target.closest('[data-dlmy]');
  if(dlBtn){
    openDownloadModal(dlBtn.dataset.dlmy);
    return;
  }
  const del = e.target.closest('[data-delfile]');
  if(del){
    api('/api/file/delete', {id: del.dataset.delfile}).then(() => { toast('File removed'); poll(); });
  }
};

$('myfiles').onchange = e => {
  const visSel = e.target.closest('[data-vis-sel]');
  if(visSel){
    const id = visSel.dataset.visSel;
    api('/api/file/visibility', {id, visibility: visSel.value, selected: selectedUsers[id] || []}).then(() => poll());
    return;
  }
  const c = e.target.closest('[data-sel]');
  if(!c) return;
  const id = c.dataset.sel;
  selectedUsers[id] = Array.from($('myfiles').querySelectorAll('[data-sel="' + CSS.escape(id) + '"]:checked')).map(x => x.value);
  api('/api/file/visibility', {id, visibility: 'selected', selected: selectedUsers[id]});
};

$('netfiles').onclick = e => {
  const copyBtn = e.target.closest('[data-copyurl]');
  if(copyBtn){
    copyText(fileStreamUrl(copyBtn.dataset.copyurl), copyBtn, '✓ File link copied');
    return;
  }
  const dl = e.target.closest('[data-dl]');
  if(dl){ openDownloadModal(dl.dataset.dl); return; }
  const hide = e.target.closest('[data-hide]');
  if(hide) api('/api/file/hide', {id: hide.dataset.hide}).then(() => { toast('Removed from list'); poll(); });
};

$('downloads').onclick = e => {
  const copyBtn = e.target.closest('[data-copypath]');
  if(copyBtn){
    copyText(copyBtn.dataset.copypath, copyBtn, '✓ Path copied');
    return;
  }
  const share = e.target.closest('[data-share]');
  if(share){
    api('/api/library/add', {name: share.dataset.share, path: share.dataset.path}).then(r => {
      toast(r.ok ? 'Added to My files as private' : (r.error || 'Failed'));
      poll();
    });
    return;
  }
  const del = e.target.closest('[data-deldl]');
  if(del){
    api('/api/download/delete', {name: del.dataset.deldl, path: del.dataset.path}).then(r => {
      toast(r.ok ? 'Removed' : (r.error || 'Failed'));
      poll();
    });
  }
};

function openDownloadModal(fid){
  const f = (S.network_files || []).find(x => x.id === fid) || (S.my_files || []).find(x => x.id === fid);
  if(!f) return;
  const isHost = S.me.role === 'host';
  pendingDlId = fid;
  $('dlfileinfo').textContent = f.name + ' (' + fmt(f.size) + ')' + (f.owner_name ? ' from ' + f.owner_name : '');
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

function renderUploads(){
  const box = $('uploads');
  if(!uploadJobs.length){
    box.style.display = 'none';
    box.innerHTML = '';
    return;
  }
  const activeCount = uploadJobs.filter(j => j.status === 'uploading' || j.status === 'processing' || j.status === 'queued').length;
  const header = '<div class="uploads-head"><span>' +
    (activeCount ? 'Uploading ' + activeCount + ' file(s)…' : 'Recent uploads') +
    '</span><span style="color:var(--muted);font-weight:400">' + uploadJobs.length + ' total</span></div>';

  box.style.display = 'block';
  box.innerHTML = header + uploadJobs.map(j => {
    const pct = j.size ? Math.min(100, Math.round(j.loaded / j.size * 100)) : (j.status === 'done' ? 100 : 0);
    let meta = '';
    let barCls = '';
    let btn = '';
    if(j.status === 'queued'){
      meta = fmt(j.size) + ' · Waiting in queue…';
      btn = '<button class="tiny" data-upcancel="' + j.id + '">Cancel</button>';
    }else if(j.status === 'uploading'){
      const spd = j.speed > 0 ? ' · ' + fmt(j.speed) + '/s' : '';
      meta = fmt(j.loaded) + ' / ' + fmt(j.size) + ' · ' + pct + '%' + spd;
      btn = '<button class="tiny" data-upcancel="' + j.id + '">Cancel</button>';
    }else if(j.status === 'processing'){
      meta = fmt(j.size) + ' · 100% · Finalizing & verifying…';
      btn = '<button class="tiny" disabled>Saving…</button>';
    }else if(j.status === 'done'){
      meta = fmt(j.size) + ' · ✓ Uploaded';
      barCls = 'done';
      btn = '<button class="tiny" data-updismiss="' + j.id + '">Dismiss</button>';
    }else if(j.status === 'cancelled'){
      meta = 'Cancelled';
      barCls = 'err';
      btn = '<button class="tiny" data-updismiss="' + j.id + '">Dismiss</button>';
    }else{
      meta = '<span style="color:var(--danger)">' + esc(j.error || 'Upload failed') + '</span>';
      barCls = 'err';
      btn = '<button class="tiny" data-updismiss="' + j.id + '">Dismiss</button>';
    }
    return '<div class="row"><div class="info"><b>' + esc(j.name) + '</b>' +
      '<small>' + meta + '</small>' +
      '<div class="bar ' + barCls + '"><i style="width:' + (j.status === 'failed' ? 100 : pct) + '%"></i></div></div>' +
      btn + '</div>';
  }).join('');
}

$('uploads').onclick = e => {
  const cancelBtn = e.target.closest('[data-upcancel]');
  if(cancelBtn){
    const id = Number(cancelBtn.dataset.upcancel);
    const job = uploadJobs.find(j => j.id === id);
    if(job && job.status === 'queued'){
      job.status = 'cancelled';
      renderUploads();
      return;
    }
    if(job && job.xhr){
      job.status = 'cancelled';
      job.xhr.abort();
      renderUploads();
    }
    return;
  }
  const dismissBtn = e.target.closest('[data-updismiss]');
  if(dismissBtn){
    const id = Number(dismissBtn.dataset.updismiss);
    uploadJobs = uploadJobs.filter(j => j.id !== id);
    renderUploads();
  }
};

function uploadOne(job){
  return new Promise(resolve => {
    if(job.status === 'cancelled'){ resolve(false); return; }
    job.status = 'uploading';
    renderUploads();
    const xhr = new XMLHttpRequest();
    job.xhr = xhr;
    job.startTime = Date.now();
    job.lastTime = job.startTime;
    job.lastLoaded = 0;

    xhr.open('POST', '/api/upload?name=' + encodeURIComponent(job.file.name));
    xhr.upload.onprogress = e => {
      if(!e.lengthComputable || job.status !== 'uploading') return;
      const now = Date.now();
      const dt = (now - job.lastTime) / 1000;
      if(dt >= 0.25){
        job.speed = Math.max(0, (e.loaded - job.lastLoaded) / dt);
        job.lastLoaded = e.loaded;
        job.lastTime = now;
      }else if(job.speed === 0 && now > job.startTime){
        job.speed = e.loaded / ((now - job.startTime) / 1000);
      }
      job.loaded = e.loaded;
      job.size = e.total || job.size;
      renderUploads();
    };
    xhr.upload.onload = () => {
      if(job.status === 'uploading'){
        job.loaded = job.size;
        job.status = 'processing';
        renderUploads();
      }
    };
    xhr.onload = () => {
      job.xhr = null;
      if(xhr.status === 200){
        job.loaded = job.size;
        job.status = 'done';
        renderUploads();
        setTimeout(() => {
          if(job.status === 'done'){
            uploadJobs = uploadJobs.filter(j => j.id !== job.id);
            renderUploads();
          }
        }, 2500);
        poll();
        resolve(true);
      }else{
        let err = 'Upload failed (HTTP ' + xhr.status + ')';
        try{ const res = JSON.parse(xhr.responseText); if(res.error) err = res.error; }catch(e){}
        job.status = 'failed';
        job.error = err;
        renderUploads();
        resolve(false);
      }
    };
    xhr.onerror = () => {
      job.xhr = null;
      if(job.status !== 'cancelled'){
        job.status = 'failed';
        job.error = 'Network error';
        renderUploads();
      }
      resolve(false);
    };
    xhr.onabort = () => {
      job.xhr = null;
      job.status = 'cancelled';
      renderUploads();
      resolve(false);
    };
    xhr.send(job.file);
  });
}

async function addFiles(files){
  const arr = Array.from(files);
  if(!arr.length) return;
  const jobs = arr.map(file => ({
    id: nextUploadId++,
    file,
    name: file.name,
    size: file.size || 0,
    loaded: 0,
    speed: 0,
    status: 'queued',
    error: '',
    xhr: null,
  }));
  uploadJobs.unshift(...jobs);
  renderUploads();
  toast('Uploading ' + arr.length + ' file(s)…');

  let cursor = 0;
  let okCount = 0;
  let failCount = 0;
  const concurrency = Math.min(3, jobs.length);
  async function runWorker(){
    while(cursor < jobs.length){
      const job = jobs[cursor++];
      const ok = await uploadOne(job);
      if(ok) okCount++;
      else if(job.status === 'failed') failCount++;
    }
  }
  await Promise.all(Array.from({length: concurrency}, runWorker));
  if(failCount > 0) toast(failCount + ' upload(s) failed');
  else if(okCount > 0) toast('✓ ' + okCount + ' file(s) uploaded', true);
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
$('qrcopy').onclick = () => { copyText(qrUrl, $('qrcopy'), '✓ QR link copied to clipboard'); };
$('portalchip').onclick = () => {
  const u = $('portalchip').dataset.url;
  if(u) copyText(u, $('portalchip'), '✓ Portal URL copied: ' + u);
};

poll();
