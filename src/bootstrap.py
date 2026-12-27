"""Private, one-time provisioning of the verified Night Owl v1.1 database."""
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import duckdb
from filelock import FileLock, Timeout

from src.config import DUCKDB_PATH, PROJECT_ROOT, RAW_DATA_DIR, RAW_FILES
from src.db import run_phase1_pipeline
from src.ingestion import compute_raw_file_checksums

# Pin the entire organizer URL without publishing a direct link to the raw archive.
SOURCE_SHA256 = "9f0ac24f7bd7c399fb7b3351812c6341a41cc12b51bb530e2cfa50416ffd2434"
MAX_BYTES = 48 * 1024 * 1024
CHUNK = 128 * 1024
MANIFEST = PROJECT_ROOT / "submission" / "data-quality.json"


class ProvisioningError(Exception):
    """Only fixed, operator-actionable messages may cross into the UI."""


def _download(url: str, path: Path) -> None:
    if sha256(url.encode()).hexdigest() != SOURCE_SHA256:
        raise ProvisioningError("Dataset source rejected. Configure the exact organizer v1.1 URL.")
    parsed = urlsplit(url)
    conn = HTTPSConnection(parsed.hostname, timeout=15)
    deadline = monotonic() + 90
    try:
        conn.request("GET", parsed.path, headers={"Accept-Encoding": "identity"})
        with conn.getresponse() as response:
            if response.status != 200:  # No redirects or alternate hosts.
                raise ProvisioningError("Organizer download unavailable. Check access or provision privately.")
            if response.length is not None and response.length > MAX_BYTES:
                raise ProvisioningError("Dataset download exceeds the size limit.")
            with path.open("xb") as out:
                while True:
                    if monotonic() > deadline:
                        raise ProvisioningError("Dataset download timed out. Retry later.")
                    block = response.read1(CHUNK)
                    if not block:
                        break
                    if out.tell() + len(block) > MAX_BYTES:
                        raise ProvisioningError("Dataset download exceeds the size limit.")
                    out.write(block)
    except ProvisioningError:
        raise
    except Exception:
        raise ProvisioningError("Dataset download failed. Check network access or provision privately.") from None
    finally:
        conn.close()


def _unpack(archive: Path, dest: Path) -> None:
    """Accept a flat archive or one wrapper directory. Never use ZIP names as paths."""
    invalid = "Invalid v1.1 archive. Check its contents and size."
    if not archive.is_file() or archive.stat().st_size > MAX_BYTES:
        raise ProvisioningError(invalid)
    dest.mkdir(mode=0o700)
    names = set(RAW_FILES.values())
    total = 0
    with ZipFile(archive) as z:
        if len(z.infolist()) > len(names) + 1:
            raise ProvisioningError(invalid)
        for info in z.infolist():
            original = info.orig_filename
            parts = original.removesuffix("/").split("/")
            kind = stat.S_IFMT(info.external_attr >> 16)
            if (len(parts) > 2 or any(p in {"", ".", ".."} for p in parts)
                    or any(c in original for c in ("\\", ":", "\x00"))
                    or info.flag_bits & 1 or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
                raise ProvisioningError(invalid)
            if info.is_dir():
                if len(parts) != 1 or kind not in (0, stat.S_IFDIR) or info.file_size:
                    raise ProvisioningError(invalid)
                continue
            name = parts[-1]
            if (name not in names or kind not in (0, stat.S_IFREG)
                    or info.file_size > MAX_BYTES - total):
                raise ProvisioningError(invalid)
            names.remove(name)
            with z.open(info) as source, (dest / name).open("xb") as target:
                while block := source.read(CHUNK):
                    total += len(block)
                    if total > MAX_BYTES:
                        raise ProvisioningError(invalid)
                    target.write(block)
    if names:
        raise ProvisioningError(invalid)


def _inputs(work: Path, raw: Path) -> Path:
    url = os.getenv("NIGHT_OWL_DATASET_URL")
    private = os.getenv("NIGHT_OWL_ARCHIVE")
    if url and private:
        raise ProvisioningError("Configure only one dataset source.")
    if url or private:
        archive = Path(private) if private else work / "source.zip"
        if url:
            _download(url, archive)
        raw = work / "raw"
        _unpack(archive, raw)
    if not raw.is_dir():
        raise ProvisioningError("Dataset missing. Configure an authorized source or provide the nine v1.1 files.")
    expected = json.loads(MANIFEST.read_bytes())["checksums"]
    if (set(expected) != set(RAW_FILES.values()) or any(p.is_symlink() for p in raw.iterdir())
            or compute_raw_file_checksums(raw) != expected):
        raise ProvisioningError("Dataset checksum mismatch. Restore the original v1.1 files.")
    return raw


@lru_cache(maxsize=4)
def _validate(path: Path, revision: tuple[int, int, int]) -> None:
    # Cheap on a warm deployment. Do not resample experiments or read individual rows.
    with duckdb.connect(str(path), read_only=True) as db:
        counts = db.execute("""
            SELECT (SELECT count(*) FROM v_orders_delivered),
                   (SELECT count(*) FROM v_orders_post_launch_delivered),
                   (SELECT count(*) FROM v_orders_post_launch_night_delivered),
                   (SELECT count(*) FROM store_night_spine),
                   (SELECT sum(fixed_night_cost_inr) FROM store_night_spine),
                   (SELECT count(*) FROM experiment_assignment_clean)
        """).fetchone()
    if counts != (316981, 173726, 29343, 896, 2060800, 42000):
        raise ProvisioningError("Prepared database does not match the v1.1 release.")


def validate_database(path: Path = DUCKDB_PATH) -> None:
    try:
        s = path.stat()
        _validate(path, (s.st_mtime_ns, s.st_ctime_ns, s.st_size))
    except (OSError, duckdb.Error):
        raise ProvisioningError("Prepared database unreadable. Restore it or rebuild from verified inputs.") from None


def ensure_database(path: Path = DUCKDB_PATH, raw: Path = RAW_DATA_DIR) -> None:
    """Publish only a checked, closed database and discard all temporary inputs."""
    if path.is_file():
        validate_database(path)
        return
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with FileLock(str(path) + ".lock", timeout=240):
            if not path.is_file():
                with TemporaryDirectory(prefix=".night-owl-", dir=path.parent) as tmp:
                    work = Path(tmp)
                    source = _inputs(work, raw)
                    staged = work / path.name
                    run_phase1_pipeline(source, work / "processed", staged)
                    validate_database(staged)
                    staged.chmod(0o600)
                    os.replace(staged, path)
            validate_database(path)
    except Timeout:
        raise ProvisioningError("Another process is preparing the data. Retry in a moment.") from None
    except ProvisioningError:
        raise
    except Exception:
        # Upstream validation errors may include customer samples or private paths.
        raise ProvisioningError("Initialization failed. Check the archive, release files and writable storage.") from None


if __name__ == "__main__":
    try:
        ensure_database()
    except ProvisioningError as exc:
        raise SystemExit(str(exc)) from None
    print("Night Owl v1.1 database ready.")
