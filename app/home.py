"""The start page, like Excel's: a greeting, a New row with a blank workbook, the agent notebook and a few
templates, then Recent files and Shared with me, with search."""
from __future__ import annotations

import json
from html import escape
from urllib.parse import quote

from app.files import TEMPLATES
from app.filesui import ACCOUNT, FILES_CSS, FILES_JS, OPEN_DIALOG, SHARE_DIALOG
from app.workbook import BASE_JS, CSS, MARK, PET_HTML, PET_JS

HOME_CSS = """
body{overflow:hidden}
.hwrap{flex:1;display:flex;min-height:0;border-top:1px solid var(--line)}
.rail{width:92px;flex:none;display:flex;flex-direction:column;align-items:stretch;gap:4px;padding:14px 8px;background:var(--sheet);border-right:1px solid var(--line)}
.rail a,.rail button{display:flex;flex-direction:column;align-items:center;gap:5px;border:0;background:none;color:var(--soft);text-decoration:none;font-size:12.5px;
padding:10px 4px;border-radius:10px;cursor:pointer;position:relative}
.rail svg{width:24px;height:24px}
.rail a:hover,.rail button:hover{background:var(--chip);color:var(--ink)}
.rail .on{color:var(--ink);font-weight:600}.rail .on::before{content:"";position:absolute;left:-8px;top:10px;bottom:10px;width:3px;border-radius:3px;background:var(--brandpurple)}
.hmain{flex:1;overflow:auto;padding:26px 40px 60px}
.hmain h1{font:700 32px/1.1 Bricolage,Instrument,sans-serif;margin:0 0 22px;letter-spacing:-.5px}
.hmain h2{font:600 17px Instrument,sans-serif;margin:0 0 12px}
.tpls{display:grid;grid-template-columns:repeat(auto-fill,minmax(168px,1fr));gap:16px;margin-bottom:34px}
.tpl{border:1px solid var(--line);background:var(--sheet);border-radius:14px;padding:10px 10px 12px;cursor:pointer;text-align:left;color:var(--ink);
display:flex;flex-direction:column;gap:10px;transition:border-color .15s,transform .15s}
.tpl:hover,.tpl:focus-visible{border-color:var(--selstrong);transform:translateY(-2px);outline:none}
.tpl b{font-weight:600;font-size:13.5px;padding:0 4px}
.tpl small{color:var(--faint);font-size:12px;padding:0 4px;margin-top:-8px}
.thumb{height:104px;border-radius:9px;background:var(--cell);border:1px solid var(--line);overflow:hidden;position:relative}
.thumb table{border-collapse:collapse;width:100%;font-size:9.5px;table-layout:fixed}
.thumb td{border:1px solid var(--line);padding:2px 4px;height:17px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--soft)}
.thumb tr:first-child td{background:var(--head);color:var(--headink);font-weight:600}
.thumb .sel{outline:2px solid var(--selstrong);outline-offset:-2px}
.thumb .chip{display:inline-block;border-radius:4px;padding:0 4px;font-weight:600}
.thumb .c-fit{background:var(--fitbg);color:var(--fit)}.thumb .c-maybe{background:var(--maybebg);color:var(--maybe)}.thumb .c-no{background:var(--nobg);color:var(--no)}
.thumb img{position:absolute;right:4px;bottom:2px;height:52px}
[data-theme=pastel] .thumb .se,[data-theme=electric] .thumb .sp{display:none}
.rhead{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-bottom:8px}
.pills{display:flex;gap:8px}
.pills button{border:1px solid var(--line);background:none;color:var(--ink);border-radius:999px;padding:7px 16px;cursor:pointer;font-size:13.5px}
.pills button.on{background:var(--btn);color:var(--btnink);border-color:var(--btn)}
.search{margin-left:auto;display:flex;align-items:center;gap:8px;border:1px solid var(--line);border-radius:10px;padding:0 12px;background:var(--cell);width:min(420px,100%)}
.search svg{width:16px;height:16px;color:var(--faint);flex:none}
.search input{flex:1;border:0;background:none;padding:9px 0;outline:none}
.search:focus-within{border-color:var(--selstrong)}
.cols,.flist a{display:grid;grid-template-columns:1fr 180px;gap:14px;align-items:center}
.cols{color:var(--soft);font-size:12.5px;padding:10px 12px;border-bottom:1px solid var(--line)}
.flist{list-style:none;margin:0;padding:0}
.flist a{padding:11px 12px;border-bottom:1px solid var(--line);text-decoration:none;color:var(--ink);border-radius:8px}
.flist a:hover,.flist a:focus-visible{background:var(--selfill);outline:none}
.fn{display:flex;align-items:center;gap:12px;min-width:0}
.fn .ic{width:34px;height:34px;flex:none;border-radius:8px;display:grid;place-items:center;background:var(--chip);border:1px solid var(--line);color:var(--brandpurple)}
.fn .ic svg{width:20px;height:20px}
.fn div{min-width:0}.fn b{display:block;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fn span{display:block;color:var(--faint);font-size:12.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fn span.pin,.fn span .pin{display:inline;color:var(--brandpurple);font-weight:600}
.when{color:var(--soft);font-size:13px}
.empty{color:var(--faint);padding:22px 12px}
@media (max-width:640px){.rail{display:none}.hmain{padding:20px 16px 60px}.cols,.flist a{grid-template-columns:1fr 92px}}
"""

