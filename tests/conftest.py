import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.auth import AuthSettings  # noqa: E402
from app.main import create_app  # noqa: E402
from logic import auth_rules as r  # noqa: E402

TESTER = "tester@shepherdsecurity.mn"
ACCOUNTS = {
    "ok": {"email": TESTER, "hd": "shepherdsecurity.mn", "name": "Tester"},
    "not-listed": {"email": "other@shepherdsecurity.mn", "hd": "shepherdsecurity.mn", "name": "Other"},
    "outside": {"email": "someone@example.com", "hd": "", "name": "Someone"},
}


@pytest.fixture
def make_client(tmp_path):
    def make(secret="s3", data_dir=None):
        s = AuthSettings(client_id="cid", allowed_emails=r.parse_allowed_emails(TESTER), session_secret=secret,
                         exchange=lambda code, _s: ACCOUNTS[code])
        return TestClient(create_app(s, data_dir or tmp_path / "data"), base_url="https://testserver", follow_redirects=False)
    return make


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def signed_in(client):
    client.cookies.set(r.SESSION_COOKIE, r.sign_session(TESTER, "s3", name="Tester"))
    return client
