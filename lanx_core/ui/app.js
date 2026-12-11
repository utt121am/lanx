const $ = id => document.getElementById(id);

let S = null, nameEdited = false, dirEdited = false, publicHostEdited = false, qrUrl = '';
let selectedUsers = {}, lastDlKey = '', lastChatKey = '', firstPoll = true;
let cache = {}, pendingDlId = '', dirBrowserPath = '', dirBrowserCb = null;
let dirParentPath = null, polling = false;
let uploadJobs = [], nextUploadId = 1;
let activeMode = localStorage.getItem('lanx-mode') === 'downloader' ? 'downloader' : 'p2p';
let dlFormat = 'mp3', dlQuality = 'best', dlInfo = null;
const DL_VIDEO_QUALITIES = [144,240,360,480,720,1080,1440,2160];
const DL_AUDIO_QUALITIES = [64,128,192,320];

const ESC_MAP = {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'};
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ESC_MAP[c]);
const safeVis = v => (v === 'public' || v === 'selected' || v === 'private') ? v : 'private';

const ICON = {
  copy: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
  check: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
  dl: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>',
  trash: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>',
  share: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/></svg>',
  close: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>',
  connect: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="8.5" cy="7" r="4"/><line x1="20" y1="8" x2="20" y2="14"/><line x1="23" y1="11" x2="17" y2="11"/></svg>',
  disconnect: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>',
};