ICON_HOME = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 11l8-6.5 8 6.5V20H4z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M10 20v-5h4v5" fill="none" stroke="currentColor" stroke-width="1.7"/></svg>'
ICON_NEW = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M12 8v8M8 12h8" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>'
ICON_OPEN = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 7.5V18a1.5 1.5 0 0 0 1.5 1.5h14a1.5 1.5 0 0 0 1.5-1.5V9.5A1.5 1.5 0 0 0 19 8h-7l-2-2.5H5A1.5 1.5 0 0 0 3.5 7v.5z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>'
ICON_SHEET = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="2.5" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M4 9.5h16M4 14.5h16M10 4v16" stroke="currentColor" stroke-width="1.4" opacity=".6"/></svg>'
ICON_SEARCH = '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="4.6" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M10.5 10.5L14 14" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>'


def _thumb(rows: list[list[str]], cols: int = 3) -> str:
    out = []
    for r in rows[:5]:
        cells = (list(r) + [""] * cols)[:cols]
        out.append("<tr>" + "".join(f"<td>{escape(c if not c.startswith('=') else c)}</td>" for c in cells) + "</tr>")
    return "<div class=thumb><table>" + "".join(out) + "</table></div>"


def _cards(owner: bool) -> str:
    blank = ('<button class="tpl" onclick="fileNew()"><div class=thumb><table>'
             + "<tr><td></td><td>A</td><td>B</td><td>C</td></tr>"
             + "".join(f"<tr><td>{n}</td><td{' class=sel' if n == 1 else ''}></td><td></td><td></td></tr>" for n in range(1, 5))
             + "</table></div><b>Blank workbook</b></button>")
    agent = ('<a class="tpl" href="/companies" style="text-decoration:none"><div class=thumb><table>'
             "<tr><td>Company</td><td>Fit</td><td>Confidence</td></tr>"
             '<tr><td>Razorpay</td><td><span class="chip c-maybe">Possible fit</span></td><td>0.75</td></tr>'
             '<tr><td>Delhivery</td><td><span class="chip c-no">Not a fit</span></td><td>0.85</td></tr>'
             '<tr><td>Freshworks</td><td><span class="chip c-maybe">Possible fit</span></td><td>0.50</td></tr>'
             '<tr><td>Type a company</td><td></td><td></td></tr></table>'
             '<img class="sp" src="/static/scout/dark-search.png" alt=""><img class="se" src="/static/scout/light-search.png" alt=""></div>'
             "<b>Company research</b><small>Scout fills the rows</small></a>")
    tpls = "".join(f'<button class="tpl" onclick="fromTemplate(\'{k}\')">{_thumb(v[2])}<b>{escape(v[0])}</b></button>'
                   for k, v in TEMPLATES.items())
    return blank + (agent if owner else "") + tpls


