"""The File menu, the Open dialog and the sheet tabs, shared by the Companies page and saved files."""

FILES_CSS = """
.filebtn{font-weight:600}
.menuwrap{position:relative}
.menu{position:absolute;top:calc(100% + 6px);left:0;z-index:40;min-width:250px;background:var(--sheet);border:1px solid var(--line);
border-radius:12px;padding:6px;box-shadow:0 14px 34px rgba(43,32,25,.18)}
.menu[hidden]{display:none}
.menu button{display:flex;width:100%;align-items:center;gap:10px;border:0;background:none;color:var(--ink);font:inherit;font-size:13.5px;
padding:8px 10px;border-radius:8px;cursor:pointer;text-align:left}
.menu button:hover,.menu button:focus-visible{background:var(--selfill);outline:none}
.menu button kbd{margin-left:auto;font:11.5px DMMono,ui-monospace,monospace;color:var(--faint)}
.menu hr{border:0;border-top:1px solid var(--line);margin:5px 4px}
.menu .danger{color:#A2413A}
.fname{border:1px solid transparent;background:none;color:var(--ink);font:600 14px Instrument,sans-serif;padding:5px 8px;border-radius:7px;
width:min(280px,32vw);text-overflow:ellipsis}
.fname:hover{border-color:var(--line)}.fname:focus{border-color:var(--selstrong);background:var(--cell);outline:none}
.fname[readonly]{cursor:default}.fname[readonly]:hover{border-color:transparent}
.bottom .tabs{display:flex;align-items:stretch;overflow-x:auto;scrollbar-width:none}
.bottom .tabs::-webkit-scrollbar{display:none}
.bottom .tab{display:flex;align-items:center;padding:0 16px;border:0;border-right:1px solid var(--line);background:none;color:var(--soft);
font:inherit;font-size:13px;cursor:pointer;white-space:nowrap}
.bottom .tab.on{background:var(--sheet);color:var(--ink);font-weight:600;box-shadow:inset 0 -2px 0 var(--selstrong)}
.bottom .tab input{font:inherit;font-weight:600;width:120px;border:1px solid var(--selstrong);border-radius:5px;padding:2px 5px;background:var(--cell);color:var(--ink)}
.bottom .addtab{border:0;border-right:1px solid var(--line);background:none;color:var(--soft);font-size:18px;line-height:1;padding:0 13px;cursor:pointer}
.bottom .addtab:hover,.bottom .tab:hover{color:var(--ink);background:var(--sheet)}
.tabmenu{position:fixed;z-index:50}
.files{list-style:none;margin:8px 0 0;padding:0;max-height:52vh;overflow:auto}
.files li{border-top:1px solid var(--line)}
.files a{display:flex;align-items:baseline;gap:10px;padding:10px 4px;text-decoration:none;color:var(--ink)}
.files a:hover{background:var(--selfill)}
.files a b{font-weight:600;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.files a span{color:var(--faint);font-size:12px;white-space:nowrap}
.files .here b::after{content:"  · open now";color:var(--faint);font-weight:400}
dialog.wide{width:min(520px,94vw)}
.ro .ed,.ro .ribbon .rb:not(.filebtn),.ro .ribbon .sep,.ro .addtab,.anon .usr,body:not(.owner) .own{display:none!important}
.sharebtn{border:0;border-radius:999px;background:var(--btn);color:var(--btnink);font-weight:600;padding:7px 16px;cursor:pointer;display:inline-flex;align-items:center;gap:7px}
.sharebtn svg{width:15px;height:15px}
.acct{color:var(--soft);font-size:13px;text-decoration:none;padding:6px 8px;border-radius:8px;white-space:nowrap}
.acct:hover{background:var(--chip);color:var(--ink)}
.rolebadge{font-size:12px;color:var(--soft);background:var(--chip);border:1px solid var(--line);border-radius:999px;padding:3px 10px;white-space:nowrap}
dialog.share h4{margin:18px 0 6px;font-size:13px;color:var(--soft);font-weight:600}
.share .addrow{display:flex;gap:8px}.share .addrow input{flex:1}
.share select{border:1px solid var(--line);border-radius:8px;background:var(--cell);color:var(--ink);padding:7px 8px;font:inherit;font-size:13px}
.share .people{list-style:none;margin:0;padding:0;max-height:34vh;overflow:auto}
.share .people li{display:flex;align-items:center;gap:10px;padding:8px 2px;border-top:1px solid var(--line)}
.share .people li span{flex:1;overflow:hidden;text-overflow:ellipsis}
.share .people li em{color:var(--faint);font-style:normal;font-size:12.5px}
.share .general{display:flex;align-items:center;gap:10px}.share .general select{flex:1}
.share .hint{color:var(--faint);font-size:12.5px;margin:6px 0 0}
.share .err{color:var(--no);font-size:13px;min-height:18px;margin:6px 0 0}
[data-theme=electric] .menu{box-shadow:0 14px 34px rgba(0,0,0,.6)}
[data-theme=electric] .bottom .tab.on{box-shadow:inset 0 -2px 0 var(--plum);color:#F07AB0}
[data-theme=electric] .menu .danger{color:#F08A8A}
"""


