"""A saved file's page: a plain spreadsheet with sheet tabs, formulas, autosave and downloads,
in the same look as the Companies page, with Scout in the corner."""
from __future__ import annotations

import json
from urllib.parse import quote

from app.filesui import ACCOUNT, FILES_CSS, FILES_JS, OPEN_DIALOG, SHARE_DIALOG, file_menu
from app.workbook import BASE_JS, CSS, ICONS, MARK, PET_HTML, PET_JS

BOOK_CSS = """
.gridwrap .jexcel thead td{text-align:center}
.ribbon .grow{flex:1}
"""

BOOK_JS = r"""
function toast(msg){const t=$('#toast');t.textContent=msg;t.classList.add('on');clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove('on'),3200);}
function setTheme(name){root.dataset.theme=name;localStorage.setItem('pe-theme',name);
  document.querySelectorAll('.theme button').forEach(b=>b.classList.toggle('on',b.dataset.t===name));}
const COLLETTERS = n => {let s='';n++;while(n){const r=(n-1)%26;s=String.fromCharCode(65+r)+s;n=Math.floor((n-1)/26);}return s;};
const F = {id: FILE_ID, kind: 'file', name: '', sheets: [], cur: 0};
let grid = null, sel = null, dirty = false, saving = null, saveTimer = null, building = false;
const T = {headers: [], rows: [], running: false};
window.PET_HELLO = "Hi, I'm Scout! Click me and ask about this sheet. I read the first row as the column names.";
window.askExtra = () => ({file_id: F.id, sheet: F.kind === 'main' ? F.cur + 1 : F.cur});
window.beforeAsk = () => saveNow();

function setSaved(text, ok=true){ $('#state').innerHTML = '<span class="dot"' + (ok ? '' : ' style="background:#C2554D"') + '></span>'; $('#state').append(text); }
function capture(){ if(!grid || building) return; const sh = F.sheets[F.cur]; if(!sh) return;
  sh.cells = grid.getData().map(r => r.map(v => v == null ? '' : String(v)));
  const w = grid.getWidth(); sh.widths = Array.isArray(w) ? w.map(x => parseInt(x) || 110) : []; }
function markDirty(){ if(building || window.ROLE === 'view') return; dirty = true; setSaved('Saving…'); clearTimeout(saveTimer); saveTimer = setTimeout(saveNow, 1200); }
async function saveNow(){ clearTimeout(saveTimer); if(saving) await saving; if(!dirty) return;
  capture(); dirty = false; setSaved('Saving…');
  saving = (async () => { try{ await api('/api/files/' + encodeURIComponent(F.id), {method:'PUT', body: JSON.stringify({sheets: F.sheets})});
      setSaved('All changes saved'); }catch(e){ dirty = true; setSaved('Not saved: ' + e.message, false); } })();
  await saving; saving = null; }
async function fileSave(){ closeMenu(); dirty = true; await saveNow(); toast('Saved'); }
window.addEventListener('beforeunload', e => { if(dirty){ e.preventDefault(); e.returnValue = ''; } });

function build(){
  building = true; const sh = F.sheets[F.cur] || {cells: [], widths: []};
  const cols = Math.max(26, ...(sh.cells.map(r => r.length + 2)), (sh.widths || []).length);
  const columns = Array.from({length: cols}, (_, i) => ({type: 'text', width: (sh.widths || [])[i] || 110, wordWrap: false, align: 'left'}));
  $('#grid').innerHTML = '';
  grid = jspreadsheet($('#grid'), {
    data: sh.cells.length ? sh.cells.map(r => r.slice()) : [[]], columns, minDimensions: [cols, Math.max(100, sh.cells.length + 30)],
    tableOverflow: true, tableWidth: '100%', tableHeight: ($('.gridwrap').clientHeight) + 'px', columnSorting: true, stripHTML: true,
    editable: window.ROLE !== 'view', allowInsertColumn: window.ROLE !== 'view', allowDeleteColumn: window.ROLE !== 'view', allowInsertRow: window.ROLE !== 'view',
    allowDeleteRow: window.ROLE !== 'view', allowRenameColumn: false, defaultColWidth: 110, contextMenu: window.ROLE === 'view' ? () => false : undefined,
    onchange: markDirty, onpaste: markDirty, oninsertrow: markDirty, ondeleterow: markDirty, oninsertcolumn: markDirty, ondeletecolumn: markDirty,
    onresizecolumn: markDirty, onmoverow: markDirty, onmovecolumn: markDirty, onsort: markDirty, onundo: markDirty, onredo: markDirty,
    onselection: (inst, x1, y1, x2, y2) => onSelect(+x1, +y1, +x2, +y2),
  });
  building = false; renderTabs(); $('#fxin').value = ''; $('#ref').textContent = 'A1';
}
function onSelect(x1, y1, x2, y2){
  sel = {x1:Math.min(x1,x2), y1:Math.min(y1,y2), x2:Math.max(x1,x2), y2:Math.max(y1,y2)};
  $('#ref').textContent = COLLETTERS(sel.x1)+(sel.y1+1) + ((sel.x2!==sel.x1||sel.y2!==sel.y1) ? ':'+COLLETTERS(sel.x2)+(sel.y2+1) : '');
  $('#fxin').value = grid.getValueFromCoords(sel.x1, sel.y1) ?? '';
  let n=0, sum=0, count=0;
  for(let y=sel.y1;y<=sel.y2;y++)for(let x=sel.x1;x<=sel.x2;x++){
    const v = grid.getValueFromCoords(x, y, true); if(String(v??'').trim()!=='') count++;
    const f = parseFloat(String(v).replace(/,/g,'')); if(!isNaN(f) && isFinite(v)){n++; sum+=f;} }
  $('#st-count').textContent = count; $('#st-sum').textContent = n ? +sum.toFixed(4) : '–'; $('#st-avg').textContent = n ? +(sum/n).toFixed(4) : '–';
}
$('#fxin').addEventListener('keydown', e => { if(e.key==='Enter' && sel){ grid.setValueFromCoords(sel.x1, sel.y1, e.target.value); e.target.blur(); } });

function renderTabs(){
  const box = $('#tabs'); box.innerHTML = '';
  if(F.kind === 'main'){ const a = document.createElement('a'); a.href = withNb('/companies'); a.textContent = 'Companies'; const b = document.createElement('a'); b.href = withNb('/runs'); b.textContent = 'Runs'; box.append(a, b); }
  F.sheets.forEach((sh, i) => { const t = document.createElement('button'); t.className = 'tab' + (i === F.cur ? ' on' : ''); t.textContent = sh.name; t.title = 'Double-click to rename, right-click for more';
    t.onclick = () => switchSheet(i); t.ondblclick = () => renameTab(i, t); t.oncontextmenu = e => { e.preventDefault(); tabMenu(i, t, e); }; box.append(t); });
  const add = document.createElement('button'); add.className = 'addtab'; add.textContent = '+'; add.title = 'Add a sheet'; add.setAttribute('aria-label', 'Add a sheet'); add.onclick = addSheet; box.append(add);
}
function nextName(){ let n = F.sheets.length + (F.kind === 'main' ? 2 : 1); const names = new Set(F.sheets.map(s => s.name.toLowerCase()));
  while(names.has(('sheet' + n))) n++; return 'Sheet' + n; }
function switchSheet(i){ if(i === F.cur) return; capture(); F.cur = i; history.replaceState(null, '', '?s=' + i); build(); }
function addSheet(){ if(F.sheets.length >= 20){ toast('A file can have up to 20 sheets'); return; } capture(); F.sheets.push({name: nextName(), cells: [], widths: []});
  F.cur = F.sheets.length - 1; history.replaceState(null, '', '?s=' + F.cur); build(); markDirty(); }
function renameTab(i, el){ const inp = document.createElement('input'); inp.value = F.sheets[i].name; inp.maxLength = 60; el.textContent = ''; el.append(inp); inp.focus(); inp.select();
  const done = keep => { const v = inp.value.trim(); if(keep && v && !F.sheets.some((s, j) => j !== i && s.name.toLowerCase() === v.toLowerCase())){ F.sheets[i].name = v; markDirty(); }
    else if(keep && v && v !== F.sheets[i].name) toast('Another sheet already has that name'); renderTabs(); };
  inp.onkeydown = e => { e.stopPropagation(); if(e.key === 'Enter') done(true); if(e.key === 'Escape') done(false); }; inp.onblur = () => done(true); inp.onclick = e => e.stopPropagation(); }
function tabMenu(i, el, e){ const old = $('#tabmenu'); if(old) old.remove(); const m = document.createElement('div'); m.className = 'menu tabmenu'; m.id = 'tabmenu';
  m.style.left = Math.min(e.clientX, innerWidth - 270) + 'px'; m.style.top = (e.clientY - 150) + 'px';
  const item = (label, fn, cls) => { const b = document.createElement('button'); b.textContent = label; if(cls) b.className = cls; b.onclick = () => { m.remove(); fn(); }; m.append(b); };
  item('Rename', () => renameTab(i, $('#tabs').querySelectorAll('.tab')[i]));
  item('Duplicate', () => { if(F.sheets.length >= 20){ toast('A file can have up to 20 sheets'); return; } capture(); const c = JSON.parse(JSON.stringify(F.sheets[i]));
    c.name = (c.name + ' copy').slice(0, 60); F.sheets.splice(i + 1, 0, c); F.cur = i + 1; build(); markDirty(); });
  if(F.sheets.length > 1 || F.kind === 'main') item('Delete', () => deleteSheet(i), 'danger');
  document.body.append(m); m.querySelector('button').focus(); }
function deleteSheet(i){ const sh = F.sheets[i]; capture(); const used = (sh.cells || []).some(r => r.some(v => String(v).trim()));
  if(used && !confirm('Delete the sheet "' + sh.name + '"? Its cells go with it.')) return;
  F.sheets.splice(i, 1); markDirty();
  if(!F.sheets.length){ saveNow().then(() => location.href = withNb('/companies')); return; }
  F.cur = Math.min(F.cur, F.sheets.length - 1); build(); }
async function fileRename(){ closeMenu(); $('#fname').focus(); $('#fname').select(); }
$('#fname').addEventListener('keydown', e => { if(e.key === 'Enter') e.target.blur(); if(e.key === 'Escape'){ e.target.value = F.name; e.target.blur(); } });
$('#fname').addEventListener('change', async e => { if(F.kind !== 'file') return; const v = e.target.value.trim() || 'Untitled spreadsheet'; e.target.value = v;
  try{ await api('/api/files/' + encodeURIComponent(F.id), {method:'PUT', body: JSON.stringify({name: v})}); F.name = v; document.title = v + ' · PastelElectric'; setSaved('All changes saved'); }
  catch(err){ toast('Could not rename: ' + err.message); } });
async function fileDelete(){ closeMenu(); if(!confirm('Delete "' + F.name + '"? This can\'t be undone.')) return;
  try{ dirty = false; await api('/api/files/' + encodeURIComponent(F.id), {method:'DELETE'}); location.href = '/'; }catch(e){ toast('Could not delete: ' + e.message); } }
function fileCsv(){ closeMenu(); capture(); downloadCsv(gridValues(grid), F.name + ' ' + (F.sheets[F.cur] || {}).name); }

window.addEventListener('resize', () => { clearTimeout(window._rz); window._rz = setTimeout(()=>{ capture(); build(); }, 300); });
(async () => {
  try{ const f = await api('/api/files/' + encodeURIComponent(F.id)); F.kind = f.kind; F.name = f.name; F.sheets = f.sheets || [];
    SHARE_ID = f.id; setRole(f.access, f.owner_email); }
  catch(e){ toast(e.message); return; }
  if(F.kind === 'file' && !F.sheets.length) F.sheets = [{name: 'Sheet1', cells: [], widths: []}];
  if(F.kind === 'main' && !F.sheets.length) F.sheets = [{name: 'Sheet2', cells: [], widths: []}];
  const want = parseInt(new URLSearchParams(location.search).get('s')); F.cur = (want >= 0 && want < F.sheets.length) ? want : 0;
  $('#fname').value = F.name; $('#fname').readOnly = F.kind !== 'file' || window.ROLE === 'view'; document.title = F.name + ' · PastelElectric';
  build(); setSaved(window.ROLE === 'view' ? 'View only' : 'All changes saved');
  if(new URLSearchParams(location.search).get('new')){ history.replaceState(null, '', location.pathname); $('#fname').focus(); $('#fname').select(); }
})();
"""


