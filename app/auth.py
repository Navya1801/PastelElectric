"""Accounts: sign up and sign in with an email and a password, kept as scrypt hashes, and a cookie
that holds a random session token (only its hash is stored). Every file is private to its owner
unless the owner shares it, like Google Sheets."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from datetime import timedelta
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select

from app.db import AuthSession, User, Workbook, utcnow

COOKIE = "pe_sid"
SESSION_DAYS = 30
EMAIL_RE = re.compile(r"^[^@\s<>\"']{1,64}@[^@\s<>\"']{1,190}\.[A-Za-z]{2,24}$")
router = APIRouter()
_cfg: dict = {}
_tries: dict[str, list[float]] = {}


def setup(session_factory, settings, on_new_user=None):
    _cfg.update(Session=session_factory, settings=settings, on_new_user=on_new_user)
    return router


class Me:
    def __init__(self, u: User, owner: bool):
        self.id, self.email, self.is_owner = u.id, u.email, owner


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def check_password(pw: str, stored: str) -> bool:
    try:
        _, salt, want = stored.split("$")
        h = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(h.hex(), want)
    except Exception:
        return False


def owner_id(s) -> int | None:
    """The account that owns the Google Sheet notebook: the one it was given to, or else the one whose
    email is OWNER_EMAIL. With neither, nobody can claim it."""
    from app.db import Workbook
    wb = s.get(Workbook, "main")
    if wb is not None and wb.owner:
        return wb.owner
    email = _cfg["settings"].owner_email
    return s.scalar(select(User.id).where(User.email == email)) if email else None


def _token_hash(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def current_user(request: Request) -> Me | None:
    if hasattr(request.state, "me"):
        return request.state.me
    me = None
    tok = request.cookies.get(COOKIE)
    if tok and len(tok) < 100:
        with _cfg["Session"]() as s:
            a = s.get(AuthSession, _token_hash(tok))
            if a and a.expires_at > utcnow():
                u = s.get(User, a.user_id)
                if u:
                    me = Me(u, u.id == owner_id(s))
    request.state.me = me
    return me


def require_user(request: Request) -> Me:
    me = current_user(request)
    if me is None:
        raise HTTPException(401, "Sign in first")
    return me


def _limit(request: Request) -> None:
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    now = time.time()
    t = _tries.setdefault(ip, [])
    t[:] = [x for x in t if now - x < 600]
    if len(t) >= 20:
        raise HTTPException(429, "Too many tries. Wait ten minutes and try again.")
    t.append(now)


def _start_session(request: Request, user_id: int, body: dict) -> JSONResponse:
    tok = secrets.token_urlsafe(32)
    with _cfg["Session"]() as s:
        s.add(AuthSession(token_hash=_token_hash(tok), user_id=user_id,
                          expires_at=utcnow() + timedelta(days=SESSION_DAYS)))
        s.commit()
    r = JSONResponse(body)
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "") == "https"
    r.set_cookie(COOKIE, tok, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=https, path="/")
    return r


class Creds(BaseModel):
    email: str
    password: str


def _clean(c: Creds) -> tuple[str, str]:
    email = c.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address")
    if len(c.password) < 8 or len(c.password) > 200:
        raise HTTPException(400, "Use a password of at least 8 characters")
    return email, c.password


@router.post("/api/auth/signup")
def signup(c: Creds, request: Request):
    _limit(request)
    email, pw = _clean(c)
    with _cfg["Session"]() as s:
        if s.scalar(select(User).where(User.email == email)):
            raise HTTPException(400, "There's already an account with this email. Sign in instead.")
        u = User(email=email, pw_hash=hash_password(pw))
        s.add(u)
        s.commit()
        uid, is_owner = u.id, u.id == owner_id(s)
        if is_owner:   # the owner takes over the files made before there were accounts
            for wb in s.scalars(select(Workbook).where(Workbook.owner.is_(None))).all():
                wb.owner = uid
            s.commit()
    if _cfg.get("on_new_user"):
        _cfg["on_new_user"](uid, is_owner)
    return _start_session(request, uid, {"ok": True})


@router.post("/api/auth/login")
def login(c: Creds, request: Request):
    _limit(request)
    email = c.email.strip().lower()
    with _cfg["Session"]() as s:
        u = s.scalar(select(User).where(User.email == email))
        ok = bool(u) and check_password(c.password, u.pw_hash)
        uid = u.id if u else None
    if not ok:
        raise HTTPException(400, "That email and password don't match an account")
    return _start_session(request, uid, {"ok": True})


@router.get("/logout")
def logout(request: Request):
    tok = request.cookies.get(COOKIE)
    if tok:
        with _cfg["Session"]() as s:
            a = s.get(AuthSession, _token_hash(tok))
            if a:
                s.delete(a)
                s.commit()
    r = RedirectResponse("/login", status_code=303)
    r.delete_cookie(COOKIE, path="/")
    return r


@router.get("/api/auth/me")
def me(request: Request):
    u = current_user(request)
    return {"signed_in": bool(u), "email": u.email if u else None}


def safe_next(nxt: str | None) -> str:
    nxt = nxt or "/"
    return nxt if nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt else "/"


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str | None = None, mode: str = "signin"):
    if current_user(request):
        return RedirectResponse(safe_next(next), status_code=303)
    from app.workbook import CSS, MARK
    nxt = safe_next(next)
    signup_mode = mode == "signup"
    icon = quote(MARK.replace("currentColor", "#A693C2").replace(' class="mark"', ' xmlns="http://www.w3.org/2000/svg"'))
    return HTMLResponse(f"""<!doctype html><html lang="en" data-theme="pastel"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Sign in · PastelElectric</title>
