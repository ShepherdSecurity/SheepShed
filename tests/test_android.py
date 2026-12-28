import json
import shutil
import subprocess
from pathlib import Path

import pytest

import app.auth as auth
from app.android import APK, fetch_release, pick_newest, start_fetching

ROOT = Path(__file__).resolve().parent.parent
X = {"x-ss": "1"}


def release(version, draft=False, asset=APK, size=3):
    return {"tag_name": "android-v" + version, "draft": draft, "assets": [{"name": asset, "url": "u/" + version, "size": size}]}


class Reply:
    def __init__(self, data):
        self.data, self.content = data, data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def github(releases, body=b"apk"):
    asked = []

    def get(url, **kw):
        asked.append(url)
        return Reply(releases if "releases?" in url else body)
    return get, asked


def test_picks_the_highest_published_release_with_the_apk():
    found = pick_newest([release("1.9.0"), release("1.10.0"), release("2.0.0", draft=True), release("3.0.0", asset="other.apk"), {"tag_name": "v9"}])
    assert found[0] == "1.10.0" and pick_newest([]) is None


def test_fetches_once_and_keeps_the_good_copy_when_something_goes_wrong(tmp_path):
    get, asked = github([release("1.0.1")])
    assert fetch_release(tmp_path, "tok", get)
    assert (tmp_path / APK).read_bytes() == b"apk"
    assert json.loads((tmp_path / "version.json").read_text()) == {"version": "1.0.1", "code": 10001}
    assert not fetch_release(tmp_path, "tok", get) and asked.count("u/1.0.1") == 1

    assert not fetch_release(tmp_path, "tok", github([release("1.0.2", size=99)])[0])

    def down(url, **kw):
        raise OSError("no network")
    assert not fetch_release(tmp_path, "tok", down)
    assert json.loads((tmp_path / "version.json").read_text())["version"] == "1.0.1"


def test_no_token_means_no_fetching(tmp_path):
    start_fetching(tmp_path, "")()


def test_apk_and_version_need_a_sign_in(client, signed_in, tmp_path):
    folder = tmp_path / "data" / "android"
    assert signed_in.get("/android/SheepShed.apk").status_code == 404
    folder.mkdir(parents=True)
    (folder / APK).write_bytes(b"apk")
    (folder / "version.json").write_text('{"version":"1.0.0","code":10000}')
    res = signed_in.get("/android/SheepShed.apk")
    assert res.content == b"apk" and "attachment" in res.headers["content-disposition"]
    assert signed_in.get("/android/version.json").json()["code"] == 10000
    signed_in.cookies.clear()
    for f in (APK, "version.json"):
        assert signed_in.get("/android/" + f).status_code == 401


def test_an_app_code_is_sent_once_with_an_empty_redirect_uri(client, monkeypatch):
    sent = []

    class Token:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            import base64
            claims = {"email": "tester@shepherdsecurity.mn", "hd": "shepherdsecurity.mn"}
            return {"id_token": "x." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode() + ".y"}

    def post(code, s, redirect_uri, post=None):
        sent.append(redirect_uri)
        return Token()
    monkeypatch.setattr(auth, "_post_token", post)
    s = auth.AuthSettings(client_id="cid")
    assert auth.google_exchange("c", s, origin="https://x", app=True)["email"] == "tester@shepherdsecurity.mn"
    assert sent == [""]
    auth.google_exchange("c", s)
    assert sent == ["", "postmessage"]


def test_the_exchange_route_still_refuses_accounts_not_on_the_list(client):
    res = client.post("/auth/exchange", json={"code": "not-listed", "source": "android"}, headers=X)
    assert res.status_code == 403 and "set-cookie" not in res.headers
    assert client.post("/auth/exchange", json={"code": "ok", "source": "android"}, headers=X).status_code == 200


@pytest.mark.skipif(not (ROOT / "android").is_dir(), reason="the Docker image leaves android/ out")
def test_the_android_project_matches_the_spec():
    cfg = json.loads((ROOT / "android" / "capacitor.config.json").read_text())
    assert cfg["appId"] == "mn.shepherdsecurity.sheepshed" and cfg["server"]["url"] == "https://sheepshed.fd-fantasy.com"
    manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text()
    assert "android.permission.CAMERA" in manifest and ".fileprovider" in manifest
    assert "mn.shepherdsecurity.sheepshed" in (ROOT / "android/app/build.gradle").read_text()