def render_book(fid: str) -> str:
    icon = quote(MARK.replace("currentColor", "#A693C2").replace(' class="mark"', ' xmlns="http://www.w3.org/2000/svg"'))
    menu = file_menu("main" if fid == "main" else "file")
    return f"""<!doctype html><html lang="en" data-theme="pastel"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PastelElectric</title>
<link rel="icon" href="data:image/svg+xml,{icon}">
<link rel="stylesheet" href="/static/vendor/jsuites.css"><link rel="stylesheet" href="/static/vendor/jspreadsheet.css">
<style>{CSS}{FILES_CSS}{BOOK_CSS}</style>
<script>(function(){{var t=localStorage.getItem('pe-theme');if(t)document.documentElement.dataset.theme=t;}})();</script>
</head><body><div class="app">
<header class="title"><a class="brand" href="/">{MARK}<b><i class="w1">Pastel</i><i class="w2">Electric</i></b></a>
<span class="tag">The spreadsheet that fills itself in</span><span class="spacer"></span>
{ACCOUNT}<div class="theme" role="group" aria-label="Theme"><button data-t="pastel" onclick="setTheme('pastel')">Pastel</button><button data-t="electric" onclick="setTheme('electric')">Electric</button></div></header>
<div class="ribbon" role="toolbar">{menu}
<input class="fname" id="fname" aria-label="File name" maxlength="120" spellcheck="false">
<span class="sep"></span>
<button class="rb" onclick="if(sel) grid.orderBy(sel.x1, 0); else toast('Select a column first')">{ICONS["az"]}<span>Sort A to Z</span></button>
<div class="state" id="state"><span class="dot"></span>Opening…</div></div>
<div class="fx"><div class="ref" id="ref">A1</div><div class="fxl">fx</div>
<input id="fxin" placeholder="Type a value or a formula like =SUM(A1:A5), then press Enter" aria-label="Cell contents"></div>
<div class="main"><div class="gridwrap"><div id="grid"></div></div></div>
<nav class="bottom"><div class="tabs" id="tabs"></div>
<span class="stats"><span>Count <b id="st-count">–</b></span><span>Sum <b id="st-sum">–</b></span><span class="avg">Average <b id="st-avg">–</b></span></span><button class="petshow" id="petshow" hidden onclick="petShow()">Show Scout</button></nav></div>
{OPEN_DIALOG}
{SHARE_DIALOG}
{PET_HTML}
<div class="toast" id="toast" role="status"></div>
<script src="/static/vendor/jsuites.js"></script><script src="/static/vendor/jspreadsheet.js"></script>
<script>window.FILE_ID = {json.dumps(fid)};
{BASE_JS}
{FILES_JS}
{BOOK_JS}
{PET_JS}
setTheme(root.dataset.theme || 'pastel');</script></body></html>"""


