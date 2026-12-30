"""PastelElectric: the main page. A spreadsheet you can type into, where an agent fills the columns.

The grid is Jspreadsheet CE (MIT): formulas such as SUM, AVERAGE, IF, COUNTIF and VLOOKUP, sorting,
copy and paste, and column resizing. Every cell a person types goes to the Google Sheet; the agent
writes its verdicts back there and this page picks them up.
"""
from __future__ import annotations

from html import escape
from urllib.parse import quote

from app.filesui import ACCOUNT, FILES_CSS, FILES_JS, OPEN_DIALOG, SHARE_DIALOG, file_menu  # noqa: E402

MARK = """<svg class="mark" viewBox="0 0 32 32" aria-hidden="true"><rect x="3" y="3" width="26" height="26" rx="7" fill="none" stroke="currentColor" stroke-width="2.6"/><path d="M3 12.5h26M12.5 3v26" stroke="currentColor" stroke-width="2.2" opacity=".45"/><path d="M19.6 13.6l-4.3 6.1h3.1l-1.6 5.3 5.2-7h-3.2l1.9-4.4z" fill="currentColor"/></svg>"""
ICONS = {
    "run": '<svg viewBox="0 0 16 16"><path d="M4.5 3.2v9.6L12.6 8z" fill="currentColor"/></svg>',
    "col": '<svg viewBox="0 0 16 16"><rect x="2" y="2.5" width="12" height="11" rx="2" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M8 2.5v11M10.5 8h3" stroke="currentColor" stroke-width="1.4"/></svg>',
    "img": '<svg viewBox="0 0 16 16"><rect x="2" y="3" width="12" height="10" rx="2" fill="none" stroke="currentColor" stroke-width="1.4"/><circle cx="6" cy="6.6" r="1.2" fill="currentColor"/><path d="M3 12l3.4-3.2 2.4 2.2 1.8-1.6L13.5 12" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>',
    "az": '<svg viewBox="0 0 16 16"><path d="M4 3v10M2 11l2 2 2-2" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/><text x="8" y="7.2" font-size="5.6" font-family="sans-serif" font-weight="700" fill="currentColor">A</text><text x="8" y="13.6" font-size="5.6" font-family="sans-serif" font-weight="700" fill="currentColor">Z</text></svg>',
    "out": '<svg viewBox="0 0 16 16"><path d="M6 3h7v7M13 3L5.5 10.5M11 9.5V13H3V5h3.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "refill": '<svg viewBox="0 0 16 16"><path d="M13 8a5 5 0 1 1-1.6-3.7M13 2.5v3h-3" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
}

PET_HTML = """<div class="pet" id="pet">
<div class="chat" id="chat" hidden role="dialog" aria-label="Ask Scout"><div class="ch"><span>Ask Scout</span><button onclick="petHide()" title="Hide Scout" aria-label="Hide Scout">–</button><button onclick="chatClose()" aria-label="Close">×</button></div>
<div class="log" id="chatlog"><div class="m him">Hi, I'm Scout. Ask me anything about your sheet.</div></div>
<div class="chips"><button onclick="askScout('Which companies are a strong fit?')">Strong fits?</button><button onclick="askScout('What is the average confidence?')">Average confidence</button><button onclick="askScout('What should I ask each company next?')">What to ask next</button></div>
<form onsubmit="event.preventDefault();askScout($('#askin').value)"><input id="askin" maxlength="400" placeholder="Ask about your companies" autocomplete="off"><button>Ask</button></form></div>
<div class="say" id="say" hidden></div>
<button class="petfig" id="petfig" data-p="" onclick="petClick()" aria-label="Scout, click to ask a question"><span class="set sp"><span class="pose p-idle"><span class="tail"><img src="/static/scout/dark-idle-tail.png" alt=""></span><img src="/static/scout/dark-idle-body.png" alt=""></span><span class="pose p-wave"><img src="/static/scout/dark-wave.png" alt=""></span><span class="pose p-heart"><img src="/static/scout/dark-heart.png" alt=""></span><span class="pose p-read"><img src="/static/scout/dark-read.png" alt=""></span><span class="pose p-sleep"><img src="/static/scout/dark-sleep.png" alt=""></span><span class="pose p-search"><img src="/static/scout/dark-search.png" alt=""></span><span class="pose p-cheer"><img src="/static/scout/dark-cheer.png" alt=""></span></span><span class="set se"><span class="pose p-idle"><span class="tail"><img src="/static/scout/light-idle-tail.png" alt=""></span><img src="/static/scout/light-idle-body.png" alt=""></span><span class="pose p-wave"><img src="/static/scout/light-wave.png" alt=""></span><span class="pose p-heart"><img src="/static/scout/light-heart.png" alt=""></span><span class="pose p-read"><img src="/static/scout/light-read.png" alt=""></span><span class="pose p-sleep"><img src="/static/scout/light-sleep.png" alt=""></span><span class="pose p-search"><img src="/static/scout/light-search.png" alt=""></span><span class="pose p-cheer"><img src="/static/scout/light-cheer.png" alt=""></span></span><i class="zz">z</i><i class="zz b">z</i></button>
</div>
"""

BASE_JS = r"""
// Formula helpers the basic engine gets wrong or lacks: plain functions on window are picked up by the grid.
const flat = a => Array.isArray(a) ? a.flat(Infinity) : [a];
function matches(v, crit){ const c = String(crit).trim(); const m = c.match(/^(<=|>=|<>|=|<|>)(.*)$/);
  const op = m ? m[1] : '='; const rhs = m ? m[2] : c; const nv = parseFloat(v), nr = parseFloat(rhs);
  const num = !isNaN(nv) && !isNaN(nr) && rhs.trim() !== '';
  const a = num ? nv : String(v ?? '').trim().toLowerCase(), b = num ? nr : rhs.trim().toLowerCase();
  return op==='='?a==b:op==='<>'?a!=b:op==='<'?a<b:op==='>'?a>b:op==='<='?a<=b:a>=b; }
// The grid passes a range as separate values, so the criterion is found by position.
window.COUNTIF = (...a) => { const crit = a.pop(); return a.map(flat).flat().filter(v => matches(v, crit)).length; };
function splitIf(a){ a = a.map(flat).flat(); if(a.length >= 3 && a.length % 2 === 1){ const n = (a.length - 1) / 2; return [a.slice(0, n), a[n], a.slice(n + 1)]; }
  const crit = a.pop(); return [a, crit, a]; }
window.SUMIF = (...a) => { const [r, crit, s] = splitIf(a); return r.reduce((t, v, i) => t + (matches(v, crit) ? (parseFloat(s[i]) || 0) : 0), 0); };
window.AVERAGEIF = (...a) => { const [r, crit, s] = splitIf(a); let n = 0, t = 0;
  r.forEach((v, i) => { if(matches(v, crit)){ const f = parseFloat(s[i]); if(!isNaN(f)){ n++; t += f; } } }); return n ? t / n : 0; };
window.COUNTA = (...args) => args.map(flat).flat().filter(v => String(v ?? '').trim() !== '').length;
const $ = s => document.querySelector(s);
const root = document.documentElement;
// A shared notebook is opened with ?nb=<id>; every call the page makes then goes to that notebook.
const NB = new URLSearchParams(location.search).get('nb');
const withNb = u => NB ? u + (u.includes('?') ? '&' : '?') + 'nb=' + encodeURIComponent(NB) : u;
if(NB){ const _fetch = window.fetch.bind(window);
  window.fetch = (u, o) => _fetch((typeof u === 'string' && u.startsWith('/api/') && !/[?&]nb=/.test(u)) ? withNb(u) : u, o); }
function fixTabLinks(){ if(!NB) return; document.querySelectorAll('.tabs a[href^="/companies"],.tabs a[href^="/runs"],.tabs a[href^="/file/main"]').forEach(a => {
  if(!/[?&]nb=/.test(a.getAttribute('href'))) a.href = withNb(a.getAttribute('href')); }); }
"""

