"""Server-rendered workspace page. No front-end build step, so the container stays small.

Layout: the company list on the left (with the add form and the run log), the selected company's
case file on the right. Colour is used for verdicts only; everything else is ink on paper.
"""
from __future__ import annotations

from html import escape
from urllib.parse import quote

from app.signals.base import plain_error

COLS = ["Company", "Website", "Verdict", "Confidence", "Operating business", "Momentum", "Automation need",
        "Within reach", "Next question", "Sources", "Last checked"]
SOURCE_NAMES = {"website_browser": "Website", "wikipedia": "Wikipedia",
                "github": "GitHub", "hackernews": "Hacker News"}
SOURCE_HOW = {"website_browser": "read in a headless browser", "wikipedia": "Wikipedia and Wikidata",
              "github": "public GitHub organisation", "hackernews": "Hacker News, last 12 months"}
CRIT_NAMES = {"operating_business": "Operating business", "momentum": "Momentum",
              "automation_need": "Automation need", "within_reach": "Within reach"}
CRIT_HINT = {"operating_business": "A real company with a working product",
             "momentum": "Hiring, launches, press or code activity",
             "automation_need": "Repetitive, people-heavy work to automate",
             "within_reach": "Startup or mid-sized, not a giant"}
STATE_WORD = {"met": "Met", "not_met": "Not met", "unknown": "Unknown"}
FIT_SHORT = {"strong_fit": "Strong fit", "possible_fit": "Possible fit", "not_a_fit": "Not a fit",
             "insufficient_evidence": "Unclear"}

MARK = """<svg class="mark" viewBox="0 0 32 32" aria-hidden="true"><circle cx="13.5" cy="13.5" r="8.5" fill="none" stroke="currentColor" stroke-width="3.2"/><path d="M20 20l7 7" stroke="currentColor" stroke-width="3.6" stroke-linecap="round"/><path d="M9.5 14.5l2.6 2.6 5-5.6" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>"""
ICON_OUT = """<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3h7v7M13 3L5.5 10.5M11 9.5V13H3V5h3.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>"""
ICON_THEME = """<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 2.5a5.5 5.5 0 0 1 0 11z" fill="currentColor"/></svg>"""

DARK_VARS = """--ground:#14120e;--panel:#1c1a15;--ink:#eee8db;--soft:#b3ab9a;--faint:#857e70;--line:#302c24;--sel:#29261f;
--fit:#7cc796;--maybe:#e3ad55;--no:#ec8a78;--unclear:#a8a192;--fill-fit:#1d2e22;--fill-maybe:#33281a;--fill-no:#35211d;--fill-unclear:#26241f;
--btn:#eee8db;--btn-ink:#14120e;--warn:#e3ad55;--warn-bg:#2e2416"""