let activeFileTab = 'private';
let activeQrTab = 'pair', qrCountdownTimer = null, qrExpiresAt = 0;
let internalCopy = false;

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
      internalCopy = true;
      try{ copied = document.execCommand('copy'); }
      finally{ internalCopy = false; }
      ta.remove();
    }catch(e){}
  }
  if(!copied){
    toast('Could not copy automatically — copy it manually');
    return;
  }
  if(btn){
    if(!btn.dataset.origHtml) btn.dataset.origHtml = btn.innerHTML;
    const hasTextSpan = Boolean(btn.querySelector('span'));
    btn.innerHTML = hasTextSpan ? (ICON.check + '<span>Copied!</span>') : ICON.check;
    btn.classList.add('copied');
    clearTimeout(btn._copyTimer);
    btn._copyTimer = setTimeout(() => {
      btn.innerHTML = btn.dataset.origHtml;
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

// Deep link: QR connect (phone), then clean the URL.
const params = new URLSearchParams(location.search);
if(params.has('connect') && params.has('token')){
  const dev = params.get('connect'), tok = params.get('token'), nm = params.get('name') || 'Phone';
  history.replaceState({}, '', location.pathname);
  api('/api/qr-connect', {device: dev, token: tok, name: nm}).then(r => {
    if(r.ok){ toast('Connected to ' + nm); }
    else toast(r.error || 'Could not connect');
    poll();
  });
}

async function poll(){
  if(polling) return;
  polling = true;
  try{
    const res = await api('/api/state');
    if(res._status && res._status >= 400) return;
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
  $('settingsbtn').style.display = isHost ? '' : 'none';
  $('net-pathbar').style.display = isHost ? '' : 'none';
  $('qrbtn').style.display = isHost ? '' : 'none';
  $('secwarn').style.display = (isHost && !S.settings.has_passcode) ? '' : 'none';
  if(isHost && S.me.portal_port){
    const pUrl = 'http://' + S.me.ip + ':' + S.me.portal_port;
    const chip = $('portalchip');
    chip.style.display = '';
    if(!chip.classList.contains('copied')) $('portalportlabel').textContent = ':' + S.me.portal_port;
    chip.dataset.url = pUrl;
  }else{
    $('portalchip').style.display = 'none';
  }

  if(isHost){
    if(!nameEdited && $('myname').value !== S.settings.name) $('myname').value = S.settings.name;
    $('passstatus').textContent = S.settings.has_passcode ? 'Passcode active' : 'No passcode set (open LAN)';
    if(!dirEdited && $('dldir').value !== S.settings.downloads_dir) $('dldir').value = S.settings.downloads_dir;
    if($('netmode') && $('netmode').value !== S.settings.network_mode) $('netmode').value = S.settings.network_mode || 'lan';
    if($('wanprofile') && $('wanprofile').value !== (S.settings.wan_profile || 'private_p2p')) $('wanprofile').value = S.settings.wan_profile || 'private_p2p';
    if($('publichost') && !publicHostEdited && $('publichost').value !== (S.settings.public_host || '')) $('publichost').value = S.settings.public_host || '';
    $('savepath').textContent = S.settings.downloads_dir;
    $('savepath').title = S.settings.downloads_dir;
    const wanMode = (S.settings.network_mode || 'lan') === 'wan';
    const pubUrl = (S.settings.wan_profile || 'private_p2p') === 'public_url';
    if($('wanprofilefield')) $('wanprofilefield').style.display = wanMode ? '' : 'none';
    if($('publichostfield')) $('publichostfield').style.display = (wanMode && pubUrl) ? '' : 'none';
    if($('wanprofilehint')) $('wanprofilehint').textContent = pubUrl
      ? 'Public URL: run behind Cloudflare Tunnel/reverse proxy (HTTPS). Set Public host and share /public/file links.'
      : 'Private P2P: connect devices over Tailscale/VPN by reachable IP:port. Files transfer via LanX peer connection.';
  }
  const mode = (S.me.network_mode || 'lan');
  const isWan = mode === 'wan';
  const wanProfile = (S.me.wan_profile || 'private_p2p');
  const isPublicUrl = wanProfile === 'public_url';
  const modeLabel = !isWan ? 'LAN / Direct P2P' : (isPublicUrl ? 'WAN / Public URL' : 'WAN / Private P2P');
  $('meinfo').innerHTML = '<b>' + esc(S.me.name) + '</b> · ' + esc(S.me.ip) + ':' + esc(S.me.port) + ' · ' + esc(modeLabel);
  $('netcount').textContent = S.network.length + ' connected';
  if($('modechip')) $('modechip').textContent = modeLabel;
  if($('modehint')) $('modehint').textContent = !isWan
    ? 'LAN mode: UDP discovery auto-finds devices on the same Wi-Fi for direct P2P transfer.'
    : (isPublicUrl
      ? 'WAN Public URL: files stay local. Set Public host (Cloudflare Tunnel/HTTPS), then copy a public download link from a Public file.'
      : 'WAN Private P2P: use Tailscale/VPN reachable IP. Add device address, then Connect for direct P2P transfer.');
  if($('wanbox')) $('wanbox').style.display = isWan ? '' : 'none';
  const peerAddr = $('peeraddr');
  if(peerAddr) peerAddr.placeholder = isPublicUrl
    ? 'Optional: add peer by address (VPN/Tailscale IP:port)'
    : 'Add device address: 100.x.y.z:8321 or host:8321';
  const wanTip = document.querySelector('#wanbox small');
  if(wanTip) wanTip.innerHTML = isPublicUrl
    ? 'Public URL: set <b>Public host/domain</b> in Settings (Cloudflare Tunnel to <code>127.0.0.1:8321</code> recommended). Make file <b>Public</b>, copy link, share it. Recipient downloads via HTTPS/link.'
    : 'Private P2P: connect both devices via <b>Tailscale/VPN</b>, add peer IP:port, then Connect. File transfer stays P2P through LanX.';

  if(isHost && changed('nearby', S.nearby)){
    $('nearby').innerHTML = S.nearby.length ? S.nearby.map(d => {
      let button = '';
      if(d.status === 'connected') button = '<span class="badge public">Connected</span>';
      else if(d.status === 'outgoing') button = '<span class="badge selected">Pending</span>';
      else if(d.status === 'incoming') button = '<button class="ok icon-btn" data-accept="' + esc(d.id) + '" title="Accept">' + ICON.check + '</button> <button class="tiny icon-btn danger-icon" data-reject="' + esc(d.id) + '" title="Reject">' + ICON.close + '</button>';
      else button = '<button class="icon-btn" data-connect="' + esc(d.id) + '" title="Connect">' + ICON.connect + '</button>';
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
        '<button class="tiny icon-btn danger-icon" data-disconnect="' + esc(u.id) + '" title="Disconnect">' + ICON.disconnect + '</button>') + '</div>').join('')
      : '<div class="empty">No connections yet</div>';
  }

  $('mycount').textContent = (S.my_files.length + S.network_files.length) ? (S.my_files.length + S.network_files.length) + ' files' : '';
  if(changed('myfiles', [S.my_files, S.network])){
    const users = S.network.filter(u => u.id !== S.me.user_id);
    const pubFiles = S.my_files.filter(f => safeVis(f.visibility) !== 'private');
    const privFiles = S.my_files.filter(f => safeVis(f.visibility) === 'private');
    $('pubcount').textContent = String(pubFiles.length);
    $('privcount').textContent = String(privFiles.length);

    const renderMyRow = (f, allowCopyDl) => {
      const vis = safeVis(f.visibility);
      const sel = selectedUsers[f.id] || f.selected || [];
      const wanMode = S && S.me && S.me.network_mode === 'wan';
      return '<div style="padding:8px 0;border-bottom:1px solid var(--line)">' +
        '<div class="row" style="border:0;padding:0;flex-wrap:wrap"><div class="info"><b>' + esc(f.name) + '</b>' +
        '<small>' + fmt(f.size) + ' · <span class="badge ' + vis + '">' + esc(vis) + '</span></small></div>' +
        '<div class="row-actions">' +
        '<select class="vis-select" data-vis-sel="' + esc(f.id) + '" title="Change visibility">' +
        '<option value="private"' + (vis === 'private' ? ' selected' : '') + '>Private</option>' +
        '<option value="public"' + (vis === 'public' ? ' selected' : '') + '>Public</option>' +
        '<option value="selected"' + (vis === 'selected' ? ' selected' : '') + '>Selected</option>' +
        '</select>' +
        (allowCopyDl ? '<button class="tiny icon-btn" data-sharelink="' + esc(f.id) + '" title="' + (wanMode ? 'Copy public WAN download link' : 'Copy share link') + '" aria-label="Copy share link">' + ICON.copy + '</button>' +
          '<button class="tiny icon-btn" data-dlmy="' + esc(f.id) + '" title="Download" aria-label="Download">' + ICON.dl + '</button>' : '') +
        '<button class="tiny icon-btn danger-icon" data-delfile="' + esc(f.id) + '" title="Remove" aria-label="Remove">' + ICON.trash + '</button>' +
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

  $('netfilecount').textContent = String(S.network_files.length);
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
        '<button class="tiny icon-btn" data-copyurl="' + esc(f.id) + '" title="Copy link" aria-label="Copy link">' + ICON.copy + '</button>' +
        '<button class="icon-btn" data-dl="' + esc(f.id) + '" ' + (d && d.status === 'downloading' ? 'disabled' : '') + ' title="Download" aria-label="Download">' + ICON.dl + '</button>' +
        '<button class="tiny icon-btn danger-icon" data-hide="' + esc(f.id) + '" title="Remove" aria-label="Remove">' + ICON.trash + '</button>' +
        '</div></div>';
    }).join('') : '<div class="empty">No received files yet</div>';
  }

  if(isHost && changed('downloads', S.downloads)){
    $('downloads').innerHTML = S.downloads.length ? S.downloads.map(d =>
      '<div class="row" style="flex-wrap:wrap"><div class="info"><b>' + esc(d.name) + '</b><small>' + fmt(d.size) +
      ' · from ' + esc(d.from) + (d.path ? ' · ' + esc(d.path) : '') + '</small></div>' +
      '<div class="row-actions">' +
      (d.path ? '<button class="tiny icon-btn" data-copypath="' + esc(d.path) + '" title="Copy path" aria-label="Copy path">' + ICON.copy + '</button>' : '') +
      '<button class="tiny icon-btn" data-share="' + esc(d.name) + '" data-path="' + esc(d.path || '') + '" title="Share to My files" aria-label="Share">' + ICON.share + '</button>' +
      '<button class="tiny icon-btn danger-icon" data-deldl="' + esc(d.name) + '" data-path="' + esc(d.path || '') + '" title="Remove" aria-label="Remove">' + ICON.trash + '</button>' +
      '</div></div>').join('')
      : '<div class="empty">Nothing downloaded yet</div>';
  }

  if(changed('chat', S.chat)){
    const log = $('chatlog');
    const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 24;
    log.innerHTML = S.chat.length ? S.chat.map(m =>
      '<div class="msg ' + (m.mine ? 'mine' : '') + '"><span class="tag">' + esc(m.mine ? 'You' : (m.from || 'Peer')) + '</span><div>' + esc(m.text) + '</div></div>'
    ).join('') : '<div class="empty">No messages yet</div>';
    if(atBottom) log.scrollTop = log.scrollHeight;
  }
  if(isHost && $('dldirlabel') && S.settings.downloads_dir)
    $('dldirlabel').textContent = S.settings.downloads_dir;
  renderDownloader();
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

// Optional WAN "add device" controls: older UI versions ship without them.
if($('addpeerbtn') && $('peeraddr')){
  $('addpeerbtn').onclick = async () => {
    const addr = $('peeraddr').value.trim();
    if(!addr) return;
    $('addpeerbtn').disabled = true;
    const r = await api('/api/peer/add', {address: addr});
    $('addpeerbtn').disabled = false;
    if(r.ok){
      $('peeraddr').value = '';
      toast('Device found: ' + (r.peer && r.peer.name ? r.peer.name : addr) + '. Click Connect.');
      poll();
    }else{
      toast(r.error || 'Could not add device');
    }
  };
  $('peeraddr').addEventListener('keydown', e => { if(e.key === 'Enter') $('addpeerbtn').click(); });
}

function fileStreamUrl(fid){
  return location.origin + '/api/file/stream?id=' + encodeURIComponent(fid);
}

$('myfiles').onclick = async e => {
  const shareBtn = e.target.closest('[data-sharelink]');
  if(shareBtn){
    const r = await api('/api/file/share-link', {id: shareBtn.dataset.sharelink});
    if(r.ok && r.url) copyText(r.url, shareBtn, '✓ Download link copied');
    else toast(r.error || 'Could not create link');
    return;
  }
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
// Optional WAN settings controls: guarded so a missing element never aborts app.js.
if($('savenetmode')) $('savenetmode').onclick = async () => {
  const mode = $('netmode').value;
  const r = await api('/api/settings', {network_mode: mode});
  if(r.ok){ toast('Network mode saved: ' + (r.network_mode || mode).toUpperCase() + ' (restart recommended)'); poll(); }
  else toast(r.error || 'Could not save mode');
};
if($('savewanprofile')) $('savewanprofile').onclick = async () => {
  const wan_profile = $('wanprofile').value;
  const r = await api('/api/settings', {wan_profile});
  if(r.ok){ toast('WAN profile saved: ' + (r.wan_profile || wan_profile)); poll(); }
  else toast(r.error || 'Could not save WAN profile');
};
if($('savepublichost')) $('savepublichost').onclick = async () => {
  const host = $('publichost').value.trim();
  const r = await api('/api/settings', {public_host: host});
  if(r.ok){ publicHostEdited = false; $('publichost').value = r.public_host || ''; toast('Public host saved'); poll(); }
  else toast(r.error || 'Could not save public host');
};
if($('publichost')) $('publichost').addEventListener('input', () => { publicHostEdited = true; });
if($('netmode')) $('netmode').addEventListener('change', () => {
  const wanMode = $('netmode').value === 'wan';
  if($('wanprofilefield')) $('wanprofilefield').style.display = wanMode ? '' : 'none';
  const pubUrl = $('wanprofile') && $('wanprofile').value === 'public_url';
  if($('publichostfield')) $('publichostfield').style.display = (wanMode && pubUrl) ? '' : 'none';
});
if($('wanprofile')) $('wanprofile').addEventListener('change', () => {
  if(!$('netmode')) return;
  const wanMode = $('netmode').value === 'wan';
  const pubUrl = $('wanprofile').value === 'public_url';
  if($('publichostfield')) $('publichostfield').style.display = (wanMode && pubUrl) ? '' : 'none';
  if($('wanprofilehint')) $('wanprofilehint').textContent = pubUrl
    ? 'Public URL: run behind Cloudflare Tunnel/reverse proxy (HTTPS). Set Public host and share /public/file links.'
    : 'Private P2P: connect devices over Tailscale/VPN by reachable IP:port. Files transfer via LanX peer connection.';
});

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
      btn = '<button class="tiny icon-btn danger-icon" data-upcancel="' + j.id + '" title="Cancel">' + ICON.close + '</button>';
    }else if(j.status === 'uploading'){
      const spd = j.speed > 0 ? ' · ' + fmt(j.speed) + '/s' : '';
      meta = fmt(j.loaded) + ' / ' + fmt(j.size) + ' · ' + pct + '%' + spd;
      btn = '<button class="tiny icon-btn danger-icon" data-upcancel="' + j.id + '" title="Cancel">' + ICON.close + '</button>';
    }else if(j.status === 'processing'){
      meta = fmt(j.size) + ' · 100% · Finalizing & verifying…';
      btn = '<button class="tiny" disabled>…</button>';
    }else if(j.status === 'done'){
      meta = fmt(j.size) + ' · ✓ Uploaded';
      barCls = 'done';
      btn = '<button class="tiny icon-btn" data-updismiss="' + j.id + '" title="Dismiss">' + ICON.close + '</button>';
    }else if(j.status === 'cancelled'){
      meta = 'Cancelled';
      barCls = 'err';
      btn = '<button class="tiny icon-btn" data-updismiss="' + j.id + '" title="Dismiss">' + ICON.close + '</button>';
    }else{
      meta = '<span style="color:var(--danger)">' + esc(j.error || 'Upload failed') + '</span>';
      barCls = 'err';
      btn = '<button class="tiny icon-btn" data-updismiss="' + j.id + '" title="Dismiss">' + ICON.close + '</button>';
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

function saveTextToPrivate(rawText){
  const text = String(rawText || '').trim();
  if(!text) return;
  const slug = text.slice(0, 28).replace(/[^a-zA-Z0-9_-]+/g, '_').replace(/^_+|_+$/g, '');
  const stamp = new Date().toTimeString().slice(0, 8).replace(/:/g, '');
  const filename = (slug ? 'text_' + slug : 'note_' + stamp) + '.txt';
  const file = new File([text], filename, {type: 'text/plain;charset=utf-8'});
  addFiles([file]);
}

$('addnote').onclick = () => {
  const val = $('textnote').value.trim();
  if(!val){ toast('Type or paste text first'); $('textnote').focus(); return; }
  $('textnote').value = '';
  saveTextToPrivate(val);
};
$('textnote').addEventListener('keydown', e => {
  if(e.key === 'Enter'){
    e.preventDefault();
    $('addnote').click();
  }
});
$('pastenote').onclick = async () => {
  if(navigator.clipboard && navigator.clipboard.readText && window.isSecureContext){
    try{
      const clip = await navigator.clipboard.readText();
      if(clip && clip.trim()){
        saveTextToPrivate(clip);
        return;
      }
    }catch(e){}
  }
  const val = $('textnote').value.trim();
  if(val){
    $('textnote').value = '';
    saveTextToPrivate(val);
  }else{
    $('textnote').focus();
    toast('Press Ctrl+V in the text box, then click +');
  }
};

document.addEventListener('copy', () => {
  if(internalCopy) return;
  const toggle = $('autocopy');
  if(!toggle || !toggle.checked) return;
  let selected = '';
  const active = document.activeElement;
  if(active && (active.tagName === 'INPUT' || active.tagName === 'TEXTAREA')
      && typeof active.selectionStart === 'number'){
    selected = active.value.substring(active.selectionStart, active.selectionEnd);
  }else{
    const sel = window.getSelection();
    selected = sel ? sel.toString() : '';
  }
  if(selected && selected.trim()){
    saveTextToPrivate(selected);
  }
});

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

function stopQrTimer(){
  if(qrCountdownTimer){
    clearInterval(qrCountdownTimer);
    qrCountdownTimer = null;
  }
}

function startQrCountdown(){
  stopQrTimer();
  const update = () => {
    const left = Math.max(0, Math.round((qrExpiresAt - Date.now()) / 1000));
    const m = Math.floor(left / 60);
    const s = String(left % 60).padStart(2, '0');
    $('qrexpire').textContent = left > 0 ? ('Single-use · ' + m + ':' + s) : 'Expired — refresh';
    if(left <= 0) stopQrTimer();
  };
  update();
  qrCountdownTimer = setInterval(update, 1000);
}

async function loadQrTab(tab){
  activeQrTab = tab;
  $('qrtabs').querySelectorAll('button[data-qrtab]').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.qrtab === activeQrTab);
  });
  $('qrwifi').textContent = 'Wi-Fi: ' + (S ? S.me.ip : 'LAN');

  if(activeQrTab === 'portal'){
    stopQrTimer();
    const portalPort = (S && S.me.portal_port) ? S.me.portal_port : 4444;
    const portalUrl = 'http://' + (S ? S.me.ip : location.hostname) + ':' + portalPort;
    qrUrl = portalUrl;
    $('qrdesc').textContent = 'Scan to open the Download Page (Android APK, Windows, Linux, macOS).';
    $('qrexpire').textContent = 'Port :' + portalPort + ' · Public LAN';
    $('qrrefresh').style.display = 'none';
    const img = document.createElement('img');
    img.alt = 'Portal QR code';
    img.src = '/api/qr.svg?text=' + encodeURIComponent(portalUrl);
    img.onerror = () => toast('Could not load QR image');
    $('qrwrap').replaceChildren(img);
    $('qrlink').textContent = portalUrl;
    $('qrlink').title = portalUrl;
    return;
  }

  $('qrdesc').textContent = 'Scan with your phone camera to join LanX immediately.';
  $('qrrefresh').style.display = '';
  $('qrlink').textContent = 'Generating...';
  const r = await api('/api/qr', {});
  if(!r.url){ toast(r.error || 'Could not create QR'); return; }
  qrUrl = r.url;
  const img = document.createElement('img');
  img.alt = 'Pair QR code';
  img.src = r.svg ? 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(r.svg) : '/api/qr.svg?text=' + encodeURIComponent(r.url);
  img.onerror = () => toast('Could not load QR image');
  $('qrwrap').replaceChildren(img);
  $('qrlink').textContent = r.url;
  $('qrlink').title = r.url;
  qrExpiresAt = Date.now() + 600000;
  startQrCountdown();
}

$('qrbtn').onclick = () => {
  const hasPortal = Boolean(S && S.me && S.me.portal_port);
  const portalTabBtn = $('qrtabs').querySelector('[data-qrtab="portal"]');
  if(portalTabBtn) portalTabBtn.style.display = hasPortal ? '' : 'none';
  $('qrmodal').style.display = 'flex';
  loadQrTab(hasPortal ? 'portal' : 'pair');
};
$('qrtabs').onclick = e => {
  const b = e.target.closest('button[data-qrtab]');
  if(b) loadQrTab(b.dataset.qrtab);
};
$('qrrefresh').onclick = () => loadQrTab(activeQrTab);
bindModalClose('settingsmodal', 'settingsclose');
$('settingsbtn').onclick = () => { $('settingsmodal').style.display = 'flex'; };

$('filetabs').onclick = e => {
  const b = e.target.closest('button[data-ftab]');
  if(!b) return;
  activeFileTab = b.dataset.ftab;
  $('filetabs').querySelectorAll('button[data-ftab]').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.ftab === activeFileTab);
  });
  $('tab-public').style.display = activeFileTab === 'public' ? '' : 'none';
  $('tab-private').style.display = activeFileTab === 'private' ? '' : 'none';
  $('tab-received').style.display = activeFileTab === 'received' ? '' : 'none';
};