<link rel="icon" href="data:image/svg+xml,{icon}">
<style>{CSS}{LOGIN_CSS}</style>
<script>(function(){{var t=localStorage.getItem('pe-theme');if(t)document.documentElement.dataset.theme=t;}})();</script></head>
<body><div class="app">
<header class="title"><a class="brand" href="/">{MARK}<b><i class="w1">Pastel</i><i class="w2">Electric</i></b></a>
<span class="tag">The spreadsheet that fills itself in</span><span class="spacer"></span>
<div class="theme" role="group" aria-label="Theme"><button data-t="pastel" onclick="setTheme('pastel')">Pastel</button><button data-t="electric" onclick="setTheme('electric')">Electric</button></div></header>
<main class="auth"><form class="card" id="f" onsubmit="go(event)">
<img class="scout sp" src="/static/scout/dark-wave.png" alt=""><img class="scout se" src="/static/scout/light-wave.png" alt="">
<h1 id="h">{"Create your account" if signup_mode else "Welcome back"}</h1>
<p class="sub" id="sub">{"Your files stay private to you unless you share them." if signup_mode else "Sign in to open your notebooks."}</p>
<label>Email<input id="email" type="email" autocomplete="email" required maxlength="254"></label>
<label>Password<input id="pw" type="password" autocomplete="{"new-password" if signup_mode else "current-password"}" required minlength="8" maxlength="200"></label>
<p class="err" id="err" role="alert"></p>
<button class="go" id="btn">{"Create account" if signup_mode else "Sign in"}</button>
<p class="swap" id="swap">{'Already have an account? <a href="#" onclick="flip(event)">Sign in</a>' if signup_mode else 'New here? <a href="#" onclick="flip(event)">Create an account</a>'}</p>
</form></main></div>
<script>
const root=document.documentElement; let SIGNUP={str(signup_mode).lower()}; const NEXT={nxt!r};
function setTheme(n){{root.dataset.theme=n;localStorage.setItem('pe-theme',n);document.querySelectorAll('.theme button').forEach(b=>b.classList.toggle('on',b.dataset.t===n));}}
setTheme(root.dataset.theme||'pastel');
function flip(e){{e.preventDefault();SIGNUP=!SIGNUP;
  document.getElementById('h').textContent=SIGNUP?'Create your account':'Welcome back';
  document.getElementById('sub').textContent=SIGNUP?'Your files stay private to you unless you share them.':'Sign in to open your notebooks.';
  document.getElementById('btn').textContent=SIGNUP?'Create account':'Sign in';
  document.getElementById('pw').autocomplete=SIGNUP?'new-password':'current-password';
  document.getElementById('swap').innerHTML=SIGNUP?'Already have an account? <a href="#" onclick="flip(event)">Sign in</a>':'New here? <a href="#" onclick="flip(event)">Create an account</a>';
  document.getElementById('err').textContent='';}}
async function go(e){{e.preventDefault();const b=document.getElementById('btn');b.disabled=true;document.getElementById('err').textContent='';
  try{{const r=await fetch(SIGNUP?'/api/auth/signup':'/api/auth/login',{{method:'POST',headers:{{'Content-Type':'application/json'}},
      body:JSON.stringify({{email:document.getElementById('email').value,password:document.getElementById('pw').value}})}});
    const j=await r.json().catch(()=>({{}}));if(!r.ok)throw new Error(j.detail||'Something went wrong');location.href=NEXT;}}
  catch(err){{document.getElementById('err').textContent=err.message;b.disabled=false;}}}}
</script></body></html>""")


LOGIN_CSS = """
body{overflow:auto}
.auth{flex:1;display:flex;align-items:center;justify-content:center;padding:30px 16px}
.card{width:min(420px,100%);background:var(--sheet);border:1px solid var(--line);border-radius:18px;padding:34px 34px 26px;position:relative}
.card .scout{position:absolute;right:-18px;top:-96px;height:130px}
[data-theme=pastel] .card .se,[data-theme=electric] .card .sp{display:none}
.card h1{font:700 28px/1.1 Bricolage,Instrument,sans-serif;margin:0 0 6px;letter-spacing:-.4px}
.card .sub{color:var(--soft);margin:0 0 22px}
.card label{display:block;font-weight:600;font-size:13px;margin-bottom:14px}
.card input{display:block;width:100%;margin-top:6px;padding:10px 12px;border:1px solid var(--line);border-radius:10px;background:var(--cell);font-weight:400}
.card input:focus{outline:none;border-color:var(--selstrong);box-shadow:0 0 0 3px var(--selfill)}
.card .go{width:100%;border:0;border-radius:10px;padding:11px;background:var(--btn);color:var(--btnink);font-weight:600;cursor:pointer;margin-top:4px}
.card .go:disabled{opacity:.6}
.card .err{color:var(--no);min-height:20px;margin:0 0 6px;font-size:13px}
.card .swap{text-align:center;color:var(--soft);margin:16px 0 0;font-size:13px}
.card .swap a{color:var(--brandpurple);font-weight:600}
"""