CSS = """
@font-face{font-family:Bricolage;src:url(/static/fonts/BricolageGrotesque-Bold.ttf) format("truetype");font-weight:700;font-display:swap}
@font-face{font-family:Instrument;src:url(/static/fonts/InstrumentSans-Regular.ttf) format("truetype");font-weight:400;font-display:swap}
@font-face{font-family:Instrument;src:url(/static/fonts/InstrumentSans-Bold.ttf) format("truetype");font-weight:600 700;font-display:swap}
@font-face{font-family:DMMono;src:url(/static/fonts/DMMono-Regular.ttf) format("truetype");font-display:swap}
:root{--ground:#f3efe6;--panel:#fbf9f4;--ink:#1e1b16;--soft:#5f594d;--faint:#8a8374;--line:#e1dacb;--sel:#e9e3d6;
--fit:#2d7a4b;--maybe:#9a610c;--no:#b03f2c;--unclear:#736d61;--fill-fit:#e2efe5;--fill-maybe:#f5ead6;--fill-no:#f6e1dc;--fill-unclear:#ebe7de;
--btn:#1e1b16;--btn-ink:#fbf9f4;--warn:#7d5209;--warn-bg:#f6ecd6}
:root[data-theme=dark]{DARK}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){DARK}}
*{box-sizing:border-box}html,body{height:100%}
body{margin:0;background:var(--ground);color:var(--ink);font:15px/1.55 Instrument,ui-sans-serif,system-ui,sans-serif;-webkit-font-smoothing:antialiased}
a{color:inherit}button{font:inherit;color:inherit}
.top{display:flex;align-items:center;gap:18px;padding:12px 22px;border-bottom:1px solid var(--line);background:var(--panel)}
.brand{display:flex;align-items:center;gap:9px;text-decoration:none}
.mark{width:26px;height:26px;color:var(--ink)}
.brand b{font:700 21px/1 Bricolage,Instrument,sans-serif;letter-spacing:-.3px}
.brand span{color:var(--faint);font-size:13px;margin-left:2px}
.status{flex:1;color:var(--soft);font-size:13px;display:flex;align-items:center;gap:8px;min-width:0}
.dot{width:7px;height:7px;border-radius:50%;background:var(--fit);flex:none}
.dot.busy{background:var(--maybe);animation:pulse 1.2s ease-in-out infinite}
@keyframes pulse{50%{opacity:.3}}
.tools{display:flex;align-items:center;gap:6px}
.ghost{display:inline-flex;align-items:center;gap:6px;border:1px solid transparent;background:none;padding:7px 10px;border-radius:8px;
font-size:14px;text-decoration:none;cursor:pointer;color:var(--soft)}
.ghost:hover{background:var(--sel);color:var(--ink)}.ghost svg{width:15px;height:15px}
.primary{border:0;background:var(--btn);color:var(--btn-ink);padding:8px 15px;border-radius:8px;font-weight:600;font-size:14px;cursor:pointer}
.primary,.ghost{white-space:nowrap}
.primary:disabled{opacity:.55;cursor:default}
:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.wrap{display:grid;grid-template-columns:minmax(300px,370px) 1fr;min-height:calc(100% - 55px)}
.list{border-right:1px solid var(--line);background:var(--panel);display:flex;flex-direction:column}
.add{padding:16px 16px 12px;border-bottom:1px solid var(--line);display:grid;grid-template-columns:1fr auto;gap:8px}
.add input{width:100%;border:1px solid var(--line);background:var(--ground);color:var(--ink);padding:8px 10px;border-radius:8px;font:inherit;font-size:14px}
.add input::placeholder{color:var(--faint)}
.add .site{grid-column:1}.add button{grid-row:1 / span 2;grid-column:2;align-self:stretch}
.add small{grid-column:1 / -1;color:var(--faint);font-size:12px}
.filters{display:flex;gap:2px;padding:10px 12px 6px;flex-wrap:wrap}
.filters a{font-size:13px;color:var(--soft);text-decoration:none;padding:4px 9px;border-radius:7px}
.filters a.on{background:var(--sel);color:var(--ink);font-weight:600}
.filters a b{font-family:DMMono,ui-monospace,monospace;font-weight:400;margin-left:4px;color:var(--faint)}
.rows{flex:1;overflow:auto;padding:2px 8px 10px}
.row{display:grid;grid-template-columns:1fr auto;gap:1px 10px;padding:10px;border-radius:9px;text-decoration:none}
.row:hover{background:var(--sel)}.row.on{background:var(--sel)}
.row .n{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.row .d{color:var(--faint);font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.row .v{font-size:13px;font-weight:600;text-align:right}
.row .c{font:12.5px DMMono,ui-monospace,monospace;color:var(--faint);text-align:right}
.strong_fit{color:var(--fit)}.possible_fit{color:var(--maybe)}.not_a_fit{color:var(--no)}.insufficient_evidence{color:var(--unclear)}
.pending{color:var(--faint);font-weight:400}
.runs{border-top:1px solid var(--line);padding:12px 18px 16px;font-size:12.5px;color:var(--faint)}
.runs h3{font:600 12.5px Instrument,sans-serif;color:var(--soft);margin:0 0 6px}
.runs div{display:flex;justify-content:space-between;gap:10px;padding:2px 0}
.runs span:last-child{font-family:DMMono,ui-monospace,monospace}
.detail{padding:30px 40px 60px;max-width:1000px;width:100%}
.head{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 14px}
.head h1{font:700 30px/1.15 Bricolage,Instrument,sans-serif;letter-spacing:-.5px;margin:0}
.head a.site{color:var(--soft);font-size:14px;display:inline-flex;gap:4px;align-items:center}
.head a.site svg{width:13px;height:13px}
.meta{color:var(--faint);font-size:13px;margin-top:4px}
.verdict{display:flex;flex-wrap:wrap;align-items:center;gap:14px 26px;margin:22px 0 6px;padding:16px 18px;border-radius:12px}
.verdict.strong_fit{background:var(--fill-fit)}.verdict.possible_fit{background:var(--fill-maybe)}
.verdict.not_a_fit{background:var(--fill-no)}.verdict.insufficient_evidence{background:var(--fill-unclear)}
.verdict .call{font:700 24px/1 Bricolage,Instrument,sans-serif}
.conf{display:flex;align-items:center;gap:10px;font-size:14px}
.conf .bar{width:150px;height:6px;border-radius:6px;background:color-mix(in srgb,currentColor 18%,transparent);overflow:hidden}
.conf .bar i{display:block;height:100%;background:currentColor}
.conf b{font:15px DMMono,ui-monospace,monospace}
.conf small{color:var(--soft);font-size:13px}
.why{font-size:16px;line-height:1.6;margin:14px 0 4px;max-width:72ch}
h2{font:600 13px Instrument,sans-serif;color:var(--soft);margin:30px 0 10px}
.case{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid var(--line);border-radius:12px;background:var(--panel);overflow:hidden}
.crit{padding:14px 14px 16px;border-left:1px solid var(--line)}.crit:first-child{border-left:0}
.crit .t{font-weight:600;font-size:14px}.crit .h{color:var(--faint);font-size:12px;line-height:1.4;min-height:2.8em}
.state{display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:600;margin:8px 0 6px}
.state i{width:8px;height:8px;border-radius:50%;background:currentColor}
.state.met{color:var(--fit)}.state.not_met{color:var(--no)}.state.unknown{color:var(--unclear)}
.ev{list-style:none;margin:0;padding:0}.ev li{font-size:13px;line-height:1.45;padding:7px 0;border-top:1px dashed var(--line)}
.ev li.against{color:var(--no)}
.tag{display:inline-block;font:11.5px DMMono,ui-monospace,monospace;color:var(--faint);margin-top:2px}
.none{color:var(--faint);font-size:13px}
.checks{overflow-wrap:anywhere;word-break:break-word;background:var(--warn-bg);color:var(--warn);border-radius:10px;padding:10px 14px;font-size:13.5px;margin-top:12px;max-width:72ch}
.checks b{font-weight:600}
.ask{font:700 19px/1.35 Bricolage,Instrument,sans-serif;margin:0;max-width:60ch}
.sources{border:1px solid var(--line);border-radius:12px;background:var(--panel)}
.src{display:grid;grid-template-columns:150px 80px minmax(0,1fr);gap:12px;padding:11px 14px;border-top:1px solid var(--line);font-size:13.5px;align-items:baseline}
.src:first-child{border-top:0}.src .ok{color:var(--fit);font-weight:600}.src .bad{color:var(--no);font-weight:600}
.src .w{color:var(--soft);overflow-wrap:anywhere;min-width:0}.src .k b{font-weight:600}.src .k small{display:block;color:var(--faint);font-size:12px}
.hist{font:12.5px DMMono,ui-monospace,monospace;color:var(--faint)}
.empty{display:flex;flex-direction:column;align-items:center;text-align:center;padding:70px 20px;color:var(--soft)}
.empty img{width:170px;height:170px}.empty h1{font:700 26px Bricolage,sans-serif;color:var(--ink);margin:10px 0 6px}
.empty p{max-width:46ch;margin:0}
.note{margin:12px 16px 0;padding:8px 12px;border-radius:8px;background:var(--fill-fit);color:var(--fit);font-size:13px}
footer{color:var(--faint);font-size:12.5px;margin-top:44px}footer a{color:var(--soft)}
@media (max-width:860px){.wrap{grid-template-columns:1fr}.list{border-right:0;border-bottom:1px solid var(--line)}.rows{max-height:300px}
.detail{padding:22px 18px 50px}.case{grid-template-columns:1fr 1fr}.crit:nth-child(3){border-left:0}.crit:nth-child(n+3){border-top:1px solid var(--line)}
.status{display:none}.brand span{display:none}.top{padding:10px 14px}.src{grid-template-columns:1fr auto}.src .w{grid-column:1 / -1}}
@media (prefers-reduced-motion:reduce){.dot.busy{animation:none}}
""".replace("{DARK}", "{" + DARK_VARS + "}")