HOME_JS = r"""
function toast(msg){const t=$('#toast');t.textContent=msg;t.classList.add('on');clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove('on'),3200);}
function setTheme(name){root.dataset.theme=name;localStorage.setItem('pe-theme',name);
  document.querySelectorAll('.theme button').forEach(b=>b.classList.toggle('on',b.dataset.t===name));}
const T = {headers: [], rows: [], running: false};
window.PET_HELLO = IS_OWNER ? "Hi, I'm Scout! Open Company research and I'll look into any company you type." : "Hi, I'm Scout! Start a blank workbook or a template above.";
const h = new Date().getHours(); $('#greet').textContent = h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
let VIEW = 'recent', MINE = [], SHARED = [];
const ROLE_NAME = {view: 'Viewer', edit: 'Editor'};
function hrefFor(f, shared){ return f.kind === 'main' ? (shared ? '/companies?nb=' + encodeURIComponent(f.id) : '/companies') : '/file/' + encodeURIComponent(f.id); }
function render(){ const q = $('#q').value.trim().toLowerCase(); const ul = $('#flist'); ul.innerHTML = '';
  const list = (VIEW === 'recent' ? MINE : SHARED).filter(f => !q || f.name.toLowerCase().includes(q));
  if(!list.length){ const li = document.createElement('li'); li.className = 'empty';
    li.textContent = q ? 'No files match that search.' : VIEW === 'shared' ? 'Nothing has been shared with you yet.' : 'No files yet. Start one from New above.'; ul.append(li); return; }
  list.forEach(f => { const li = document.createElement('li'); const a = document.createElement('a'); a.href = hrefFor(f, VIEW === 'shared');
    const fn = document.createElement('div'); fn.className = 'fn'; const ic = document.createElement('span'); ic.className = 'ic';
    ic.innerHTML = f.kind === 'main' ? MARKSVG : SHEETSVG; const box = document.createElement('div'); const b = document.createElement('b'); b.textContent = f.name;
    const s = document.createElement('span');
    if(VIEW === 'shared') s.textContent = 'Shared by ' + (f.owner_email || 'someone') + ' · ' + (ROLE_NAME[f.access] || f.access);
    else if(f.kind === 'main'){ s.innerHTML = '<span class="pin">Pinned</span> · the agent fills this one' + (f.google_sheet ? ' · synced with your Google Sheet' : ''); }
    else s.textContent = f.sheet_count + (f.sheet_count === 1 ? ' sheet' : ' sheets') + (f.link_access && f.link_access !== 'restricted' ? ' · anyone with the link can ' + f.link_access : '');
    box.append(b, s); fn.append(ic, box); const w = document.createElement('span'); w.className = 'when'; w.textContent = when(f.updated_at);
    a.append(fn, w); li.append(a); ul.append(li); }); }
function show(v){ VIEW = v; document.querySelectorAll('.pills button').forEach(b => b.classList.toggle('on', b.dataset.v === v)); render(); }
async function loadFiles(){ try{ [MINE, SHARED] = await Promise.all([api('/api/files'), api('/api/files-shared')]); render(); }
  catch(e){ toast('Could not load your files: ' + e.message); } }
async function fromTemplate(key){ try{ const f = await api('/api/files', {method: 'POST', body: JSON.stringify({template: key})});
  location.href = '/file/' + encodeURIComponent(f.id); }catch(e){ toast('Could not make the file: ' + e.message); } }
$('#q').addEventListener('input', render);
loadFiles();
"""


def render_home(me) -> str:
    icon = quote(MARK.replace("currentColor", "#A693C2").replace(' class="mark"', ' xmlns="http://www.w3.org/2000/svg"'))
    marksvg = MARK.replace(' class="mark"', "")
    who = escape(me.email) if me else ""
    return f"""<!doctype html><html lang="en" data-theme="pastel"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Home · PastelElectric</title>
<link rel="icon" href="data:image/svg+xml,{icon}">
<style>{CSS}{FILES_CSS}{HOME_CSS}</style>
<script>(function(){{var t=localStorage.getItem('pe-theme');if(t)document.documentElement.dataset.theme=t;}})();</script>
</head><body><div class="app">
<header class="title"><a class="brand" href="/">{MARK}<b><i class="w1">Pastel</i><i class="w2">Electric</i></b></a>
<span class="tag">The spreadsheet that fills itself in</span><span class="spacer"></span><span class="acct" title="Signed in">{who}</span>
{ACCOUNT}<div class="theme" role="group" aria-label="Theme"><button data-t="pastel" onclick="setTheme('pastel')">Pastel</button><button data-t="electric" onclick="setTheme('electric')">Electric</button></div></header>
<div class="hwrap"><nav class="rail" aria-label="Start"><a class="on" href="/">{ICON_HOME}Home</a>
<button onclick="fileNew()">{ICON_NEW}New</button><button onclick="fileOpen()">{ICON_OPEN}Open</button></nav>
<main class="hmain"><h1 id="greet">Hello</h1>
<section><h2>New</h2><div class="tpls">{_cards(bool(me and me.is_owner))}</div></section>
<section><div class="rhead"><div class="pills" role="tablist"><button class="on" data-v="recent" onclick="show('recent')">Recent</button>
<button data-v="shared" onclick="show('shared')">Shared with me</button></div>
<label class="search">{ICON_SEARCH}<input id="q" type="search" placeholder="Search for a file" aria-label="Search for a file"></label></div>
<div class="cols"><span>Name</span><span>Date modified</span></div><ul class="flist" id="flist"><li class="empty">Loading…</li></ul></section>
</main></div></div>
{OPEN_DIALOG}
{SHARE_DIALOG}
{PET_HTML}
<div class="toast" id="toast" role="status"></div>
<script>const IS_OWNER = {json.dumps(bool(me and me.is_owner))}; window.FILE_ID = 'main'; window.ON_FILE_PAGE = false; const MARKSVG = {json.dumps(marksvg)}; const SHEETSVG = {json.dumps(ICON_SHEET)};
{BASE_JS}
{FILES_JS}
{HOME_JS}
{PET_JS}
setTheme(root.dataset.theme || 'pastel');</script></body></html>"""