$('qrclose').onclick = () => { stopQrTimer(); $('qrmodal').style.display = 'none'; };
$('qrmodal').onclick = e => { if(e.target === $('qrmodal')){ stopQrTimer(); $('qrmodal').style.display = 'none'; } };
$('qrcopy').onclick = () => { copyText(qrUrl, $('qrcopy'), '✓ Link copied to clipboard'); };
$('portalchip').onclick = () => {
  const u = $('portalchip').dataset.url;
  if(u) window.location.href = u;
};
$('homelink').onclick = e => {
  e.preventDefault();
  localStorage.setItem('lanx-mode', 'p2p');
  window.location.href = location.origin + '/';
};

// ---------------------------------------------------------------------------
// Link Downloader mode (swap between P2P and URL downloader in the header).
// ---------------------------------------------------------------------------

function applyMode(mode, persist){
  activeMode = mode === 'downloader' ? 'downloader' : 'p2p';
  if(persist !== false) localStorage.setItem('lanx-mode', activeMode);
  const isDl = activeMode === 'downloader';
  if($('mode-p2p')) $('mode-p2p').style.display = isDl ? 'none' : '';
  if($('mode-downloader')) $('mode-downloader').style.display = isDl ? '' : 'none';
  $('modeswitch').querySelectorAll('[data-mode]').forEach(b => {
    b.classList.toggle('active', b.dataset.mode === activeMode);
  });
  if(isDl) poll();
}

