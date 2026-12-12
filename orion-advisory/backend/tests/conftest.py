import io
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import db
from seed import data, seed

PASSWORD = "ReconcileDemo!2026"


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    """Migrate and seed once; each test gets a private copy."""
    root = tmp_path_factory.mktemp("template")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("RECONCILIATION_DEV_PASSWORD", PASSWORD)
        patch.setenv("RECONCILIATION_ENV", "development")
        seed.initialise(f"sqlite:///{(root / 'seed.db').as_posix()}", root / "data")
        db.get_engine().dispose()
    return root


@pytest.fixture
def env(template, tmp_path, monkeypatch):
    shutil.copy(template / "seed.db", tmp_path / "test.db")
    url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("RECONCILIATION_DATA_DIR", str(template / "data"))
    monkeypatch.setenv("RECONCILIATION_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.setenv("RECONCILIATION_AI_MODE", "local")
    db.configure(url)
    yield template / "data"
    db.get_engine().dispose()


@pytest.fixture
def session(env):
    with db.SessionLocal() as s:
        yield s


class Api:
    def __init__(self, data_dir):
        self.client = TestClient(app)
        self.data_dir = data_dir
        self._tokens = {}

    def headers(self, who):
        if who not in self._tokens:
            reply = self.client.post("/api/auth/login", json={"username": who, "password": PASSWORD})
            assert reply.status_code == 200, reply.text
            self._tokens[who] = {"Authorization": f"Bearer {reply.json()['token']}"}
        return self._tokens[who]

    def get(self, path, who="analyst"):
        return self.client.get("/api" + path, headers=self.headers(who))

    def post(self, path, body=None, who="analyst"):
        return self.client.post("/api" + path, headers=self.headers(who), json=body)

    def upload(self, name="QID-28638_sample_scrub.xlsx", content=None, mapping=None, who="analyst"):
        content = content or (self.data_dir / "sample_uploads" / name).read_bytes()
        if mapping is None:
            preview = self.client.post("/api/uploads/preview", headers=self.headers("analyst"),
                                       files={"file": (name, io.BytesIO(content))})
            assert preview.status_code == 200, preview.text
            mapping = preview.json()["suggested_mapping"]
        return self.client.post("/api/uploads", headers=self.headers(who), files={"file": (name, io.BytesIO(content))},
                                data={"mapping": json.dumps(mapping), "household_id": 1, "person_id": 1})

    def rows(self):
        """Uploaded rows only, by source row number."""
        return {r["source_row_number"]: r for r in self.get("/workbench").json()["rows"]
                if r["source_type"] == "UPLOADED"}

    def history(self, query="account_id=1"):
        return {r["transaction_id"]: r for r in self.get(f"/workbench?{query}").json()["rows"]
                if r["source_type"] == "HISTORY" and "DUPLICATE" not in r["correction_reason"]}

    def act(self, ident, action, who="analyst", **body):
        return self.post(f"/workbench/{ident}/action", {"action": action, **body}, who)

    def approve(self, ident):
        assert self.act(ident, "accept").status_code == 200
        assert self.act(ident, "approve", "checker").status_code == 200


@pytest.fixture
def api(env):
    return Api(env)


@pytest.fixture
def uploaded(api):
    reply = api.upload()
    assert reply.status_code == 200, reply.text
    api.batch = reply.json()
    return api


def scrub_csv(rows):
    """CSV bytes for a list of {column: value} overrides on a valid base row."""
    import csv

    base = data.scrub_rows()[0]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=data.SCRUB_COLUMNS)
    writer.writeheader()
    writer.writerows([{**base, **r} for r in rows])
    return out.getvalue().encode()