THEME_JS = ("const root=document.documentElement,saved=localStorage.getItem('scout-theme');"
            "if(saved)root.dataset.theme=saved;")
JS = """
function cycleTheme(){const cur=root.dataset.theme||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');
 const next=cur==='dark'?'light':'dark';root.dataset.theme=next;localStorage.setItem('scout-theme',next);}
async function runNow(btn){btn.disabled=true;btn.textContent='Starting…';
 try{const r=await fetch('/api/run',{method:'POST'});const j=await r.json();
  if(!r.ok){btn.textContent=(j.detail||'').includes('minute')?'Just ran, try in a minute':'Could not start';
   setTimeout(()=>{btn.disabled=false;btn.textContent='Run now'},4000);return;}
  btn.textContent='Running…';watch();}catch(e){btn.textContent='Could not start';btn.disabled=false;}}
let lastSeen=null;
async function watch(){try{const r=await fetch('/api/runs?limit=1');const j=await r.json();const top=j[0];
 const key=top?top.id+':'+top.status:'none';if(lastSeen===null)lastSeen=key;
 if(key!==lastSeen&&top&&top.status!=='running'){location.reload();return;}lastSeen=key;}catch(e){}
 setTimeout(watch,4000);}
if(document.body.dataset.busy==='1')watch();
const addf=document.getElementById('addf');
if(addf){addf.addEventListener('submit',async ev=>{ev.preventDefault();
 const name=document.querySelector('[form=addf][name=company]'),site=document.querySelector('[form=addf][name=website]');
 const company=name.value.trim();if(!company)return;const btn=document.querySelector('[form=addf][type=submit]');btn.disabled=true;
 try{const r=await fetch('/api/add',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({company,website:site.value.trim()})});
  const j=await r.json();if(!r.ok)throw new Error(j.detail||'could not add');
  const add=document.querySelector('tr.addrow'),tr=document.createElement('tr');const n=add.querySelector('.rn').textContent;
  const esc=s=>s.replace(/[&<>"]/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]));
  tr.className='on';tr.innerHTML='<td class="rn">'+n+'</td><td class="c-company"><span class="cell">'+esc(company)+'</span></td><td class="c-site"><span class="cell">'+esc(site.value.trim()||'–')+'</span></td>'+
   '<td class="c-verdict"><span class="cell pending">Filling in…</span></td>'+'<td><span class="cell"><span class="fill"></span></span></td>'.repeat(7)+'<td class="c-when"><span class="cell">–</span></td>';
  add.parentNode.insertBefore(tr,add);[...add.parentNode.querySelectorAll('tr')].forEach((x,i)=>{const c=x.querySelector('.rn');if(c)c.textContent=String(i+2)});const em=document.querySelector('.emptycell');if(em)em.remove();
  document.querySelectorAll('tr.on').forEach(x=>{if(x!==tr)x.classList.remove('on')});
  const fx=document.querySelector('.fx .val');if(fx)fx.textContent='Scout is looking into '+company+': reading its website and checking three other sources…';
  name.value='';site.value='';btn.disabled=false;name.focus();
  const poll=async()=>{try{const c=await fetch('/api/companies/'+encodeURIComponent(j.key));if(c.ok){const d=await c.json();if(d.verdict){location.href='/companies?c='+encodeURIComponent(j.key);return;}}}catch(e){}setTimeout(poll,3000);};
  setTimeout(poll,3000);
 }catch(e){btn.disabled=false;alert('Could not add: '+e.message);}});}
"""