PET_JS = r"""
const pet = $('#pet'), fig = $('#petfig'); let sayTimer, prevStatus = {}, petBusy = false, petReady = false, petWaiting = {};
let curPose = '', introUntil = 0, tempPose = '', tempUntil = 0, hovering = false, asking = false;
function say(text, ms=4200){ const b=$('#say'); if(!$('#chat').hidden) return; b.textContent=text; b.hidden=false; clearTimeout(sayTimer); sayTimer=setTimeout(()=>b.hidden=true, ms); }
function wantedPose(){ const now = Date.now();
  if(now < introUntil) return 'wave';
  if(tempPose && now < tempUntil) return tempPose;
  if(asking) return 'read';
  if(hovering) return 'heart';
  if(petBusy) return 'search';
  if(!$('#chat').hidden) return 'idle';
  return 'sleep'; }
function setPose(p){ if(p===curPose) return; curPose = p; fig.dataset.p = p;
  document.querySelectorAll('.petfig .pose').forEach(el => el.classList.toggle('on', el.classList.contains('p-'+p))); }
function petTick(){ setPose(wantedPose()); }
setInterval(petTick, 250);
function flash(p, ms){ tempPose = p; tempUntil = Date.now() + ms; petTick(); }
function boop(){ fig.classList.remove('boop'); void fig.offsetWidth; fig.classList.add('boop'); setTimeout(()=>fig.classList.remove('boop'), 520); }
fig.addEventListener('mouseenter', ()=>{ hovering = true; petTick(); });
fig.addEventListener('mouseleave', ()=>{ hovering = false; petTick(); });
function petClick(){ boop(); const c=$('#chat'); c.hidden=!c.hidden; $('#say').hidden=true; if(!c.hidden) setTimeout(()=>$('#askin').focus(), 50); petTick(); }
function chatClose(){ $('#chat').hidden=true; petTick(); }
function petHide(){ pet.classList.add('hidden'); $('#petshow').hidden=false; localStorage.setItem('pe-pet','hidden'); }
function petShow(){ pet.classList.remove('hidden'); $('#petshow').hidden=true; localStorage.removeItem('pe-pet'); introUntil = Date.now() + 2600; petTick(); say("I'm back. Hover to say hi, click to ask me something."); }
function addMsg(text, who){ const d=document.createElement('div'); d.className='m '+who; d.textContent=text; $('#chatlog').appendChild(d); $('#chatlog').scrollTop=1e6; return d; }
async function askScout(q){ q=(q||'').trim(); if(!q) return; $('#chat').hidden=false; $('#askin').value=''; addMsg(q,'me');
  if(/^(thanks?|thank you|thx|ty|love (it|you)|you'?re (the )?best|good (boy|job))\b/i.test(q)){ flash('heart', 2600); addMsg('Happy to help!', 'him'); return; }
  const t=addMsg('Scout is reading…','him typing'); asking = true; petTick();
  if(window.beforeAsk){ try{ await beforeAsk(); }catch(e){} }
  try{ const r=await fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.assign({question:q}, window.askExtra ? askExtra() : {}))}); const j=await r.json();
    t.classList.remove('typing'); t.textContent = r.ok ? j.answer : (j.detail||'I could not answer that just now.'); }
  catch(e){ t.classList.remove('typing'); t.textContent='I could not reach the sheet just now.'; }
  finally{ asking = false; flash('read', 2400); $('#chatlog').scrollTop=1e6; } }
function petExpect(y){ const ci = T.headers.findIndex(h=>h.trim().toLowerCase()==='company'); const name = (grid && grid.getValueFromCoords(ci<0?0:ci, y)) || 'this company';
  petWaiting[String(name).trim().toLowerCase()] = true; petBusy = true; petTick(); say("Got it. I'll look into " + name + '…', 4200); }
function petWatch(){
  const ci = T.headers.findIndex(h=>h.trim().toLowerCase()==='company'), fi = T.headers.findIndex(h=>h.trim().toLowerCase()==='fit');
  const busyRow = T.rows.find(r=>r.status==='processing');
  T.rows.forEach(r => { if(!r.key) return; const was = prevStatus[r.key], name = (r.cells[ci]||'').trim();
    if(petReady && r.status==='processing' && was!=='processing' && !petWaiting[name.toLowerCase()]) say('Looking into ' + (name||'this company') + '…', 3800);
    if(petReady && r.status==='done' && was!=='done'){ delete petWaiting[name.toLowerCase()]; const fit = fi>=0 ? r.cells[fi] : '';
      flash('cheer', 2300); say('Done! ' + name + (fit ? ': ' + fit + '.' : '.'), 5200); }
    prevStatus[r.key] = r.status; });
  petReady = true;
  petBusy = !!(T.running || busyRow || Object.keys(petWaiting).length); petTick();
}
if($('#panel')) new MutationObserver(()=>document.body.classList.toggle('panelopen', $('#panel').classList.contains('open'))).observe($('#panel'), {attributes:true, attributeFilter:['class']});
if(localStorage.getItem('pe-pet')==='hidden'){ pet.classList.add('hidden'); $('#petshow').hidden=false; }
introUntil = Date.now() + 3800; petTick();
setTimeout(()=>{ if(!pet.classList.contains('hidden')) say(sessionStorage.getItem('pe-hi') ? "Welcome back! I'll nap until there's work." : (window.PET_HELLO || "Hi, I'm Scout! Type a company in column A and I'll look into it. Hover to say hi, click me to ask about your sheet."), 5200); sessionStorage.setItem('pe-hi','1'); }, 500);
"""

