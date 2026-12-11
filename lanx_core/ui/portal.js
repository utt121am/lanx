const $ = id => document.getElementById(id);

const ESC_MAP = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ESC_MAP[c]);

const ICON = {
  sun: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>',
  moon: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>',
  copy: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
  check: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
};

function fmt(n){
  if(!n) return '0 B';
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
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
    if(!btn.dataset.origHtml) btn.dataset.origHtml = btn.innerHTML;
    const hasText = Boolean(btn.textContent.trim());
    btn.innerHTML = hasText ? (ICON.check + ' <span>Copied!</span>') : ICON.check;
    btn.classList.add('copied');
    clearTimeout(btn._copyTimer);
    btn._copyTimer = setTimeout(() => {
      btn.innerHTML = btn.dataset.origHtml;
      btn.classList.remove('copied');
    }, 1800);
  }
  toast(toastMsg || 'Copied to clipboard', true);
}

function syncThemeIcon(){
  const isLight = document.body.classList.contains('light');
  $('theme').innerHTML = isLight ? ICON.moon : ICON.sun;
  $('theme').title = isLight ? 'Switch to dark theme' : 'Switch to light theme';
}

if(localStorage.getItem('lanx-theme') === 'light') document.body.classList.add('light');
syncThemeIcon();
$('theme').onclick = () => {
  const on = document.body.classList.toggle('light');
  localStorage.setItem('lanx-theme', on ? 'light' : 'dark');
  syncThemeIcon();
};

$('homelink').onclick = e => {
  e.preventDefault();
  const port = PORTAL && PORTAL.main_port ? PORTAL.main_port : 8321;
  window.location.href = location.protocol + '//' + location.hostname + ':' + port + '/';
};

function detectOS(){
  const ua = (navigator.userAgent || '').toLowerCase();
  if(ua.includes('android')) return 'android';
  if(ua.includes('windows')) return 'windows';
  if(ua.includes('mac os') || ua.includes('macintosh')) return 'macos';
  if(ua.includes('linux')) return 'linux';
  return 'python';
}

const OS_LABELS = {
  windows: 'Windows',
  linux: 'Linux',
  macos: 'macOS',
  android: 'Android',
  python: 'Python / Universal',
  all: 'All Platforms & Files',
};

const OS_NOTES = {
  windows: 'Recommended: Download the Windows .zip and double-click Run-LanX.bat, or use the PowerShell installer.',
  linux: 'Recommended: Install the .deb package on Debian/Ubuntu, run the single-file lanx.pyz executable, or use the Bash installer.',
  macos: 'Recommended: Download the macOS .zip and double-click LanX.command, or run the Terminal installer.',
  android: 'Recommended: Install the LanX Android APK directly, or use Termux for a full Python node.',
  python: 'Universal Python Wheel (.whl), single-file executable (.pyz), and source bundle (.zip) for any OS.',
  all: 'All downloadable installers, executables, scripts, and the signed Android APK hosted on this node.',
};

let PORTAL = null;
const detectedOS = detectOS();
let currentOS = detectedOS;

function absUrl(url){
  if(!url) return '';
  try{ return new URL(url, location.origin).href; }catch(e){ return url; }
}

function renderQr(pkg){
  const panel = $('qrpanel');
  if(!pkg){
    panel.style.display = 'none';
    return;
  }
  panel.style.display = 'flex';
  const url = absUrl(pkg.url);
  $('qrdesc').textContent = 'Scan to download ' + pkg.filename + ' (' + (OS_LABELS[currentOS] || currentOS) + ').';
  $('qrlink').textContent = url;
  $('qrlink').title = url;
  $('qropen').href = pkg.url;
  $('qropen').setAttribute('download', pkg.filename || '');
  $('qrcopy').dataset.copy = url;

  const img = document.createElement('img');
  img.alt = 'Download QR code';
  img.style.width = '160px';
  img.style.height = '160px';
  img.style.display = 'block';
  img.src = '/api/qr.svg?text=' + encodeURIComponent(url);
  img.onerror = () => { $('qrwrap').innerHTML = '<div class="empty" style="padding:8px">QR unavailable</div>'; };
  $('qrwrap').replaceChildren(img);
}

