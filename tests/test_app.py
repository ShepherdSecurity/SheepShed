import json
import re

from app.main import STATIC, build_info
from logic import auth_rules as r

TESTER = "tester@shepherdsecurity.mn"
X = {"x-ss": "1"}


def test_not_signed_in_is_refused(client):
    page = client.get("/", headers={"accept": "text/html"})
    assert page.status_code == 303 and page.headers["location"] == "/auth/login"
    assert client.get("/").status_code == 401
    for path in ("/auth/me", "/docs", "/openapi.json", *("/" + f for f in STATIC)):
        assert client.get(path).status_code == 401, path


def test_only_health_and_auth_are_open(client):
    assert client.get("/auth/login").status_code == 200
    h = client.get("/health")
    assert h.status_code == 200 and h.json()["status"] == "ok" and h.json()["version"]


def test_accounts_not_on_the_list_are_refused(client):
    for code in ("not-listed", "outside"):
        res = client.post("/auth/exchange", json={"code": code}, headers=X)
        assert res.status_code == 403 and "set-cookie" not in res.headers


def test_allowed_account_signs_in_stays_in_and_signs_out(client):
    assert client.post("/auth/exchange", json={"code": "ok"}).status_code == 400  # no CSRF header
    res = client.post("/auth/exchange", json={"code": "ok"}, headers=X)
    assert res.status_code == 200
    flags = res.headers["set-cookie"].lower()
    assert all(f in flags for f in ("httponly", "secure", "samesite=lax", "max-age=15552000"))
    assert client.get("/auth/me").json() == {"email": TESTER}
    client.post("/auth/logout")
    assert client.get("/auth/me").status_code == 401


def test_forged_expired_or_unsigned_cookies_are_refused(client, make_client):
    def refused(c, cookie):
        c.cookies.clear()
        c.cookies.set(r.SESSION_COOKIE, cookie)
        return c.get("/").status_code == 401
    assert refused(client, r.sign_session(TESTER, "wrong"))
    assert refused(client, r.sign_session(TESTER, "s3", now=0))
    assert refused(client, r.sign_session("other@shepherdsecurity.mn", "s3"))
    assert refused(client, "junk")
    assert refused(make_client(secret=""), r.sign_session(TESTER, ""))  # SESSION_SECRET left blank: nobody gets in


def test_empty_shed_page(signed_in):
    html = signed_in.get("/").text
    assert "Your shed is empty" in html and html.count('id="add-first"') == 1
    assert 'name="viewport"' in html
    for f in re.findall(r'"/(app\.(?:js|css)\?v=\w+)"', html):
        assert signed_in.get("/" + f).status_code == 200
    assert signed_in.get("/api/shelf").json()["products"] == []


def test_it_can_go_on_the_home_screen(signed_in):
    html = signed_in.get("/").text
    assert 'rel="manifest"' in html and 'rel="apple-touch-icon"' in html
    m = signed_in.get("/manifest.webmanifest").json()
    assert m["display"] == "standalone" and {"192x192", "512x512"} <= {i["sizes"] for i in m["icons"]}
    for icon in m["icons"]:
        assert signed_in.get(icon["src"]).content.startswith(b"\x89PNG")


def test_health_reports_the_running_commit_and_date(tmp_path):
    (tmp_path / "VERSION").write_text("1.2.3\n")
    assert build_info(tmp_path) == {"version": "1.2.3"}
    (tmp_path / "BUILD.json").write_text(json.dumps({"commit": "abc", "updatedAt": "2026-12-28T08:00:00-06:00"}))
    assert build_info(tmp_path) == {"version": "1.2.3", "commit": "abc", "updatedAt": "2026-12-28T08:00:00-06:00"}
    (tmp_path / "BUILD.json").write_text("half a fi")
    assert build_info(tmp_path) == {"version": "1.2.3"}


def test_continue_button_stays_hidden_until_an_account_is_known(client):
    html = client.get("/auth/login").text
    assert "[hidden]{display:none!important}" in html
    assert re.search(r'<button id="again"[^>]*\shidden></button>', html)