CSS = """
@font-face{font-family:Bricolage;src:url(/static/fonts/BricolageGrotesque-Bold.ttf) format("truetype");font-weight:700;font-display:swap}
@font-face{font-family:Instrument;src:url(/static/fonts/InstrumentSans-Regular.ttf) format("truetype");font-weight:400;font-display:swap}
@font-face{font-family:Instrument;src:url(/static/fonts/InstrumentSans-Bold.ttf) format("truetype");font-weight:600 700;font-display:swap}
@font-face{font-family:DMMono;src:url(/static/fonts/DMMono-Regular.ttf) format("truetype");font-display:swap}
/* Pastel: warm beige page, cream sheet, dark brown ink, lavender selection */
:root,[data-theme=pastel]{--page:#E7DCC6;--sheet:#F5F0E6;--cell:#FBF8F1;--ink:#2B2019;--soft:#6A5B4E;--faint:#958676;
--line:#CBBEB1;--head:#DED1BA;--headink:#5C4D40;--sel:#C6B5D8;--selstrong:#A693C2;--selfill:rgba(198,181,216,.45);
--btn:#2B2019;--btnink:#F5F0E6;--chip:#EFE7D8;--read:#F1EBDF;
--fit:#4E7A52;--fitbg:#DCE8D6;--maybe:#94661A;--maybebg:#F1E3C6;--no:#A3433A;--nobg:#F1D8D2;--unclear:#7D7266;--unclearbg:#E6DED2;
--shine1:rgba(149,134,118,.32);--shine2:rgba(149,134,118,.1);--brandpurple:#6F589A}
/* Electric: black, with the deep red, coral, wine and plum palette */
[data-theme=electric]{--page:#000000;--sheet:#000000;--cell:#000000;--ink:#F5F0F1;--soft:#B9AEB2;--faint:#7E7478;
--line:#2A1422;--head:#12060E;--headink:#E7A3C3;--sel:#8B1E50;--selstrong:#E2504A;--selfill:rgba(139,30,80,.38);
--btn:#E2504A;--btnink:#000000;--chip:#1E0A17;--read:#050205;--plum:#8B1E50;--brandpurple:#C2489A;
--fit:#7FD3A2;--fitbg:#0E2117;--maybe:#F2A65A;--maybebg:#2A1A0B;--no:#FF7A6E;--nobg:#330E12;--unclear:#B79DA8;--unclearbg:#1A1216;
--shine1:rgba(139,30,80,.55);--shine2:rgba(139,30,80,.18)}

*{box-sizing:border-box}html,body{height:100%;margin:0}
body{background:var(--page);color:var(--ink);font:14px/1.5 Instrument,ui-sans-serif,system-ui,sans-serif;-webkit-font-smoothing:antialiased;overflow:hidden}
button,input{font:inherit;color:inherit}
.app{display:flex;flex-direction:column;height:100vh}
.title{display:flex;align-items:center;gap:14px;padding:10px 18px 8px}
.brand{display:flex;align-items:center;gap:9px;text-decoration:none;color:var(--ink)}
.mark{width:27px;height:27px;color:var(--brandpurple)}
.brand b{font:700 21px/1 Bricolage,Instrument,sans-serif;letter-spacing:-.3px}
.brand b i{font-style:normal}.brand b .w1{color:var(--brandpurple)}.brand b .w2{color:var(--ink)}
.tag{color:var(--soft);font-size:13px}
.spacer{flex:1}
.theme{display:inline-flex;background:var(--chip);border:1px solid var(--line);border-radius:999px;padding:3px}
.theme button{border:0;background:none;padding:5px 13px;border-radius:999px;cursor:pointer;font-size:13px;color:var(--soft)}
.theme button.on{background:var(--sheet);color:var(--ink);font-weight:600;box-shadow:0 0 0 1px var(--line)}
[data-theme=electric] .theme button.on{background:var(--btn);color:var(--btnink);box-shadow:none}
.link{display:inline-flex;align-items:center;gap:5px;color:var(--soft);text-decoration:none;font-size:13px;padding:6px 8px;border-radius:8px}
.link:hover{background:var(--chip);color:var(--ink)}.link svg{width:14px;height:14px}
.ribbon{display:flex;align-items:center;gap:4px;padding:6px 14px;border-top:1px solid var(--line);border-bottom:1px solid var(--line);background:var(--sheet);flex-wrap:wrap}
.rb{display:inline-flex;align-items:center;gap:7px;border:1px solid transparent;background:none;padding:6px 10px;border-radius:8px;cursor:pointer;font-size:13.5px;color:var(--ink)}
.rb svg{width:16px;height:16px;color:var(--soft)}
.rb:hover{background:var(--chip);border-color:var(--line)}
.rb.primary{background:var(--btn);color:var(--btnink)}.rb.primary svg{color:var(--btnink)}
.rb:disabled{opacity:.5;cursor:default}
.sep{width:1px;height:22px;background:var(--line);margin:0 6px}
.state{margin-left:auto;color:var(--soft);font-size:12.5px;display:flex;align-items:center;gap:7px}
.dot{width:7px;height:7px;border-radius:50%;background:var(--fit)}.dot.busy{background:var(--selstrong);animation:pulse 1.1s infinite}
@keyframes pulse{50%{opacity:.25}}
.fx{display:flex;align-items:stretch;background:var(--sheet);border-bottom:1px solid var(--line);height:34px}
.fx .ref{width:84px;border-right:1px solid var(--line);display:flex;align-items:center;justify-content:center;font:12.5px DMMono,ui-monospace,monospace;color:var(--soft)}
.fx .fxl{padding:0 10px;display:flex;align-items:center;color:var(--faint);font-style:italic;font-weight:600;border-right:1px solid var(--line)}
.fx input{flex:1;border:0;background:transparent;padding:0 12px;outline:none;font-size:13.5px}
.fx input:focus{background:var(--cell)}
.fx input[readonly]{color:var(--soft)}
.main{flex:1;display:flex;min-height:0}
.gridwrap{flex:1;min-width:0;position:relative;background:var(--sheet)}
#grid{height:100%}
.jexcel td.hint::before{content:'Your note for Scout (optional)';color:var(--faint);font-style:italic}
.panel{width:440px;flex:none;border-left:1px solid var(--line);background:var(--page);overflow:auto;padding:20px 22px 40px;display:none}
.panel.open{display:block}
.panel .x{float:right;border:0;background:none;color:var(--faint);font-size:20px;cursor:pointer;line-height:1;padding:2px 8px;border-radius:6px}
.panel .x:hover{background:var(--chip);color:var(--ink)}
.bottom{display:flex;align-items:stretch;background:var(--page);border-top:1px solid var(--line);height:34px;font-size:13px}
.bottom a{display:flex;align-items:center;padding:0 16px;text-decoration:none;color:var(--soft);border-right:1px solid var(--line)}
.bottom a.on{background:var(--sheet);color:var(--ink);font-weight:600;box-shadow:inset 0 -2px 0 var(--selstrong)}
.stats{margin-left:auto;display:flex;align-items:center;gap:16px;padding:0 16px;color:var(--faint);font-size:12.5px}
.stats b{color:var(--ink);font:12.5px DMMono,ui-monospace,monospace}
/* grid skin */
.jexcel_container{width:100%;height:100%}
.jexcel_content{width:100%!important;height:100%!important;max-height:none!important;box-shadow:none!important;padding:0!important;background:var(--sheet)}
.jexcel{background:var(--cell);border-right:1px solid var(--line);border-bottom:1px solid var(--line);font-size:13.5px;color:var(--ink)}
.jexcel>thead>tr>td{background:var(--head)!important;color:var(--headink);border-top:1px solid var(--line);border-left:1px solid var(--line);font:600 12.5px Instrument,sans-serif;height:30px}
.jexcel>thead>tr>td.selected{background:var(--sel)!important;color:var(--ink)}
.jexcel>tbody>tr>td{border-top:1px solid var(--line);border-left:1px solid var(--line);padding:5px 8px;height:30px;background:var(--cell)}
.jexcel>tbody>tr>td:first-child{background:var(--head);color:var(--faint);font:11.5px DMMono,ui-monospace,monospace;text-align:center}
.jexcel>tbody>tr.selected>td:first-child{background:var(--sel);color:var(--ink)}
.jexcel>tbody>tr>td.readonly{color:var(--ink);background:var(--read)}
.jexcel .highlight{background-color:var(--selfill)!important}
.jexcel .highlight-selected{background-color:var(--selfill)!important}
.jexcel .highlight-top{border-top:2px solid var(--selstrong)!important;box-shadow:none}
.jexcel .highlight-left{border-left:2px solid var(--selstrong)!important;box-shadow:none}
.jexcel .highlight-right{border-right:2px solid var(--selstrong)!important}
.jexcel .highlight-bottom{border-bottom:2px solid var(--selstrong)!important}
.jexcel_corner{background-color:var(--selstrong)!important;border:1px solid var(--cell)!important}
.jexcel>tbody>tr>td>input,.jexcel_textarea{background:var(--cell);color:var(--ink)}
.jexcel>tbody>tr>td.editor{outline:2px solid var(--selstrong);outline-offset:-2px;background:var(--cell)}
.jexcel_contextmenu,.jcontextmenu{background:var(--sheet)!important;color:var(--ink)!important;border:1px solid var(--line)!important}
.jcontextmenu>div:hover{background:var(--chip)!important}.jcontextmenu>div a{color:var(--ink)!important}
td.v-strong_fit{color:var(--fit)!important;background:var(--fitbg)!important;font-weight:600}
td.v-possible_fit{color:var(--maybe)!important;background:var(--maybebg)!important;font-weight:600}
td.v-not_a_fit{color:var(--no)!important;background:var(--nobg)!important;font-weight:600}
td.v-insufficient_evidence{color:var(--unclear)!important;background:var(--unclearbg)!important;font-weight:600}
td.num{font-family:DMMono,ui-monospace,monospace;font-size:12.5px}
td.muted{color:var(--soft)!important}
td.filling{background:linear-gradient(90deg,var(--shine1),var(--shine2),var(--shine1))!important;background-size:200% 100%!important;animation:shine 1.3s linear infinite;color:transparent!important}
@keyframes shine{to{background-position:-200% 0}}
td.mine{box-shadow:inset 3px 0 0 var(--selstrong)}
@media (prefers-reduced-motion:reduce){td.filling,.dot.busy{animation:none}}
/* case file panel */
.head h1{font:700 24px/1.15 Bricolage,sans-serif;margin:0;letter-spacing:-.4px}
.head{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px}
.head a.site{color:var(--soft);font-size:13px;display:inline-flex;gap:4px;align-items:center}.head a.site svg{width:12px;height:12px}
.meta{color:var(--faint);font-size:12.5px;margin-top:3px}
.verdict{display:flex;flex-wrap:wrap;align-items:center;gap:10px 20px;margin:16px 0 4px;padding:13px 16px;border-radius:12px}
.verdict.strong_fit{background:var(--fitbg)}.verdict.possible_fit{background:var(--maybebg)}.verdict.not_a_fit{background:var(--nobg)}.verdict.insufficient_evidence{background:var(--unclearbg)}
.call{font:700 20px/1 Bricolage,sans-serif}
.strong_fit{color:var(--fit)}.possible_fit{color:var(--maybe)}.not_a_fit{color:var(--no)}.insufficient_evidence{color:var(--unclear)}
.conf{display:flex;align-items:center;gap:8px;font-size:13px}.conf small{color:var(--soft)}
.conf .bar{width:100px;height:6px;border-radius:6px;background:color-mix(in srgb,currentColor 20%,transparent);overflow:hidden}.conf .bar i{display:block;height:100%;background:currentColor}
.conf b{font:14px DMMono,ui-monospace,monospace}
.why{font-size:14px;line-height:1.6;margin:12px 0 4px}
h2{font:600 12.5px Instrument,sans-serif;color:var(--soft);margin:22px 0 8px}
.checks{overflow-wrap:anywhere;word-break:break-word;background:var(--maybebg);color:var(--maybe);border-radius:10px;padding:9px 12px;font-size:13px;margin-top:10px}
.case{display:grid;grid-template-columns:1fr 1fr;border:1px solid var(--line);border-radius:12px;background:var(--sheet);overflow:hidden}
.crit{padding:12px 12px 14px;border-left:1px solid var(--line)}.crit:nth-child(odd){border-left:0}.crit:nth-child(n+3){border-top:1px solid var(--line)}
.crit .t{font-weight:600;font-size:13.5px}.crit .h{color:var(--faint);font-size:11.5px;line-height:1.35}
.state2,.state{font-size:12.5px}
.case .state{display:inline-flex;align-items:center;gap:6px;font-weight:600;margin:7px 0 5px;color:var(--unclear)}
.case .state i{width:7px;height:7px;border-radius:50%;background:currentColor}
.case .state.met{color:var(--fit)}.case .state.not_met{color:var(--no)}
.ev{list-style:none;margin:0;padding:0}.ev li{font-size:12.5px;line-height:1.45;padding:6px 0;border-top:1px dashed var(--line)}.ev li.against{color:var(--no)}
.ev .tag{display:inline-block;font:11px DMMono,ui-monospace,monospace;color:var(--faint);margin-top:2px}
.none{color:var(--faint);font-size:12.5px}
.ask{font:700 16px/1.35 Bricolage,sans-serif;margin:0}
.sources{border:1px solid var(--line);border-radius:12px;background:var(--sheet)}
.src{display:grid;grid-template-columns:100px 60px 1fr;gap:10px;padding:9px 12px;border-top:1px solid var(--line);font-size:12.5px;align-items:baseline}
.src:first-child{border-top:0}.src .ok{color:var(--fit);font-weight:600}.src .bad{color:var(--no);font-weight:600}.src .w{color:var(--soft)}
.src .k small{display:block;color:var(--faint);font-size:11px}
.hist{font:12px DMMono,ui-monospace,monospace;color:var(--faint)}
.hello{padding:30px 10px;text-align:center;color:var(--soft)}.hello img{height:150px;width:auto;margin:0 auto 4px}.scout{animation:bob 2.4s ease-in-out infinite}.scout.se{display:none}[data-theme=electric] .scout.sp{display:none}[data-theme=electric] .scout.se{display:block}.hello .scout.sp{display:block}[data-theme=electric] .hello .scout.sp{display:none}.mini{height:22px;width:auto;vertical-align:-6px;margin-right:6px;animation:peer 1.2s ease-in-out infinite}.mini.se{display:none}[data-theme=electric] .mini.sp{display:none}[data-theme=electric] .mini.se{display:inline}@keyframes bob{0%,100%{transform:translateY(0) rotate(0)}50%{transform:translateY(-5px) rotate(-2deg)}}@keyframes peer{0%,100%{transform:rotate(-6deg)}50%{transform:rotate(6deg)}}@media(prefers-reduced-motion:reduce){.scout,.mini{animation:none}}
.hello h3{font:700 19px Bricolage,sans-serif;color:var(--ink);margin:4px 0 6px}
.toast{position:fixed;left:50%;bottom:48px;transform:translateX(-50%);background:var(--btn);color:var(--btnink);padding:9px 16px;border-radius:10px;font-size:13.5px;opacity:0;transition:opacity .25s;pointer-events:none;z-index:50}
.toast.on{opacity:1}
dialog{border:1px solid var(--line);border-radius:14px;background:var(--sheet);color:var(--ink);padding:20px 22px;width:min(420px,92vw)}
dialog::backdrop{background:rgba(0,0,0,.35)}
dialog h3{font:700 18px Bricolage,sans-serif;margin:0 0 4px}dialog p{color:var(--soft);margin:0 0 12px;font-size:13.5px}
dialog input{width:100%;border:1px solid var(--line);background:var(--cell);border-radius:8px;padding:9px 11px}
dialog .row{display:flex;gap:8px;justify-content:flex-end;margin-top:14px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}.chips button{border:1px solid var(--line);background:var(--chip);border-radius:999px;padding:4px 10px;font-size:12.5px;cursor:pointer}
[data-theme=electric] .jexcel>thead>tr>td.selected,[data-theme=electric] .jexcel>tbody>tr.selected>td:first-child{background:var(--plum)!important;color:#fff}
[data-theme=electric] .rb:hover{background:var(--chip);border-color:var(--plum)}
[data-theme=electric] .brand b .w1{color:#FFFFFF}[data-theme=electric] .brand b .w2{color:#C2489A}
[data-theme=electric] .mark{color:#C2489A}
[data-theme=electric] .bottom a.on{box-shadow:inset 0 -2px 0 var(--plum),inset 0 -4px 0 transparent;color:#F07AB0}
[data-theme=electric] .theme button.on{background:#8B1E50;color:#fff}
[data-theme=electric] .dot.busy{background:#B23A86}
[data-theme=electric] .panel{border-left-color:var(--plum)}
[data-theme=electric] .fx .ref{color:#E7A3C3}
.pet{position:fixed;right:18px;bottom:42px;z-index:30;display:flex;flex-direction:column;align-items:flex-end;gap:6px;pointer-events:none}
.pet>*{pointer-events:auto}.pet.hidden{display:none}
body.panelopen .pet{right:462px}
.petfig{position:relative;width:104px;height:111px;cursor:pointer;background:none;border:0;padding:0;transform-origin:50% 100%}
.petfig .set{position:absolute;inset:0;filter:drop-shadow(0 6px 8px rgba(43,32,25,.16))}
.petfig .set.se{display:none}[data-theme=electric] .petfig .set.sp{display:none}[data-theme=electric] .petfig .set.se{display:block}
.pose{position:absolute;inset:0;width:100%;height:100%;opacity:0;transform:scale(.9) translateY(4px);transform-origin:50% 96%;
  transition:opacity .32s ease,transform .42s cubic-bezier(.3,1.5,.5,1);pointer-events:none}
.pose.on{opacity:1;transform:none}
.pose img{position:absolute;left:0;top:0;width:100%;height:100%}
.p-idle .tail{position:absolute;inset:0;overflow:hidden;clip-path:inset(0 58% 0 0)}
.p-idle .tail img{width:1600%;max-width:none;animation:swish 1.6s steps(16) infinite}
.pose.on.p-idle>img,.pose.on.p-idle .tail{animation:breathe 2.8s ease-in-out infinite;transform-origin:50% 96%}
.pose.on.p-sleep img{animation:snooze 3.4s ease-in-out infinite;transform-origin:50% 96%}
.pose.on.p-heart img{animation:love 1.1s ease-in-out infinite;transform-origin:50% 96%}
.pose.on.p-read img{animation:nod 1.8s ease-in-out infinite;transform-origin:50% 96%}
.pose.on.p-search img{animation:sniff 1.3s ease-in-out infinite;transform-origin:50% 96%}
.pose.on.p-cheer img{animation:hop .7s cubic-bezier(.3,1.4,.5,1) infinite;transform-origin:50% 96%}
.pose.on.p-wave img{animation:wavey 1s ease-in-out infinite;transform-origin:50% 96%}
.zz{position:absolute;right:10px;top:18px;font:700 13px Bricolage,sans-serif;color:var(--brandpurple);opacity:0;pointer-events:none}
.petfig[data-p=sleep] .zz{animation:zz 2.8s ease-in-out infinite}.petfig[data-p=sleep] .zz.b{animation-delay:1.4s;right:2px;font-size:10px}
.petfig.boop{animation:boop .5s cubic-bezier(.3,1.6,.5,1)}
@keyframes swish{to{transform:translateX(-100%)}}
@keyframes breathe{0%,100%{transform:scale(1,1)}50%{transform:scale(1.015,.985)}}
@keyframes snooze{0%,100%{transform:scale(1,1)}50%{transform:scale(1.03,.96)}}
@keyframes love{0%,100%{transform:scale(1)}50%{transform:scale(1.05) translateY(-2px)}}
@keyframes nod{0%,100%{transform:rotate(0)}50%{transform:rotate(-3deg) translateY(1px)}}
@keyframes sniff{0%,100%{transform:translateX(0)}50%{transform:translateX(-5px)}}
@keyframes hop{0%,100%{transform:translateY(0) scale(1)}45%{transform:translateY(-16px) scale(1.02,.98)}80%{transform:translateY(0) scale(1.06,.94)}}
@keyframes wavey{0%,100%{transform:rotate(0)}50%{transform:rotate(3deg)}}
@keyframes zz{0%{opacity:0;transform:translate(0,6px)}30%{opacity:.9}100%{opacity:0;transform:translate(8px,-18px)}}
@keyframes boop{0%{transform:scale(1)}30%{transform:scale(1.1,.9)}60%{transform:scale(.95,1.06) translateY(-6px)}100%{transform:scale(1)}}
.say{max-width:250px;background:var(--cell);color:var(--ink);border:1px solid var(--line);border-radius:14px 14px 4px 14px;padding:9px 12px;font-size:13.5px;line-height:1.4;box-shadow:0 8px 24px rgba(43,32,25,.14);animation:pop .25s ease-out}
.say[hidden]{display:none}
@keyframes pop{from{opacity:0;transform:translateY(6px) scale(.96)}to{opacity:1;transform:none}}
.chat{width:320px;background:var(--cell);border:1px solid var(--line);border-radius:16px;box-shadow:0 14px 40px rgba(43,32,25,.2);display:flex;flex-direction:column;overflow:hidden;animation:pop .25s ease-out}
.chat[hidden]{display:none}
.chat .ch{display:flex;align-items:center;gap:8px;padding:10px 12px;border-bottom:1px solid var(--line);font:700 15px Bricolage,sans-serif}
.chat .ch span{flex:1}.chat .ch button{background:none;border:0;color:var(--soft);font-size:18px;cursor:pointer;line-height:1}
.chat .log{max-height:260px;overflow:auto;padding:10px 12px;display:flex;flex-direction:column;gap:8px;font-size:13.5px;line-height:1.45}
.chat .m{padding:8px 11px;border-radius:12px;max-width:88%;white-space:pre-wrap}
.chat .me{align-self:flex-end;background:var(--sel);color:var(--ink)}
.chat .him{align-self:flex-start;background:var(--page);color:var(--ink)}
.chat .him.typing{color:var(--soft);font-style:italic}
.chat .chips{display:flex;flex-wrap:wrap;gap:6px;padding:0 12px 8px}
.chat .chips button{font:inherit;font-size:12.5px;border:1px solid var(--line);background:var(--sheet);color:var(--ink);border-radius:999px;padding:4px 10px;cursor:pointer}
.chat form{display:flex;gap:6px;padding:10px 12px;border-top:1px solid var(--line)}
.chat input{flex:1;font:inherit;font-size:13.5px;border:1px solid var(--line);background:var(--sheet);color:var(--ink);border-radius:10px;padding:8px 10px;outline:none}
.chat input:focus{border-color:var(--selstrong)}
.chat form button{font:inherit;font-size:13.5px;border:0;border-radius:10px;padding:8px 12px;background:var(--btn);color:var(--btnink);cursor:pointer}
[data-theme=electric] .chat,[data-theme=electric] .say{border-color:var(--plum);box-shadow:0 14px 40px rgba(139,30,80,.25)}
[data-theme=electric] .chat .me{background:var(--plum);color:#fff}
.bottom .petshow{margin-left:auto;background:none;border:0;color:var(--soft);font:inherit;font-size:13px;cursor:pointer;padding:0 12px}
.bottom .petshow[hidden]{display:none}
@media (max-width:1000px){body.panelopen .pet{display:none}.chat{width:min(320px,calc(100vw - 44px))}}
@media(prefers-reduced-motion:reduce){.pose,.pose img,.pose .tail img,.petfig.boop,.zz{animation:none!important;transition:none}}
@media (max-width:1000px){.panel{position:fixed;right:0;top:0;bottom:34px;width:min(440px,100%);z-index:20;box-shadow:-10px 0 30px rgba(0,0,0,.2)}.tag{display:none}}
@media (max-width:640px){.state,.stats .avg{display:none}.rb span{display:none}}
"""