def file_menu(kind: str) -> str:
    """kind: 'companies' (the agent page), 'main' (extra sheets of Company research) or 'file'."""
    rename = '<button class="ed" onclick="fileRename()">Rename</button>' if kind == "file" else ""
    delete = ('<hr class="own"><button class="danger own" onclick="fileDelete()">Delete this file</button>' if kind == "file" else "")
    csv_label = "Download the Companies sheet as CSV" if kind == "companies" else "Download this sheet as CSV"
    return f"""<div class="menuwrap"><button class="rb filebtn" id="filebtn" aria-haspopup="menu" aria-expanded="false"
onclick="toggleMenu(event)">File<svg viewBox="0 0 16 16" width="12" height="12"><path d="M4 6l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg></button>
<div class="menu" id="filemenu" role="menu" hidden>
<button class="usr" onclick="location.href='/'">Home</button>
<button class="usr" onclick="fileNew()">New file</button>
<button class="usr" onclick="fileOpen()">Open…<kbd>Ctrl+O</kbd></button>
<button class="usr" onclick="fileCopy()">Make a copy</button>{rename}
<button class="own" onclick="openShare()">Share…</button>
<hr class="ed"><button class="ed" onclick="fileSave()">Save<kbd>Ctrl+S</kbd></button>
<hr><button onclick="fileXlsx()">Download as Excel (.xlsx)</button>
<button onclick="fileCsv()">{csv_label}</button>{delete}</div></div>"""


OPEN_DIALOG = """<dialog id="opendlg" class="wide"><h3>Open a file</h3><p>Files are saved as you work, and they stay here for next time.</p>
<ul class="files" id="filelist"><li><a>Loading…</a></li></ul>
<div class="row"><button type="button" class="rb" onclick="$('#opendlg').close()">Close</button>
<button type="button" class="rb primary" onclick="fileNew()">New file</button></div></dialog>"""

SHARE_DIALOG = """<dialog id="sharedlg" class="wide share"><h3>Share “<span id="sh-name"></span>”</h3>
<form class="addrow" onsubmit="shareAdd(event)"><input id="sh-email" type="email" maxlength="254" placeholder="Add people by email" required>
<select id="sh-role" aria-label="Role"><option value="view">Viewer</option><option value="edit">Editor</option></select>
<button class="rb primary" type="submit">Share</button></form>
<p class="hint">They sign in to PastelElectric with this email to open it.</p><p class="err" id="sh-err" role="alert"></p>
<h4>People with access</h4><ul class="people" id="sh-people"></ul>
<h4>General access</h4><div class="general"><select id="sh-link" aria-label="General access" onchange="shareLink(this.value)">
<option value="restricted">Restricted: only people added can open it</option>
<option value="view">Anyone with the link can view</option><option value="edit">Anyone with the link can edit</option></select></div>
<div class="row"><button type="button" class="rb" onclick="copyLink()">Copy link</button><button type="button" class="rb primary" onclick="$('#sharedlg').close()">Done</button></div></dialog>"""

ACCOUNT = """<button class="sharebtn own" id="sharebtn" onclick="openShare()"><svg viewBox="0 0 16 16" aria-hidden="true"><rect x="3.5" y="7" width="9" height="6.5" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>Share</button>
<span class="rolebadge" id="rolebadge" hidden></span><a class="acct" id="acct" href="/logout">Sign out</a>"""

