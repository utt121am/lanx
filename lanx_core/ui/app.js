const $ = id => document.getElementById(id);

let S = null, nameEdited = false, dirEdited = false, qrUrl = '';
let selectedUsers = {}, lastDlKey = '', lastChatKey = '', firstPoll = true;
let cache = {}, pendingDlId = '', dirBrowserPath = '', dirBrowserCb = null;
let dirParentPath = null, polling = false;
let uploadJobs = [], nextUploadId = 1;
const _savedMode = localStorage.getItem('lanx-mode');
let activeMode = (_savedMode === 'downloader' || _savedMode === 'calculator') ? _savedMode : 'p2p';
let ciUnit = 'year';
let ciChartType = 'area';
let ciLastSummary = '';
let ciLastData = null;
let dlFormat = 'mp3', dlQuality = 'best', dlInfo = null;
let dlSelected = '', dlHistFilter = 'all', dlMainTab = 'details';
let dlReady = false, dlProbing = false, dlStarting = false;
const DL_VIDEO_QUALITIES = [144, 240, 360, 480, 720, 1080, 1440, 2160];
const DL_AUDIO_QUALITIES = [64, 128, 192, 320];
let bulkSelected = {private: new Set(), public: new Set(), received: new Set()};
let bulkMode = null; // {action:'download', ids:[], tab:'private'|'public'|'received'}

const ESC_MAP = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ESC_MAP[c]);
const safeVis = v => (v === 'public' || v === 'selected' || v === 'private') ? v : 'private';
const thumbUrl = (url, download) => '/api/downloader/thumbnail?url=' +
  encodeURIComponent(String(url || '')) + (download ? '&download=1' : '');
const dlFileUrl = (id, inline) => '/api/downloader/file?id=' +
  encodeURIComponent(String(id || '')) + (inline ? '&inline=1' : '');
const dlActive = j => ['queued', 'downloading', 'processing'].includes(j && j.status);
let previewDlItem = null;

const DL_SOURCE_KEYS = ['youtube', 'facebook', 'instagram', 'tiktok', 'twitter',
  'reddit', 'vimeo', 'soundcloud', 'spotify', 'telegram', 'whatsapp',
  'pinterest', 'twitch', 'linkedin'];

function sourceIcon(source){
  const value = String(source || '').toLowerCase();
  const key = DL_SOURCE_KEYS.find(k => value.includes(k)) || 'web';
  const svg = inner => '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">' + inner + '</svg>';
  if(key === 'youtube') return svg('<rect x="2" y="5" width="20" height="14" rx="4" fill="#ff0033"/><path d="M10 9l6 3-6 3z" fill="#fff"/>');
  if(key === 'facebook') return svg('<rect x="2" y="2" width="20" height="20" rx="5" fill="#1877f2"/><text x="12" y="17.5" text-anchor="middle" font-size="15" font-weight="700" font-family="Arial,sans-serif" fill="#fff">f</text>');
  if(key === 'instagram') return svg('<rect x="2" y="2" width="20" height="20" rx="5" fill="#e1306c"/><circle cx="12" cy="12" r="4.5" fill="none" stroke="#fff" stroke-width="2"/><circle cx="17" cy="7" r="1.2" fill="#fff"/>');
  if(key === 'tiktok') return svg('<rect x="2" y="2" width="20" height="20" rx="5" fill="#111"/><path d="M13.5 4v10.5a3.3 3.3 0 1 1-2.8-3.3V8.8a6 6 0 1 0 5.3 5.9V7.6a4.8 4.8 0 0 0 3 1.5V6a3 3 0 0 1-3-2z" fill="#fff"/><circle cx="17" cy="6" r="1" fill="#25f4ee"/><circle cx="18" cy="8" r="1" fill="#fe2c55"/>');
  if(key === 'twitter' || value.includes(' x ')) return svg('<rect x="2" y="2" width="20" height="20" rx="5" fill="#000"/><path d="M6.5 6.5l11 11M17.5 6.5l-11 11" stroke="#fff" stroke-width="2" stroke-linecap="round"/>');
  if(key === 'reddit') return svg('<circle cx="12" cy="12" r="10" fill="#ff4500"/><circle cx="12" cy="13" r="5.5" fill="#fff"/><circle cx="9.7" cy="12.2" r="1" fill="#ff4500"/><circle cx="14.3" cy="12.2" r="1" fill="#ff4500"/><path d="M9.5 15.2q2.5 1.8 5 0" stroke="#ff4500" stroke-width="1.2" fill="none" stroke-linecap="round"/>');
  if(key === 'vimeo') return svg('<rect x="2" y="2" width="20" height="20" rx="5" fill="#1ab7ea"/><text x="12" y="17.5" text-anchor="middle" font-size="15" font-weight="700" font-family="Arial,sans-serif" fill="#fff">v</text>');
  if(key === 'soundcloud') return svg('<rect x="2" y="2" width="20" height="20" rx="5" fill="#ff5500"/><path d="M5 14h2v4H5zM8 12h2v6H8zM11 10h2v8h-2zM14 8h2v10h-2z" fill="#fff"/><path d="M16 10a4 4 0 0 1 3 6" stroke="#fff" stroke-width="1.5" fill="none" stroke-linecap="round"/>');
  if(key === 'spotify') return svg('<circle cx="12" cy="12" r="10" fill="#1db954"/><path d="M6.5 9.5c4-1.2 8-.8 11 1M7 12.5c3.4-.9 6.8-.6 9.4 1M7.5 15.5c2.8-.7 5.5-.5 7.8.8" stroke="#08280f" stroke-width="1.5" fill="none" stroke-linecap="round"/>');
  if(key === 'telegram') return svg('<circle cx="12" cy="12" r="10" fill="#229ed9"/><path d="M6 12l12-5.5-3.2 12-3.1-4.2-5.7 2.7 3-4.2z" fill="#fff"/>');
  if(key === 'whatsapp') return svg('<circle cx="12" cy="12" r="10" fill="#25d366"/><path d="M9 7.5c-1.5 1.7-1.8 4.3-.4 6.3 1.4 2 3.9 2.7 6 1.6l1.3 1.3 1.6-.5.4-2.3-2-1-1.2 1a5.6 5.6 0 0 1-2.9-2.9l1-1.2-1-2z" fill="#fff"/>');
  if(key === 'pinterest') return svg('<circle cx="12" cy="12" r="10" fill="#e60023"/><text x="12" y="17" text-anchor="middle" font-size="14" font-weight="700" font-family="Georgia,serif" fill="#fff">P</text>');
  if(key === 'twitch') return svg('<rect x="2" y="2" width="20" height="20" rx="5" fill="#9146ff"/><path d="M6 6h11v8l-3 3h-3l-2 2v-2H6z" fill="#fff"/><path d="M12 8v5M15 8v5" stroke="#9146ff" stroke-width="1.5"/>');
  if(key === 'linkedin') return svg('<rect x="2" y="2" width="20" height="20" rx="5" fill="#0a66c2"/><text x="12" y="16.5" text-anchor="middle" font-size="11" font-weight="700" font-family="Arial,sans-serif" fill="#fff">in</text>');
  return svg('<circle cx="12" cy="12" r="10" fill="#64748b"/><circle cx="12" cy="12" r="4" fill="none" stroke="#fff" stroke-width="1.4"/><path d="M8 12h8M12 8c2 2 2 6 0 8M12 8c-2 2-2 6 0 8" stroke="#fff" stroke-width="1.1" fill="none"/>');
}

function sourceBadge(source){
  return '<span class="src-badge" title="' + esc(source || 'Web link') + '">' + sourceIcon(source) + '</span>';
}

