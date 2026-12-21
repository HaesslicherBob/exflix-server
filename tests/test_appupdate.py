import hashlib
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from recommender import appupdate, config

APP = "com.haesslicherbob.exflix"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "APP_UPDATE_DIR", str(tmp_path))
    app = FastAPI()
    app.include_router(appupdate.build_router())
    c = TestClient(app)
    c.dir = tmp_path
    return c


def test_ohne_datei_404(client):
    assert client.get("/api/v1/app/update", params={"app": APP}).status_code == 404


def test_update_und_download(client):
    data = b"PK\x03\x04apk" * 100
    (client.dir / f"{APP}.apk").write_bytes(data)
    (client.dir / f"{APP}.json").write_text(json.dumps({"version_code": 13, "version_name": "1.3.0", "notes": "Neu", "signature": "QUJD"}))
    r = client.get("/api/v1/app/update", params={"app": APP})
    assert r.status_code == 200
    j = r.json()
    assert (j["version_code"], j["version_name"], j["size"]) == (13, "1.3.0", len(data))
    assert j["sha256"] == hashlib.sha256(data).hexdigest() and j["signature"] == "QUJD"
    d = client.get(j["url"])
    assert d.status_code == 200 and d.content == data


def test_kaputte_metadaten_und_ungueltige_id(client):
    (client.dir / f"{APP}.apk").write_bytes(b"x")
    (client.dir / f"{APP}.json").write_text("kaputt")
    assert client.get("/api/v1/app/update", params={"app": APP}).status_code == 404
    assert client.get("/api/v1/app/update", params={"app": "../etc/passwd"}).status_code == 400
    assert client.get("/api/v1/app/apk/..%2Fx.apk").status_code in (400, 404)