def _domain(url: str | None) -> str:
    if not url:
        return ""
    u = url.split("://", 1)[-1]
    u = u[4:] if u.startswith("www.") else u
    return u.rstrip("/")


def _when(iso: str | None) -> str:
    return (iso or "")[:16].replace("T", " ") + " UTC" if iso else ""


def _row(c: dict, selected: str | None, fit_filter: str | None) -> str:
    v = c.get("verdict")
    q = f"?c={quote(c['key'])}" + (f"&fit={quote(fit_filter)}" if fit_filter else "")
    on = " on" if c["key"] == selected else ""
    dom = escape(_domain(c.get("website")))
    if v:
        right = (f'<span class="v {escape(v["fit"])}">{escape(FIT_SHORT.get(v["fit"], v["label"]))}</span>'
                 f'<span class="d">{dom}</span><span class="c">{v["confidence"]:.2f}</span>')
    else:
        label = {"processing": "Looking into it…", "error": "Will retry"}.get(c.get("status"), "Waiting")
        right = f'<span class="v pending">{label}</span><span class="d">{dom}</span><span class="c">–</span>'
    return f'<a class="row{on}" href="/{q}"><span class="n">{escape(c["company"])}</span>{right}</a>'


def _case_file(v: dict) -> str:
    cells = []
    for key, name in CRIT_NAMES.items():
        state = v["criteria"].get(key, "unknown")
        items = [e for e in v["evidence"] if e.get("bears_on") == key]
        lis = "".join(
            f'<li class="{escape(e.get("direction") or "")}">{escape(e.get("fact") or "")}<br>'
            f'<span class="tag">{escape(SOURCE_NAMES.get(e.get("signal"), e.get("signal") or ""))}'
            f'{" · against" if e.get("direction") == "against" else ""}</span></li>' for e in items)
        body = f'<ul class="ev">{lis}</ul>' if lis else '<div class="none">No evidence found.</div>'
        cells.append(f'<div class="crit"><div class="t">{name}</div><div class="h">{CRIT_HINT[key]}</div>'
                     f'<div class="state {escape(state)}"><i></i>{STATE_WORD.get(state, state)}</div>{body}</div>')
    return f'<div class="case">{"".join(cells)}</div>'


def _signal_summary(s: dict) -> str:
    d = s.get("data") or {}
    if not s.get("ok"):
        return escape(plain_error(s.get("error")) or "did not work")
    src = s["source"]
    if src == "website_browser":
        bits = [f'"{d.get("title")}"' if d.get("title") else "page loaded"]
        if (d.get("careers") or {}).get("job_like_links") is not None:
            bits.append(f'{d["careers"]["job_like_links"]} role-like links on the careers page')
        pages = [k for k in (d.get("has_pages") or {}) if k != "careers"]
        if pages:
            bits.append("has " + ", ".join(pages) + " pages")
        return escape("; ".join(bits))
    if src == "wikipedia":
        bits = [d.get("description") or "article found"]
        if d.get("founded"):
            bits.append(f"founded {d['founded']}")
        if isinstance(d.get("employees"), int):
            bits.append(f"{d['employees']:,} employees")
        return escape("; ".join(bits))
    if src == "github":
        if not d.get("public_repos"):
            return escape(f'{d.get("org")}: no public repositories')
        days = d.get("last_push_days_ago")
        return escape(f'{d.get("org")}: {d.get("public_repos")} public repos'
                      + (f', last push {days} days ago' if days is not None else ""))
    if src == "hackernews":
        return escape(f'{d.get("stories_last_12_months", 0)} stories in the last 12 months')
    return ""


