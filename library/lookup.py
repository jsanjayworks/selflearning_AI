"""Exact lookups the vector search is bad at: "what is CVE-2021-44228?".

The CVE list is converted to one markdown page per CVE but not embedded (it
would add ~30 GB of index). When a question names CVE IDs, the brain reads
those pages straight from library_data/md/cve-list/<year>/<id>.md.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Tuple

from . import config, convert

CVE_ID = re.compile(r"\bCVE-(\d{4})-(\d{4,7})\b", re.IGNORECASE)
MAX_IDS = 5


def cve_pages(question: str) -> List[Tuple[str, dict, str]]:
    """Return (lib_path, header, body) for every CVE named in the question that we have."""
    out = []
    seen = set()
    for year, num in CVE_ID.findall(question):
        cve = f"CVE-{year}-{num}"
        if cve in seen:
            continue
        seen.add(cve)
        path: Path = config.MD_DIR / "cve-list" / year / f"{cve}.md"
        if path.is_file():
            meta, body = convert.parse_header(path.read_text("utf-8", "replace"))
            out.append((path.relative_to(config.MD_DIR).as_posix(), meta, body))
        if len(seen) >= MAX_IDS:
            break
    return out