function renderQualities(){
  const box = $('dlqualities');
  if(!box) return;
  const isAudio = dlFormat === 'mp3';
  const values = isAudio ? DL_AUDIO_QUALITIES : DL_VIDEO_QUALITIES;
  const available = dlInfo && Array.isArray(dlInfo.qualities) ? dlInfo.qualities : null;
  const label = q => isAudio ? q + ' kbps' : q + 'p';
  const options = ['best'].concat(values.map(String));
  if(!options.includes(dlQuality)) dlQuality = 'best';
  box.innerHTML = options.map(q => {
    const usable = q === 'best' || isAudio || !available || available.includes(Number(q));
    const text = q === 'best' ? (isAudio ? 'Best' : 'Best') : label(q);
    const title = !usable ? 'Not offered by this link' : (q === 'best' ? 'Highest available' : label(q));
    return '<button class="seg-tab' + (q === dlQuality ? ' active' : '') + '" data-q="' + q + '"' +
      (usable ? '' : ' disabled') + ' title="' + title + '">' + esc(text) + '</button>';
  }).join('');
  const hint = $('dlqualityhint');
  if(hint) hint.textContent = isAudio ? 'audio bitrate' : 'max resolution';
  const note = $('dlqualitynote');
  if(note){
    note.textContent = isAudio
      ? 'MP3 bitrate. "Best" extracts the highest-quality audio the source offers.'
      : 'Resolution is an upper limit — the best stream at or below it is used. Greyed options are not offered by the probed link.';
  }
}

