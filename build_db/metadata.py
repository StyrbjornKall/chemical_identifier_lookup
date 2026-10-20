"""Helpers for the <db>.meta.json provenance sidecars next to every local db and cache."""

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def meta_path(db_path: Path) -> Path:
    return db_path.with_suffix(".meta.json")


def read_meta(db_path: Path) -> dict:
    path = meta_path(db_path)
    return json.loads(path.read_text()) if path.exists() else {}


def update_meta(db_path: Path, **fields) -> dict:
    """Merge `fields` into the sidecar of `db_path` (top-level keys are replaced)."""
    meta = read_meta(db_path) | fields
    meta_path(db_path).write_text(json.dumps(meta, indent=2, default=str) + "\n")
    return meta


def git_commit() -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