def _detail(c: dict, detail: dict | None) -> str:
    v = c.get("verdict")
    site = c.get("website")
    site_link = (f'<a class="site" href="{escape(site if "://" in site else "https://" + site)}" target="_blank" '
                 f'rel="noopener">{escape(_domain(site))}{ICON_OUT}</a>') if site else ""
    if not v:
        msg = {"processing": "Scout is looking into this company now. The page updates when it's done.",
               "error": escape(c.get("last_error") or "The last try failed. It will be tried again on the next run.")
               }.get(c.get("status"), "This company will be looked at on the next run.")
        return f'<div class="head"><h1>{escape(c["company"])}</h1>{site_link}</div><p class="why">{msg}</p>'
    pct = int(round(v["confidence"] * 100))
    notes = [("Basic checks only, because the AI model could not be reached. It will be judged again on the next run."
              if str(n).startswith("model unavailable") else n) for n in (v.get("grounding_notes") or [])]
    checks = ('<div class="checks"><b>Checks applied:</b> ' + escape("; ".join(notes)) + "</div>") if notes else ""
    extra = ""
    if detail:
        rows = "".join(
            f'<div class="src"><div class="k"><b>{escape(SOURCE_NAMES.get(s["source"], s["source"]))}</b>'
            f'<small>{escape(SOURCE_HOW.get(s["source"], ""))}</small></div>'
            f'<div class="{"ok" if s["ok"] else "bad"}">{"Worked" if s["ok"] else "Failed"}</div>'
            f'<div class="w">{_signal_summary(s)}</div></div>' for s in detail.get("signals", []))
        extra = f'<h2>Sources checked</h2><div class="sources">{rows}</div>'
        hist = detail.get("history") or []
        if len(hist) > 1:
            extra += ('<h2>Earlier calls</h2><div class="hist">' + "<br>".join(
                f'{escape(_when(h["made_at"]))} · {escape(FIT_SHORT.get(h["fit"], h["fit"]))} · {h["confidence"]:.2f}'
                for h in reversed(hist[:-1])) + "</div>")
    return f"""<div class="head"><h1>{escape(c["company"])}</h1>{site_link}</div>
<div class="meta">Judged {escape(_when(v["made_at"]))} by {escape(v["judge"])}</div>
<div class="verdict {escape(v["fit"])}"><span class="call {escape(v["fit"])}">{escape(v["label"])}</span>
<span class="conf {escape(v["fit"])}"><small>Confidence</small><span class="bar"><i style="width:{pct}%"></i></span><b>{v["confidence"]:.2f}</b></span></div>
<p class="why">{escape(v["reasoning"])}</p>{checks}
<h2>Case file: the four things that make a fit</h2>{_case_file(v)}
<h2>Ask next</h2><p class="ask">{escape(v["follow_up_question"])}</p>
{extra}"""