function render(){
  if(!PORTAL) return;
  $('portalhost').innerHTML = '<span class="pulse-dot"></span>Hosted by <b>' + esc(PORTAL.host_name) + '</b> · v' + esc(PORTAL.version);
  $('detectedbadge').textContent = 'Detected: ' + (OS_LABELS[detectedOS] || detectedOS);

  $('ostabs').querySelectorAll('button[data-os]').forEach(btn => {
    btn.className = 'os-tab' + (btn.dataset.os === currentOS ? ' active' : '');
  });

  $('osnote').textContent = OS_NOTES[currentOS] || '';

  const allPkgs = PORTAL.packages || [];
  const pkgs = currentOS === 'all' ? allPkgs : allPkgs.filter(p => p.os === currentOS);
  const primary = pkgs[0];
  renderQr(primary);
  if(primary){
    $('herotitle').textContent = currentOS === 'all'
      ? 'All LanX Downloads'
      : ('LanX for ' + (OS_LABELS[currentOS] || currentOS));
    $('herodesc').textContent = primary.title + ' (' + primary.filename + ' · ' + fmt(primary.size) + ')';
    $('herocta').innerHTML =
      '<a class="btn btn-lg" href="' + esc(primary.url) + '" download="' + esc(primary.filename) + '">' +
      'Download ' + esc(primary.filename) + '</a>' +
      '<button class="ghost btn-lg" data-copy="' + esc(primary.note) + '">Copy command</button>';
  }else{
    $('herotitle').textContent = 'LanX Downloads';
    $('herodesc').textContent = 'Pick another platform below.';
    $('herocta').innerHTML = '';
  }

  $('pkglist').innerHTML = pkgs.length ? pkgs.map((p, idx) => {
    const osTag = currentOS === 'all'
      ? '<span class="badge private">' + esc(OS_LABELS[p.os] || p.os) + '</span> '
      : '';
    const badge = p.native
      ? '<span class="badge public">APK / Native</span>'
      : (idx === 0 && currentOS !== 'all' ? '<span class="badge public">Recommended</span>' : '<span class="badge selected">Ready</span>');
    const hash = p.sha256 ? ' · sha256: ' + esc(p.sha256.slice(0, 10)) + '…' : '';
    return '<div class="pkg-card' + (idx === 0 ? ' featured' : '') + '">' +
      '<div class="pkg-head"><div><b>' + esc(p.title) + '</b>' +
      '<span class="pkg-meta"><code>' + esc(p.filename) + '</code> · ' + fmt(p.size) + hash + '</span></div>' +
      '<div style="display:flex;gap:4px;align-items:center">' + osTag + badge + '</div></div>' +
      '<div class="cmd-box"><code title="' + esc(p.note) + '">' + esc(p.note) + '</code>' +
      '<button class="tiny icon-btn" data-copy="' + esc(p.note) + '" title="Copy command">' + ICON.copy + '</button></div>' +
      '<div class="pkg-foot"><span class="pkg-meta">' + (p.native ? 'Direct device package' : 'Generated by host') + '</span>' +
      '<div style="display:flex;gap:6px;flex-wrap:wrap">' +
      '<button class="ghost tiny" data-qr="' + esc(p.url) + '" data-fn="' + esc(p.filename) + '" data-title="' + esc(p.title) + '">QR</button>' +
      '<a class="btn" href="' + esc(p.url) + '" download="' + esc(p.filename) + '">Download</a>' +
      '</div></div>' +
      '</div>';
  }).join('') : '<div class="empty">No packages available for this OS</div>';
}

$('ostabs').onclick = e => {
  const b = e.target.closest('button[data-os]');
  if(!b) return;
  currentOS = b.dataset.os;
  render();
};

document.addEventListener('click', e => {
  const qrBtn = e.target.closest('button[data-qr]');
  if(qrBtn){
    const url = absUrl(qrBtn.dataset.qr);
    const filename = qrBtn.dataset.fn || 'file';
    renderQr({url, filename, title: qrBtn.dataset.title || filename});
    $('qrpanel').scrollIntoView({behavior: 'smooth', block: 'nearest'});
    return;
  }
  const b = e.target.closest('button[data-copy]');
  if(!b) return;
  copyText(b.dataset.copy, b, '✓ Copied to clipboard');
});

fetch('/api/packages')
  .then(r => r.json())
  .then(data => {
    PORTAL = data;
    render();
  })
  .catch(() => {
    $('pkglist').innerHTML = '<div class="empty">Could not load package list</div>';
  });
