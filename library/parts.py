"""Two storage parts: part 1 (capped, 120 GB by default) and part 2 (the rest).

Settings (in .env or the environment):

    LIBRARY_DIR       part 1 folder (default library_data/ in the repo)
    LIBRARY_PART1_GB  most part 1 may hold, index included (default 120)
    LIBRARY_DIR_2     part 2 folder, e.g. /Volumes/External/library_data
                      (unset = no part 2: what doesn't fit in part 1 is skipped)
    LIBRARY_PART2_GB  most part 2 may hold (default 0 = no limit)

Placement: sources are taken in priority order (core guides and foundations,
then the indexed Stack Exchange sites, then the search-only archives from
small to large, Wikipedia last) and each goes to part 1 while its estimated
footprint (download + markdown + index) still fits under the cap. The rest
goes to part 2. The search index (chroma_db) and the progress files always
live with part 1, so the brain works with only part 1 plugged in.

A source that is already on disk stays in the part it's in, so changing the
settings later never orphans a finished download.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional

from . import config
from .config import GB, NotEnoughSpace, ensure_space
from .sources import SOURCES, Source

INDEX_RATIO = 16.0     # index bytes per markdown byte (measured 3 Dec 2026: 66 MB of guides -> 1.07 GB)

# Rough "markdown size / raw size" per converter, only for planning before a
# source has been converted.
TEXT_RATIO = {
    "markdown": 1.0, "gtfobins": 1.2, "lolbas": 1.0, "attack": 0.5, "cwe": 0.8, "capec": 0.8,
    "kev": 1.5, "exploitdb": 1.0, "cve": 0.3, "manpages": 1.2, "rfc": 1.0, "plaintext": 1.0,
    "rst": 1.0, "zim": 1.5,
}


def _cap(env: str, default: str) -> float:
    return float(os.getenv(env, default) or 0)


PART1_DIR: Path = config.LIBRARY_DIR
PART2_DIR: Optional[Path] = config._path("LIBRARY_DIR_2", "") if os.getenv("LIBRARY_DIR_2") else None
CAP_GB = {1: _cap("LIBRARY_PART1_GB", "120"), 2: _cap("LIBRARY_PART2_GB", "0")}   # 0 = no limit


class PartMissing(Exception):
    """The source belongs to part 2, which isn't set up or isn't plugged in."""


def text_gb(src: Source) -> float:
    return src.est_gb * TEXT_RATIO.get(src.converter or "", 1.0) if src.converter else 0.0


def index_gb(src: Source) -> float:
    return text_gb(src) * INDEX_RATIO if (src.index and src.converter) else 0.0


def footprint_gb(src: Source) -> float:
    return src.est_gb + text_gb(src) + index_gb(src)


def priority(src: Source):
    optional = src.group == "optional"
    return (optional, optional and not src.index, src.est_gb if optional else 0)


def _present(part_dir: Optional[Path], src: Source) -> bool:
    if part_dir is None:
        return False
    return any((part_dir / sub / src.name).exists() for sub in ("raw", "zim", "md"))


def plan() -> Dict[str, int]:
    """Source name -> part number, for every known source."""
    order = sorted(SOURCES, key=priority)           # sorted() is stable: list order breaks ties
    out: Dict[str, int] = {}
    used = 0.0
    cap = CAP_GB[1]
    for s in order:
        if _present(PART2_DIR, s) and not _present(PART1_DIR, s):
            out[s.name] = 2
            continue
        fp = footprint_gb(s)
        if _present(PART1_DIR, s) or not cap or used + fp <= cap:
            out[s.name] = 1
            used += fp
        else:
            out[s.name] = 2
    return out


def part_of(src: Source) -> int:
    return plan().get(src.name, 1)       # sources not in the list (tests) live in part 1


def part_dir(part: int) -> Path:
    if part == 1:
        return PART1_DIR
    if PART2_DIR is None:
        raise PartMissing("it belongs in part 2, and LIBRARY_DIR_2 isn't set (see README: two storage parts)")
    if not PART2_DIR.exists() and not PART2_DIR.parent.exists():
        raise PartMissing(f"it lives in part 2 ({PART2_DIR}), which isn't plugged in")
    return PART2_DIR


def available_parts() -> List[int]:
    out = [1]
    try:
        part_dir(2)
        out.append(2)
    except PartMissing:
        pass
    return out


def root(src: Source) -> Path:
    return part_dir(part_of(src))


def raw_dir(src: Source) -> Path:
    return root(src) / ("zim" if src.kind == "kiwix" else "raw") / src.name


def md_dir(src: Source) -> Path:
    return root(src) / "md" / src.name


def partial_dir(src: Source) -> Path:
    """Half-finished downloads sit on the same disk they'll end up on."""
    return root(src) / "partial" / src.name


def used_bytes(part: int) -> int:
    d = part_dir(part)
    total = config.dir_size(d)
    if part == 1:
        try:
            config.DB_DIR.resolve().relative_to(d.resolve())
        except ValueError:                # the index lives outside part 1's folder: count it too
            total += config.dir_size(config.DB_DIR)
    return total


def ensure_room(part: int, path: Path, need_bytes: int, what: str) -> None:
    """Free-disk check plus the part's own cap."""
    ensure_space(path, need_bytes, what)
    cap = CAP_GB[part]
    if cap:
        used = used_bytes(part)
        if used + need_bytes > cap * GB:
            raise NotEnoughSpace(
                f"{what} would take part {part} over its {cap:.0f} GB limit "
                f"(using {used / GB:.1f} GB, needs about {need_bytes / GB:.1f} GB more). "
                f"Raise LIBRARY_PART{part}_GB or skip it with --only.")


def check_not_tracked() -> None:
    """Refuse to put library data where git could commit it.

    A folder inside the repo is fine only if .gitignore ignores it (the
    defaults are). GitHub refuses files over 100 MB, and this data is far too
    big for a git repo anyway: the repo holds the scripts, not the library.
    """
    import subprocess
    dirs = [PART1_DIR, config.DB_DIR] + ([PART2_DIR] if PART2_DIR else [])
    repo = config.REPO_ROOT.resolve()
    for d in dirs:
        d = d.resolve()
        try:
            d.relative_to(repo)
        except ValueError:
            continue                              # outside the repo: git can't see it
        if d == repo:
            raise SystemExit(f"Refusing to use the repo folder itself for library data ({d}).")
        try:
            r = subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", str(d) + "/"],
                               capture_output=True)
        except FileNotFoundError:
            return                                # no git installed: nothing can be committed
        if r.returncode == 1:                     # 0 = ignored, 1 = not ignored, 128 = not a repo
            raise SystemExit(
                f"Refusing to write library data to {d}: it's inside the repo and not in "
                f".gitignore, so it could end up in a commit. Add it to .gitignore or "
                f"choose a folder outside the repo.")
