"""File storage. Local folder for now; the interface stays the same when we move to S3."""
import hashlib
from pathlib import Path

from app.config import settings


def _root() -> Path:
    root = Path(settings.storage_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def save(content: bytes, project_id: int, filename: str) -> tuple[str, str]:
    """Store bytes; returns (file_key, sha256). Files are keyed by hash, so a
    re-upload of the same file is detected instead of stored twice."""
    digest = hashlib.sha256(content).hexdigest()
    suffix = Path(filename).suffix.lower() or ".bin"
    key = f"projects/{project_id}/{digest}{suffix}"
    path = _root() / key
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(content)
    return key, digest


def load(file_key: str) -> bytes:
    return (_root() / file_key).read_bytes()