function renderDlInfo(){
  const box = $('dlinfo');
  if(!box) return;
  if(!dlInfo){ box.style.display = 'none'; box.innerHTML = ''; return; }
  const secs = Number(dlInfo.duration) || 0;
  const dur = secs ? Math.floor(secs / 60) + ':' + String(Math.floor(secs % 60)).padStart(2, '0') : '';
  box.style.display = '';
  box.innerHTML = '<b>' + esc(dlInfo.title || 'Untitled') + '</b> ' +
    '<span>' + esc(dlInfo.extractor || 'link') + (dur ? ' · ' + dur : '') + '</span>' +
    (dlInfo.formats && dlInfo.formats.length ? '<div style="margin-top:4px">Formats: ' +
      esc(dlInfo.formats.slice(0, 6).join(', ')) + '</div>' : '');
}

function renderDownloader(){
  if(!S || !S.downloader || !$('dljobs')) return;
  const cap = S.downloader.capabilities || {};
  const jobs = S.downloader.jobs || [];
  const badge = $('dlcapbadge');
  if(badge) badge.textContent = cap.ready ? 'tools ready' : 'setup needed';
  const capBox = $('dlcap');
  if(capBox){
    capBox.className = 'dl-cap' + (cap.ready ? ' ok' : '');
    capBox.textContent = cap.ready
      ? 'yt-dlp ' + (cap.yt_dlp_version || '') + ' · ffmpeg ' + (cap.ffmpeg_version || '') + ' detected.'
      : (cap.hint || 'yt-dlp and ffmpeg are required for link downloads.');
  }
  if(!changed('dljobs', jobs)) return;
  const box = $('dljobs');
  if(!jobs.length){
    box.innerHTML = '<div class="empty">No downloads yet</div>';
    return;
  }
  box.innerHTML = jobs.map(j => {
    const active = j.status === 'downloading' || j.status === 'processing' || j.status === 'queued';
    const rawPct = parseInt(String(j.percent || '').replace('%', '').trim(), 10);
    const pct = active && !isNaN(rawPct) ? Math.max(0, Math.min(100, rawPct)) : (j.status === 'done' ? 100 : 0);
    const pctStr = active ? esc(j.percent && j.percent !== 'NA' ? j.percent : '0%') : '';
    const qLabel = !j.quality || j.quality === 'best' ? 'best'
      : (j.format === 'mp3' ? j.quality + ' kbps' : j.quality + 'p');
    const meta = [String(j.format || '').toUpperCase(), qLabel, j.size ? fmt(j.size) : '',
                  j.speed, j.eta].filter(Boolean).join(' · ');
    const action = active
      ? '<button class="tiny icon-btn" data-dlcancel="' + esc(j.id) + '" title="Cancel">' + ICON.close + '</button>'
      : (j.path ? '<button class="tiny icon-btn" data-dlcpath="' + esc(j.path) + '" title="Copy saved path">' + ICON.copy + '</button>' : '');
    return '<div class="dl-job"><div class="dl-job-head"><div class="info">' +
      '<b>' + esc(j.title || j.name || j.id) + '</b><small>' + esc(meta) +
      (j.error ? ' · ' + esc(j.error) : '') + '</small></div>' +
      '<span class="state ' + esc(j.status) + '">' + esc(j.status) + ' ' + pctStr + '</span>' +
      action + '</div>' +
      (active ? '<div class="bar"><i style="width:' + pct + '%"></i></div>' : '') +
      (j.path ? '<small style="color:var(--muted);word-break:break-all">' + esc(j.path) + '</small>' : '') +
      '</div>';
  }).join('');
}