FILES_JS = r"""
const FILE_ID = window.FILE_ID || 'main';
let SHARE_ID = null;
function setRole(role, ownerEmail){ window.ROLE = role; document.body.classList.toggle('owner', role === 'owner');
  document.body.classList.toggle('ro', role === 'view'); const b = $('#rolebadge');
  if(b){ b.hidden = role === 'owner'; b.textContent = (role === 'view' ? 'View only' : 'Can edit') + (ownerEmail ? ' · shared by ' + ownerEmail : ''); } }
(async () => { try{ const r = await fetch('/api/auth/me'); const j = await r.json(); if(!j.signed_in){ document.body.classList.add('anon');
  const a = $('#acct'); if(a){ a.textContent = 'Sign in'; a.href = '/login?next=' + encodeURIComponent(location.pathname + location.search); } }
  else { const a = $('#acct'); if(a) a.title = 'Signed in as ' + j.email; } }catch(e){} })();
async function openShare(){ closeMenu(); if(!SHARE_ID) return; $('#sh-err').textContent = ''; $('#sharedlg').showModal(); await shareLoad(); }
async function shareLoad(d){ try{ d = d || await api('/api/files/' + encodeURIComponent(SHARE_ID) + '/sharing'); }catch(e){ $('#sh-err').textContent = e.message; return; }
  $('#sh-name').textContent = d.name; $('#sh-link').value = d.link_access; window._shareLink = d.link;
  const ul = $('#sh-people'); ul.innerHTML = '';
  const me = document.createElement('li'); const ms = document.createElement('span'); ms.textContent = (d.owner_email || 'You') + ' (you)';
  const mo = document.createElement('em'); mo.textContent = 'Owner'; me.append(ms, mo); ul.append(me);
  d.people.forEach(p => { const li = document.createElement('li'); const s = document.createElement('span'); s.textContent = p.email;
    const sel = document.createElement('select'); sel.setAttribute('aria-label', 'Role for ' + p.email);
    [['view','Viewer'],['edit','Editor'],['remove','Remove access']].forEach(([v,l]) => { const o = document.createElement('option'); o.value = v; o.textContent = l; sel.append(o); });
    sel.value = p.role; sel.onchange = () => shareSet(p.email, sel.value); li.append(s, sel); ul.append(li); }); }
async function shareSet(email, role){ $('#sh-err').textContent = ''; try{ shareLoad(await api('/api/files/' + encodeURIComponent(SHARE_ID) + '/sharing', {method:'POST', body: JSON.stringify({email, role})})); }
  catch(e){ $('#sh-err').textContent = e.message; } }
async function shareAdd(e){ e.preventDefault(); const email = $('#sh-email').value.trim(); if(!email) return;
  await shareSet(email, $('#sh-role').value); if(!$('#sh-err').textContent){ $('#sh-email').value = ''; toast('Shared with ' + email); } }
async function shareLink(v){ $('#sh-err').textContent = ''; try{ shareLoad(await api('/api/files/' + encodeURIComponent(SHARE_ID) + '/sharing', {method:'POST', body: JSON.stringify({link_access: v})}));
  toast(v === 'restricted' ? 'Only people you add can open it now' : 'Anyone with the link can ' + v + ' it now'); }catch(e){ $('#sh-err').textContent = e.message; } }
async function copyLink(){ const url = location.origin + (window._shareLink || location.pathname);
  try{ await navigator.clipboard.writeText(url); toast('Link copied'); }catch(e){ prompt('Copy this link', url); } }
function toggleMenu(e){ e.stopPropagation(); const m=$('#filemenu'); m.hidden=!m.hidden; $('#filebtn').setAttribute('aria-expanded', String(!m.hidden));
  if(!m.hidden) m.querySelector('button').focus(); }
document.addEventListener('click', e => { const m=$('#filemenu'); if(m && !m.hidden && !e.target.closest('.menuwrap')){ m.hidden=true; $('#filebtn').setAttribute('aria-expanded','false'); }
  const tm=$('#tabmenu'); if(tm && !e.target.closest('#tabmenu')) tm.remove(); });
document.addEventListener('keydown', e => { if(e.key==='Escape'){ const m=$('#filemenu'); if(m) m.hidden=true; const tm=$('#tabmenu'); if(tm) tm.remove(); }
  if((e.ctrlKey||e.metaKey) && e.key.toLowerCase()==='s'){ e.preventDefault(); fileSave(); }
  if((e.ctrlKey||e.metaKey) && e.key.toLowerCase()==='o'){ e.preventDefault(); fileOpen(); } });
function closeMenu(){ const m=$('#filemenu'); if(m) m.hidden=true; }
async function api(url, opts={}){ const r = await fetch(url, Object.assign({headers:{'Content-Type':'application/json'}}, opts));
  let j = {}; try{ j = await r.json(); }catch(e){} if(!r.ok) throw new Error(j.detail || 'something went wrong'); return j; }
async function fileNew(){ closeMenu(); try{ if(window.saveNow) await saveNow(); const f = await api('/api/files', {method:'POST', body: JSON.stringify({name:''})});
  location.href = '/file/' + encodeURIComponent(f.id) + '?new=1'; }catch(e){ toast('Could not make a file: ' + e.message); } }
function when(iso){ if(!iso) return ''; const d = new Date(iso); const today = new Date();
  return d.toDateString()===today.toDateString() ? d.toLocaleTimeString([], {hour:'numeric', minute:'2-digit'}) : d.toLocaleDateString([], {day:'numeric', month:'short', year: d.getFullYear()===today.getFullYear() ? undefined : 'numeric'}); }
async function fileOpen(){ closeMenu(); $('#opendlg').showModal(); const ul = $('#filelist');
  try{ const files = await api('/api/files'); ul.innerHTML = '';
    files.forEach(f => { const li = document.createElement('li'); const a = document.createElement('a');
      a.href = f.id==='main' ? '/companies' : '/file/' + encodeURIComponent(f.id); if(f.id===FILE_ID && window.ON_FILE_PAGE !== false) a.className='here';
      const b = document.createElement('b'); b.textContent = f.name; const s = document.createElement('span');
      s.textContent = (f.kind==='main' ? 'the agent fills this one · ' : '') + f.sheet_count + (f.sheet_count===1?' sheet':' sheets') + ' · ' + when(f.updated_at);
      a.append(b, s); li.append(a); ul.append(li); });
    if(files.length===1){ const li=document.createElement('li'); li.innerHTML='<a><span>No other files yet. Make one with New file.</span></a>'; ul.append(li); }
  }catch(e){ ul.innerHTML=''; const li=document.createElement('li'); li.textContent='Could not load the files: '+e.message; ul.append(li); } }
async function fileCopy(){ closeMenu(); try{ if(window.saveNow) await saveNow(); const f = await api('/api/files/' + encodeURIComponent(FILE_ID) + '/copy', {method:'POST'});
  toast('Made a copy'); location.href = '/file/' + encodeURIComponent(f.id); }catch(e){ toast('Could not copy: ' + e.message); } }
async function fileXlsx(){ closeMenu(); if(window.saveNow) await saveNow(); location.href = withNb('/api/files/' + encodeURIComponent(FILE_ID) + '/export.xlsx'); }
function csvCell(v){ v = v==null ? '' : String(v); if(/^[=+\-@]/.test(v) && isNaN(parseFloat(v))) v = "'" + v;
  return /[",\n\r]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
function downloadCsv(rows, name){ const text = rows.map(r => r.map(csvCell).join(',')).join('\r\n');
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['\ufeff' + text], {type:'text/csv;charset=utf-8'}));
  a.download = (name || 'sheet').replace(/[^\w\- ]+/g, ' ').trim().replace(/\s+/g, '-') + '.csv'; document.body.append(a); a.click(); a.remove(); }
function gridValues(g, header){ const data = g.getData(); let last = data.length;
  while(last > 0 && !data[last-1].some(v => String(v ?? '').trim())) last--;
  let width = 0; data.slice(0, last).forEach(r => r.forEach((v, i) => { if(String(v ?? '').trim()) width = Math.max(width, i + 1); }));
  const out = header ? [header.slice(0, Math.max(width, header.length))] : [];
  for(let y = 0; y < last; y++){ const row = []; for(let x = 0; x < Math.max(width, header ? header.length : 0); x++) row.push(g.getValueFromCoords(x, y, true)); out.push(row); }
  return out; }
"""