function downloadTextFile(name, text){
  const raw = String(name || 'download').replace(/[<>:"/\\|?*\x00-\x1f]/g, '_').trim();
  const filename = (raw.slice(0, 90) || 'download').replace(/\.txt$/i, '') + '.txt';
  const url = URL.createObjectURL(new Blob([String(text == null ? '' : text)],
    {type: 'text/plain;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function dlButtonBusy(btn, busy, label){
  if(!btn) return;
  if(busy){
    if(!btn.dataset.normalHtml) btn.dataset.normalHtml = btn.innerHTML;
    btn.innerHTML = '<i class="spinner small"></i>' + (label ? '<span>' + esc(label) + '</span>' : '');
    btn.disabled = true;
  }else{
    if(btn.dataset.normalHtml){
      btn.innerHTML = btn.dataset.normalHtml;
      delete btn.dataset.normalHtml;
    }
    btn.disabled = false;
  }
}

function dlCopyField(btn, field, item){
  const text = field === 'url' ? ((item && (item.webpage_url || item.url)) || '')
    : field === 'path' ? ((item && item.path) || '')
    : ((item && item[field]) || '');
  if(!text){ toast('Nothing to copy yet'); return; }
  const labels = {title: 'Title', description: 'Description', url: 'Link', path: 'Path'};
  copyText(text, btn, '✓ ' + (labels[field] || 'Text') + ' copied');
}

function dlInlineActions(item, fields){
  return '<span class="inline-actions">' + fields.map(field => {
    const labels = {title: 'Copy title', description: 'Copy description', url: 'Copy link', path: 'Copy path'};
    const dlLabels = {title: 'Download title as .txt', description: 'Download description as .txt'};
    return '<button class="inline-btn" data-dlcopy="' + field + '" title="' +
      (labels[field] || 'Copy') + '" aria-label="' + (labels[field] || 'Copy') + '">' +
      ICON.copy + '</button>' +
      (dlLabels[field] ? '<button class="inline-btn" data-dldownload="' + field +
        '" title="' + dlLabels[field] + '" aria-label="' + dlLabels[field] + '">' +
        ICON.dl + '</button>' : '');
  }).join('') + '</span>';
}

function dlThumbBlock(item, imgClass, id){
  if(!item || !item.thumbnail) return '';
  const href = esc(thumbUrl(item.thumbnail, true));
  const name = 'thumbnail-' + esc(id || 'image');
  return '<div class="thumb-col">' +
    '<span class="thumb-wrap"><img class="' + imgClass + '" data-thumb src="' +
    esc(thumbUrl(item.thumbnail)) + '" alt="Thumbnail"><i class="spinner"></i></span>' +
    '<a class="thumb-download-btn" href="' + href + '" download="' + name +
    '" title="Download thumbnail image">' +
    ICON.dl + '<span>Download thumbnail</span></a>' +
    '</div>';
}

function setDlMainTab(tab){
  dlMainTab = tab === 'format' ? 'format' : 'details';
  const tabs = $('dlmainTabs');
  if(tabs){
    tabs.querySelectorAll('[data-mtab]').forEach(btn => {
      const active = btn.dataset.mtab === dlMainTab;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
  }
  const format = $('dlmainPaneFormat'), details = $('dlmainPaneDetails');
  if(details) details.style.display = dlMainTab === 'details' ? '' : 'none';
  if(format) format.style.display = dlMainTab === 'format' ? '' : 'none';
}

function syncDlMainTabsDisabled(){
  const tabs = $('dlmainTabs');
  if(!tabs) return;
  const busy = !dlReady || dlProbing || dlStarting;
  tabs.querySelectorAll('[data-mtab]').forEach(btn => {
    btn.disabled = busy;
  });
}

const ICON = {
  copy: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
  check: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
  dl: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>',
  trash: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>',
  share: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/></svg>',
  close: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>',
  connect: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="8.5" cy="7" r="4"/><line x1="20" y1="8" x2="20" y2="14"/><line x1="23" y1="11" x2="17" y2="11"/></svg>',
  disconnect: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>',
  sun: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>',
  moon: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>',
  folder: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>',
  file: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>',
  video: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2.5" y="5" width="14" height="14" rx="3"/><path d="M16.5 9l4-2.2v10.4l-4-2.2z"/><polygon points="8 9 12 12 8 15 8 9" fill="currentColor" stroke="none"/></svg>',
  audio: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18V6l10-2v12"/><circle cx="7" cy="18" r="2.5"/><circle cx="17" cy="16" r="2.5"/><path d="M9 10l10-2" /></svg>',
  image: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>',
  text: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7z"/><polyline points="14 2 14 8 20 8"/><line x1="8.2" y1="13" x2="15.8" y2="13"/><line x1="8.2" y1="16.5" x2="13.8" y2="16.5"/><line x1="8.2" y1="9.5" x2="10.5" y2="9.5"/></svg>',
  archive: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="21 8 21 21 3 21 3 8"/><rect x="1" y="3" width="22" height="5"/><line x1="10" y1="12" x2="14" y2="12"/></svg>',
  pin: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg>',
  tag: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/></svg>',
};

let activeFileTab = 'private';
let activeQrTab = 'pair', qrCountdownTimer = null, qrExpiresAt = 0;
let internalCopy = false;
let fileFilter = {q: '', type: 'all'};
let tagModalFid = '', tagDraft = [];

function tabFiles(tab){
  if(!S) return [];
  if(tab === 'private') return (S.my_files || []).filter(f => safeVis(f.visibility) === 'private');
  if(tab === 'public') return (S.my_files || []).filter(f => safeVis(f.visibility) !== 'private');
  return (S.network_files || []);
}
function fileKind(name){
  const ext = fileExt(name);
  if(['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp', 'avif', 'heic', 'heif', 'ico', 'tif', 'tiff'].includes(ext)) return 'photo';
  if(['mp4', 'mkv', 'webm', 'mov', 'avi', 'm4v', 'ogv', 'flv', 'wmv'].includes(ext)) return 'video';
  if(['mp3', 'wav', 'flac', 'aac', 'ogg', 'm4a', 'opus', 'wma'].includes(ext)) return 'audio';
  if(isTextName(name)) return 'text';
  if(['pdf', 'doc', 'docx', 'odt', 'rtf', 'xls', 'xlsx', 'ods', 'ppt', 'pptx', 'odp', 'epub', 'pages', 'numbers', 'key'].includes(ext)) return 'document';
  if(['zip', 'tar', 'gz', 'tgz', '7z', 'rar', 'xz', 'bz2', 'deb', 'rpm', 'whl', 'apk', 'dmg', 'iso'].includes(ext)) return 'archive';
  return 'other';
}
function matchesFileFilter(file){
  const rawQ = String(fileFilter.q || '').trim().toLowerCase();
  const type = fileFilter.type || 'all';
  if(type !== 'all' && fileKind(file.name) !== type) return false;
  if(!rawQ) return true;
  const tags = Array.isArray(file.tags) ? file.tags.map(t => String(t).toLowerCase()) : [];
  if(rawQ.startsWith('#')){
    const tq = rawQ.slice(1).trim();
    return !tq || tags.some(t => t.includes(tq));
  }
  const hay = ((file.name || '') + ' ' + (file.owner_name || '') + ' ' + tags.join(' ')).toLowerCase();
  return hay.includes(rawQ);
}
function collectAllTags(files){
  const counts = new Map();
  const labels = new Map();
  (files || []).forEach(f => {
    (Array.isArray(f.tags) ? f.tags : []).forEach(raw => {
      const tag = String(raw || '').trim();
      if(!tag) return;
      const key = tag.toLowerCase();
      counts.set(key, (counts.get(key) || 0) + 1);
      if(!labels.has(key)) labels.set(key, tag);
    });
  });
  return [...counts.entries()]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([key, count]) => ({key, label: labels.get(key), count}));
}
function renderTagSuggestions(){
  const box = $('tagsuggestions');
  if(!box || !S) return;
  const activeTags = collectAllTags(tabFiles(activeFileTab));
  const rawQ = String(fileFilter.q || '').trim().toLowerCase();
  const qTag = rawQ.startsWith('#') ? rawQ.slice(1).trim() : rawQ;
  const matchedActive = qTag ? activeTags.filter(t => t.key.includes(qTag)) : activeTags;
  const activeKeys = new Set(activeTags.map(t => t.key));

  const otherMatched = [];
  if(qTag){
    ['private', 'public', 'received'].forEach(tab => {
      if(tab === activeFileTab) return;
      collectAllTags(tabFiles(tab)).forEach(t => {
        if(t.key.includes(qTag) && !activeKeys.has(t.key) && !otherMatched.some(x => x.key === t.key)){
          otherMatched.push({...t, tab});
        }
      });
    });
  }

  const list = matchedActive.slice(0, 16);
  const otherList = otherMatched.slice(0, 6);
  if(!list.length && !otherList.length){
    box.style.display = 'none';
    box.innerHTML = '';
    return;
  }
  const tabNames = {private: 'Private', public: 'Public', received: 'Received'};
  box.style.display = 'flex';
  box.innerHTML = '<span class="tag-suggest-label">' + (qTag ? 'Matching tags:' : 'Tags:') + '</span>' +
    list.map(t => {
      const active = rawQ === ('#' + t.key) || rawQ === t.key;
      return '<button type="button" class="tag-chip' + (active ? ' active' : '') + '" data-suggesttag="' + esc(t.label) + '" title="Filter by #' + esc(t.label) + '">' +
        '#' + esc(t.label) + ' <small>' + t.count + '</small></button>';
    }).join('') +
    otherList.map(t =>
      '<button type="button" class="tag-chip" data-suggesttag="' + esc(t.label) + '" data-suggesttab="' + esc(t.tab) + '" title="Switch to ' + esc(tabNames[t.tab]) + ' and filter by #' + esc(t.label) + '">' +
      '#' + esc(t.label) + ' <small>' + esc(tabNames[t.tab]) + '</small></button>'
    ).join('');
}
function renderFileTags(tags){
  const list = Array.isArray(tags) ? tags : [];
  if(!list.length) return '';
  return '<div class="file-tags">' + list.map(t =>
    '<button type="button" class="file-tag" data-filtertag="' + esc(t) + '" title="Search #' + esc(t) + '">#' + esc(t) + '</button>'
  ).join('') + '</div>';
}
function visibleTabFiles(tab){
  return tabFiles(tab).filter(matchesFileFilter);
}
function currentTabIds(){
  return visibleTabFiles(activeFileTab).map(f => f.id);
}
function selectedIdsForTab(tab){
  const ids = tabFiles(tab).map(f => f.id);
  const set = bulkSelected[tab] || new Set();
  return ids.filter(id => set.has(id));
}
function pruneBulkSelection(){
  if(!S) return;
  const valid = {
    private: new Set(tabFiles('private').map(f=>f.id)),
    public: new Set(tabFiles('public').map(f=>f.id)),
    received: new Set(tabFiles('received').map(f=>f.id)),
  };
  ['private','public','received'].forEach(tab => {
    bulkSelected[tab] = new Set([...bulkSelected[tab]].filter(id => valid[tab].has(id)));
  });
}
function renderBulkBar(){
  const bar = $('bulkbar'); if(!bar || !S) return;
  const ids = currentTabIds();
  const set = bulkSelected[activeFileTab] || new Set();
  const selVisible = ids.filter(id => set.has(id));
  const selAllCount = selectedIdsForTab(activeFileTab).length;
  $('bulkcount').textContent = selAllCount + ' selected' + (selAllCount !== selVisible.length ? ' (' + selVisible.length + ' shown)' : '');
  const all = ids.length > 0 && selVisible.length === ids.length;
  const some = selVisible.length > 0 && !all;
  $('selectall').checked = all;
  $('selectall').indeterminate = some;
  $('selectalllabel').textContent = all ? 'Unselect all' : 'Select all';
  const isHost = S && S.me && S.me.role === 'host';
  const mine = activeFileTab !== 'received';
  $('bulkpublic').style.display = mine ? '' : 'none';
  $('bulkprivate').style.display = mine ? '' : 'none';
  $('bulkdelete').style.display = (mine || isHost || activeFileTab === 'received') ? '' : 'none';
  $('bulkdelete').textContent = mine ? 'Delete' : 'Remove';
  const hasSel = selAllCount > 0;
  $('bulkdl').disabled = !hasSel;
  $('bulkdelete').disabled = !hasSel;
  $('bulkpublic').disabled = !hasSel;
  $('bulkprivate').disabled = !hasSel;
  const hasFilter = Boolean((fileFilter.q || '').trim() || (fileFilter.type && fileFilter.type !== 'all'));
  if($('filefilterclear')) $('filefilterclear').disabled = !hasFilter;
}
function getFileById(fid){
  if(!S) return null;
  return (S.my_files||[]).find(x=>x.id===fid) || (S.network_files||[]).find(x=>x.id===fid) || null;
}
function nameForIds(ids){
  if(ids.length === 1){
    const f = getFileById(ids[0]);
    return f ? f.name : 'file';
  }
  return 'LanX-files-' + ids.length + '.zip';
}

function fileIcon(name){
  const ext = fileExt(name);
  if(['mp4', 'mkv', 'webm', 'mov', 'avi', 'm4v', 'ogv', 'flv', 'wmv'].includes(ext)) return ['video', ICON.video];
  if(['mp3', 'wav', 'flac', 'aac', 'ogg', 'm4a', 'opus', 'wma'].includes(ext)) return ['audio', ICON.audio];
  if(['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp', 'avif', 'heic', 'heif', 'ico', 'tif', 'tiff'].includes(ext)) return ['image', ICON.image];
  if(['zip', 'tar', 'gz', 'tgz', '7z', 'rar', 'xz', 'bz2', 'deb', 'rpm', 'whl', 'apk', 'dmg', 'iso'].includes(ext)) return ['archive', ICON.archive];
  return ['doc', ICON.file];
}

function fileBadge(name, fid, extraCls){
  const kindMap = {photo: 'image', video: 'video', audio: 'audio', text: 'text', document: 'doc', archive: 'archive', other: 'doc'};
  const kind = kindMap[fileKind(name)] || fileIcon(name)[0];
  const svg = ({video: ICON.video, audio: ICON.audio, image: ICON.image, archive: ICON.archive, text: ICON.text, doc: ICON.file}[kind] || ICON.file);
  const cls = 'ficon ficon-' + kind + (extraCls ? ' ' + extraCls : '');
  const preview = fid ? filePreview(fid, name) : '';
  if(preview){
    return '<button type="button" class="' + cls + ' has-preview" data-preview="' + esc(fid) + '" title="' + esc(name) + '">' +
      preview + '<span class="ficon-fallback">' + svg + '</span></button>';
  }
  return '<span class="' + cls + '" title="' + esc(name) + '">' + svg + '</span>';
}

function fileKindLabel(name){
  const labels = {photo: 'Photo', video: 'Video', audio: 'Audio', text: 'Text', document: 'Document', archive: 'Archive'};
  return labels[fileKind(name)] || '';
}

function fileExt(name){
  return (String(name || '').split('.').pop() || '').toLowerCase();
}
function isImageName(name){ return ['png','jpg','jpeg','gif','webp','bmp','avif','svg'].includes(fileExt(name)); }
function isVideoName(name){ return ['mp4','webm','mov','m4v','ogv'].includes(fileExt(name)); }
function isAudioName(name){ return ['mp3','wav','ogg','m4a','aac','flac','opus'].includes(fileExt(name)); }
function isTextName(name){ 
  const ext = fileExt(name);
  if(['txt','md','log','json','csv','xml','yaml','yml','ini','cfg','conf','py','js','ts','html','css','sh'].includes(ext)) return true;
  // Treat extension-less text notes (created from "Add text") as text items.
  const n = String(name || '');
  return !!n && !n.includes('.') && n.length <= 60;
}
function isTextNoteItem(name){
  const ext = fileExt(name);
  if(ext === 'txt' || ext === 'md' || ext === 'log') return true;
  const n = String(name || '');
  return !!n && !n.includes('.') && n.length <= 60;
}
function downloadNameForText(name){
  const n = String(name || 'note');
  if(/\.(txt|md|log)$/i.test(n)) return n;
  // sanitize to a safe filename
  const base = n.replace(/[\\/:*?"<>|]+/g, '_').trim() || 'note';
  return base + '.txt';
}
async function copyTextItem(fid, btn){
  try{
    const r = await fetch(fileStreamUrl(fid));
    if(!r.ok) throw new Error('fetch failed');
    const text = await r.text();
    await copyText(text, btn, '✓ Text copied');
  }catch(e){
    toast('Could not copy text');
  }
}
function filePreview(fid, name){
  const url = fileStreamUrl(fid);
  if(isImageName(name)){
    return '<img class="file-thumb" loading="lazy" src="' + esc(url) + '" alt="">';
  }
  if(isVideoName(name)){
    // lightweight muted preview frame; click opens full preview modal
    return '<video class="file-thumb" muted preload="metadata" src="' + esc(url) + '#t=0.1"></video>';
  }
  return '';
}

function openFilePreview(fid){
  const f = getFileById(fid);
  if(!f) return;
  previewDlItem = null;
  const url = fileStreamUrl(fid);
  const name = f.name || 'file';
  const body = $('previewbody');
  const title = $('previewtitle');
  const meta = $('previewmeta');
  title.textContent = name;
  meta.textContent = fmt(f.size || 0) + (f.owner_name ? ' · from ' + f.owner_name : '');
  $('previewdownload').style.display = '';
  $('previewdownload').dataset.fid = fid;
  $('previewopen').style.display = '';
  $('previewopen').href = url;
  let html = '';
  if(isImageName(name)){
    html = '<img class="preview-media" src="' + esc(url) + '" alt="' + esc(name) + '">';
  }else if(isVideoName(name)){
    html = '<video class="preview-media" controls preload="metadata" src="' + esc(url) + '"></video>';
  }else if(isAudioName(name)){
    html = '<div class="preview-audio"><div class="ficon ficon-audio preview-audio-icon">' + ICON.audio + '</div><audio controls preload="metadata" src="' + esc(url) + '" style="width:100%"></audio></div>';
  }else if(isTextName(name)){
    html = '<div class="preview-text-wrap"><div class="preview-text-actions"><button class="tiny icon-btn" id="previewcopytext" data-fid="' + esc(fid) + '">Copy text</button></div><div class="preview-text" id="previewtext">Loading text…</div></div>';
    fetch(url).then(r => r.text()).then(t => {
      const el = $('previewtext');
      if(el) el.textContent = t.length > 200000 ? t.slice(0, 200000) + '\n\n…(truncated)…' : t;
    }).catch(() => { const el = $('previewtext'); if(el) el.textContent = 'Could not load text preview.'; });
  }else{
    html = '<div class="preview-generic">' + fileBadge(name, '', 'preview-big') + '<div><b>' + esc(name) + '</b><p class="hint" style="margin:6px 0 0">Preview not available for this file type. Use Download or Open.</p></div></div>';
  }
  body.innerHTML = html;
  $('previewmodal').style.display = 'flex';
}

function fmt(n){
  if(!n) return '0 B';
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0, x = n;
  while(x >= 1024 && i < 4){ x /= 1024; i++; }
  return (i === 0 ? Math.round(x) : x.toFixed(1)) + ' ' + u[i];
}

function fmtTime(ts){
  if(!ts) return '';
  const d = new Date(ts * 1000);
  if(Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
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

function closePreviewModal(){
  if($('previewmodal')) $('previewmodal').style.display = 'none';
  if($('previewbody')) $('previewbody').innerHTML = '';
  previewDlItem = null;
}

function closeAllModals(){
  stopQrTimer();
  ['settingsmodal', 'qrmodal', 'dlmodal', 'dirmodal', 'tagmodal'].forEach(id => {
    if($(id)) $(id).style.display = 'none';
  });
  closePreviewModal();
}

function bindModalClose(modalId, closeId){
  $(closeId).onclick = () => { $(modalId).style.display = 'none'; };
  $(modalId).onclick = e => { if(e.target === $(modalId)) $(modalId).style.display = 'none'; };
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

document.addEventListener('keydown', e => {
  if(e.key === 'Escape') closeAllModals();
});

// Deep link: QR connect (phone), then clean the URL.
const params = new URLSearchParams(location.search);
if(params.has('connect') && params.has('token')){
  const dev = params.get('connect'), tok = params.get('token'), nm = params.get('name') || 'Phone';
  history.replaceState({}, '', location.pathname);
  api('/api/qr-connect', {device: dev, token: tok, name: nm}).then(r => {
    if(r.ok){ toast('Connected to ' + nm, true); }
    else toast(r.error || 'Could not connect');
    poll();
  });
}

function enforceDownloaderRole(){
  const isHost = Boolean(S && S.me && S.me.role === 'host');
  const tab = $('modeswitch') && $('modeswitch').querySelector('[data-mode="downloader"]');
  if(tab){
    tab.disabled = !isHost;
    tab.title = isHost ? 'Switch to the link downloader'
      : 'The link downloader runs on the host device';
  }
  if(!isHost && activeMode === 'downloader') applyMode('p2p');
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
      if(dlKey && dlKey !== lastDlKey) toast('Download complete: ' + dl0.name, true);
      if(chatKey && chatKey !== lastChatKey && chLast && !chLast.mine)
        toast('Message from ' + chLast.from);
    }
    lastDlKey = dlKey;
    lastChatKey = chatKey;
    firstPoll = false;
    enforceDownloaderRole();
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
    $('savepath').textContent = S.settings.downloads_dir;
    $('savepath').title = S.settings.downloads_dir;
  }

  $('meinfo').innerHTML = '<span class="pulse-dot"></span><b>' + esc(S.me.name) + '</b><span class="chip-sep">·</span>' + esc(S.me.ip) + ':' + esc(S.me.port);
  $('netcount').textContent = S.network.length + ' online';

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
    }).join('') : '<div class="empty">Scanning Wi-Fi for nearby devices…</div>';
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
  pruneBulkSelection();
  const fileViewKey = [S.my_files, S.network, [...bulkSelected.private], [...bulkSelected.public], [...bulkSelected.received], fileFilter.q, fileFilter.type, activeFileTab];
  if(changed('myfiles', fileViewKey)){
    const users = S.network.filter(u => u.id !== S.me.user_id);
    const allPubFiles = S.my_files.filter(f => safeVis(f.visibility) !== 'private');
    const allPrivFiles = S.my_files.filter(f => safeVis(f.visibility) === 'private');
    const pubFiles = allPubFiles.filter(matchesFileFilter);
    const privFiles = allPrivFiles.filter(matchesFileFilter);
    $('pubcount').textContent = String(allPubFiles.length);
    $('privcount').textContent = String(allPrivFiles.length);

    const renderMyRow = (f, allowCopyDl, tab) => {
      const vis = safeVis(f.visibility);
      const sel = selectedUsers[f.id] || f.selected || [];
      const checked = (bulkSelected[tab] || new Set()).has(f.id);
      const pinned = Boolean(f.pinned);
      const tags = Array.isArray(f.tags) ? f.tags : [];
      const kindLabel = fileKindLabel(f.name);
      const textItem = isTextName(f.name);
      const copyBtnHtml = textItem
        ? '<button class="tiny icon-btn" data-copytext="' + esc(f.id) + '" title="Copy text" aria-label="Copy text">' + ICON.copy + '</button>'
        : (allowCopyDl ? '<button class="tiny icon-btn" data-sharelink="' + esc(f.id) + '" title="Copy share link" aria-label="Copy share link">' + ICON.copy + '</button>' : '');
      return '<div class="file-item' + (pinned ? ' is-pinned' : '') + (checked ? ' is-selected' : '') + '">' +
        '<div class="row file-row">' +
        '<label class="file-select" title="Select file"><input type="checkbox" data-pick="' + esc(f.id) + '" data-picktab="' + tab + '" ' + (checked ? 'checked' : '') + '></label>' +
        fileBadge(f.name, f.id) +
        '<div class="info file-info-main" data-preview-open="' + esc(f.id) + '" title="' + esc(f.name) + '">' +
          '<b class="file-name" title="' + esc(f.name) + '">' + esc(f.name) + '</b>' +
          '<small class="file-meta">' + (pinned ? '<span class="badge pinned">Pinned</span>' : '') + '<span>' + fmt(f.size) + '</span><span class="badge ' + vis + '">' + esc(vis) + '</span>' +
          (kindLabel ? '<span class="file-kind">' + esc(kindLabel) + '</span>' : '') +
          '</small>' +
          renderFileTags(tags) +
        '</div>' +
        '<div class="row-actions">' +
        '<select class="vis-select" data-vis-sel="' + esc(f.id) + '" title="Change visibility">' +
        '<option value="private"' + (vis === 'private' ? ' selected' : '') + '>Private</option>' +
        '<option value="public"' + (vis === 'public' ? ' selected' : '') + '>Public</option>' +
        '<option value="selected"' + (vis === 'selected' ? ' selected' : '') + '>Selected</option>' +
        '</select>' +
        '<button class="tiny icon-btn' + (pinned ? ' is-pinned' : '') + '" data-pin="' + esc(f.id) + '" title="' + (pinned ? 'Unpin file' : 'Pin file') + '" aria-label="Pin file">' + ICON.pin + '</button>' +
        '<button class="tiny icon-btn' + (tags.length ? ' has-tags' : '') + '" data-tag="' + esc(f.id) + '" title="Manage tags" aria-label="Manage tags">' + ICON.tag + '</button>' +
        copyBtnHtml +
        '<button class="tiny icon-btn" data-dlone="' + esc(f.id) + '" title="Download" aria-label="Download">' + ICON.dl + '</button>' +
        '<button class="tiny icon-btn danger-icon" data-delfile="' + esc(f.id) + '" title="Remove" aria-label="Remove">' + ICON.trash + '</button>' +
        '</div></div>' +
        (allowCopyDl && vis === 'selected' ? '<div class="users">' + (users.length ? users.map(u =>
          '<label><input type="checkbox" data-sel="' + esc(f.id) + '" value="' + esc(u.id) + '" ' +
          (sel.includes(u.id) ? 'checked' : '') + '> ' + esc(u.name) + '</label>').join('') :
          '<small>Connect devices first</small>') + '</div>' : '') + '</div>';
    };

    const noPub = allPubFiles.length ? 'No matching public files' : 'No public files — switch a private file to Public or Selected';
    const noPriv = allPrivFiles.length ? 'No matching private files' : 'No private files yet — drop files above to get started';
    $('pubfiles').innerHTML = pubFiles.length
      ? pubFiles.map(f => renderMyRow(f, true, 'public')).join('')
      : '<div class="empty">' + esc(noPub) + '</div>';
    $('privfiles').innerHTML = privFiles.length
      ? privFiles.map(f => renderMyRow(f, false, 'private')).join('')
      : '<div class="empty">' + esc(noPriv) + '</div>';
  }

  $('netfilecount').textContent = String((S.network_files||[]).length);
  if(changed('netfiles', [S.network_files, [...bulkSelected.received], fileFilter.q, fileFilter.type, activeFileTab])){
    const netFiles = (S.network_files || []).filter(matchesFileFilter);
    const netEmpty = (S.network_files && S.network_files.length) ? 'No matching received files' : 'No files shared with you yet';
    $('netfiles').innerHTML = netFiles.length ? netFiles.map(f => {
      const vis = safeVis(f.visibility);
      const d = f.download;
      const pct = d && d.size ? Math.min(100, Math.round(d.done / d.size * 100)) : 0;
      const err = d && d.status === 'failed' && d.error ? '<span class="file-err">' + esc(d.error) + '</span>' : '';
      const checked = (bulkSelected.received || new Set()).has(f.id);
      const pinned = Boolean(f.pinned);
      const tags = Array.isArray(f.tags) ? f.tags : [];
      const kindLabel = fileKindLabel(f.name);
      const textItem = isTextName(f.name);
      const copyBtnHtml = textItem
        ? '<button class="tiny icon-btn" data-copytext="' + esc(f.id) + '" title="Copy text" aria-label="Copy text">' + ICON.copy + '</button>'
        : '<button class="tiny icon-btn" data-copyurl="' + esc(f.id) + '" title="Copy link" aria-label="Copy link">' + ICON.copy + '</button>';
      return '<div class="row file-row' + (pinned ? ' is-pinned' : '') + (checked ? ' is-selected' : '') + '">' +
        '<label class="file-select" title="Select file"><input type="checkbox" data-pick="' + esc(f.id) + '" data-picktab="received" ' + (checked ? 'checked' : '') + '></label>' +
        fileBadge(f.name, f.id) +
        '<div class="info file-info-main" data-preview-open="' + esc(f.id) + '" title="' + esc(f.name) + '">' +
          '<b class="file-name" title="' + esc(f.name) + '">' + esc(f.name) + '</b>' +
          '<small class="file-meta">' + (pinned ? '<span class="badge pinned">Pinned</span>' : '') + '<span>' + fmt(f.size) + '</span><span>from ' + esc(f.owner_name) + '</span><span class="badge ' + vis + '">' + esc(vis) + '</span>' +
          (kindLabel ? '<span class="file-kind">' + esc(kindLabel) + '</span>' : '') +
          err + '</small>' +
          renderFileTags(tags) +
          (d && d.status === 'downloading' ? '<div class="bar"><i style="width:' + pct + '%"></i></div>' : '') +
        '</div>' +
        '<div class="row-actions">' +
        '<button class="tiny icon-btn' + (pinned ? ' is-pinned' : '') + '" data-pin="' + esc(f.id) + '" title="' + (pinned ? 'Unpin file' : 'Pin file') + '" aria-label="Pin file">' + ICON.pin + '</button>' +
        '<button class="tiny icon-btn' + (tags.length ? ' has-tags' : '') + '" data-tag="' + esc(f.id) + '" title="Manage tags" aria-label="Manage tags">' + ICON.tag + '</button>' +
        copyBtnHtml +
        '<button class="tiny icon-btn" data-dlone="' + esc(f.id) + '" ' + (d && d.status === 'downloading' ? 'disabled' : '') + ' title="Download" aria-label="Download">' + ICON.dl + '</button>' +
        '<button class="tiny icon-btn danger-icon" data-hide="' + esc(f.id) + '" title="Remove" aria-label="Remove">' + ICON.trash + '</button>' +
        '</div></div>';
    }).join('') : '<div class="empty">' + esc(netEmpty) + '</div>';
  }
  renderTagSuggestions();
  renderBulkBar();

  if(isHost && changed('downloads', S.downloads)){
    $('downloads').innerHTML = S.downloads.length ? S.downloads.map(d =>
      '<div class="row" style="flex-wrap:wrap">' +
      fileBadge(d.name) +
      '<div class="info"><b>' + esc(d.name) + '</b><small>' + fmt(d.size) +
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
    log.innerHTML = S.chat.length ? S.chat.map(m => {
      const when = fmtTime(m.time);
      return '<div class="msg ' + (m.mine ? 'mine' : '') + '"><span class="tag">' +
        esc(m.mine ? 'You' : (m.from || 'Peer')) + (when ? ' · ' + esc(when) : '') +
        '</span><div>' + esc(m.text) + '</div></div>';
    }).join('') : '<div class="empty">No messages yet — say hello!</div>';
    if(atBottom) log.scrollTop = log.scrollHeight;
  }

  if(isHost && $('dldirlabel') && S.settings.downloads_dir){
    $('dldirlabel').textContent = S.settings.downloads_dir;
    $('dldirlabel').title = S.settings.downloads_dir;
  }
  renderDownloader();
}

// Event delegation for dynamic panels
$('nearby').onclick = e => {
  const b = e.target.closest('button');
  if(!b) return;
  if(b.dataset.connect) api('/connect', {id: b.dataset.connect}).then(r => toast(r.ok ? 'Connection request sent' : (r.error || 'Failed'), r.ok));
  else if(b.dataset.accept) api('/connection/accept', {id: b.dataset.accept}).then(r => { toast(r.ok ? 'Connected' : (r.error || 'Failed'), r.ok); poll(); });
  else if(b.dataset.reject) api('/connection/reject', {id: b.dataset.reject}).then(() => poll());
};

$('network').onclick = e => {
  const b = e.target.closest('[data-disconnect]');
  if(b) api('/connection/remove', {id: b.dataset.disconnect}).then(() => { toast('Disconnected'); poll(); });
};

function fileStreamUrl(fid){
  return location.origin + '/api/file/stream?id=' + encodeURIComponent(fid);
}

function applyTagSearch(tag, targetTab){
  const target = '#' + String(tag || '').trim();
  if(!target || target === '#') return;
  if(targetTab && targetTab !== activeFileTab){
    switchFileTab(targetTab);
    fileFilter.q = target;
  }else{
    const cur = String(fileFilter.q || '').trim().toLowerCase();
    fileFilter.q = cur === target.toLowerCase() ? '' : target;
  }
  if($('filefilterq')) $('filefilterq').value = fileFilter.q;
  render();
}
function switchFileTab(tab){
  activeFileTab = tab;
  $('filetabs').querySelectorAll('button[data-ftab]').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.ftab === activeFileTab);
  });
  $('tab-public').style.display = activeFileTab === 'public' ? '' : 'none';
  $('tab-private').style.display = activeFileTab === 'private' ? '' : 'none';
  $('tab-received').style.display = activeFileTab === 'received' ? '' : 'none';
}
async function toggleFilePin(fid){
  const f = getFileById(fid);
  if(!f) return;
  const r = await api('/api/file/meta', {id: fid, pinned: !f.pinned});
  if(r && r.ok){
    toast(r.pinned ? 'Pinned to top' : 'Unpinned', true);
    poll();
  }else{
    toast((r && r.error) || 'Could not update pin');
  }
}
function renderTagModal(){
  const listEl = $('tagmodallist');
  if(listEl){
    listEl.innerHTML = tagDraft.length
      ? tagDraft.map((t, i) => '<span class="tag-pill">#' + esc(t) +
          '<button type="button" class="tag-remove" data-tagrm="' + i + '" title="Remove tag" aria-label="Remove tag">×</button></span>').join('')
      : '<span class="hint" style="margin:0">No tags yet — add one below.</span>';
  }
  const wrap = $('tagmodalsuggestwrap');
  const sugEl = $('tagmodalsuggest');
  const sugLabel = $('tagmodalsuggestlabel');
  if(wrap && sugEl && S){
    const existing = collectAllTags([...(S.my_files || []), ...(S.network_files || [])]);
    const used = new Set(tagDraft.map(t => t.toLowerCase()));
    const q = String(($('taginput') && $('taginput').value) || '').trim().replace(/^#+/, '').toLowerCase();
    const avail = existing.filter(t => !used.has(t.key) && (!q || t.key.includes(q))).slice(0, 20);
    if(avail.length){
      wrap.style.display = '';
      if(sugLabel) sugLabel.textContent = q ? 'Matching existing tags' : 'Existing tags';
      sugEl.innerHTML = avail.map(t => '<button type="button" class="tag-chip" data-tagpick="' + esc(t.label) + '">+ #' + esc(t.label) + '</button>').join('');
    }else{
      wrap.style.display = 'none';
      sugEl.innerHTML = '';
    }
  }
}
function addDraftTags(raw){
  const parts = String(raw || '').split(',');
  parts.forEach(part => {
    const clean = part.replace(/\s+/g, ' ').trim().replace(/^#+/, '').trim().slice(0, 24);
    if(!clean) return;
    if(tagDraft.length >= 8) return;
    if(tagDraft.some(t => t.toLowerCase() === clean.toLowerCase())) return;
    tagDraft.push(clean);
  });
  renderTagModal();
}
function openTagModal(fid){
  const f = getFileById(fid);
  if(!f) return;
  tagModalFid = fid;
  tagDraft = Array.isArray(f.tags) ? f.tags.slice(0, 8) : [];
  $('tagfileinfo').textContent = f.name || 'file';
  $('taginput').value = '';
  renderTagModal();
  $('tagmodal').style.display = 'flex';
  setTimeout(() => { if($('taginput')) $('taginput').focus(); }, 20);
}
bindModalClose('tagmodal', 'tagclose');
if($('tagcancel')) $('tagcancel').onclick = () => { $('tagmodal').style.display = 'none'; };
if($('taginput')){
  $('taginput').addEventListener('input', () => renderTagModal());
  $('taginput').addEventListener('keydown', e => {
    if(e.key === 'Enter' || e.key === ','){
      e.preventDefault();
      addDraftTags($('taginput').value);
      $('taginput').value = '';
      renderTagModal();
    }
  });
}
if($('tagmodallist')) $('tagmodallist').onclick = e => {
  const rm = e.target.closest('[data-tagrm]');
  if(!rm) return;
  const idx = Number(rm.dataset.tagrm);
  if(idx >= 0 && idx < tagDraft.length){
    tagDraft.splice(idx, 1);
    renderTagModal();
  }
};
if($('tagmodalsuggest')) $('tagmodalsuggest').onclick = e => {
  const pick = e.target.closest('[data-tagpick]');
  if(pick){
    addDraftTags(pick.dataset.tagpick);
    if($('taginput')){ $('taginput').value = ''; $('taginput').focus(); }
    renderTagModal();
  }
};
if($('tagsave')) $('tagsave').onclick = async () => {
  if(!tagModalFid) return;
  if($('taginput') && $('taginput').value.trim()){
    addDraftTags($('taginput').value);
    $('taginput').value = '';
  }
  const r = await api('/api/file/meta', {id: tagModalFid, tags: tagDraft});
  if(r && r.ok){
    $('tagmodal').style.display = 'none';
    toast('Tags saved', true);
    poll();
  }else{
    toast((r && r.error) || 'Could not save tags');
  }
};

$('myfiles').onclick = async e => {
  const filterTagBtn = e.target.closest('[data-filtertag]');
  if(filterTagBtn){ applyTagSearch(filterTagBtn.dataset.filtertag); return; }
  const pinBtn = e.target.closest('[data-pin]');
  if(pinBtn){ await toggleFilePin(pinBtn.dataset.pin); return; }
  const tagBtn = e.target.closest('[data-tag]');
  if(tagBtn){ openTagModal(tagBtn.dataset.tag); return; }
  const previewBtn = e.target.closest('[data-preview]');
  if(previewBtn){ openFilePreview(previewBtn.dataset.preview); return; }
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
  const copyTextBtn = e.target.closest('[data-copytext]');
  if(copyTextBtn){
    await copyTextItem(copyTextBtn.dataset.copytext, copyTextBtn);
    return;
  }
  const dlBtn = e.target.closest('[data-dlone]');
  if(dlBtn){
    openDownloadModal([dlBtn.dataset.dlone], activeFileTab);
    return;
  }
  const del = e.target.closest('[data-delfile]');
  if(del){
    if(!confirm('Delete this file?')) return;
    api('/api/file/delete', {id: del.dataset.delfile}).then(() => { toast('File removed'); poll(); });
    return;
  }
  const row = e.target.closest('[data-preview-open]');
  if(row && !e.target.closest('button') && !e.target.closest('select') && !e.target.closest('label') && !e.target.closest('input')){
    openFilePreview(row.dataset.previewOpen);
  }
};

$('myfiles').onchange = e => {
  const pick = e.target.closest('[data-pick]');
  if(pick){
    const tab = pick.dataset.picktab;
    const set = bulkSelected[tab] || new Set();
    if(pick.checked) set.add(pick.dataset.pick); else set.delete(pick.dataset.pick);
    bulkSelected[tab] = set;
    render(); // refresh highlight + bar
    return;
  }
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

$('netfiles').onclick = async e => {
  const filterTagBtn = e.target.closest('[data-filtertag]');
  if(filterTagBtn){ applyTagSearch(filterTagBtn.dataset.filtertag); return; }
  const pinBtn = e.target.closest('[data-pin]');
  if(pinBtn){ await toggleFilePin(pinBtn.dataset.pin); return; }
  const tagBtn = e.target.closest('[data-tag]');
  if(tagBtn){ openTagModal(tagBtn.dataset.tag); return; }
  const previewBtn = e.target.closest('[data-preview]');
  if(previewBtn){ openFilePreview(previewBtn.dataset.preview); return; }
  const copyBtn = e.target.closest('[data-copyurl]');
  if(copyBtn){
    copyText(fileStreamUrl(copyBtn.dataset.copyurl), copyBtn, '✓ File link copied');
    return;
  }
  const copyTextBtn = e.target.closest('[data-copytext]');
  if(copyTextBtn){
    await copyTextItem(copyTextBtn.dataset.copytext, copyTextBtn);
    return;
  }
  const dl = e.target.closest('[data-dlone]');
  if(dl){ openDownloadModal([dl.dataset.dlone], 'received'); return; }
  const hide = e.target.closest('[data-hide]');
  if(hide) api('/api/file/hide', {id: hide.dataset.hide}).then(() => { toast('Removed from list'); poll(); });
  const row = e.target.closest('[data-preview-open]');
  if(row && !e.target.closest('button') && !e.target.closest('select') && !e.target.closest('label') && !e.target.closest('input')){
    openFilePreview(row.dataset.previewOpen);
  }
};
$('netfiles').onchange = e => {
  const pick = e.target.closest('[data-pick]');
  if(!pick) return;
  const tab = pick.dataset.picktab || 'received';
  const set = bulkSelected[tab] || new Set();
  if(pick.checked) set.add(pick.dataset.pick); else set.delete(pick.dataset.pick);
  bulkSelected[tab] = set;
  render();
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
      toast(r.ok ? 'Added to Private files' : (r.error || 'Failed'), r.ok);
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

function triggerBrowserDownloads(ids){
  ids.forEach(id => {
    const f = getFileById(id);
    const a = document.createElement('a');
    a.href = fileStreamUrl(id);
    a.download = f ? (isTextNoteItem(f.name) ? downloadNameForText(f.name) : f.name) : '';
    a.rel = 'noopener';
    document.body.appendChild(a);
    a.click();
    a.remove();
  });
  toast(ids.length > 1 ? ('Started ' + ids.length + ' browser downloads') : 'Download started', true);
}

function openDownloadModal(ids, tab){
  const list = Array.isArray(ids) ? ids.filter(Boolean) : [ids];
  const valid = list.map(getFileById).filter(Boolean);
  if(!valid.length){ toast('No file selected'); return; }
  const isHost = S && S.me && S.me.role === 'host';
  const multi = valid.length > 1;

  // Remote browsers/phones: 1-click immediate download for single files.
  if(!isHost && !multi){
    triggerBrowserDownloads([valid[0].id]);
    return;
  }

  pendingDlId = valid[0].id;
  bulkMode = {action:'download', ids: valid.map(f=>f.id), tab: tab || activeFileTab};
  const totalSize = valid.reduce((n,f)=>n + (Number(f.size)||0), 0);
  if($('dltitle')) $('dltitle').textContent = multi ? ('Download ' + valid.length + ' files') : 'Download file';
  $('dlfileinfo').textContent = multi
    ? (valid.length + ' files selected · ' + fmt(totalSize))
    : (valid[0].name + ' · ' + fmt(valid[0].size) + (valid[0].owner_name ? ' · from ' + valid[0].owner_name : ''));

  if($('dlfolder-section')) $('dlfolder-section').style.display = isHost ? '' : 'none';
  if($('dlfilename-field')) $('dlfilename-field').style.display = multi ? 'none' : '';
  $('dlfolder').value = (S && S.settings.downloads_dir) || '';
  const single = valid[0];
  $('dlfilename').value = multi ? nameForIds(bulkMode.ids) : (isTextNoteItem(single.name) ? downloadNameForText(single.name) : single.name);
  $('dlconfirm').textContent = multi ? ('Save ' + valid.length + ' files to folder') : 'Save to folder';
  if($('dlsavezip')) $('dlsavezip').style.display = (isHost && multi) ? '' : 'none';

  const zipBtn = $('dlzip');
  if(zipBtn){
    zipBtn.style.display = multi ? '' : 'none';
    zipBtn.className = (!isHost && multi) ? '' : 'ghost';
  }
  $('dlbrowser').textContent = multi ? 'Download separately' : 'Download in browser';
  if($('dlbrowserhint')){
    $('dlbrowserhint').textContent = multi
      ? 'Downloads through your browser (to browser Downloads)'
      : 'Saves through your browser’s default Downloads';
  }
  $('dlmodal').style.display = 'flex';
}

bindModalClose('dlmodal', 'dlcancel');
$('dlbrowse').onclick = () => openDirBrowser($('dlfolder').value, p => {
  $('dlfolder').value = p;
  saveDefaultDir(p);
});
async function runBulkSaveToFolder(asZip){
  const mode = bulkMode && bulkMode.action === 'download' ? bulkMode : {ids:[pendingDlId]};
  const ids = (mode.ids || []).filter(Boolean);
  if(!ids.length) return;
  const dir = $('dlfolder').value.trim();
  const names = {};
  ids.forEach(id => {
    const f = getFileById(id);
    if(f && isTextNoteItem(f.name)) names[id] = downloadNameForText(f.name);
  });
  const confirmBtn = $('dlconfirm');
  const saveZipBtn = $('dlsavezip');
  if(confirmBtn) confirmBtn.disabled = true;
  if(saveZipBtn) saveZipBtn.disabled = true;
  try{
    const r = await api('/api/download/bulk', {
      ids, dir, as_zip: !!asZip, zip_name: nameForIds(ids), names,
    });
    if(r && r.ok){
      $('dlmodal').style.display = 'none';
      const savedCount = Array.isArray(r.saved) ? r.saved.length : 0;
      const failCount = Array.isArray(r.failed) ? r.failed.length : 0;
      const msg = asZip
        ? ('Saved ZIP to ' + (r.dir || dir || 'download folder'))
        : ('Saved ' + savedCount + ' file(s) to ' + (r.dir || dir || 'download folder') + (failCount ? (', ' + failCount + ' failed') : ''));
      toast(msg, failCount === 0);
      poll();
    }else{
      toast((r && r.error) || 'Could not save files to folder');
    }
  }finally{
    if(confirmBtn) confirmBtn.disabled = false;
    if(saveZipBtn) saveZipBtn.disabled = false;
  }
}
$('dlconfirm').onclick = async () => {
  const mode = bulkMode && bulkMode.action === 'download' ? bulkMode : {ids:[pendingDlId]};
  const ids = (mode.ids || []).filter(Boolean);
  if(!ids.length) return;
  const dir = $('dlfolder').value.trim();
  if(ids.length === 1){
    const f = getFileById(ids[0]);
    let name = $('dlfilename').value.trim();
    if(f && isTextNoteItem(f.name)) name = downloadNameForText(name || f.name);
    const r = await api('/api/download', {id: ids[0], dir, name});
    if(r.ok){ $('dlmodal').style.display = 'none'; toast('Saving to ' + (r.dir || dir), true); poll(); }
    else toast(r.error || 'Could not start download');
    return;
  }
  await runBulkSaveToFolder(false);
};
if($('dlsavezip')) $('dlsavezip').onclick = () => runBulkSaveToFolder(true);
$('dlbrowser').onclick = () => {
  const mode = bulkMode && bulkMode.action === 'download' ? bulkMode : {ids:[pendingDlId]};
  const ids = (mode.ids || []).filter(Boolean);
  if(!ids.length) return;
  $('dlmodal').style.display = 'none';
  triggerBrowserDownloads(ids);
};
if($('dlzip')) $('dlzip').onclick = () => {
  const mode = bulkMode && bulkMode.action === 'download' ? bulkMode : {ids:[pendingDlId]};
  const ids = (mode.ids || []).filter(Boolean);
  if(ids.length < 2){ toast('Select multiple files for ZIP'); return; }
  const name = nameForIds(ids);
  const url = '/api/files/archive?ids=' + encodeURIComponent(ids.join(',')) + '&name=' + encodeURIComponent(name);
  $('dlmodal').style.display = 'none';
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.rel = 'noopener';
  document.body.appendChild(a);
  a.click();
  a.remove();
  toast('Preparing ZIP download…', true);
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
    '<div class="diritem" data-dir="' + esc(d.path) + '">' + ICON.folder + '<span>' + esc(d.name) + '</span></div>').join('')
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
    if(r.ok){ dirEdited = false; toast('Download folder saved', true); poll(); }
    else toast(r.error || 'Invalid folder');
  });
}

$('pickdldir').onclick = () => openDirBrowser(S.settings.downloads_dir, saveDefaultDir);
$('browsedldir').onclick = () => openDirBrowser($('dldir').value || S.settings.downloads_dir, p => {
  $('dldir').value = p;
  saveDefaultDir(p);
});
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

function textLabel(text){
  const t = String(text || '').trim().replace(/\s+/g, ' ');
  if(!t) return 'Text note';
  return t.length > 48 ? t.slice(0, 48) + '…' : t;
}
function saveTextToPrivate(rawText){
  const text = String(rawText || '').trim();
  if(!text) return;
  // Store as a real "text item" (not a .txt filename) for a cleaner UI.
  const label = textLabel(text);
  const blob = new Blob([text], {type: 'text/plain;charset=utf-8'});
  const file = new File([blob], label, {type: 'text/plain;charset=utf-8'});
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
$('savename').onclick = async () => { nameEdited = false; await api('/api/settings', {name: $('myname').value.trim()}); toast('Name saved', true); poll(); };
$('savepass').onclick = async () => {
  const p = $('passcode').value;
  $('passcode').value = '';
  await api('/api/settings', {passcode: p});
  toast(p ? 'Passcode updated' : 'Passcode cleared', true);
  poll();
};

if($('autostarttoggle')){
  $('autostarttoggle').onchange = async () => {
    const toggle = $('autostarttoggle');
    const enabled = !!toggle.checked;
    toggle.disabled = true;
    try{
      const res = await api('/api/autostart', {enabled});
      if(!res || !res.ok || (res._status && res._status >= 400)){
        throw new Error((res && res.error) || 'Failed to update autostart');
      }
      const st = $('autostartstatus');
      if(st){
        st.textContent = (res.enabled ? 'Enabled' : 'Disabled') + (res.path ? ' · ' + res.path : '');
      }
      toast(res.enabled ? 'Auto-start enabled' : 'Auto-start disabled', true);
    }catch(e){
      toggle.checked = !enabled;
      toast((e && e.message) ? e.message : 'Failed to update autostart');
    }finally{
      toggle.disabled = false;
    }
  };
}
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
$('settingsbtn').onclick = async () => {
  $('settingsmodal').style.display = 'flex';
  if(S && S.me && S.me.role === 'host'){
    try{
      const d = await api('/api/autostart/status');
      const field = $('autostartfield');
      if(field) field.style.display = d && d.supported ? '' : 'none';
      const toggle = $('autostarttoggle');
      if(toggle) toggle.checked = !!(d && d.enabled);
      const st = $('autostartstatus');
      if(st){
        if(!d || !d.supported) st.textContent = 'Auto-start is not supported on this platform.';
        else st.textContent = d.enabled ? ('Enabled' + (d.path ? ' · ' + d.path : '')) : 'Disabled';
      }
    }catch(_e){
      const st = $('autostartstatus');
      if(st) st.textContent = 'Could not read auto-start status.';
    }
  }
};

$('filetabs').onclick = e => {
  const b = e.target.closest('button[data-ftab]');
  if(!b) return;
  switchFileTab(b.dataset.ftab);
  render();
};

if($('filefilterq')) $('filefilterq').oninput = e => { fileFilter.q = e.target.value || ''; render(); };
if($('filefiltertype')) $('filefiltertype').onchange = e => { fileFilter.type = e.target.value || 'all'; render(); };
if($('tagsuggestions')) $('tagsuggestions').onclick = e => {
  const btn = e.target.closest('[data-suggesttag]');
  if(btn) applyTagSearch(btn.dataset.suggesttag, btn.dataset.suggesttab || '');
};
if($('filefilterclear')) $('filefilterclear').onclick = () => {
  fileFilter = {q: '', type: 'all'};
  if($('filefilterq')) $('filefilterq').value = '';
  if($('filefiltertype')) $('filefiltertype').value = 'all';
  render();
};

$('selectall').onchange = () => {
  const ids = currentTabIds();
  const set = bulkSelected[activeFileTab] || new Set();
  if($('selectall').checked) ids.forEach(id => set.add(id));
  else ids.forEach(id => set.delete(id));
  bulkSelected[activeFileTab] = set;
  render();
};
$('bulkdl').onclick = () => {
  const ids = selectedIdsForTab(activeFileTab);
  if(!ids.length) return toast('Select files first');
  openDownloadModal(ids, activeFileTab);
};
$('bulkpublic').onclick = async () => {
  const ids = selectedIdsForTab(activeFileTab);
  if(!ids.length) return toast('Select files first');
  let ok=0;
  for(const id of ids){ const r = await api('/api/file/visibility', {id, visibility:'public', selected:selectedUsers[id]||[]}); if(r && r.ok) ok++; }
  toast(ok + ' file(s) set to public', ok>0); poll();
};
$('bulkprivate').onclick = async () => {
  const ids = selectedIdsForTab(activeFileTab);
  if(!ids.length) return toast('Select files first');
  let ok=0;
  for(const id of ids){ const r = await api('/api/file/visibility', {id, visibility:'private', selected:[]}); if(r && r.ok) ok++; }
  toast(ok + ' file(s) set to private', ok>0); poll();
};
$('bulkdelete').onclick = async () => {
  const ids = selectedIdsForTab(activeFileTab);
  if(!ids.length) return toast('Select files first');
  const mine = activeFileTab !== 'received';
  if(!confirm((mine ? 'Delete ' : 'Remove ') + ids.length + ' selected file(s)?')) return;
  let ok=0;
  for(const id of ids){
    const r = await api(mine ? '/api/file/delete' : '/api/file/hide', {id});
    if(r && r.ok) ok++;
  }
  const set = bulkSelected[activeFileTab] || new Set();
  ids.forEach(id => set.delete(id));
  bulkSelected[activeFileTab] = set;
  toast(ok + ' file(s) ' + (mine ? 'deleted' : 'removed'), ok>0);
  poll();
};

$('qrclose').onclick = () => { stopQrTimer(); $('qrmodal').style.display = 'none'; };
$('qrmodal').onclick = e => { if(e.target === $('qrmodal')){ stopQrTimer(); $('qrmodal').style.display = 'none'; } };
$('qrcopy').onclick = () => { copyText(qrUrl, $('qrcopy'), '✓ Link copied to clipboard'); };
$('portalchip').onclick = () => {
  const u = $('portalchip').dataset.url;
  if(u) window.location.href = u;
};

$('previewclose').onclick = closePreviewModal;
$('previewmodal').onclick = e => { if(e.target === $('previewmodal')) closePreviewModal(); };
$('previewdownload').onclick = () => {
  if(previewDlItem){
    triggerHistoryDownload(previewDlItem);
    return;
  }
  const fid = $('previewdownload').dataset.fid;
  if(fid) openDownloadModal([fid], activeFileTab);
};
$('previewbody').addEventListener('click', async (e) => {
  const copyBtn = e.target.closest('#previewcopytext');
  if(copyBtn){
    if(previewDlItem){
      const text = previewDlItem[previewDlItem.format] || '';
      if(text) await copyText(text, copyBtn, '✓ Text copied');
      return;
    }
    const fid = copyBtn.dataset.fid;
    if(fid) await copyTextItem(fid, copyBtn);
    return;
  }
  const media = e.target.closest('img.preview-media');
  if(media){ window.open(media.src, '_blank', 'noopener'); }
});
$('homelink').onclick = e => {
  e.preventDefault();
  localStorage.setItem('lanx-mode', 'p2p');
  window.location.href = location.origin + '/';
};

// ---------------------------------------------------------------------------
// Link Downloader mode (swap between P2P and URL downloader in the header).
// ---------------------------------------------------------------------------

function applyMode(mode, persist){
  activeMode = (mode === 'downloader' || mode === 'calculator') ? mode : 'p2p';
  if(persist !== false) localStorage.setItem('lanx-mode', activeMode);
  if($('mode-p2p')) $('mode-p2p').style.display = activeMode === 'p2p' ? '' : 'none';
  if($('mode-downloader')) $('mode-downloader').style.display = activeMode === 'downloader' ? '' : 'none';
  if($('mode-calculator')) $('mode-calculator').style.display = activeMode === 'calculator' ? '' : 'none';
  $('modeswitch').querySelectorAll('[data-mode]').forEach(b => {
    b.classList.toggle('active', b.dataset.mode === activeMode);
  });
  if(activeMode === 'downloader') poll();
  if(activeMode === 'calculator') renderCalculator();
}

function renderQualities(){
  const box = $('dlqualities');
  if(!box) return;
  const isAudio = dlFormat === 'mp3';
  const values = isAudio ? DL_AUDIO_QUALITIES : DL_VIDEO_QUALITIES;
  const available = dlInfo && Array.isArray(dlInfo.qualities) ? dlInfo.qualities : null;
  const sizes = (dlInfo && dlInfo.sizes && dlInfo.sizes[dlFormat]) || {};
  const label = q => isAudio ? q + ' kbps' : q + 'p';
  const options = ['best'].concat(values.map(String));
  if(!options.includes(dlQuality)) dlQuality = 'best';
  box.innerHTML = options.map(q => {
    const usable = q === 'best' || isAudio || !available || available.includes(Number(q));
    const text = q === 'best' ? 'Best' : label(q);
    const estBytes = usable ? Number(sizes[q] || 0) : 0;
    const sizeText = estBytes > 0 ? '~' + fmt(estBytes) : '';
    const baseTitle = !usable ? 'Not offered by this link' : (q === 'best' ? 'Highest available' : label(q));
    const title = sizeText ? (baseTitle + ' · Est. ' + sizeText) : baseTitle;
    return '<button class="seg-tab' + (q === dlQuality ? ' active' : '') + '" data-q="' + q + '"' +
      (usable ? '' : ' disabled') + ' title="' + esc(title) + '">' +
      '<span>' + esc(text) + '</span>' +
      (sizeText ? '<small class="q-size">' + esc(sizeText) + '</small>' : '') +
      '</button>';
  }).join('');
  const hint = $('dlqualityhint');
  if(hint) hint.textContent = isAudio ? 'audio bitrate' : 'max resolution';
  const note = $('dlqualitynote');
  if(note){
    note.textContent = isAudio
      ? 'MP3 bitrate with estimated file size. "Best" extracts the highest-quality audio the source offers.'
      : 'Resolution is an upper limit — the best stream at or below it is used. Probe a link to see offered qualities and estimated file sizes.';
  }
}

function renderDlInfo(){
  const box = $('dlinfo');
  if(!box) return;
  box.style.display = '';
  if(!dlInfo){
    box.innerHTML = '<div class="empty">Paste a link above and click the search icon to inspect its title, thumbnail, source and description.</div>';
    return;
  }
  const secs = Number(dlInfo.duration) || 0;
  const dur = secs ? Math.floor(secs / 60) + ':' + String(Math.floor(secs % 60)).padStart(2, '0') : '';
  const quals = Array.isArray(dlInfo.qualities) && dlInfo.qualities.length
    ? dlInfo.qualities.map(q => q + 'p').join(' · ')
    : '';
  const thumb = dlThumbBlock(dlInfo, 'dl-info-thumb', 'preview');
  const desc = dlInfo.description
    ? '<div class="detail-desc-row"><div class="dl-info-desc">' + esc(dlInfo.description) +
      '</div>' + dlInlineActions(dlInfo, ['description']) + '</div>'
    : '';
  box.innerHTML =
    '<div class="detail-top">' + thumb + '<div class="dl-info-body">' +
    '<div class="detail-title-row"><b>' + esc(dlInfo.title || 'Untitled') + '</b>' +
    dlInlineActions(dlInfo, ['title']) + '</div>' +
    '<div class="dl-info-meta">' + sourceBadge(dlInfo.source || dlInfo.extractor || '') +
    (dlInfo.channel ? '<span class="chip">' + esc(dlInfo.channel) + '</span>' : '') +
    (dur ? '<span class="chip">' + esc(dur) + '</span>' : '') +
    (quals ? '<span class="chip">' + esc(quals) + '</span>' : '') +
    '</div>' + desc +
    (dlInfo.formats && dlInfo.formats.length ? '<div class="dl-info-formats">Formats: ' +
      esc(dlInfo.formats.slice(0, 6).join(', ')) + '</div>' : '') +
    '</div></div>';
  bindThumbFallback(box);
}

function showDlInfoLoading(){
  const box = $('dlinfo');
  if(!box) return;
  setDlMainTab('details');
  box.style.display = '';
  box.innerHTML = '<div class="dl-loading-inline"><i class="spinner"></i>' +
    '<span>Reading link details…</span></div>';
}

function bindThumbFallback(root){
  root.querySelectorAll('img[data-thumb]').forEach(img => {
    const wrap = img.parentElement && img.parentElement.classList.contains('thumb-wrap')
      ? img.parentElement : null;
    const col = img.closest('.thumb-col');
    const done = () => { if(wrap) wrap.classList.add('loaded'); };
    img.addEventListener('load', done);
    img.addEventListener('error', () => {
      img.classList.add('missing');
      if(wrap) wrap.classList.add('missing');
      if(col) col.classList.add('missing');
    });
    if(img.complete && img.naturalWidth > 0) done();
  });
}

function dlHistoryItems(jobs, history){
  const items = [], seen = new Set();
  jobs.forEach(j => { seen.add(j.id); items.push({...j, _active: dlActive(j)}); });
  history.forEach(h => { if(!seen.has(h.id)) items.push({...h, _active: false}); });
  items.sort((a, b) => (Number(b._active) - Number(a._active)) ||
                       ((Number(b.started) || 0) - (Number(a.started) || 0)));
  return items;
}

function dlPercent(item){
  const raw = parseInt(String(item.percent || '').replace('%', '').trim(), 10);
  if(isNaN(raw)) return item.status === 'done' ? 100 : 0;
  return Math.max(0, Math.min(100, raw));
}

function dlQualityLabel(item){
  const q = String(item.quality || 'best');
  if(q === 'best') return 'best';
  return item.format === 'mp3' ? q + ' kbps' : q + 'p';
}

function dlHistoryTypeLabel(item){
  const fmt = String((item && item.format) || '').toLowerCase();
  if(fmt === 'thumbnail') return 'Thumbnail';
  if(fmt === 'title') return 'Title (.txt)';
  if(fmt === 'description') return 'Description (.txt)';
  return fmt ? fmt.toUpperCase() : '';
}

function triggerBrowserLink(url, filename){
  const link = document.createElement('a');
  link.href = url;
  if(filename) link.download = filename;
  link.rel = 'noopener';
  document.body.appendChild(link);
  link.click();
  link.remove();
}

function openHistoryDownloadPopup(item){
  if(!item) return;
  previewDlItem = item;
  delete $('previewdownload').dataset.fid;
  const body = $('previewbody');
  const title = $('previewtitle');
  const meta = $('previewmeta');
  const openLink = $('previewopen');
  const dlBtn = $('previewdownload');
  const isAsset = ['thumbnail', 'title', 'description'].includes(item.format);
  title.textContent = item.title || item.name || item.id;
  meta.textContent = [
    dlHistoryTypeLabel(item),
    isAsset ? '' : dlQualityLabel(item),
    item.size ? fmt(item.size) : '',
    item.source || '',
  ].filter(Boolean).join(' · ');

  let canDownload = false;
  let openHref = '';
  let html = '';

  if(item._active){
    const pct = dlPercent(item);
    html = '<div class="preview-generic"><div class="spinner"></div><div><b>Downloading… ' +
      esc(String(item.percent || (pct + '%'))) + '</b><p class="hint" style="margin:6px 0 0">' +
      esc(item.status || 'working') + '</p></div></div>';
  }else if(item.format === 'thumbnail'){
    if(item.thumbnail){
      canDownload = true;
      openHref = thumbUrl(item.thumbnail);
      html = '<img class="preview-media" src="' + esc(openHref) + '" alt="' + esc(title.textContent) + '">';
    }else{
      html = '<div class="preview-generic"><div><b>Thumbnail unavailable</b></div></div>';
    }
  }else if(item.format === 'title' || item.format === 'description'){
    const text = item[item.format] || '';
    canDownload = Boolean(text);
    html = '<div class="preview-text-wrap"><div class="preview-text-actions">' +
      '<button class="tiny icon-btn" id="previewcopytext">Copy text</button></div>' +
      '<div class="preview-text" id="previewtext"></div></div>';
  }else if(item.status === 'done' && item.path){
    canDownload = true;
    openHref = dlFileUrl(item.id, true);
    if(item.format === 'mp3'){
      html = '<div class="preview-audio"><div class="ficon ficon-audio preview-audio-icon">' +
        ICON.audio + '</div><audio controls preload="metadata" src="' + esc(openHref) +
        '" style="width:100%"></audio></div>';
    }else{
      const poster = item.thumbnail ? ' poster="' + esc(thumbUrl(item.thumbnail)) + '"' : '';
      html = '<video class="preview-media" controls preload="metadata"' + poster +
        ' src="' + esc(openHref) + '"></video>';
    }
  }else{
    html = '<div class="preview-generic"><div><b>' + esc(item.status || 'Unavailable') + '</b>' +
      (item.error ? '<p class="hint" style="margin:6px 0 0">' + esc(item.error) + '</p>' : '') +
      '</div></div>';
  }

  openLink.style.display = openHref ? '' : 'none';
  openLink.href = openHref || '#';
  dlBtn.style.display = canDownload ? '' : 'none';
  body.innerHTML = html;
  if(item.format === 'title' || item.format === 'description'){
    const el = $('previewtext');
    if(el) el.textContent = item[item.format] || 'Empty';
  }
  $('previewmodal').style.display = 'flex';
}

function triggerHistoryDownload(item){
  if(!item) return;
  if(item._active){ toast('Download is still in progress'); return; }
  if(item.format === 'thumbnail'){
    if(!item.thumbnail){ toast('Thumbnail is not available'); return; }
    triggerBrowserLink(thumbUrl(item.thumbnail, true), item.name || ('thumbnail-' + item.id + '.jpg'));
    toast('Downloading thumbnail…', true);
    return;
  }
  if(item.format === 'title' || item.format === 'description'){
    const text = item[item.format];
    if(!text){ toast('Text is not available'); return; }
    downloadTextFile((item.title || 'download') + '-' + item.format, text);
    toast((item.format === 'description' ? 'Description' : 'Title') + ' saved as .txt', true);
    return;
  }
  if(item.status !== 'done' || !item.path){
    toast(item.error || 'Download is not available');
    return;
  }
  const fname = item.name || ((item.title || 'download') + '.' + (item.format || 'mp4'));
  triggerBrowserLink(dlFileUrl(item.id), fname);
  toast('Downloading ' + fname + '…', true);
}

async function recordDownloaderAsset(kind, info){
  if(!info) return;
  const pageUrl = info.webpage_url || ($('dlurl') && $('dlurl').value.trim()) || '';
  try{
    await api('/api/downloader/history/record', {
      kind: kind,
      url: pageUrl,
      webpage_url: pageUrl,
      title: info.title || '',
      description: info.description || '',
      thumbnail: info.thumbnail || '',
      source: info.source || info.extractor || '',
      channel: info.channel || '',
      duration: info.duration || null,
    });
    poll();
  }catch(_e){}
}

function renderDlHistory(items){
  const box = $('dlhistory');
  if(!box) return;
  const query = ($('dlhistoryfilter') && $('dlhistoryfilter').value || '').trim().toLowerCase();
  const filtered = items.filter(item => {
    if(dlHistFilter === 'active' && !item._active) return false;
    if(dlHistFilter === 'done' && item._active) return false;
    if(!query) return true;
    return [item.title, item.name, item.source, item.status, item.format, item.channel]
      .some(v => String(v || '').toLowerCase().includes(query));
  });
  const count = $('dlhistorycount');
  if(count) count.textContent = items.length ? String(items.length) : '';
  if(!filtered.length){
    box.innerHTML = '<div class="empty">' +
      (items.length ? 'No downloads match this filter' : 'No link downloads yet — start one on the left') +
      '</div>';
    return;
  }
  box.innerHTML = filtered.map(item => {
    const active = item._active;
    const isSelected = dlSelected === item.id;
    const isAsset = ['thumbnail', 'title', 'description'].includes(item.format);
    const src = item.thumbnail ? thumbUrl(item.thumbnail) : '';
    const pct = dlPercent(item);
    const meta = [
      dlHistoryTypeLabel(item),
      isAsset ? '' : dlQualityLabel(item),
      item.size ? fmt(item.size) : '',
      item.source || '',
      fmtTime(item.finished || item.started),
    ].filter(Boolean).join(' · ');
    const thumbCell = src
      ? '<span class="thumb-wrap"><img class="hist-thumb" data-thumb src="' + esc(src) +
        '" alt=""><i class="spinner"></i></span>'
      : '<span class="src-badge src-thumb" title="' + esc(item.source || 'Web link') + '">' +
        sourceIcon(item.source) + '</span>';
    return '<div class="dl-hist-card' + (isSelected ? ' selected' : '') +
      '" data-dlselect="' + esc(item.id) + '">' +
      '<div class="dl-hist-row" role="button" tabindex="0" title="Click to open download popup">' +
      thumbCell +
      '<div class="hist-info"><b>' + esc(item.title || item.name || item.id) + '</b>' +
      '<small>' + esc(meta) + '</small>' +
      (active ? '<div class="bar"><i style="width:' + pct + '%"></i></div>' : '') +
      '</div>' +
      '<span class="hist-state ' + esc(item.status) + '">' +
      esc(active ? String(item.percent || item.status) : (item.status || '')) + '</span>' +
      '<button type="button" class="tiny ghost hist-details-btn' + (isSelected ? ' active' : '') +
      '" data-dldetails="' + esc(item.id) + '" title="Show or hide details">' +
      (isSelected ? 'Hide' : 'Details') + '</button>' +
      (active ? '<button type="button" class="tiny icon-btn danger-icon" data-dlcancel="' + esc(item.id) +
        '" title="Cancel download">' + ICON.close + '</button>' : '') +
      '</div></div>';
  }).join('');
  bindThumbFallback(box);
}

function renderDlDetails(items){
  const box = $('dldetails');
  if(!box) return;
  const item = items.find(i => i.id === dlSelected);
  if(!item){
    box.style.display = 'none';
    box.innerHTML = '';
    return;
  }
  box.style.display = '';
  const active = item._active;
  const isAsset = ['thumbnail', 'title', 'description'].includes(item.format);
  const fmtUpper = String(item.format || '').toUpperCase();
  const meta = [
    dlHistoryTypeLabel(item),
    isAsset ? '' : dlQualityLabel(item),
    item.status || '',
    item.duration ? Math.round(item.duration) + 's' : '',
    item.size ? fmt(item.size) : '',
  ].filter(Boolean);
  const thumb = dlThumbBlock(item, 'detail-thumb', item.id);
  const titleActions = dlInlineActions(item, ['title']) +
    (active ? '<button class="inline-btn danger-icon" data-dlcancel="' + esc(item.id) +
      '" title="Cancel download" aria-label="Cancel download">' + ICON.close + '</button>' : '');
  const desc = item.description
    ? '<div class="detail-desc-row"><div class="detail-desc">' + esc(item.description) +
      '</div>' + dlInlineActions(item, ['description']) + '</div>'
    : '';
  const mediaLabel = item.format === 'mp3' ? 'Download Audio (MP3)' : ('Download Video (' + (fmtUpper || 'FILE') + ')');
  const mediaBtn = (!isAsset && item.status === 'done' && item.path)
    ? '<div class="detail-actions"><a class="thumb-download-btn detail-media-dl" href="' +
      esc(dlFileUrl(item.id)) + '" download="' +
      esc(item.name || ((item.title || 'download') + '.' + (item.format || 'mp4'))) + '">' +
      ICON.dl + '<span>' + esc(mediaLabel) + '</span></a></div>'
    : '';
  box.innerHTML =
    '<div class="detail-bar"><span>Download details</span>' +
    '<button type="button" class="tiny icon-btn" data-dldetailsclose title="Close details" aria-label="Close details">' +
    ICON.close + '</button></div>' +
    '<div class="detail-top">' + thumb + '<div class="detail-head">' +
    '<div class="detail-title-row"><b>' + esc(item.title || item.name || item.id) + '</b>' +
    titleActions + '</div>' +
    '<div class="detail-meta">' + sourceBadge(item.source) +
    meta.map(m => '<span class="chip">' + esc(m) + '</span>').join('') +
    '</div></div></div>' +
    (item.channel ? '<div class="detail-row">Channel: <code>' + esc(item.channel) + '</code></div>' : '') +
    desc +
    mediaBtn +
    (active ? '<div class="bar' + (item.status === 'failed' ? ' err' : '') + '"><i style="width:' +
      dlPercent(item) + '%"></i></div>' : '') +
    (item.error ? '<div class="detail-row">' + esc(item.error) + '</div>' : '') +
    (item.path ? '<div class="detail-row">Saved: <code>' + esc(item.path) + '</code>' +
      dlInlineActions(item, ['path']) + '</div>' : '') +
    ((item.webpage_url || item.url) ? '<div class="detail-row">Source link: <code>' +
      esc(item.webpage_url || item.url) + '</code>' + dlInlineActions(item, ['url']) + '</div>' : '');
  bindThumbFallback(box);
}

function renderDownloader(force){
  if(!S || !S.downloader || !$('dlhistory')) return;
  const boot = $('dlloading');
  if(boot) boot.style.display = 'none';
  dlReady = true;
  syncDlMainTabsDisabled();
  const cap = S.downloader.capabilities || {};
  const jobs = S.downloader.jobs || [];
  const history = S.downloader.history || [];
  const badge = $('dlcapbadge');
  if(badge){
    badge.textContent = cap.ready ? 'tools ready' : 'setup needed';
    badge.className = 'badge ' + (cap.ready ? 'public' : 'selected');
  }
  const capBox = $('dlcap');
  if(capBox){
    capBox.className = 'dl-cap' + (cap.ready ? ' ok' : '');
    capBox.textContent = cap.ready
      ? 'yt-dlp ' + (cap.yt_dlp_version || '') + ' · ffmpeg ' + (cap.ffmpeg_version || '') + ' detected.'
      : (cap.hint || 'yt-dlp and ffmpeg are required for link downloads.');
  }
  const a = changed('dljobs', jobs), b = changed('dlhistory', history),
        c = changed('dlhistui', dlHistFilter + '|' +
          (($('dlhistoryfilter') && $('dlhistoryfilter').value) || '') + '|' + dlSelected);
  if(!force && !a && !b && !c) return;
  const items = dlHistoryItems(jobs, history);
  if(dlSelected && !items.some(i => i.id === dlSelected)) dlSelected = '';
  renderDlHistory(items);
  renderDlDetails(items);
}

async function probeLink(){
  const url = $('dlurl').value.trim();
  if(!url){ toast('Paste a link first'); $('dlurl').focus(); return; }
  dlProbing = true;
  syncDlMainTabsDisabled();
  showDlInfoLoading();
  dlButtonBusy($('dlprobe'), true);
  try{
    const r = await api('/api/downloader/probe', {url});
    if(!r.ok){ dlInfo = null; renderDlInfo(); toast(r.error || 'Could not read that link'); return; }
    dlInfo = r.info || null;
    renderDlInfo();
    renderQualities();
    const n = dlInfo && dlInfo.qualities ? dlInfo.qualities.length : 0;
    toast('Link ready' + (n ? ' · ' + n + ' video qualities' : '') +
          (dlInfo && dlInfo.title ? ': ' + dlInfo.title : ''), true);
  }catch(e){
    toast('Network error — could not read that link');
  }finally{
    dlProbing = false;
    syncDlMainTabsDisabled();
    dlButtonBusy($('dlprobe'), false);
  }
}

async function startLinkDownload(){
  const url = $('dlurl').value.trim();
  if(!url){ toast('Paste a link first'); $('dlurl').focus(); return; }
  dlStarting = true;
  syncDlMainTabsDisabled();
  dlButtonBusy($('dlstart'), true, 'Starting…');
  try{
    const r = await api('/api/downloader/start', {
      url: url, format: dlFormat, quality: dlQuality,
      name: dlInfo && dlInfo.title ? dlInfo.title : '',
      extractor: dlInfo && dlInfo.extractor ? dlInfo.extractor : '',
      meta: dlInfo ? {
        description: dlInfo.description || '', thumbnail: dlInfo.thumbnail || '',
        source: dlInfo.source || dlInfo.extractor || '', duration: dlInfo.duration || 0,
        webpage_url: dlInfo.webpage_url || url, channel: dlInfo.channel || '',
      } : {},
    });
    if(!r.ok){ toast(r.error || 'Could not start download'); return; }
    toast('Download started (' + dlFormat.toUpperCase() + ')', true);
    $('dlurl').value = '';
    dlInfo = null;
    renderDlInfo();
    poll();
  }catch(e){
    toast('Network error — could not start download');
  }finally{
    dlStarting = false;
    syncDlMainTabsDisabled();
    dlButtonBusy($('dlstart'), false);
  }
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
  if(r.ok){ toast('Finished downloads cleared', true); poll(); }
};
function dlCancel(id){
  api('/api/downloader/cancel', {id}).then(r => {
    toast(r.ok ? 'Cancelled' : (r.error || 'Could not cancel'), !!r.ok);
    poll();
  });
}

$('dlhistory').onclick = e => {
  const cancel = e.target.closest('[data-dlcancel]');
  if(cancel){ dlCancel(cancel.dataset.dlcancel); return; }
  const detBtn = e.target.closest('[data-dldetails]');
  if(detBtn){
    const id = detBtn.dataset.dldetails;
    dlSelected = dlSelected === id ? '' : id;
    renderDownloader(true);
    return;
  }
  const row = e.target.closest('.dl-hist-row');
  const card = e.target.closest('[data-dlselect]');
  if(row && card && S && S.downloader){
    const item = dlHistoryItems(S.downloader.jobs || [], S.downloader.history || [])
      .find(i => i.id === card.dataset.dlselect);
    if(item) openHistoryDownloadPopup(item);
  }
};
$('dlhistory').onkeydown = e => {
  if(e.key !== 'Enter' && e.key !== ' ') return;
  if(e.target.closest('a, button')) return;
  const card = e.target.closest('[data-dlselect]');
  if(card && S && S.downloader){
    e.preventDefault();
    const item = dlHistoryItems(S.downloader.jobs || [], S.downloader.history || [])
      .find(i => i.id === card.dataset.dlselect);
    if(item) openHistoryDownloadPopup(item);
  }
};
if($('dlmainTabs')) $('dlmainTabs').onclick = e => {
  const btn = e.target.closest('[data-mtab]');
  if(btn && !btn.disabled) setDlMainTab(btn.dataset.mtab);
};
function dlDownloadText(btn, field, source, shouldRecord){
  const item = source ? {title: source.title, description: source.description}
    : dlHistoryItems(S && S.downloader ? S.downloader.jobs || [] : [],
        S && S.downloader ? S.downloader.history || [] : []).find(i => i.id === dlSelected);
  const text = item && item[field];
  if(!text){ toast('Nothing to download yet'); return; }
  const name = (item.title || 'download') + '-' + field;
  downloadTextFile(name, text);
  if(shouldRecord && source) recordDownloaderAsset(field, source);
  toast((field === 'description' ? 'Description' : 'Title') + ' saved as .txt', true);
}

$('dlinfo').onclick = e => {
  const thumbBtn = e.target.closest('.thumb-download-btn');
  if(thumbBtn && dlInfo){
    recordDownloaderAsset('thumbnail', dlInfo);
    return;
  }
  const copy = e.target.closest('[data-dlcopy]');
  if(copy){ dlCopyField(copy, copy.dataset.dlcopy, dlInfo); return; }
  const btn = e.target.closest('[data-dldownload]');
  if(btn) dlDownloadText(btn, btn.dataset.dldownload, dlInfo, true);
};

$('dldetails').onclick = e => {
  if(e.target.closest('[data-dldetailsclose]')){
    dlSelected = '';
    renderDownloader(true);
    return;
  }
  const cancel = e.target.closest('[data-dlcancel]');
  if(cancel){ dlCancel(cancel.dataset.dlcancel); return; }
  const dlTextBtn = e.target.closest('[data-dldownload]');
  if(dlTextBtn){ dlDownloadText(dlTextBtn, dlTextBtn.dataset.dldownload); return; }
  const copy = e.target.closest('[data-dlcopy]');
  if(!copy || !S || !S.downloader) return;
  const item = dlHistoryItems(S.downloader.jobs || [], S.downloader.history || [])
    .find(i => i.id === dlSelected);
  if(item) dlCopyField(copy, copy.dataset.dlcopy, item);
};
$('dlhistoryfilter').addEventListener('input', () => renderDownloader(true));
$('dlhistorytabs').onclick = e => {
  const btn = e.target.closest('[data-hfilter]');
  if(!btn) return;
  dlHistFilter = btn.dataset.hfilter;
  $('dlhistorytabs').querySelectorAll('[data-hfilter]').forEach(b =>
    b.classList.toggle('active', b === btn));
  renderDownloader(true);
};
$('dlclearhistory').onclick = async () => {
  if(!confirm('Clear saved link-download history? Active downloads keep running.')) return;
  const r = await api('/api/downloader/history/clear', {});
  toast(r.ok ? 'Download history cleared' : (r.error || 'Could not clear history'), !!r.ok);
  if(r.ok) poll();
};
$('dldlchange').onclick = () => {
  if(!S) return;
  openDirBrowser(S.settings.downloads_dir, p => saveDefaultDir(p));
};

// ---------------------------------------------------------------------------
// Compound Interest Calculator mode
// ---------------------------------------------------------------------------

function ciFmtNum(n){
  if(!Number.isFinite(n)) return '—';
  return new Intl.NumberFormat(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(n);
}

function ciFmtCompact(n){
  if(!Number.isFinite(n)) return '0';
  const abs = Math.abs(n);
  const trim = s => s.replace(/\.0+$|(\.\d*[1-9])0+$/, '$1');
  if(abs >= 1e12) return trim((n / 1e12).toFixed(2)) + 'T';
  if(abs >= 1e9) return trim((n / 1e9).toFixed(2)) + 'B';
  if(abs >= 1e6) return trim((n / 1e6).toFixed(2)) + 'M';
  if(abs >= 1e3) return trim((n / 1e3).toFixed(1)) + 'K';
  if(abs > 0 && abs < 10) return trim(n.toFixed(2));
  return String(Math.round(n));
}

function ciDurationToYears(duration, unit){
  if(unit === 'day') return duration / 365;
  if(unit === 'month') return duration / 12;
  return duration;
}

function ciUnitLabel(unit, val){
  const singular = unit === 'day' ? 'day' : unit === 'month' ? 'month' : 'year';
  return val === 1 ? singular : singular + 's';
}

function ciBuildSchedule(principal, rate, duration, unit){
  if(duration <= 0 || principal < 0 || rate < 0) return [];
  let stepUnit = unit;
  let stepSize = 1;
  let totalSteps = duration;
  if(unit === 'day' && duration > 730){
    stepUnit = 'year';
    totalSteps = duration / 365;
  }else if(unit === 'day' && duration > 31){
    stepSize = 30;
  }else if(unit === 'month' && duration > 60){
    stepUnit = 'year';
    totalSteps = duration / 12;
  }

  const points = [];
  const maxRows = 100;
  if(totalSteps / stepSize > maxRows){
    stepSize = Math.ceil(totalSteps / maxRows);
  }
  for(let t = stepSize; t < totalSteps - 1e-9; t += stepSize){
    points.push(t);
  }
  points.push(totalSteps);

  const rows = [];
  let prevBalance = principal;
  for(const pt of points){
    const yrs = ciDurationToYears(pt, stepUnit);
    const balance = principal * Math.pow(1 + rate / 100, yrs);
    if(!Number.isFinite(balance)) break;
    const cumInterest = balance - principal;
    const periodInterest = balance - prevBalance;
    const labelNum = Number.isInteger(pt) ? String(pt) : pt.toFixed(2).replace(/\.?0+$/, '');
    rows.push({
      label: labelNum + ' ' + ciUnitLabel(stepUnit, Number(labelNum)),
      years: yrs,
      startBalance: prevBalance,
      periodInterest,
      cumInterest,
      balance,
    });
    prevBalance = balance;
  }
  return rows;
}

function ciSamplePoints(points, limit){
  if(points.length <= limit) return points;
  const out = [];
  const last = points.length - 1;
  for(let i = 0; i < limit; i++){
    const idx = Math.round((i * last) / (limit - 1));
    if(!out.length || out[out.length - 1]._idx !== idx){
      out.push({...points[idx], _idx: idx});
    }
  }
  return out;
}

const CI_TONE_HEX = {
  sky: '#38bdf8',
  teal: '#14b8a6',
  amber: '#f59e0b',
  violet: '#a855f7',
  green: '#22c55e',
  final: '#10b981',
};

function ciReadoutHtml(pt){
  return '<span class="calc-readout-period">' + esc(pt.label) + '</span>' +
    '<span>Principal: <span class="prin">' + esc(ciFmtNum(pt.principal)) + '</span></span>' +
    '<span>Interest: <span class="pos">+' + esc(ciFmtNum(pt.cumInterest)) + '</span></span>' +
    '<span>Total: <b>' + esc(ciFmtNum(pt.balance)) + '</b></span>';
}

function ciSmoothPath(pts){
  if(!pts.length) return '';
  if(pts.length === 1) return 'M' + pts[0].x.toFixed(1) + ',' + pts[0].y.toFixed(1);
  if(pts.length === 2){
    return 'M' + pts[0].x.toFixed(1) + ',' + pts[0].y.toFixed(1) +
      ' L' + pts[1].x.toFixed(1) + ',' + pts[1].y.toFixed(1);
  }
  // Catmull-Rom converted to cubic Bezier with Y clamped inside segment bounds (no overshoot).
  let d = 'M' + pts[0].x.toFixed(1) + ',' + pts[0].y.toFixed(1);
  for(let i = 0; i < pts.length - 1; i++){
    const p0 = pts[Math.max(0, i - 1)];
    const p1 = pts[i];
    const p2 = pts[i + 1];
    const p3 = pts[Math.min(pts.length - 1, i + 2)];
    const minY = Math.min(p1.y, p2.y);
    const maxY = Math.max(p1.y, p2.y);
    const cp1x = p1.x + (p2.x - p0.x) / 6;
    const cp1y = Math.max(minY, Math.min(maxY, p1.y + (p2.y - p0.y) / 6));
    const cp2x = p2.x - (p3.x - p1.x) / 6;
    const cp2y = Math.max(minY, Math.min(maxY, p2.y - (p3.y - p1.y) / 6));
    d += ' C' + cp1x.toFixed(1) + ',' + cp1y.toFixed(1) +
      ' ' + cp2x.toFixed(1) + ',' + cp2y.toFixed(1) +
      ' ' + p2.x.toFixed(1) + ',' + p2.y.toFixed(1);
  }
  return d;
}

function ciRenderChartSvg(principal, total, schedule){
  const rawPoints = [{
    label: 'Start',
    years: 0,
    principal,
    cumInterest: 0,
    balance: principal,
    ms: null,
  }].concat(schedule.map((r, idx) => ({
    label: r.label,
    years: r.years,
    principal,
    cumInterest: r.cumInterest,
    balance: r.balance,
    ms: ciRowMilestone(r, idx === schedule.length - 1),
  })));
  if(rawPoints.length === 1){
    rawPoints.push({
      label: 'Final',
      years: 0,
      principal,
      cumInterest: total - principal,
      balance: total,
      ms: {tone: 'final', tag: 'Final'},
    });
  }

  const W = 640, H = 264;
  const padL = 62, padR = 24, padT = 28, padB = 34;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const maxVal = Math.max(total, principal, 1);
  const yScale = v => padT + plotH - (Math.max(0, v) / maxVal) * plotH;

  const gridLines = [];
  for(let i = 0; i <= 4; i++){
    const val = (maxVal * i) / 4;
    const y = yScale(val);
    const cls = i === 0 ? 'calc-axis-base' : 'calc-grid-line';
    gridLines.push(
      '<line class="' + cls + '" x1="' + padL + '" y1="' + y.toFixed(1) +
      '" x2="' + (W - padR) + '" y2="' + y.toFixed(1) + '"/>' +
      '<text class="calc-axis-text" x="' + (padL - 9) + '" y="' + (y + 3.5).toFixed(1) +
      '" text-anchor="end">' + esc(ciFmtCompact(val)) + '</text>'
    );
  }

  let bodySvg = '';
  let chartPts = rawPoints;

  if(ciChartType === 'bar'){
    chartPts = ciSamplePoints(rawPoints.slice(1), 24);
    const n = Math.max(1, chartPts.length);
    const slotW = plotW / n;
    const barW = Math.max(5, Math.min(30, slotW * 0.64));
    const baseY = yScale(0);
    const labelStep = Math.max(1, Math.ceil(n / 6));
    const bars = chartPts.map((pt, idx) => {
      const cx = padL + slotW * (idx + 0.5);
      const x = cx - barW / 2;
      const yTotal = yScale(pt.balance);
      const yPrin = yScale(pt.principal);
      const hPrin = Math.max(0, baseY - yPrin);
      const hInt = Math.max(0, yPrin - yTotal);
      const isLast = idx === chartPts.length - 1;
      const activeCls = isLast ? ' active' : '';
      const xLabel = (idx === 0 || isLast || idx % labelStep === 0)
        ? '<text class="calc-axis-text" x="' + cx.toFixed(1) + '" y="' + (H - 10) +
          '" text-anchor="middle">' + esc(pt.label) + '</text>'
        : '';
      const topLabel = isLast
        ? '<text class="calc-final-pill-text" x="' + Math.min(W - padR, cx).toFixed(1) + '" y="' +
          Math.max(14, yTotal - 7).toFixed(1) + '" text-anchor="middle">' +
          esc(ciFmtCompact(pt.balance)) + '</text>'
        : '';
      return '<g class="calc-bar-group' + activeCls + '" data-cibar="' + idx + '">' +
        '<rect x="' + (cx - slotW / 2).toFixed(1) + '" y="' + padT + '" width="' + slotW.toFixed(1) +
        '" height="' + plotH + '" fill="transparent"/>' +
        '<rect x="' + x.toFixed(1) + '" y="' + padT + '" width="' + barW.toFixed(1) +
        '" height="' + plotH + '" rx="4" fill="var(--line)" opacity="0.16"/>' +
        '<rect class="calc-bar-p" x="' + x.toFixed(1) + '" y="' + yPrin.toFixed(1) +
        '" width="' + barW.toFixed(1) + '" height="' + hPrin.toFixed(1) + '" rx="2" fill="var(--accent)" opacity="0.9"/>' +
        '<rect class="calc-bar-i" x="' + x.toFixed(1) + '" y="' + yTotal.toFixed(1) +
        '" width="' + barW.toFixed(1) + '" height="' + hInt.toFixed(1) + '" rx="4" fill="var(--ok)"/>' +
        topLabel + xLabel +
        '</g>';
    }).join('');
    bodySvg = bars;
  }else{
    const n = chartPts.length;
    const coords = chartPts.map((pt, idx) => {
      const x = padL + (n > 1 ? (idx / (n - 1)) * plotW : plotW);
      const yT = yScale(pt.balance);
      const yP = yScale(pt.principal);
      return {x, yT, yP, pt};
    });
    const baseY = yScale(0);
    const totalLine = ciSmoothPath(coords.map(c => ({x: c.x, y: c.yT})));
    const prinLine = coords.map((c, i) => (i === 0 ? 'M' : 'L') + c.x.toFixed(1) + ',' + c.yP.toFixed(1)).join(' ');
    const areaPath = totalLine +
      ' L' + coords[coords.length - 1].x.toFixed(1) + ',' + baseY.toFixed(1) +
      ' L' + coords[0].x.toFixed(1) + ',' + baseY.toFixed(1) + ' Z';
    const prinAreaPath = prinLine +
      ' L' + coords[coords.length - 1].x.toFixed(1) + ',' + baseY.toFixed(1) +
      ' L' + coords[0].x.toFixed(1) + ',' + baseY.toFixed(1) + ' Z';

    const labelStep = Math.max(1, Math.ceil(n / 5));
    const xLabels = coords.map((c, idx) => {
      if(idx !== 0 && idx !== n - 1 && idx % labelStep !== 0) return '';
      const anchor = idx === 0 ? 'start' : (idx === n - 1 ? 'end' : 'middle');
      return '<text class="calc-axis-text" x="' + c.x.toFixed(1) + '" y="' + (H - 10) +
        '" text-anchor="' + anchor + '">' + esc(c.pt.label) + '</text>';
    }).join('');

    const msPins = coords.map((c, idx) => {
      if(idx === 0 || !c.pt.ms) return '';
      const color = CI_TONE_HEX[c.pt.ms.tone] || 'var(--ok)';
      return '<line class="calc-ms-pin-line" x1="' + c.x.toFixed(1) + '" y1="' + c.yT.toFixed(1) +
        '" x2="' + c.x.toFixed(1) + '" y2="' + baseY.toFixed(1) + '" stroke="' + color + '"/>' +
        '<circle cx="' + c.x.toFixed(1) + '" cy="' + c.yT.toFixed(1) + '" r="4" fill="' + color +
        '" stroke="var(--panel2)" stroke-width="1.5"/>';
    }).join('');

    const last = coords[coords.length - 1];
    const finalLabel = 'Final: ' + ciFmtCompact(last.pt.balance);
    const pillW = Math.max(66, finalLabel.length * 6.5 + 14);
    const pillX = Math.max(padL, last.x - pillW - 4);
    const pillY = Math.max(4, last.yT - 24);
    const finalPill =
      '<g>' +
        '<rect class="calc-final-pill-bg" x="' + pillX.toFixed(1) + '" y="' + pillY.toFixed(1) +
          '" width="' + pillW.toFixed(1) + '" height="18" rx="9"/>' +
        '<text class="calc-final-pill-text" x="' + (pillX + pillW / 2).toFixed(1) + '" y="' +
          (pillY + 12.5).toFixed(1) + '" text-anchor="middle">' + esc(finalLabel) + '</text>' +
      '</g>';

    bodySvg =
      '<defs>' +
        '<linearGradient id="ciGradTotal" x1="0" y1="0" x2="0" y2="1">' +
          '<stop offset="0%" stop-color="var(--ok)" stop-opacity="0.38"/>' +
          '<stop offset="75%" stop-color="var(--ok)" stop-opacity="0.09"/>' +
          '<stop offset="100%" stop-color="var(--ok)" stop-opacity="0.01"/>' +
        '</linearGradient>' +
        '<linearGradient id="ciGradPrin" x1="0" y1="0" x2="0" y2="1">' +
          '<stop offset="0%" stop-color="var(--accent)" stop-opacity="0.22"/>' +
          '<stop offset="100%" stop-color="var(--accent)" stop-opacity="0.03"/>' +
        '</linearGradient>' +
        '<filter id="ciCurveGlow" x="-10%" y="-20%" width="120%" height="140%">' +
          '<feDropShadow dx="0" dy="2" stdDeviation="2.2" flood-color="#22c55e" flood-opacity="0.35"/>' +
        '</filter>' +
      '</defs>' +
      '<path d="' + areaPath + '" fill="url(#ciGradTotal)"/>' +
      '<path d="' + prinAreaPath + '" fill="url(#ciGradPrin)"/>' +
      '<path class="calc-line-principal" d="' + prinLine + '"/>' +
      '<path class="calc-line-total" filter="url(#ciCurveGlow)" d="' + totalLine + '"/>' +
      msPins +
      xLabels +
      finalPill +
      '<line id="cihoverline" class="calc-hover-line" x1="' + last.x.toFixed(1) + '" y1="' + padT +
        '" x2="' + last.x.toFixed(1) + '" y2="' + baseY.toFixed(1) + '"/>' +
      '<circle id="cihoverring" cx="' + last.x.toFixed(1) + '" cy="' + last.yT.toFixed(1) +
        '" r="8" fill="var(--ok)" opacity="0.22"/>' +
      '<circle id="cihoverdot" cx="' + last.x.toFixed(1) + '" cy="' + last.yT.toFixed(1) +
        '" r="4.5" fill="var(--ok)" stroke="var(--panel2)" stroke-width="2"/>' +
      '<rect id="cihoverzone" x="' + padL + '" y="' + padT + '" width="' + plotW +
        '" height="' + plotH + '" fill="transparent" style="cursor:crosshair"/>';
  }

  return {
    points: chartPts,
    lastPoint: chartPts[chartPts.length - 1],
    padL, plotW,
    yScale,
    svg: '<svg class="calc-chart-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Compound interest growth chart">' +
      gridLines.join('') + bodySvg + '</svg>',
  };
}

function ciBindChartEvents(chartMeta){
  const readout = $('cichartreadout');
  if(!chartMeta || !readout) return;
  if(ciChartType === 'bar'){
    const groups = Array.from(document.querySelectorAll('#cichartwrap .calc-bar-group'));
    const activate = idx => {
      const pt = chartMeta.points[idx];
      if(!pt) return;
      groups.forEach((g, i) => g.classList.toggle('active', i === idx));
      readout.innerHTML = ciReadoutHtml(pt);
    };
    groups.forEach(g => {
      const idx = Number(g.dataset.cibar);
      g.addEventListener('mouseenter', () => activate(idx));
      g.addEventListener('click', () => activate(idx));
    });
    const wrap = $('cichartwrap');
    if(wrap){
      wrap.addEventListener('mouseleave', () => activate(chartMeta.points.length - 1));
    }
    return;
  }

  const zone = $('cihoverzone');
  const line = $('cihoverline');
  const dot = $('cihoverdot');
  const ring = $('cihoverring');
  const svg = zone && zone.ownerSVGElement;
  if(!zone || !line || !dot || !ring || !svg) return;

  const updateAt = clientX => {
    const rect = svg.getBoundingClientRect();
    if(!rect.width) return;
    const svgX = ((clientX - rect.left) / rect.width) * 640;
    const ratio = Math.max(0, Math.min(1, (svgX - chartMeta.padL) / Math.max(1, chartMeta.plotW)));
    const idx = Math.round(ratio * (chartMeta.points.length - 1));
    const pt = chartMeta.points[idx];
    if(!pt) return;
    const x = chartMeta.padL + (chartMeta.points.length > 1
      ? (idx / (chartMeta.points.length - 1)) * chartMeta.plotW
      : chartMeta.plotW);
    const y = chartMeta.yScale(pt.balance);
    line.setAttribute('x1', x.toFixed(1));
    line.setAttribute('x2', x.toFixed(1));
    dot.setAttribute('cx', x.toFixed(1));
    dot.setAttribute('cy', y.toFixed(1));
    ring.setAttribute('cx', x.toFixed(1));
    ring.setAttribute('cy', y.toFixed(1));
    readout.innerHTML = ciReadoutHtml(pt);
  };

  zone.addEventListener('mousemove', e => updateAt(e.clientX));
  zone.addEventListener('touchmove', e => {
    if(e.touches && e.touches[0]) updateAt(e.touches[0].clientX);
  }, {passive: true});
  zone.addEventListener('click', e => updateAt(e.clientX));
  zone.addEventListener('mouseleave', () => {
    const lastIdx = chartMeta.points.length - 1;
    const pt = chartMeta.points[lastIdx];
    const x = chartMeta.padL + chartMeta.plotW;
    const y = chartMeta.yScale(pt.balance);
    line.setAttribute('x1', x.toFixed(1));
    line.setAttribute('x2', x.toFixed(1));
    dot.setAttribute('cx', x.toFixed(1));
    dot.setAttribute('cy', y.toFixed(1));
    ring.setAttribute('cx', x.toFixed(1));
    ring.setAttribute('cy', y.toFixed(1));
    readout.innerHTML = ciReadoutHtml(pt);
  });
}

function ciExportCsv(){
  if(!ciLastData || !ciLastData.schedule.length){
    toast('Enter a non-zero duration to export CSV');
    return;
  }
  const lines = ['Period,Starting Balance,Period Interest,Total Interest,Ending Balance'];
  ciLastData.schedule.forEach(r => {
    lines.push([
      '"' + String(r.label).replace(/"/g, '""') + '"',
      r.startBalance.toFixed(2),
      r.periodInterest.toFixed(2),
      r.cumInterest.toFixed(2),
      r.balance.toFixed(2),
    ].join(','));
  });
  const url = URL.createObjectURL(new Blob([lines.join('\n') + '\n'], {type: 'text/csv;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'compound-interest-' + ciLastData.duration + '-' + ciLastData.unit + '.csv';
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast('Schedule exported as CSV', true);
}

function ciFormatAmountStr(raw){
  let cleaned = String(raw || '').replace(/[^\d.]/g, '');
  const dot = cleaned.indexOf('.');
  if(dot !== -1){
    cleaned = cleaned.slice(0, dot + 1) + cleaned.slice(dot + 1).replace(/\./g, '');
  }
  if(!cleaned) return '';
  const parts = cleaned.split('.');
  const intPart = parts[0].replace(/^0+(?=\d)/, '');
  const formattedInt = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return parts.length > 1 ? (formattedInt + '.' + parts[1]) : formattedInt;
}

function ciSyncAmountInput(el){
  if(!el) return;
  const oldVal = el.value;
  const sel = typeof el.selectionStart === 'number' ? el.selectionStart : oldVal.length;
  const nonCommasBefore = oldVal.slice(0, sel).replace(/[^\d.]/g, '').length;
  const formatted = ciFormatAmountStr(oldVal);
  if(formatted !== oldVal){
    el.value = formatted;
    if(document.activeElement === el && typeof el.setSelectionRange === 'function'){
      let pos = 0, seen = 0;
      while(pos < formatted.length && seen < nonCommasBefore){
        if(formatted[pos] !== ',') seen++;
        pos++;
      }
      el.setSelectionRange(pos, pos);
    }
  }
}

function ciParseAmount(raw){
  const clean = String(raw || '').replace(/,/g, '').trim();
  if(!clean || clean === '.' || !/^\d*(\.\d*)?$/.test(clean)) return NaN;
  return Number(clean);
}

const CI_MILESTONES = [
  {dur: 30, unit: 'day', label: '30 days', tag: '30d', tone: 'sky'},
  {dur: 365, unit: 'day', label: '365 days', tag: '365d / 1 yr', tone: 'teal'},
  {dur: 1.5, unit: 'year', label: '1.5 years', tag: '1.5 yr', tone: 'amber'},
  {dur: 2, unit: 'year', label: '2 years', tag: '2 yr', tone: 'violet'},
  {dur: 5, unit: 'year', label: '5 years', tag: '5 yr', tone: 'green'},
];

function ciRowMilestone(row, isLast){
  let matched = null;
  if(row && Number.isFinite(row.years)){
    for(const m of CI_MILESTONES){
      const mYears = ciDurationToYears(m.dur, m.unit);
      if(Math.abs(row.years - mYears) < 1e-4){
        matched = m;
        break;
      }
    }
  }
  if(isLast){
    return {tone: 'final', tag: matched ? (matched.tag + ' · Final') : 'Final'};
  }
  return matched ? {tone: matched.tone, tag: matched.tag} : null;
}

function ciRenderMilestones(principal, rate, duration, unit){
  const box = $('cimilestones');
  if(!box) return;
  if(!Number.isFinite(principal) || !Number.isFinite(rate) || principal < 0 || rate < 0){
    box.innerHTML = '';
    box.style.display = 'none';
    return;
  }
  box.style.display = '';
  const hasDur = Number.isFinite(duration) && duration >= 0;
  const curYears = hasDur ? ciDurationToYears(duration, unit) : -1;
  const cards = CI_MILESTONES.map(m => {
    const yrs = ciDurationToYears(m.dur, m.unit);
    const val = principal * Math.pow(1 + rate / 100, yrs);
    const gain = Number.isFinite(val) ? (val - principal) : NaN;
    const isExact = (duration === m.dur && unit === m.unit) ||
      (curYears >= 0 && Math.abs(curYears - yrs) < 1e-4);
    return '<button type="button" class="calc-ms-card tone-' + m.tone + (isExact ? ' active' : '') +
      '" data-ms-dur="' + m.dur + '" data-ms-unit="' + m.unit + '" title="Apply ' + esc(m.label) + '">' +
      '<span class="calc-ms-top"><i class="calc-ms-dot"></i>' + esc(m.label) + '</span>' +
      '<span class="calc-ms-val">' + esc(ciFmtNum(val)) + '</span>' +
      '<span class="calc-ms-gain">' + (Number.isFinite(gain) ? '+' + esc(ciFmtCompact(gain)) : '—') + '</span>' +
      '</button>';
  });
  if(hasDur){
    const finalVal = principal * Math.pow(1 + rate / 100, curYears);
    const finalGain = Number.isFinite(finalVal) ? (finalVal - principal) : NaN;
    const durLabel = duration + ' ' + ciUnitLabel(unit, duration);
    cards.push(
      '<button type="button" class="calc-ms-card tone-final active" data-ms-dur="' + esc(String(duration)) +
      '" data-ms-unit="' + esc(unit) + '" title="Current final duration: ' + esc(durLabel) + '">' +
      '<span class="calc-ms-top"><i class="calc-ms-dot"></i>Final (' + esc(durLabel) + ')</span>' +
      '<span class="calc-ms-val">' + esc(ciFmtNum(finalVal)) + '</span>' +
      '<span class="calc-ms-gain">' + (Number.isFinite(finalGain) ? '+' + esc(ciFmtCompact(finalGain)) : '—') + '</span>' +
      '</button>'
    );
  }
  box.innerHTML = cards.join('');
}

function renderCalculator(){
  const amountEl = $('ciamount'), rateEl = $('cirate'), durEl = $('ciduration');
  const box = $('ciresult'), badge = $('cibadge'), sub = $('cisubtitle');
  if(!amountEl || !rateEl || !durEl || !box) return;

  ciSyncAmountInput(amountEl);

  if($('ciunits')){
    $('ciunits').querySelectorAll('[data-ciunit]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.ciunit === ciUnit);
    });
  }

  const rawAmt = amountEl.value.trim();
  const rawRate = rateEl.value.trim();
  const rawDur = durEl.value.trim();
  const principalParsed = (rawAmt && rawAmt !== '.') ? ciParseAmount(rawAmt) : NaN;
  const rateParsed = rawRate ? Number(rawRate) : NaN;
  const durParsed = rawDur ? Number(rawDur) : NaN;
  ciRenderMilestones(principalParsed, rateParsed, durParsed, ciUnit);

  if(!rawAmt || rawAmt === '.' || !rawRate || !rawDur){
    ciLastSummary = '';
    ciLastData = null;
    if($('cicsv')) $('cicsv').disabled = true;
    if(badge){ badge.textContent = 'Waiting'; badge.className = 'badge selected'; }
    if(sub) sub.textContent = 'Enter amount, rate per year, and duration.';
    box.innerHTML = '<div class="empty">Enter amount, annual rate, and duration to see the growth graph and schedule.</div>';
    return;
  }

  const principal = principalParsed;
  const rate = rateParsed;
  const duration = durParsed;

  if(!Number.isFinite(principal) || !Number.isFinite(rate) || !Number.isFinite(duration) ||
      principal < 0 || rate < 0 || duration < 0){
    ciLastSummary = '';
    ciLastData = null;
    if($('cicsv')) $('cicsv').disabled = true;
    if(badge){ badge.textContent = 'Invalid'; badge.className = 'badge private'; }
    if(sub) sub.textContent = 'All inputs must be non-negative numbers.';
    box.innerHTML = '<div class="empty">Please enter valid non-negative numbers for amount, rate, and duration.</div>';
    return;
  }

  const years = ciDurationToYears(duration, ciUnit);
  const total = principal * Math.pow(1 + rate / 100, years);
  if(!Number.isFinite(total)){
    ciLastSummary = '';
    ciLastData = null;
    if($('cicsv')) $('cicsv').disabled = true;
    if(badge){ badge.textContent = 'Overflow'; badge.className = 'badge private'; }
    if(sub) sub.textContent = 'Values are too large to compute.';
    box.innerHTML = '<div class="empty">Result exceeds JavaScript numeric range. Reduce rate or duration.</div>';
    return;
  }

  const interest = total - principal;
  const growthPct = principal > 0 ? (interest / principal) * 100 : 0;
  const multiple = principal > 0 ? (total / principal) : 1;
  const principalPct = total > 0 ? (principal / total) * 100 : 100;
  const interestPct = total > 0 ? Math.max(0, 100 - principalPct) : 0;
  const yearsLabel = Number.isInteger(years) ? String(years) : years.toFixed(4).replace(/\.?0+$/, '');
  const durText = duration + ' ' + ciUnitLabel(ciUnit, duration);

  if(badge){ badge.textContent = 'Calculated'; badge.className = 'badge public'; }
  if(sub) sub.textContent = durText + ' (' + yearsLabel + ' yr' + (years === 1 ? '' : 's') + ') at ' + rate + '% / year';

  ciLastSummary =
    'Amount: ' + ciFmtNum(principal) + '\n' +
    'Rate: ' + rate + '% / year\n' +
    'Duration: ' + durText + ' (' + yearsLabel + ' years)\n' +
    'Compound Interest: ' + ciFmtNum(interest) + ' (+' + growthPct.toFixed(2) + '%)\n' +
    'Total Amount: ' + ciFmtNum(total);

  const schedule = ciBuildSchedule(principal, rate, duration, ciUnit);
  ciLastData = {principal, rate, duration, unit: ciUnit, total, interest, schedule};
  if($('cicsv')) $('cicsv').disabled = !schedule.length;

  const chart = ciRenderChartSvg(principal, total, schedule);
  const tableHtml =
    '<div class="calc-section-card">' +
      '<div class="calc-section-head">' +
        '<div><b>Period Breakdown</b> <span class="calc-section-sub">· ' + esc(String(schedule.length)) + ' ' +
          (schedule.length === 1 ? 'period' : 'periods') + '</span></div>' +
        '<span class="badge selected">' + esc(durText) + '</span>' +
      '</div>' +
      (schedule.length ? (
        '<div class="calc-table-wrap"><table class="calc-table">' +
        '<thead><tr><th>Period</th><th>Starting</th><th>Period Interest</th><th>Total Interest</th><th>Balance</th></tr></thead>' +
        '<tbody>' + schedule.map((r, idx) => {
          const ms = ciRowMilestone(r, idx === schedule.length - 1);
          const rowCls = ms ? (' class="calc-row-ms tone-' + ms.tone + '"') : '';
          const pill = ms ? ('<span class="calc-ms-pill tone-' + ms.tone + '">' + esc(ms.tag) + '</span>') : '';
          return '<tr' + rowCls + '><td>' + esc(r.label) + pill + '</td>' +
            '<td class="calc-td-start">' + esc(ciFmtNum(r.startBalance)) + '</td>' +
            '<td class="calc-td-int">+' + esc(ciFmtNum(r.periodInterest)) + '</td>' +
            '<td class="calc-td-int">+' + esc(ciFmtNum(r.cumInterest)) + '</td>' +
            '<td><b>' + esc(ciFmtNum(r.balance)) + '</b></td></tr>';
        }).join('') + '</tbody></table></div>'
      ) : '<div class="empty">Duration is 0 — no growth periods yet.</div>') +
    '</div>';

  const chartHtml =
    '<div class="calc-chart-card" style="margin-bottom:0">' +
      '<div class="calc-chart-head">' +
        '<div class="calc-chart-title">' +
          '<b>Growth Projection</b>' +
          '<div class="calc-legend">' +
            '<span><i class="calc-dot principal"></i>Principal</span>' +
            '<span><i class="calc-dot interest"></i>Interest / Total</span>' +
          '</div>' +
        '</div>' +
        '<div class="seg-tabs calc-chart-tabs" id="cicharttabs">' +
          '<button type="button" class="seg-tab' + (ciChartType === 'area' ? ' active' : '') + '" data-cichart="area">Curve</button>' +
          '<button type="button" class="seg-tab' + (ciChartType === 'bar' ? ' active' : '') + '" data-cichart="bar">Bars</button>' +
        '</div>' +
      '</div>' +
      '<div class="calc-readout" id="cichartreadout">' + ciReadoutHtml(chart.lastPoint) + '</div>' +
      '<div class="calc-chart-wrap" id="cichartwrap">' + chart.svg + '</div>' +
    '</div>';

  const analysisHtml =
    '<div class="calc-section-card">' +
      '<div class="calc-section-head">' +
        '<b>Summary &amp; Analysis</b>' +
        '<span class="calc-section-sub">' + esc(yearsLabel) + ' yr' + (years === 1 ? '' : 's') + ' @ ' + esc(String(rate)) + '% / year</span>' +
      '</div>' +
      '<div class="calc-hero">' +
        '<div class="calc-hero-top">' +
          '<div class="calc-hero-label">Total Maturity Amount (Final)</div>' +
          '<span class="calc-mult-pill">' + esc(multiple.toFixed(2)) + '×</span>' +
        '</div>' +
        '<div class="calc-hero-value">' + esc(ciFmtNum(total)) + '</div>' +
        '<div class="calc-hero-sub">+' + esc(ciFmtNum(interest)) + ' interest (+' + esc(growthPct.toFixed(2)) + '% total return)</div>' +
      '</div>' +
      '<div class="calc-stats">' +
        '<div class="calc-stat principal"><small>Principal</small><b>' + esc(ciFmtNum(principal)) + '</b></div>' +
        '<div class="calc-stat accent"><small>Compound Interest</small><b>' + esc(ciFmtNum(interest)) + '</b></div>' +
        '<div class="calc-stat"><small>Rate / Year</small><b>' + esc(String(rate)) + '%</b></div>' +
        '<div class="calc-stat"><small>Duration</small><b>' + esc(durText) + '</b></div>' +
      '</div>' +
      '<div class="calc-split">' +
        '<div class="calc-split-head">' +
          '<span><i class="calc-dot principal"></i>Principal: ' + esc(principalPct.toFixed(1)) + '%</span>' +
          '<span><i class="calc-dot interest"></i>Interest: ' + esc(interestPct.toFixed(1)) + '%</span>' +
        '</div>' +
        '<div class="calc-split-bar">' +
          '<div class="calc-split-principal" style="width:' + principalPct.toFixed(2) + '%"></div>' +
          '<div class="calc-split-interest" style="width:' + interestPct.toFixed(2) + '%"></div>' +
        '</div>' +
      '</div>' +
    '</div>';

  // Summary & Analysis on top, Period Breakdown in the middle, Growth Projection at the bottom.
  box.innerHTML = analysisHtml + tableHtml + chartHtml;

  const chartTabs = $('cicharttabs');
  if(chartTabs){
    chartTabs.onclick = e => {
      const btn = e.target.closest('[data-cichart]');
      if(!btn) return;
      ciChartType = btn.dataset.cichart === 'bar' ? 'bar' : 'area';
      renderCalculator();
    };
  }
  ciBindChartEvents(chart);
}

if($('cicsv')) $('cicsv').onclick = ciExportCsv;

if($('cimilestones')) $('cimilestones').onclick = e => {
  const btn = e.target.closest('[data-ms-dur]');
  if(!btn) return;
  if($('ciduration')) $('ciduration').value = btn.dataset.msDur;
  ciUnit = btn.dataset.msUnit || 'year';
  renderCalculator();
};

if($('ciunits')) $('ciunits').onclick = e => {
  const btn = e.target.closest('[data-ciunit]');
  if(!btn) return;
  ciUnit = btn.dataset.ciunit;
  renderCalculator();
};
['ciamount', 'cirate', 'ciduration'].forEach(id => {
  if($(id)){
    $(id).addEventListener('input', renderCalculator);
    $(id).addEventListener('keydown', e => {
      if(e.key === 'Enter'){ e.preventDefault(); renderCalculator(); }
    });
  }
});
if($('cicalcbtn')) $('cicalcbtn').onclick = renderCalculator;
if($('cicopy')) $('cicopy').onclick = () => {
  if(!ciLastSummary){ toast('Enter valid values first'); return; }
  copyText(ciLastSummary, $('cicopy'), '✓ Result copied');
};
if($('cireset')) $('cireset').onclick = () => {
  if($('ciamount')) $('ciamount').value = '';
  if($('cirate')) $('cirate').value = '';
  if($('ciduration')) $('ciduration').value = '';
  ciUnit = 'year';
  renderCalculator();
  if($('ciamount')) $('ciamount').focus();
};

renderQualities();
renderDlInfo();
setDlMainTab(dlMainTab);
syncDlMainTabsDisabled();
renderCalculator();
applyMode(activeMode, false);
poll();
