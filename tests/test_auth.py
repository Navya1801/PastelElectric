"""Sign-in, private files and sharing, like Google Sheets."""
from tests.test_api import OWNER, another, make_client


def test_signed_out_people_are_sent_to_sign_in(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch, email=None)
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    assert c.get("/companies", follow_redirects=False).status_code == 303
    assert c.get("/api/table").status_code == 401
    assert c.get("/api/files").status_code == 401
    assert c.get("/login").status_code == 200
    assert c.get("/health").status_code == 200


def test_sign_up_sign_in_and_wrong_password(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch, email=None)
    assert c.post("/api/auth/signup", json={"email": "a@example.com", "password": "short"}).status_code == 400
    assert c.post("/api/auth/signup", json={"email": "a@example.com", "password": "long enough 1"}).status_code == 200
    assert c.post("/api/auth/signup", json={"email": "A@example.com", "password": "long enough 1"}).status_code == 400
    assert c.get("/api/auth/me").json()["email"] == "a@example.com"
    c.get("/logout")
    assert c.get("/api/auth/me").json()["signed_in"] is False
    assert c.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong password"}).status_code == 400
    assert c.post("/api/auth/login", json={"email": "a@example.com", "password": "long enough 1"}).status_code == 200


def test_files_are_private_until_shared(tmp_path, monkeypatch):
    owner = make_client(tmp_path, monkeypatch)
    f = owner.post("/api/files", json={"name": "Plans"}).json()
    guest = another(owner, "guest@example.com")
    # the guest can't open the owner's file or notebook, and gets a notebook of their own
    assert guest.get(f"/api/files/{f['id']}").status_code == 404
    assert guest.get("/api/table?nb=main").status_code == 404
    assert guest.get("/companies?nb=main").status_code == 404
    mine = guest.get("/api/files").json()
    assert mine[0]["id"].startswith("nb-") and all(x["id"] != f["id"] for x in mine)
    t = guest.get("/api/table").json()
    assert t["access"] == "owner" and [r["cells"][0] for r in t["rows"]][:3] == ["Razorpay", "Delhivery", "Freshworks"]
    assert t["rows"][0]["cells"][2]                                           # the samples come with a note
    # shared as a viewer: can read, can't change, can't reshare
    assert owner.post(f"/api/files/{f['id']}/sharing", json={"email": "guest@example.com", "role": "view"}).status_code == 200
    got = guest.get(f"/api/files/{f['id']}").json()
    assert got["access"] == "view" and got["owner_email"] == OWNER
    assert guest.put(f"/api/files/{f['id']}", json={"name": "hacked"}).status_code == 403
    assert guest.get(f"/api/files/{f['id']}/sharing").status_code == 403
    assert [x["id"] for x in guest.get("/api/files-shared").json()] == [f["id"]]
    # as an editor: can change it, still can't delete it
    owner.post(f"/api/files/{f['id']}/sharing", json={"email": "guest@example.com", "role": "edit"})
    assert guest.put(f"/api/files/{f['id']}", json={"name": "Plans v2"}).status_code == 200
    assert guest.delete(f"/api/files/{f['id']}").status_code == 403
    # access removed
    owner.post(f"/api/files/{f['id']}/sharing", json={"email": "guest@example.com", "role": "remove"})
    assert guest.get(f"/api/files/{f['id']}").status_code == 404


def test_sharing_the_agent_notebook_and_links(tmp_path, monkeypatch):
    owner = make_client(tmp_path, monkeypatch)
    owner.post("/api/cell", json={"row": 0, "column": "Company", "value": "Acme"})
    guest = another(owner, "lh2@example.com")
    assert guest.get("/api/table?nb=main").status_code == 404
    owner.post("/api/files/main/sharing", json={"email": "lh2@example.com", "role": "view"})
    t = guest.get("/api/table?nb=main").json()
    assert t["access"] == "view" and t["rows"][0]["cells"][0] == "Acme"
    assert guest.post("/api/cell?nb=main", json={"row": 1, "column": "Company", "value": "Spam"}).status_code == 403
    assert guest.get("/companies?nb=main").status_code == 200
    # anyone with the link, signed out too
    f = owner.post("/api/files", json={"name": "Public list"}).json()
    anon = make_client.__globals__["TestClient"](owner.app_module.app)
    assert anon.get(f"/api/files/{f['id']}").status_code == 401
    owner.post(f"/api/files/{f['id']}/sharing", json={"link_access": "view"})
    assert anon.get(f"/api/files/{f['id']}").json()["access"] == "view"
    assert anon.put(f"/api/files/{f['id']}", json={"name": "x"}).status_code == 403
    assert anon.get(f"/file/{f['id']}").status_code == 200


def test_only_the_owner_email_gets_the_old_files(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch, email=None)
    m = c.app_module
    from app.db import Workbook
    with m.Session() as s:
        s.add(Workbook(id="old1", kind="file", name="Made before sign-in", sheets=[]))
        s.commit()
    first = another(c, "stranger@example.com")              # signs up first, but isn't OWNER_EMAIL
    assert first.get("/api/files/old1").status_code == 404
    owner = another(c, OWNER)
    assert owner.get("/api/files/old1").json()["access"] == "owner"
    assert owner.get("/api/table").json()["notebook"] == "main"


def test_templates_and_home(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    f = c.post("/api/files", json={"template": "monthly-budget"}).json()
    assert f["name"] == "Monthly budget" and f["sheets"][0]["cells"][0][0] == "Category"
    assert c.post("/api/files", json={"template": "nope"}).status_code == 400
    assert "Good" in c.get("/").text or "greet" in c.get("/").text


def test_notebook_given_to_an_account_is_theirs(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch, email=None)
    m = c.app_module
    me = another(c, "me@example.com")
    from app.db import User, Workbook
    with m.Session() as s:
        uid = s.query(User).filter_by(email="me@example.com").one().id
        wb = s.get(Workbook, "main") or Workbook(id="main", kind="main", name="Company research", sheets=[])
        wb.owner = uid
        s.merge(wb)
        s.commit()
    assert me.get("/api/table").json()["notebook"] == "main"
    other = another(c, "other@example.com")
    assert other.get("/api/table?nb=main").status_code == 404