SHEET_CSS = """
body{overflow:hidden}
.app{display:flex;flex-direction:column;height:100vh}
.fx{display:flex;align-items:stretch;border-bottom:1px solid var(--line);background:var(--panel);font-size:13px;min-height:34px}
.fx .ref{width:120px;flex:none;border-right:1px solid var(--line);padding:7px 12px;font:12.5px DMMono,ui-monospace,monospace;color:var(--soft);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fx .fxl{flex:none;padding:7px 10px;color:var(--faint);font:italic 600 13px Instrument,serif;border-right:1px solid var(--line)}
.fx .val{flex:1;padding:7px 12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--ink)}
.body{flex:1;display:flex;min-height:0}
.gridwrap{flex:1;overflow:auto;min-width:0;background:var(--panel)}
table.sheet{border-collapse:separate;border-spacing:0;font-size:13px;min-width:100%}
.sheet th,.sheet td{border-right:1px solid var(--line);border-bottom:1px solid var(--line);padding:0;height:34px;white-space:nowrap}
.sheet thead th{position:sticky;top:0;z-index:2;background:var(--ground);color:var(--faint);font:500 11.5px DMMono,ui-monospace,monospace;height:24px;text-align:center}
.sheet thead tr.labels th{top:24px;height:30px;color:var(--soft);font:600 12.5px Instrument,sans-serif;text-align:left;padding:0 10px;background:var(--sel)}
.sheet .rn{position:sticky;left:0;z-index:1;background:var(--ground);color:var(--faint);font:11.5px DMMono,ui-monospace,monospace;text-align:center;width:44px;min-width:44px}
.sheet thead .rn{z-index:3}
.sheet td a.cell,.sheet td .cell{display:flex;align-items:center;gap:7px;height:100%;padding:0 10px;text-decoration:none;color:inherit;overflow:hidden;text-overflow:ellipsis}
.sheet tbody tr:hover td{background:color-mix(in srgb,var(--sel) 55%,transparent)}
.sheet tbody tr.on td{background:var(--sel)}
.sheet tbody tr.on td.rn{background:var(--fit);color:var(--btn-ink)}
.sheet tbody tr.on td:not(.rn){box-shadow:inset 0 2px 0 var(--fit),inset 0 -2px 0 var(--fit)}
.sheet tbody tr.on td:nth-child(2){box-shadow:inset 2px 2px 0 var(--fit),inset 0 -2px 0 var(--fit)}
.sheet tbody tr.on td:last-child{box-shadow:inset -2px 2px 0 var(--fit),inset 0 -2px 0 var(--fit)}
.c-company{font-weight:600;min-width:170px;max-width:220px}.c-site{color:var(--soft);min-width:150px;max-width:190px}
.c-verdict{min-width:130px}.c-conf{min-width:120px}.c-crit{min-width:118px}.c-q{min-width:260px;max-width:320px;color:var(--soft)}
.c-src{min-width:100px}.c-when{min-width:132px;font-family:DMMono,ui-monospace,monospace;font-size:12px;color:var(--faint)}
.pill{display:inline-block;padding:2px 8px;border-radius:5px;font-weight:600;font-size:12.5px}
.pill.strong_fit{background:var(--fill-fit)}.pill.possible_fit{background:var(--fill-maybe)}.pill.not_a_fit{background:var(--fill-no)}.pill.insufficient_evidence{background:var(--fill-unclear)}
.mini{width:54px;height:5px;border-radius:5px;background:var(--line);overflow:hidden;flex:none}.mini i{display:block;height:100%}
.num{font:12.5px DMMono,ui-monospace,monospace}
.cs{font-size:12.5px;font-weight:600;display:inline-flex;align-items:center;gap:5px}.cs i{width:7px;height:7px;border-radius:50%;background:currentColor}
.cs.met{color:var(--fit)}.cs.not_met{color:var(--no)}.cs.unknown{color:var(--unclear);font-weight:400}
.sd{display:inline-flex;gap:3px}.sd i{width:8px;height:8px;border-radius:2px;background:var(--fit)}.sd i.x{background:var(--line)}
.addrow td{background:var(--ground)}
.fill{display:block;height:9px;width:78%;border-radius:5px;background:linear-gradient(90deg,color-mix(in srgb,var(--faint) 30%,transparent) 0%,color-mix(in srgb,var(--faint) 10%,transparent) 50%,color-mix(in srgb,var(--faint) 30%,transparent) 100%);background-size:200% 100%;animation:shimmer 1.3s linear infinite}
@keyframes shimmer{to{background-position:-200% 0}}
@media (prefers-reduced-motion:reduce){.fill{animation:none}}
.addrow input{width:100%;height:100%;border:0;background:transparent;color:var(--ink);font:inherit;font-size:13px;padding:0 10px}
.addrow input:focus{outline:2px solid var(--fit);outline-offset:-2px;background:var(--panel)}
.addrow button{margin:0 8px;border:0;background:var(--btn);color:var(--btn-ink);border-radius:6px;padding:4px 12px;font-weight:600;font-size:12.5px;cursor:pointer}
.addrow .hint{color:var(--faint);font-size:12px;padding:0 10px}
.blank td{height:34px;background:var(--panel)}
.panel{width:470px;flex:none;border-left:1px solid var(--line);background:var(--ground);overflow:auto;padding:22px 24px 40px}
.panel .head h1{font-size:25px}.panel .verdict{margin-top:16px}.panel .verdict .call{font-size:21px}
.panel .conf .bar{width:110px}.panel .why{font-size:14.5px}
.panel .case{grid-template-columns:1fr 1fr}.panel .crit:nth-child(3){border-left:0}.panel .crit:nth-child(n+3){border-top:1px solid var(--line)}
.panel .src{grid-template-columns:110px 64px minmax(0,1fr);font-size:13px}.panel .ask{font-size:17px}
.panel .x{float:right;color:var(--faint);text-decoration:none;font-size:20px;line-height:1;margin:-4px -6px 0 0;padding:4px 8px;border-radius:6px}
.panel .x:hover{background:var(--sel);color:var(--ink)}
.tabs{display:flex;align-items:stretch;border-top:1px solid var(--line);background:var(--ground);font-size:13px;min-height:36px}
.tabs a{padding:8px 16px;text-decoration:none;color:var(--soft);border-right:1px solid var(--line)}
.tabs a.on{background:var(--panel);color:var(--fit);font-weight:600;box-shadow:inset 0 -2px 0 var(--fit)}
.tabs .stat{margin-left:auto;display:flex;gap:16px;align-items:center;padding:0 16px;color:var(--faint);font-size:12.5px}
.tabs .stat b{color:var(--ink);font-family:DMMono,ui-monospace,monospace;font-weight:400}
.tabs .filters{display:flex;align-items:center;gap:2px;padding:0 8px;border-right:1px solid var(--line)}
.tabs .filters a{border:0;padding:4px 8px;border-radius:6px;box-shadow:none}
.tabs .filters a.on{background:var(--sel);color:var(--ink)}
.emptycell{padding:40px 20px;text-align:center;color:var(--soft)}.emptycell img{width:130px;height:130px;display:block;margin:0 auto 6px}
.note2{background:var(--fill-fit);color:var(--fit);padding:6px 14px;font-size:13px;border-bottom:1px solid var(--line)}
@media (max-width:980px){.panel{position:fixed;inset:55px 0 36px auto;width:min(470px,100%);box-shadow:-10px 0 30px rgba(0,0,0,.15)}}
@media (max-width:700px){.tabs .stat{display:none}.fx .ref{width:80px}}
"""


def _cell_link(q: str, inner: str, cls: str = "") -> str:
    return f'<td class="{cls}"><a class="cell" href="/{q}">{inner}</a></td>'