RUNS_JS = r"""
function toast(msg){const t=$('#toast');t.textContent=msg;t.classList.add('on');clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove('on'),3200);}
function setTheme(name){root.dataset.theme=name;localStorage.setItem('pe-theme',name);
  document.querySelectorAll('.theme button').forEach(b=>b.classList.toggle('on',b.dataset.t===name));}
const T = {headers: [], rows: [], running: false};
window.PET_HELLO = "These are the agent's runs. Each one checks the Sheet for new or changed companies.";
const LABEL = {strong_fit:'Strong fit', possible_fit:'Possible fit', not_a_fit:'Not a fit', insufficient_evidence:'Insufficient evidence'};
const WHO = {schedule:'the app, every 5 minutes', startup:'the app, on start', api:'Run agent button', github:'GitHub, every 30 minutes', 'typed-row':'a typed row', upload:'an image upload', 'image-upload':'an image upload', 'new-column':'a new column', cli:'command line'};
let grid = null, RUNS = [];
function fmt(iso){ if(!iso) return ''; const d = new Date(iso); return d.toLocaleString([], {day:'numeric', month:'short', hour:'numeric', minute:'2-digit'}); }
function took(a, b){ if(!a || !b) return ''; const s = Math.round((new Date(b) - new Date(a)) / 1000); return s < 60 ? s + ' s' : Math.floor(s / 60) + ' min ' + (s % 60) + ' s'; }
function rowsFor(runs){ return runs.map(r => { const sm = r.summary || {}; const done = (sm.processed || []);
  const res = done.map(p => p.company + ': ' + (LABEL[p.fit] || p.fit) + ' ' + Number(p.confidence).toFixed(2)).join('; ');
  const status = r.status === 'running' ? 'Running' : r.status === 'done' ? 'Done' : (sm.note ? 'Stopped: ' + sm.note : 'Failed');
  return ['#' + r.id, fmt(r.started_at), took(r.started_at, r.finished_at), WHO[r.trigger] || r.trigger || '', status, String(done.length), String(sm.skipped ?? ''), res || (sm.errors && sm.errors.length ? sm.errors.join('; ') : '')]; }); }
const HEAD = ['Run', 'Started', 'Took', 'Started by', 'Status', 'Checked', 'Unchanged', 'Results'];
const WIDTHS = [70, 140, 100, 190, 150, 80, 95, 620];
function build(){ $('#grid').innerHTML = '';
  grid = jspreadsheet($('#grid'), {data: rowsFor(RUNS), columns: HEAD.map((h, i) => ({title: h, width: WIDTHS[i], type: 'text', readOnly: true, align: 'left', wordWrap: false})),
    tableOverflow: true, tableWidth: '100%', tableHeight: ($('.gridwrap').clientHeight) + 'px', minDimensions: [8, 30], stripHTML: true, columnSorting: true,
    allowInsertColumn: false, allowDeleteColumn: false, allowInsertRow: false, allowDeleteRow: false, allowRenameColumn: false, contextMenu: () => false,
    onselection: (inst, x1, y1) => { const v = grid.getValueFromCoords(+x1, +y1); $('#fxin').value = v ?? ''; $('#ref').textContent = String.fromCharCode(65 + (+x1)) + (+y1 + 1); } }); }
async function loadRuns(){ try{ RUNS = await api('/api/runs?limit=50'); T.running = RUNS.some(r => r.status === 'running');
    $('#state').innerHTML = T.running ? '<img class="mini sp" src="/static/scout-dark.png" alt=""><img class="mini se" src="/static/scout-light.png" alt="">Scout is running now…' : '<span class="dot"></span>' + RUNS.length + ' runs';
    if(grid){ grid.setData(rowsFor(RUNS)); } else build(); if(window.petTick){ petBusy = T.running; petTick(); } }catch(e){ toast('Could not load the runs'); }
  setTimeout(loadRuns, T.running ? 4000 : 20000); }
async function runNow(btn){ btn.disabled = true; try{ const r = await fetch('/api/run', {method:'POST'}); const j = await r.json();
  toast(r.ok ? 'The agent is checking the Sheet now.' : (j.detail || 'Could not start')); setTimeout(loadRuns, 1500); } finally { setTimeout(()=>btn.disabled=false, 4000); } }
function fileSave(){ closeMenu(); toast('Runs are saved by the app as they happen.'); }
function fileCsv(){ closeMenu(); downloadCsv([HEAD].concat(rowsFor(RUNS)), 'PastelElectric runs'); }
let MAIN_SHEETS = [];
async function loadTabs(){ try{ const f = await api('/api/files/main'); MAIN_SHEETS = f.sheets || []; const box = $('#xtabs'); box.innerHTML = '';
  setRole(f.access, f.owner_email); SHARE_ID = f.id;
  MAIN_SHEETS.forEach((sh, i) => { const a = document.createElement('a'); a.href = withNb('/file/main?s=' + i); a.textContent = sh.name; box.append(a); }); fixTabLinks(); }catch(e){} }
async function addMainSheet(){ try{ const names = new Set(MAIN_SHEETS.map(s => s.name.toLowerCase())); let n = MAIN_SHEETS.length + 2; while(names.has('sheet' + n)) n++;
  const sheets = MAIN_SHEETS.concat([{name: 'Sheet' + n, cells: [], widths: []}]); await api('/api/files/main', {method: 'PUT', body: JSON.stringify({sheets})});
  location.href = withNb('/file/main?s=' + (sheets.length - 1)); }catch(e){ toast('Could not add a sheet: ' + e.message); } }
window.addEventListener('resize', () => { clearTimeout(window._rz); window._rz = setTimeout(build, 300); });
loadTabs(); loadRuns();
"""