JS = r"""
__BASE_JS__
const T = {headers: [], rows: [], agent: [], input: [], custom: [], running: false};
let grid = null, applying = false, sel = null, pollTimer = null, lastKey = '';
function toast(msg){const t=$('#toast');t.textContent=msg;t.classList.add('on');clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove('on'),3200);}
function setTheme(name){root.dataset.theme=name;localStorage.setItem('pe-theme',name);
  document.querySelectorAll('.theme button').forEach(b=>b.classList.toggle('on',b.dataset.t===name));}
const colIndex = name => T.headers.findIndex(h => h.trim().toLowerCase() === name.toLowerCase());
const FIT = {'Strong fit':'strong_fit','Possible fit':'possible_fit','Not a fit':'not_a_fit','Insufficient evidence':'insufficient_evidence'};
const COLLETTERS = n => {let s='';n++;while(n){const r=(n-1)%26;s=String.fromCharCode(65+r)+s;n=Math.floor((n-1)/26);}return s;};

async function load(){
  const r = await fetch('/api/table'); const d = await r.json();
  T.headers=d.headers; T.rows=d.rows; T.agent=d.agent_columns; T.input=d.input_columns; T.custom=d.custom_columns; T.running=d.running;
  T.google = !!d.google_sheet; SHARE_ID = d.notebook; if(window.ROLE !== d.access){ setRole(d.access); if(grid) build(); }
  return d;
}
function widthFor(h){const l=h.toLowerCase();
  if(l==='company')return 170; if(l==='website')return 160; if(l==='notes')return 150; if(l==='fit')return 140;
  if(l==='confidence')return 96; if(l==='reasoning')return 250; if(l==='evidence')return 210; if(l==='follow-up question')return 220;
  if(l==='status')return 170; if(l==='last checked')return 140; return 140;}
function styleCell(cell, x, y, value){
  const h=(T.headers[x]||'').toLowerCase(); cell.classList.remove('v-strong_fit','v-possible_fit','v-not_a_fit','v-insufficient_evidence','filling','num','muted','mine');
  const row=T.rows[y]; const busy=row&&(row.status==='processing'||(row.cells[colIndex('Company')]&&!row.cells[colIndex('Status')]));
  const isAgent=T.agent.some(a=>a.toLowerCase()===h); const isCustom=T.custom.some(a=>a.toLowerCase()===h);
  if(busy && (isAgent || isCustom) && !String(value||'').trim() && h!=='status') cell.classList.add('filling');
  if(h==='fit' && FIT[value]) cell.classList.add('v-'+FIT[value]);
  if(h==='confidence'||h==='last checked') cell.classList.add('num');
  if(h==='status'||h==='evidence') cell.classList.add('muted');
  cell.classList.toggle('hint', h==='notes' && !String(value||'').trim() && !!(row && row.key) && window.ROLE !== 'view');
}
function build(){
  const data = T.rows.map(r => r.cells.slice());
  const columns = T.headers.map(h => ({title: h, width: widthFor(h), type: 'text', wordWrap: false, align: 'left',
      readOnly: window.ROLE === 'view' || T.agent.some(a => a.toLowerCase() === h.toLowerCase())}));
  $('#grid').innerHTML='';
  grid = jspreadsheet($('#grid'), {
    data: data.length ? data : [Array(T.headers.length).fill('')], columns, minSpareRows: 30, tableOverflow: true,
    tableWidth: '100%', tableHeight: ($('.gridwrap').clientHeight) + 'px', columnSorting: true, allowInsertColumn: false,
    editable: window.ROLE !== 'view', allowDeleteColumn: false, allowRenameColumn: false, allowInsertRow: window.ROLE !== 'view', allowDeleteRow: false, defaultColWidth: 150,
    updateTable: (inst, cell, x, y, value) => styleCell(cell, x, y, value),
    onchange: (inst, cell, x, y, value) => { if(!applying) saveCell(+x, +y, value); },
    onselection: (inst, x1, y1, x2, y2) => onSelect(+x1, +y1, +x2, +y2),
    onsort: () => toast('Sorted on this page. The Google Sheet keeps its order.'),
  });
}
function apply(){
  if(!grid){build();return;}
  const cur = grid.getData();
  if(cur[0] && cur[0].length !== T.headers.length){build();return;}
  applying = true;
  T.rows.forEach((r, y) => r.cells.forEach((v, x) => {
    const h=T.headers[x].toLowerCase(); const isMine=!T.agent.some(a=>a.toLowerCase()===h);
    const now = grid.getValueFromCoords(x, y);
    if(String(now ?? '') !== String(v ?? '') && !(isMine && String(now||'').trim() && !String(v||'').trim()))
      grid.setValueFromCoords(x, y, v, true);
    else { const c = cellAt(x, y); if(c) styleCell(c, x, y, v); }
  }));
  applying = false;
}
function cellAt(x, y){ try{ return grid.records[y][x]; }catch(e){ return null; } }
function markBusy(y){ const cells = grid.getRowData(y) || []; T.rows[y] = {cells: cells.slice(), status: 'processing', key: (T.rows[y]||{}).key || null};
  T.headers.forEach((h, x) => { const c = cellAt(x, y); if(c) styleCell(c, x, y, grid.getValueFromCoords(x, y)); });
  if(!lastKey) closePanel(); setState(); }
async function saveCell(x, y, value){
  const col = T.headers[x];
  try{ const r = await fetch('/api/cell', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({row:y, column:col, value: String(value ?? '')})});
    const j = await r.json(); if(!r.ok) throw new Error(j.detail||'not saved');
    const where = T.google ? 'Saved to the Google Sheet' : 'Saved';
    if(j.run_started){ markBusy(y); petExpect(y); toast(where + '. The agent will fill in the rest of the row.'); watchSoon(); }
    else toast(where);
  }catch(e){ toast('Could not save: '+e.message); }
}
function onSelect(x1, y1, x2, y2){
  sel = {x1:Math.min(x1,x2), y1:Math.min(y1,y2), x2:Math.max(x1,x2), y2:Math.max(y1,y2)};
  const ref = COLLETTERS(sel.x1)+(sel.y1+1) + ((sel.x2!==sel.x1||sel.y2!==sel.y1) ? ':'+COLLETTERS(sel.x2)+(sel.y2+1) : '');
  $('#ref').textContent = ref;
  const raw = grid.getValueFromCoords(sel.x1, sel.y1); const fx = $('#fxin');
  fx.value = raw ?? ''; fx.readOnly = T.agent.some(a=>a.toLowerCase()===(T.headers[sel.x1]||'').toLowerCase());
  let n=0, sum=0, count=0;
  for(let y=sel.y1;y<=sel.y2;y++)for(let x=sel.x1;x<=sel.x2;x++){
    const v = grid.getValueFromCoords(x, y, true); if(String(v??'').trim()!=='') count++;
    const f = parseFloat(String(v).replace(/,/g,'')); if(!isNaN(f) && isFinite(v)){n++; sum+=f;} }
  $('#st-count').textContent = count; $('#st-sum').textContent = n ? +sum.toFixed(4) : '–'; $('#st-avg').textContent = n ? +(sum/n).toFixed(4) : '–';
  const row = T.rows[sel.y1]; if(row && row.key) openPanel(row.key);
}
async function openPanel(key){
  if(lastKey===key && $('#panel').classList.contains('open')) return; lastKey=key;
  const r = await fetch('/api/panel/'+encodeURIComponent(key)); const html = await r.text();
  $('#panel-body').innerHTML = html; $('#panel').classList.add('open'); setTimeout(()=>grid&&grid.updateTable&&0,0);
}
function closePanel(){$('#panel').classList.remove('open'); lastKey='';}
$('#fxin').addEventListener('keydown', e => { if(e.key==='Enter' && sel && !e.target.readOnly){ grid.setValueFromCoords(sel.x1, sel.y1, e.target.value); e.target.blur(); } });
async function runNow(btn){ btn.disabled = true; try{ const r = await fetch('/api/run', {method:'POST'}); const j = await r.json();
  toast(r.ok ? 'The agent is checking the Sheet now.' : (j.detail||'Could not start')); if(r.ok) watchSoon(); } finally { setTimeout(()=>btn.disabled=false, 4000); } }
function refillRow(){ if(!sel){toast('Select a row first');return;} const row=T.rows[sel.y1]; if(!row||!row.key){toast('Type a company in that row first');return;}
  fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({companies:[row.cells[colIndex('Company')]]})})
   .then(r=>r.json().then(j=>{toast(r.ok?'Checking '+row.cells[colIndex('Company')]+' again.':(j.detail||'Could not start')); if(r.ok) watchSoon();})); }
function sortAZ(){ if(!sel){toast('Select a column first');return;} grid.orderBy(sel.x1, 0); }
function askColumn(){ $('#coldlg').showModal(); $('#colname').value=''; $('#colname').focus(); }
async function addColumn(name){ name=(name||'').trim(); if(!name) return; $('#coldlg').close();
  const r = await fetch('/api/columns',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name})});
  const j = await r.json(); if(!r.ok){toast(j.detail||'Could not add');return;}
  toast('Added "'+name+'". The agent is filling it for every company.'); await load(); build(); watchSoon(); }
function pickImage(){ $('#imgfile').click(); }
$('#imgfile').addEventListener('change', async e => { const f = e.target.files[0]; if(!f) return; const fd = new FormData(); fd.append('file', f);
  toast('Reading the image…'); try{ const r = await fetch('/api/upload',{method:'POST',body:fd}); const j = await r.json();
  if(!r.ok) throw new Error(j.detail||'failed'); toast(j.added ? 'Found '+j.added+' compan'+(j.added===1?'y':'ies')+'. The agent is filling the rows.' : 'No companies found in that image.');
  await load(); apply(); watchSoon(); }catch(err){ toast('Could not read the image: '+err.message); } e.target.value=''; });
__PET_JS__
__FILES_JS__
function fileSave(){ closeMenu(); toast(T.google ? 'Everything on this sheet saves to the Google Sheet as you type.' : 'Everything on this sheet saves as you type.'); }
function fileCsv(){ closeMenu(); if(!grid) return; downloadCsv(gridValues(grid, T.headers), 'Companies'); }
let MAIN_SHEETS = [];
async function loadTabs(){ try{ const f = await api('/api/files/main'); MAIN_SHEETS = f.sheets || []; const box = $('#xtabs'); box.innerHTML = '';
  setRole(f.access, f.owner_email); SHARE_ID = f.id;
  MAIN_SHEETS.forEach((sh, i) => { const a = document.createElement('a'); a.href = withNb('/file/main?s=' + i); a.textContent = sh.name; box.append(a); }); fixTabLinks(); }catch(e){} }
async function addMainSheet(){ try{ if(MAIN_SHEETS.length >= 20){ toast('A file can have up to 20 sheets'); return; }
  const names = new Set(MAIN_SHEETS.map(s => s.name.toLowerCase())); let n = MAIN_SHEETS.length + 2; while(names.has('sheet' + n)) n++;
  const sheets = MAIN_SHEETS.concat([{name: 'Sheet' + n, cells: [], widths: []}]);
  await api('/api/files/main', {method: 'PUT', body: JSON.stringify({sheets})}); location.href = withNb('/file/main?s=' + (sheets.length - 1)); }
  catch(e){ toast('Could not add a sheet: ' + e.message); } }
loadTabs();

function setState(){ const busy = T.running || T.rows.some(r=>r.status==='processing'); petWatch();
  $('#state').innerHTML = busy ? '<img class="mini sp" src="/static/scout-dark.png" alt=""><img class="mini se" src="/static/scout-light.png" alt="">Scout is looking into it…' : '<span class="dot"></span>' + (T.google ? 'Synced with the Google Sheet' : window.ROLE === 'view' ? 'View only' : 'All changes saved');
  $('#st-rows').textContent = T.rows.filter(r=>r.key).length; }
function watchSoon(){ clearTimeout(pollTimer); pollTimer = setTimeout(poll, 2500); }
async function poll(){ try{ await load(); apply(); setState(); if(!lastKey && T.rows.some(r=>r.key) && $('#panel-body .hello')) closePanel();
  if(lastKey){ const r=T.rows.find(r=>r.key===lastKey); if(r && r.status==='done'){ const k=lastKey; lastKey=''; openPanel(k);} } }catch(e){}
  pollTimer = setTimeout(poll, (T.running || petBusy || T.rows.some(r=>r.status==='processing')) ? 3000 : 15000); }
window.addEventListener('resize', () => { clearTimeout(window._rz); window._rz = setTimeout(()=>{ build(); }, 300); });
(async () => { await load(); build(); setState(); if(!T.rows.length){ $('#panel-body').innerHTML = $('#hello').innerHTML; $('#panel').classList.add('open'); } watchSoon(); })();
"""