def _grid_row(i: int, c: dict, selected: str | None, fit_filter: str | None, signals: dict) -> str:
    v = c.get("verdict")
    q = f"?c={quote(c['key'])}" + (f"&fit={quote(fit_filter)}" if fit_filter else "")
    on = ' class="on"' if c["key"] == selected else ""
    cells = [f'<td class="rn">{i}</td>',
             _cell_link(q, escape(c["company"]), "c-company"),
             _cell_link(q, escape(_domain(c.get("website"))) or '<span class="pending">–</span>', "c-site")]
    if v:
        pct = int(round(v["confidence"] * 100))
        cells.append(_cell_link(q, f'<span class="pill {escape(v["fit"])}"><span class="{escape(v["fit"])}">'
                                   f'{escape(FIT_SHORT.get(v["fit"], v["label"]))}</span></span>', "c-verdict"))
        cells.append(_cell_link(q, f'<span class="num">{v["confidence"]:.2f}</span><span class="mini">'
                                   f'<i class="{escape(v["fit"])}" style="width:{pct}%;background:currentColor"></i></span>',
                                "c-conf"))
        for k in CRIT_NAMES:
            st = v["criteria"].get(k, "unknown")
            cells.append(_cell_link(q, f'<span class="cs {escape(st)}"><i></i>{STATE_WORD.get(st, st)}</span>', "c-crit"))
        cells.append(_cell_link(q, escape(v["follow_up_question"]), "c-q"))
    else:
        busy = c.get("status") in ("processing", "new", None)
        label = {"processing": "Filling in…", "error": "Will retry"}.get(c.get("status"), "Waiting for a run")
        cells.append(_cell_link(q, f'<span class="pending">{label}</span>', "c-verdict"))
        filler = '<span class="fill"></span>' if busy else '<span class="pending">–</span>'
        cells += [_cell_link(q, filler, cls) for cls in ("c-conf", "c-crit", "c-crit", "c-crit", "c-crit", "c-q")]
    st = c.get("signals_status") or {}
    if st:
        dots = "".join(f'<i class="{"" if ok else "x"}" title="{escape(SOURCE_NAMES.get(k, k))}: '
                       f'{"worked" if ok else "failed"}"></i>' for k, ok in st.items())
        n_ok = sum(1 for ok in st.values() if ok)
        cells.append(_cell_link(q, f'<span class="sd">{dots}</span><span class="num">{n_ok}/{len(st)}</span>', "c-src"))
    else:
        cells.append(_cell_link(q, '<span class="pending">–</span>', "c-src"))
    when = _when(c.get("checked_at"))[:16] if c.get("checked_at") else "–"
    cells.append(_cell_link(q, escape(when), "c-when"))
    return f"<tr{on}>{''.join(cells)}</tr>"


