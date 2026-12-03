"""Paths, settings and the free-disk-space guard shared by every step."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Read KEY=VALUE lines from .env without needing python-dotenv.

    Values already set in the real environment win.
    """
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(REPO_ROOT / ".env")


def _path(env: str, default: str) -> Path:
    p = Path(os.getenv(env, default)).expanduser()
    return p if p.is_absolute() else REPO_ROOT / p


# Everything the library downloads or builds lives under one folder that is
# kept out of git and away from your personal notes/.
LIBRARY_DIR = _path("LIBRARY_DIR", "library_data")
RAW_DIR = LIBRARY_DIR / "raw"          # untouched downloads, readable on their own
MD_DIR = LIBRARY_DIR / "md"            # converted markdown, one file per page/entry
ZIM_DIR = LIBRARY_DIR / "zim"          # Kiwix archives (Wikipedia, Stack Exchange, Arch Wiki)
STATE_DIR = LIBRARY_DIR / "state"      # download markers + index progress
START_HERE_SRC = Path(__file__).resolve().parent / "start_here"

DB_DIR = _path("DB_DIR", "chroma_db")  # same ChromaDB folder as your notes
LIBRARY_COLLECTION = os.getenv("LIBRARY_COLLECTION", "library")

# Never leave less than this much free space on the Mac (it's a friend's machine).
RESERVE_GB = float(os.getenv("LIBRARY_RESERVE_GB", "15"))

GB = 1024 ** 3


class NotEnoughSpace(Exception):
    pass


def free_bytes(path: Path) -> int:
    """Free bytes on the disk that holds `path` (or its nearest existing parent)."""
    p = path
    while not p.exists():
        p = p.parent
    return shutil.disk_usage(p).free


def ensure_space(path: Path, need_bytes: int, what: str) -> None:
    """Refuse cleanly if writing `need_bytes` would leave less than the reserve."""
    free = free_bytes(path)
    reserve = int(RESERVE_GB * GB)
    if need_bytes + reserve > free:
        raise NotEnoughSpace(
            f"Not enough disk for {what}: needs about {need_bytes / GB:.1f} GB "
            f"plus a {RESERVE_GB:.0f} GB safety reserve, but only {free / GB:.1f} GB is free. "
            f"Free some space, lower LIBRARY_RESERVE_GB, or skip it with --only."
        )


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def dir_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    for root, dirs, files in os.walk(path):
        for f in files:
            try:
                total += (Path(root) / f).lstat().st_size
            except OSError:
                pass
    return total
