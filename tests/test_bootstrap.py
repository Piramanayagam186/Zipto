"""Offline checks for the same private provisioning path used by both servers."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
import stat
from zipfile import ZipFile, ZipInfo

import pytest

from api import main
from src import bootstrap as boot, experiment_view


@pytest.fixture(autouse=True)
def no_remote(monkeypatch):
    monkeypatch.delenv("NIGHT_OWL_DATASET_URL", raising=False)
    monkeypatch.delenv("NIGHT_OWL_ARCHIVE", raising=False)
    monkeypatch.setattr(boot, "HTTPSConnection", lambda *a, **kw: pytest.fail("Unexpected network"))


def test_missing_private_input_and_rejected_source(tmp_path, monkeypatch):
    with pytest.raises(boot.ProvisioningError, match="Dataset missing"):
        boot.ensure_database(tmp_path / "db", tmp_path / "absent")
    monkeypatch.setenv("NIGHT_OWL_DATASET_URL", "https://example.invalid/data.zip")
    with pytest.raises(boot.ProvisioningError, match="source rejected"):
        boot.ensure_database(tmp_path / "db")
    monkeypatch.setenv("NIGHT_OWL_ARCHIVE", "private.zip")
    with pytest.raises(boot.ProvisioningError, match="only one"):
        boot.ensure_database(tmp_path / "db")
    assert not (tmp_path / "db").exists()


@pytest.mark.parametrize("status,length,payload,error", [
    (302, 0, b"", "unavailable"),
    (200, 99, b"", "size limit"),
    (200, None, b"excess", "size limit"),
    (200, 3, b"zip", None),
])
def test_pinned_request(monkeypatch, tmp_path, status, length, payload, error):
    url = "https://example.invalid/v1.zip"
    monkeypatch.setattr(boot, "SOURCE_SHA256", sha256(url.encode()).hexdigest())
    monkeypatch.setattr(boot, "MAX_BYTES", 4)
    response = BytesIO(payload)
    response.status, response.length = status, length

    class Connection:
        def __init__(self, host, timeout):
            assert host == "example.invalid" and timeout == 15

        def request(self, method, path, headers):
            assert (method, path) == ("GET", "/v1.zip")

        def getresponse(self):
            return response

        def close(self):
            response.close()

    monkeypatch.setattr(boot, "HTTPSConnection", Connection)
    path = tmp_path / "input.zip"
    if error:
        with pytest.raises(boot.ProvisioningError, match=error):
            boot._download(url, path)
    else:
        boot._download(url, path)
        assert path.read_bytes() == payload
    assert response.closed


@pytest.mark.parametrize("bad", ["../orders.csv", "/orders.csv", "C:/orders.csv",
                                 "a\\orders.csv", "extra.csv", "link", "duplicate", "missing"])
def test_unsafe_archives(tmp_path, bad):
    path = tmp_path / "bad.zip"
    with ZipFile(path, "w") as z:
        for name in boot.RAW_FILES.values():
            if name != "orders.csv":
                z.writestr(name, b"sample")
        if bad == "link":
            info = ZipInfo("orders.csv")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, "../other")
        elif bad == "duplicate":
            z.writestr("orders.csv", b"x")
            z.writestr("a/orders.csv", b"y")
        elif bad != "missing":
            z.writestr(bad.replace("\\", "/"), b"x")
    if "\\" in bad:
        # Windows normalizes member names on write. Exercise the actual wire bytes.
        path.write_bytes(path.read_bytes().replace(b"a/orders.csv", bad.encode()))
    with pytest.raises(boot.ProvisioningError):
        boot._unpack(path, tmp_path / "raw")
    assert not (tmp_path / "orders.csv").exists()


def test_invalid_input_never_published(tmp_path, monkeypatch):
    path = tmp_path / "bad.zip"
    with ZipFile(path, "w") as z:
        for name in boot.RAW_FILES.values():
            z.writestr(name, b"tampered")
    monkeypatch.setenv("NIGHT_OWL_ARCHIVE", str(path))
    with pytest.raises(boot.ProvisioningError, match="checksum mismatch"):
        boot.ensure_database(tmp_path / "db")
    assert not (tmp_path / "db").exists()
    assert not list(tmp_path.glob(".night-owl-*"))


def test_cold_start_atomic_retry_and_warm_reuse(tmp_path, monkeypatch):
    path = tmp_path / "db"
    manifest = tmp_path / "manifest"
    manifest.write_text(json.dumps({"checksums": {
        name: sha256(b"sample").hexdigest() for name in boot.RAW_FILES.values()}}))
    monkeypatch.setattr(boot, "MANIFEST", manifest)
    with ZipFile(tmp_path / "inputs.zip", "w") as z:
        for name in boot.RAW_FILES.values():
            z.writestr("dataset/" + name, b"sample")
    monkeypatch.setenv("NIGHT_OWL_ARCHIVE", str(tmp_path / "inputs.zip"))
    attempts = []

    def build(raw, out, db):
        attempts.append(db)
        assert raw.is_dir() and not path.exists()
        db.write_bytes(b"partial")
        if len(attempts) == 1:
            raise ValueError("private customer details")
        db.write_bytes(b"ready")

    def validate(db):
        assert db.read_bytes() == b"ready"

    monkeypatch.setattr(boot, "run_phase1_pipeline", build)
    monkeypatch.setattr(boot, "validate_database", validate)
    with pytest.raises(boot.ProvisioningError) as err:
        boot.ensure_database(path)
    assert "customer" not in str(err.value)
    assert not path.exists()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(boot.ensure_database, [path] * 4))
    monkeypatch.delenv("NIGHT_OWL_ARCHIVE")
    boot.ensure_database(path)
    assert len(attempts) == 2
    assert not list(tmp_path.glob(".night-owl-*"))


def test_invalid_existing_database_is_preserved_and_unhealthy(tmp_path, monkeypatch):
    path = tmp_path / "broken.duckdb"
    path.write_bytes(b"damaged")
    with pytest.raises(boot.ProvisioningError, match="unreadable"):
        boot.ensure_database(path)
    assert path.read_bytes() == b"damaged"
    monkeypatch.setattr(main, "DUCKDB_PATH", path)
    with pytest.raises(main.HTTPException) as err:
        main.health()
    assert err.value.status_code == 503


def test_changed_experiment_release_is_rejected(monkeypatch):
    monkeypatch.setattr(experiment_view, "RELEASE_SHA256", "0" * 64)
    with pytest.raises(experiment_view.ReportUnavailable):
        experiment_view.load_experiment()