async function probeLink(){
  const url = $('dlurl').value.trim();
  if(!url){ toast('Paste a link first'); $('dlurl').focus(); return; }
  $('dlprobe').disabled = true;
  const r = await api('/api/downloader/probe', {url});
  $('dlprobe').disabled = false;
  if(!r.ok){ dlInfo = null; renderDlInfo(); toast(r.error || 'Could not read that link'); return; }
  dlInfo = r.info || null;
  renderDlInfo();
  renderQualities();
  const n = dlInfo && dlInfo.qualities ? dlInfo.qualities.length : 0;
  toast('Link ready' + (n ? ' · ' + n + ' video qualities' : '') +
        (dlInfo && dlInfo.title ? ': ' + dlInfo.title : ''), true);
}

async function startLinkDownload(){
  const url = $('dlurl').value.trim();
  if(!url){ toast('Paste a link first'); $('dlurl').focus(); return; }
  $('dlstart').disabled = true;
  const r = await api('/api/downloader/start', {
    url: url, format: dlFormat, quality: dlQuality,
    name: dlInfo && dlInfo.title ? dlInfo.title : '',
    extractor: dlInfo && dlInfo.extractor ? dlInfo.extractor : '',
  });
  $('dlstart').disabled = false;
  if(!r.ok){ toast(r.error || 'Could not start download'); return; }
  toast('Download started (' + dlFormat.toUpperCase() + ')', true);
  $('dlurl').value = '';
  dlInfo = null;
  renderDlInfo();
  poll();
}

