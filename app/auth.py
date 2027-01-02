"""Google sign-in for the whole app: login page, code exchange, session cookie, gate.

Copied from SheepGate (same Google client as SheepImages). Wire it in with `install_auth(app, settings)`.
"""
import json
import os
from dataclasses import dataclass
from typing import Callable, Optional

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from logic import auth_rules as rules

SIGN_IN_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SheepShed: sign in</title><script src="https://accounts.google.com/gsi/client" async></script>
<style>body{{font-family:system-ui,sans-serif;background:#F0E6D5;color:#092226;display:grid;place-items:center;min-height:100vh;margin:0;padding:16px;box-sizing:border-box}}
.signin{{background:#fff;border:1px solid #9DBEB8;border-radius:14px;box-shadow:0 4px 18px rgba(9,34,38,.12);max-width:420px;width:100%;box-sizing:border-box;padding:32px 24px;text-align:center}}
.signin svg{{width:72px;height:72px;border-radius:16px}}.signin h1{{margin:14px 0 6px;font-size:1.6rem;color:#092226}}
.muted{{color:#5a5a52;margin:0 0 20px}}.err{{color:#DD2428;min-height:1.2em;margin:0 0 12px}}
.signin button{{display:block;width:100%;background:#DD2428;color:#fff;border:0;border-radius:8px;padding:.85rem 1rem;font-size:1rem;cursor:pointer;margin-top:10px}}
.signin button:disabled{{opacity:.6;cursor:default}}
.signin button.alt{{background:#fff;color:#092226;border:1px solid #9DBEB8}}
[hidden]{{display:none!important}}</style></head>
<body><main class="signin"><svg viewBox="0 0 72 72" aria-label="SheepShed"><rect width="72" height="72" fill="#092226"/>
<path d="M36 13 60 29v30H12V29z" fill="#DD2428"/><path d="M22 34h28M22 44h28M22 54h28" fill="none" stroke="#F0E6D5" stroke-width="4" stroke-linecap="round"/></svg>
<h1>SheepShed</h1><p class="muted">Sign in with your shepherdsecurity.mn account.</p><p class="err" id="err">{error}</p>
<button id="again" class="alt" hidden></button><button id="go">Sign in with Google</button></main>
<script>
const CLIENT_ID={client_id};
let known='';try{{known=localStorage.getItem('ss.email')||'';}}catch(e){{}}
const C=window.Capacitor,native=C&&C.isNativePlatform&&C.isNativePlatform()?C.Plugins.NativeSignIn:null;
const fail=t=>{{document.getElementById('err').textContent=t;}};
const UNFINISHED="Sign-in didn't finish. Try again.",OFFLINE="Couldn't reach SheepShed. Check your connection and try again.";
let tapped=null,label='';
function done(message){{if(tapped){{tapped.textContent=label;tapped=null;}}
  for(const b of document.querySelectorAll('.signin button'))b.disabled=false;fail(message);}}
async function finish(body){{let x;
  try{{x=await fetch('/auth/exchange',{{method:'POST',headers:{{'Content-Type':'application/json','X-SS':'1'}},body:JSON.stringify(body)}});}}
  catch(e){{done(OFFLINE);return;}}
  const j=await x.json().catch(()=>({{}}));
  if(x.ok){{try{{localStorage.setItem('ss.email',j.email||'');}}catch(e){{}}location.replace('/');}}else done(j.detail||'Sign-in failed.');}}
function loadGoogle(){{const s=document.createElement('script');s.src='https://accounts.google.com/gsi/client';s.async=true;document.head.appendChild(s);}}
function start(button,hint){{
  if(tapped)return;
  fail('');tapped=button;label=button.textContent;button.textContent='Signing in...';
  for(const b of document.querySelectorAll('.signin button'))b.disabled=true;
  try{{
    if(native){{native.signIn({{serverClientId:CLIENT_ID,scope:{scope}}}).then(r=>finish({{code:r.code,source:'android'}}))
      .catch(e=>{{const m=String(e&&e.message||e);done(/cancel/i.test(m)?UNFINISHED:m);}});return;}}
    if(!(window.google&&google.accounts&&google.accounts.oauth2)){{loadGoogle();done("Google sign-in didn't load. Check your connection and try again.");return;}}
    const o={{client_id:CLIENT_ID,scope:{scope},ux_mode:'popup',hosted_domain:'shepherdsecurity.mn',
      callback:r=>{{if(r.code)finish({{code:r.code}});else done(UNFINISHED);}},
      error_callback:e=>done(e&&e.type==='popup_failed_to_open'?'Your browser blocked the Google window. Allow pop-ups for this site and try again.':UNFINISHED)}};
    if(hint)o.login_hint=hint;google.accounts.oauth2.initCodeClient(o).requestCode();
  }}catch(e){{done(UNFINISHED);}}}}
document.getElementById('go').onclick=e=>start(e.currentTarget,'');
if(known&&!native){{const b=document.getElementById('again');b.hidden=false;b.textContent='Continue as '+known;b.onclick=()=>start(b,known);}}
</script></body></html>"""


@dataclass
class AuthSettings:
    client_id: str = ""
    client_secret: str = ""
    allowed_emails: frozenset = frozenset()
    session_secret: str = ""
    hosted_domain: str = "shepherdsecurity.mn"
    # Swapped for a fake in tests: code -> {"email", "name", "hd"}
    exchange: Optional[Callable[[str, "AuthSettings"], dict]] = None

    @classmethod
    def from_env(cls) -> "AuthSettings":
        e = os.environ.get
        return cls(client_id=e("GOOGLE_CLIENT_ID", ""), client_secret=e("GOOGLE_CLIENT_SECRET", ""),
                   allowed_emails=rules.parse_allowed_emails(e("ALLOWED_EMAILS", "")),
                   session_secret=e("SESSION_SECRET", ""))


def _post_token(code: str, s: AuthSettings, redirect_uri: str, post=None):
    import requests
    return (post or requests.post)("https://oauth2.googleapis.com/token", data={
        "code": code, "client_id": s.client_id, "client_secret": s.client_secret,
        "redirect_uri": redirect_uri, "grant_type": "authorization_code"}, timeout=15)


def _is_redirect_mismatch(r) -> bool:
    try:
        return r.status_code == 400 and "redirect_uri_mismatch" in json.dumps(r.json())
    except ValueError:
        return False


def google_exchange(code: str, s: AuthSettings, origin: str = "", post=None, app: bool = False) -> dict:
    """Trade the popup's code for tokens at Google (the only network call here).

    Tries redirect_uri "postmessage" first; on redirect_uri_mismatch retries with the
    page's origin, like SheepImages' exchange().
    A code from the Android app has no redirect URI at all, so it is sent once with an empty one
    (codes are single-use: a wrong first guess would burn it).
    """
    import base64
    r = _post_token(code, s, "" if app else "postmessage", post)
    if not app and origin and _is_redirect_mismatch(r):
        r = _post_token(code, s, origin, post)
    r.raise_for_status()
    t = r.json()
    part = t["id_token"].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    return {"email": claims.get("email", ""), "hd": claims.get("hd", ""), "name": claims.get("given_name") or claims.get("name", "")}


def install_auth(app: FastAPI, s: AuthSettings) -> None:
    """Gate every page and API except /health and /auth/*; add the sign-in routes."""
    router = APIRouter(prefix="/auth")

    @router.get("/login", response_class=HTMLResponse)
    def login(message: str = ""):
        import html
        return SIGN_IN_PAGE.format(error=html.escape(message), client_id=json.dumps(s.client_id), scope=json.dumps(rules.GOOGLE_SCOPES))

    @router.post("/exchange")
    async def exchange(request: Request):
        if request.headers.get("x-ss") != "1":  # simple CSRF guard
            return JSONResponse({"detail": "Bad request."}, status_code=400)
        body = await request.json()
        code = body.get("code", "")
        try:
            info = s.exchange(code, s) if s.exchange else google_exchange(code, s, origin=request.headers.get("origin", ""), app=body.get("source") == "android")
        except Exception:
            return JSONResponse({"detail": "Google sign-in failed. Please try again."}, status_code=401)
        email = info.get("email", "")
        if (s.hosted_domain and info.get("hd") != s.hosted_domain) or not rules.is_allowed(email, s.allowed_emails):
            return JSONResponse({"detail": "This account isn't on the list. Ask Shepherd Security for access."}, status_code=403)
        resp = JSONResponse({"email": email})
        resp.set_cookie(rules.SESSION_COOKIE, rules.sign_session(email, s.session_secret, name=info.get("name", "")), max_age=rules.SESSION_SECONDS, **rules.COOKIE_FLAGS)
        return resp

    @router.post("/logout")
    def logout():
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(rules.SESSION_COOKIE, path="/")
        return resp

    @router.get("/me")
    def me(request: Request):
        return {"email": request.state.user}

    app.include_router(router)

    @app.middleware("http")
    async def gate(request: Request, call_next):
        path = request.url.path
        if path == "/auth/me" or not rules.is_public_path(path):
            info = rules.session_info(request.cookies.get(rules.SESSION_COOKIE, ""), s.session_secret)
            email = info["email"] if info else None
            if email is None or not rules.is_allowed(email, s.allowed_emails):
                wants_page = "text/html" in request.headers.get("accept", "")
                if wants_page and request.method == "GET":
                    return RedirectResponse("/auth/login", status_code=303)
                return JSONResponse({"detail": "Sign in required."}, status_code=401)
            request.state.user = email
            request.state.name = info["name"]
        return await call_next(request)