def render(companies: list[dict], runs: list[dict], sheet_url: str | None, settings, added: str | None,
           selected: str | None = None, detail_for=None, fit_filter: str | None = None,
           tab: str = "companies") -> str:
    running = any(r["status"] == "running" for r in runs)
    last = runs[0] if runs else None
    if running:
        status = '<span class="dot busy"></span>Run in progress: reading the Sheet and checking companies'
    elif last:
        s = last.get("summary") or {}
        status = (f'<span class="dot"></span>Watching the Sheet every {settings.poll_minutes} min · last run '
                  f'{escape(_when(last.get("finished_at") or last["started_at"]))}: '
                  f'{len(s.get("processed", []))} judged, {s.get("skipped", 0)} unchanged')
    else:
        status = f'<span class="dot"></span>Watching the Sheet every {settings.poll_minutes} min'

    counts = {k: 0 for k in FIT_SHORT}
    confs = []
    for c in companies:
        v = c.get("verdict") or {}
        if v.get("fit") in counts:
            counts[v["fit"]] += 1
            confs.append(v["confidence"])
    shown = [c for c in companies if not fit_filter or c.get("verdict", {}).get("fit") == fit_filter]
    sel = next((c for c in companies if c["key"] == selected), None) if selected else None
    if sel is None and selected is None and shown and tab == "companies":
        sel = shown[0]
    selected_key = sel["key"] if sel else None

    letters = "".join(f"<th>{chr(65 + i)}</th>" for i in range(len(COLS)))
    labels = "".join(f"<th>{escape(col)}</th>" for col in COLS)
    if tab == "runs":
        rows = []
        for i, r in enumerate(runs, start=2):
            s = r.get("summary") or {}
            vals = [f"#{r['id']}", (r["trigger"] or "").replace("api-token", "api").replace("-", " "), r["status"],
                    _when(r["started_at"]), _when(r.get("finished_at")) or "–",
                    str(len(s.get("processed", []))), str(s.get("skipped", 0)), str(len(s.get("errors", []))),
                    ", ".join(p["company"] for p in s.get("processed", []))[:120] or "–"]
            rows.append(f'<tr><td class="rn">{i}</td>' + "".join(
                f'<td><span class="cell{" num" if j in (0, 5, 6, 7) else ""}">{escape(x)}</span></td>'
                for j, x in enumerate(vals)) + "</tr>")
        rcols = ["Run", "Started by", "Status", "Started", "Finished", "Judged", "Unchanged", "Errors", "Companies judged"]
        table = ('<table class="sheet"><thead><tr><th class="rn"></th>'
                 + "".join(f"<th>{chr(65 + i)}</th>" for i in range(len(rcols)))
                 + '</tr><tr class="labels"><th class="rn">1</th>' + "".join(f"<th>{c}</th>" for c in rcols)
                 + "</tr></thead><tbody>" + ("".join(rows) or
                 f'<tr><td class="rn">2</td><td colspan="{len(rcols)}"><span class="cell pending">No runs yet</span></td></tr>')
                 + "</tbody></table>")
        fx_ref, fx_val = "Runs", "Every run, whoever started it: the schedule, GitHub, the Run now button or the API."
    else:
        body = "".join(_grid_row(i, c, selected_key, fit_filter, {}) for i, c in enumerate(shown, start=2))
        n = len(shown) + 2
        add_row = (f'<tr class="addrow"><td class="rn">{n}</td><td class="c-company"><input form="addf" name="company" '
                   f'placeholder="Type a company…" required maxlength="120" aria-label="Company name"></td>'
                   f'<td class="c-site"><input form="addf" name="website" placeholder="website (optional)" maxlength="300" '
                   f'aria-label="Website"></td><td colspan="2"><button form="addf" type="submit">Add</button></td>'
                   f'<td colspan="{len(COLS) - 4}"><span class="hint">Added rows go into the Google Sheet, then a run starts.'
                   f'</span></td></tr>')
        blanks = "".join(f'<tr class="blank"><td class="rn">{n + k}</td>' + "<td></td>" * len(COLS) + "</tr>"
                         for k in range(1, 8))
        table = (f'<table class="sheet"><thead><tr><th class="rn"></th>{letters}</tr><tr class="labels">'
                 f'<th class="rn">1</th>{labels}</tr></thead><tbody>{body}{add_row}{blanks}</tbody></table>')
        if not companies:
            table += ('<div class="emptycell"><img src="/static/scout-dark.png" alt="Scout, a little ferret detective with a magnifying glass">Type a company in the first empty row, or add one to the '
                      "Google Sheet. Scout reads its website in a real browser, checks three other sources and decides "
                      "whether it's a fit.</div>")
        if sel:
            idx = shown.index(sel) + 2 if sel in shown else "–"
            fx_ref = f"Row {idx}"
            fx_val = (sel.get("verdict") or {}).get("reasoning") or "Waiting for its first verdict."
        else:
            fx_ref, fx_val = "Companies", "Click a row to open its case file."

    panel = ""
    if sel and tab == "companies":
        close = f'/?c=__none__{"&fit=" + quote(fit_filter) if fit_filter else ""}'
        panel = (f'<aside class="panel" aria-label="Case file"><a class="x" href="{close}" aria-label="Close">×</a>'
                 f'{_detail(sel, detail_for(sel["key"]) if detail_for else None)}</aside>')

    keep = f"&c={quote(selected_key)}" if selected_key else ""
    filt = "".join(
        f'<a class="{"on" if (fit_filter or "") == k else ""}" href="/?fit={k}{keep}">{label} {n}</a>' if k else
        f'<a class="{"on" if not fit_filter else ""}" href="/?{keep[1:]}">All {n}</a>'
        for k, label, n in [("", "All", len(companies))] + [(k, FIT_SHORT[k], n) for k, n in counts.items()])
    avg = f"{sum(confs) / len(confs):.2f}" if confs else "–"
    sheet_link = (f'<a class="ghost" href="{escape(sheet_url)}" target="_blank" rel="noopener">Open the Google Sheet{ICON_OUT}</a>'
                  if sheet_url else "")
    note = f'<div class="note2">Added {escape(added)} to the Sheet. Scout is on it.</div>' if added else ""
    busy = "1" if (running or added or any(c.get("status") == "processing" for c in companies)) else "0"
    icon = quote(MARK.replace("currentColor", "#2d7a4b").replace(' class="mark"', ' xmlns="http://www.w3.org/2000/svg"'))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Scout · company intelligence</title>
<link rel="icon" href="data:image/svg+xml,{icon}"><style>{CSS}{SHEET_CSS}</style><script>{THEME_JS}</script></head>
<body data-busy="{busy}"><div class="app">
<header class="top"><a class="brand" href="/">{MARK}<b>Scout</b><span>company intelligence</span></a>
<div class="status">{status}</div>
<div class="tools">{sheet_link}<button class="ghost" onclick="cycleTheme()" aria-label="Switch between light and dark">{ICON_THEME}</button>
<button class="primary" onclick="runNow(this)"{" disabled" if running else ""}>{"Running…" if running else "Run now"}</button></div></header>
<form id="addf" method="post" action="/add"></form>{note}
<div class="fx"><div class="ref">{escape(fx_ref)}</div><div class="fxl">fx</div><div class="val" title="{escape(fx_val)}">{escape(fx_val)}</div></div>
<div class="body"><div class="gridwrap">{table}</div>{panel}</div>
<nav class="tabs"><a class="{"on" if tab == "companies" else ""}" href="/">Companies</a><a class="{"on" if tab == "runs" else ""}" href="/?tab=runs">Runs</a>
<span class="filters">{filt if tab == "companies" else ""}</span>
<span class="stat">Count <b>{len(companies)}</b> Average confidence <b>{avg}</b> <a href="/api/companies" style="color:inherit">JSON</a></span></nav>
</div><script>{JS}</script></body></html>"""