def render_runs() -> str:
    icon = quote(MARK.replace("currentColor", "#A693C2").replace(' class="mark"', ' xmlns="http://www.w3.org/2000/svg"'))
    menu = file_menu("main").replace("Download this sheet as CSV", "Download the runs as CSV")
    return f"""<!doctype html><html lang="en" data-theme="pastel"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Runs · PastelElectric</title>
<link rel="icon" href="data:image/svg+xml,{icon}">
<link rel="stylesheet" href="/static/vendor/jsuites.css"><link rel="stylesheet" href="/static/vendor/jspreadsheet.css">
<style>{CSS}{FILES_CSS}{BOOK_CSS}</style>
<script>(function(){{var t=localStorage.getItem('pe-theme');if(t)document.documentElement.dataset.theme=t;}})();</script>
</head><body><div class="app">
<header class="title"><a class="brand" href="/">{MARK}<b><i class="w1">Pastel</i><i class="w2">Electric</i></b></a>
<span class="tag">The spreadsheet that fills itself in</span><span class="spacer"></span>
{ACCOUNT}<div class="theme" role="group" aria-label="Theme"><button data-t="pastel" onclick="setTheme('pastel')">Pastel</button><button data-t="electric" onclick="setTheme('electric')">Electric</button></div></header>
<div class="ribbon" role="toolbar">{menu}<span class="sep"></span>
<button class="rb primary" onclick="runNow(this)">{ICONS["run"]}<span>Run agent</span></button>
<div class="state" id="state"><span class="dot"></span>Loading…</div></div>
<div class="fx"><div class="ref" id="ref">A1</div><div class="fxl">fx</div><input id="fxin" readonly aria-label="Cell contents" placeholder="Every run of the agent, newest first"></div>
<div class="main"><div class="gridwrap"><div id="grid"></div></div></div>
<nav class="bottom"><div class="tabs" id="tabs"><a href="/companies">Companies</a><a class="on" href="/runs">Runs</a><span id="xtabs" style="display:contents"></span><button class="addtab" onclick="addMainSheet()" title="Add a sheet" aria-label="Add a sheet">+</button></div>
<span class="stats"></span><button class="petshow" id="petshow" hidden onclick="petShow()">Show Scout</button></nav></div>
{OPEN_DIALOG}
{SHARE_DIALOG}
{PET_HTML}
<div class="toast" id="toast" role="status"></div>
<script src="/static/vendor/jsuites.js"></script><script src="/static/vendor/jspreadsheet.js"></script>
<script>window.FILE_ID = "main"; window.ON_FILE_PAGE = false;
{BASE_JS}
{FILES_JS}
{RUNS_JS}
{PET_JS}
setTheme(root.dataset.theme || 'pastel');</script></body></html>"""