$('modeswitch').onclick = e => {
  const b = e.target.closest('[data-mode]');
  if(b) applyMode(b.dataset.mode);
};
$('dlformats').onclick = e => {
  const b = e.target.closest('[data-fmt]');
  if(!b) return;
  dlFormat = b.dataset.fmt;
  dlQuality = 'best';
  $('dlformats').querySelectorAll('[data-fmt]').forEach(x => x.classList.toggle('active', x === b));
  renderQualities();
};
$('dlqualities').onclick = e => {
  const b = e.target.closest('button[data-q]');
  if(!b || b.disabled) return;
  dlQuality = b.dataset.q;
  $('dlqualities').querySelectorAll('button[data-q]').forEach(x => x.classList.toggle('active', x === b));
};
$('dlurl').addEventListener('input', () => { dlInfo = null; renderDlInfo(); renderQualities(); });
$('dlurl').addEventListener('keydown', e => {
  if(e.key === 'Enter'){ e.preventDefault(); startLinkDownload(); }
});
$('dlpaste').onclick = async () => {
  try{
    const text = await navigator.clipboard.readText();
    if(!text || !text.trim()){ toast('Clipboard is empty'); return; }
    $('dlurl').value = text.trim();
    await probeLink();
  }catch(e){
    toast('Clipboard blocked — paste the link with Ctrl+V');
  }
};
$('dlprobe').onclick = probeLink;
$('dlstart').onclick = startLinkDownload;
$('dlclear').onclick = async () => {
  const r = await api('/api/downloader/clear', {});
  if(r.ok){ toast('Finished downloads cleared'); poll(); }
};
$('dljobs').onclick = e => {
  const cancel = e.target.closest('[data-dlcancel]');
  if(cancel){
    api('/api/downloader/cancel', {id: cancel.dataset.dlcancel}).then(r => {
      toast(r.ok ? 'Cancelled' : (r.error || 'Could not cancel'));
      poll();
    });
    return;
  }
  const path = e.target.closest('[data-dlcpath]');
  if(path) copyText(path.dataset.dlcpath, path, '✓ Path copied');
};
$('dldlchange').onclick = () => {
  if(!S) return;
  openDirBrowser(S.settings.downloads_dir, p => saveDefaultDir(p));
};

renderQualities();
applyMode(activeMode, false);
poll();