JS = JS.replace("__BASE_JS__", BASE_JS).replace("__PET_JS__", PET_JS).replace("__FILES_JS__", FILES_JS)


def render_workbook(sheet_url: str | None, settings) -> str:
    sheet = (f'<a class="link" href="{escape(sheet_url)}" target="_blank" rel="noopener">Open the Google Sheet{ICONS["out"]}</a>'
             if sheet_url else "")
    icon = quote(MARK.replace("currentColor", "#A693C2").replace(' class="mark"', ' xmlns="http://www.w3.org/2000/svg"'))
    return f"""<!doctype html><html lang="en" data-theme="pastel"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PastelElectric · the agent spreadsheet</title>
<link rel="icon" href="data:image/svg+xml,{icon}">
<link rel="stylesheet" href="/static/vendor/jsuites.css"><link rel="stylesheet" href="/static/vendor/jspreadsheet.css">
<style>{CSS}{FILES_CSS}</style>
<script>(function(){{var t=localStorage.getItem('pe-theme');if(t)document.documentElement.dataset.theme=t;}})();</script>
</head><body><div class="app">
<header class="title"><a class="brand" href="/">{MARK}<b><i class="w1">Pastel</i><i class="w2">Electric</i></b></a>
<span class="tag">The spreadsheet that fills itself in</span><span class="spacer"></span>{sheet}
{ACCOUNT}<div class="theme" role="group" aria-label="Theme"><button data-t="pastel" onclick="setTheme('pastel')">Pastel</button><button data-t="electric" onclick="setTheme('electric')">Electric</button></div></header>
<div class="ribbon" role="toolbar">{file_menu("companies")}<span class="sep"></span>
<button class="rb primary" onclick="runNow(this)">{ICONS["run"]}<span>Run agent</span></button>
<button class="rb" onclick="refillRow()">{ICONS["refill"]}<span>Fill this row again</span></button>
<span class="sep"></span>
<button class="rb" onclick="askColumn()">{ICONS["col"]}<span>Add column</span></button>
<button class="rb" onclick="pickImage()">{ICONS["img"]}<span>Upload image</span></button>
<button class="rb" onclick="sortAZ()">{ICONS["az"]}<span>Sort A to Z</span></button>
<input type="file" id="imgfile" accept="image/png,image/jpeg,image/webp" hidden>
<div class="state" id="state"><span class="dot"></span>Connecting…</div></div>
<div class="fx"><div class="ref" id="ref">A1</div><div class="fxl">fx</div>
<input id="fxin" placeholder="Type a company in column A, or a formula like =AVERAGE(E1:E5), then press Enter" aria-label="Cell contents"></div>
<div class="main"><div class="gridwrap"><div id="grid"></div></div>
<aside class="panel" id="panel" aria-label="Case file"><button class="x" onclick="closePanel()" aria-label="Close">×</button><div id="panel-body"></div></aside></div>
<nav class="bottom"><div class="tabs" id="tabs"><a class="on" href="/companies">Companies</a><a href="/runs">Runs</a><span id="xtabs" style="display:contents"></span><button class="addtab" onclick="addMainSheet()" title="Add a sheet" aria-label="Add a sheet">+</button></div>
<span class="stats"><span>Companies <b id="st-rows">0</b></span><span>Count <b id="st-count">–</b></span><span>Sum <b id="st-sum">–</b></span><span class="avg">Average <b id="st-avg">–</b></span></span><button class="petshow" id="petshow" hidden onclick="petShow()">Show Scout</button></nav></div>
<template id="hello"><div class="hello"><img class="scout sp" src="/static/scout-dark.png" alt="Scout, a little ferret detective with a magnifying glass"><img class="scout se" src="/static/scout-light.png" alt="Scout, a little ferret detective with a magnifying glass">
<h3>Type a company to begin</h3><p>Write a company name in column A. The agent reads its website in a real browser, checks three
other sources and fills in the rest of the row. Add your own columns, like Founded or CEO, and it fills those too.</p></div></template>
<dialog id="coldlg"><h3>Add a column</h3><p>Name it and the agent fills it for every company, for example Founded, Headquarters or CEO.</p>
<form onsubmit="event.preventDefault();addColumn($('#colname').value)"><input id="colname" maxlength="60" placeholder="Column name">
<div class="chips"><button type="button" onclick="addColumn('Founded')">Founded</button><button type="button" onclick="addColumn('Headquarters')">Headquarters</button><button type="button" onclick="addColumn('Industry')">Industry</button><button type="button" onclick="addColumn('CEO')">CEO</button></div>
<div class="row"><button type="button" class="rb" onclick="$('#coldlg').close()">Cancel</button><button class="rb primary" type="submit">Add column</button></div></form></dialog>
{OPEN_DIALOG}
{SHARE_DIALOG}
{PET_HTML}
<div class="toast" id="toast" role="status"></div>
<script src="/static/vendor/jsuites.js"></script><script src="/static/vendor/jspreadsheet.js"></script>
<script>window.FILE_ID = 'main';
{JS}
setTheme(root.dataset.theme || 'pastel');</script></body></html>"""
