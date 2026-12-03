"""Download step: fetch every source into library_data/raw/ (or zim/).

* Resumable: HTTP downloads continue from a .part file, git clones go to a
  temporary folder and are only moved into place when complete, rsync skips
  finished files. A source with a `.done` marker is skipped next time.
* Disk-safe: before every download (and every archive extraction) it checks
  free space and refuses that source cleanly if the download would leave less
  than LIBRARY_RESERVE_GB free.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Tuple

from . import config, parts
from .config import GB, NotEnoughSpace, ensure_space, human
from .sources import Source

USER_AGENT = "selflearning-ai-library/1.0 (offline study library)"
KIWIX_BASE = "https://download.kiwix.org/zim"
CHUNK = 1024 * 1024


# ----------------------------------------------------------------- helpers
def dest_for(src: Source) -> Path:
    """Where the source's raw files live: raw/ or zim/ in its storage part."""
    return parts.raw_dir(src)


def marker_for(src: Source) -> Path:
    return config.STATE_DIR / "downloads" / f"{src.name}.done"


def is_done(src: Source) -> bool:
    return marker_for(src).exists()


def read_marker(src: Source) -> dict:
    try:
        return json.loads(marker_for(src).read_text())
    except (OSError, ValueError):
        return {}


def write_marker(src: Source, **info) -> None:
    m = marker_for(src)
    m.parent.mkdir(parents=True, exist_ok=True)
    info.setdefault("downloaded", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    info.setdefault("url", src.url)
    m.write_text(json.dumps(info, indent=2))


def _request(url: str, method: str = "GET", headers: Optional[dict] = None):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT, **(headers or {})})
    return urllib.request.urlopen(req, timeout=60)


def fetch_text(url: str) -> str:
    with _request(url) as r:
        return r.read().decode("utf-8", "replace")


def remote_size(url: str) -> Optional[int]:
    try:
        with _request(url, "HEAD") as r:
            n = r.headers.get("Content-Length")
            return int(n) if n else None
    except (urllib.error.URLError, ValueError, OSError):
        return None


def http_download(url: str, out: Path, size: Optional[int] = None, retries: int = 5) -> Path:
    """Download `url` to `out`, resuming from `out.part` after any interruption."""
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        return out
    part = out.with_name(out.name + ".part")
    size = size if size is not None else remote_size(url)
    have = part.stat().st_size if part.exists() else 0
    ensure_space(out.parent, max((size or 0) - have, 0), f"downloading {out.name}")

    attempt = 0
    while True:
        have = part.stat().st_size if part.exists() else 0
        if size is not None and have >= size:
            break
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            with _request(url, headers=headers) as r:
                if have and r.status != 206:      # server ignored Range: start again
                    have = 0
                    part.unlink(missing_ok=True)
                mode = "ab" if have else "wb"
                last = time.time()
                with open(part, mode) as f:
                    while True:
                        block = r.read(CHUNK)
                        if not block:
                            break
                        f.write(block)
                        have += len(block)
                        if time.time() - last > 10:
                            pct = f" ({have / size:.0%})" if size else ""
                            print(f"    {out.name}: {human(have)}{pct}", flush=True)
                            last = time.time()
            if size is None or have >= size:
                break
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            attempt += 1
            if attempt > retries:
                raise RuntimeError(f"download of {url} kept failing ({e}); run again to resume") from e
            wait = min(60, 5 * attempt)
            print(f"    connection problem ({e}); retrying in {wait}s, resuming at {human(have)}", flush=True)
            time.sleep(wait)
    part.rename(out)
    return out


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(16 * CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def _archive_unpacked_size(path: Path) -> int:
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            return sum(i.file_size for i in z.infolist())
    if tarfile.is_tarfile(path):
        with tarfile.open(path) as t:
            return sum(m.size for m in t.getmembers())
    return 0


def _safe_target(base: Path, name: str) -> Path:
    target = (base / name).resolve()
    if base.resolve() not in target.parents and target != base.resolve():
        raise RuntimeError(f"refusing to extract {name!r} outside {base}")
    return target


def extract(archive: Path, into: Path) -> None:
    """Unpack zip/tar archives (and a zip nested inside a zip, as the CVE list ships)."""
    ensure_space(into, _archive_unpacked_size(archive), f"unpacking {archive.name}")
    into.mkdir(parents=True, exist_ok=True)
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                _safe_target(into, info.filename)
            z.extractall(into)
            names = [i.filename for i in z.infolist()]
    else:
        with tarfile.open(archive) as t:
            members = []
            for m in t.getmembers():
                if m.issym() or m.islnk() or m.isdev():
                    continue
                _safe_target(into, m.name)
                members.append(m)
            t.extractall(into, members=members)
            names = [m.name for m in members]
    for name in names:
        inner = into / name
        if name.endswith(".zip") and inner.is_file():
            extract(inner, inner.parent)
            inner.unlink()


def need_tool(tool: str, hint: str) -> str:
    path = shutil.which(tool)
    if not path:
        raise RuntimeError(f"`{tool}` is not installed. {hint}")
    return path


# -------------------------------------------------------------- per kind
def get_git(src: Source, update: bool) -> dict:
    need_tool("git", "Install it with `brew install git` or `xcode-select --install`.")
    dest = dest_for(src)
    if (dest / ".git").exists():
        if update:
            print(f"    updating {src.name}")
            subprocess.run(["git", "-C", str(dest), "fetch", "--depth", "1", "origin"], check=True)
            subprocess.run(["git", "-C", str(dest), "reset", "--hard", "FETCH_HEAD"], check=True)
        commit = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"],
                                capture_output=True, text=True).stdout.strip()
        return {"commit": commit}

    ensure_space(dest.parent, int(src.est_gb * GB), f"cloning {src.title}")
    tmp = dest.with_name(f".{src.name}.partial")
    if tmp.exists():
        shutil.rmtree(tmp)                     # half-finished clone from an earlier run
    tmp.parent.mkdir(parents=True, exist_ok=True)
    if src.sparse:
        # Blobless + sparse: only the files we need (e.g. *.md, no images) come down.
        subprocess.run(["git", "clone", "--depth", "1", "--filter=blob:none", "--no-checkout",
                        src.url, str(tmp)], check=True)
        subprocess.run(["git", "-C", str(tmp), "config", "core.sparseCheckout", "true"], check=True)
        (tmp / ".git" / "info").mkdir(parents=True, exist_ok=True)
        (tmp / ".git" / "info" / "sparse-checkout").write_text("\n".join(src.sparse) + "\n")
        subprocess.run(["git", "-C", str(tmp), "checkout"], check=True)
    else:
        subprocess.run(["git", "clone", "--depth", "1", src.url, str(tmp)], check=True)
    tmp.rename(dest)
    commit = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    return {"commit": commit}


def get_http(src: Source, url: Optional[str] = None, size: Optional[int] = None) -> dict:
    url = url or src.url
    dest = dest_for(src)
    fname = url.rstrip("/").split("/")[-1].split("?")[0]
    downloads = parts.partial_dir(src)
    file = http_download(url, downloads / fname, size)
    dest.mkdir(parents=True, exist_ok=True)
    if zipfile.is_zipfile(file) or (fname.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz"))
                                     and tarfile.is_tarfile(file)):
        extract(file, dest)
        file.unlink()                           # the unpacked copy is what we keep
    else:
        ensure_space(dest, 0, f"moving {fname}")
        shutil.move(str(file), str(dest / fname))
    return {"url": url, "file": fname}


def get_github_release(src: Source) -> dict:
    api = f"https://api.github.com/repos/{src.url}/releases/latest"
    data = json.loads(fetch_text(api))
    rx = re.compile(src.options["asset_regex"])
    assets = [a for a in data.get("assets", []) if rx.search(a["name"])]
    if not assets:
        raise RuntimeError(f"no release asset matching {rx.pattern} in {src.url} {data.get('tag_name')}")
    a = assets[0]
    print(f"    {a['name']} ({human(a['size'])})")
    info = get_http(src, a["browser_download_url"], a["size"])
    info["release"] = data.get("tag_name", "")
    return info


def get_python_docs(src: Source) -> dict:
    page = fetch_text(src.url)
    m = re.search(r'href="([^"]*python-[\d.]+-docs-text\.tar\.bz2)"', page)
    if not m:
        raise RuntimeError("couldn't find the plain-text docs link on docs.python.org/3/download.html")
    url = urllib.request.urljoin(src.url, m.group(1))
    return get_http(src, url)


def get_rsync(src: Source) -> dict:
    need_tool("rsync", "macOS ships rsync; on Linux install it with your package manager.")
    dest = dest_for(src)
    dest.mkdir(parents=True, exist_ok=True)
    have = config.dir_size(dest)
    ensure_space(dest, max(int(src.est_gb * GB) - have, 0), f"syncing {src.title}")
    # rsync is resumable by nature: finished files are skipped on the next run.
    subprocess.run(["rsync", "-az", src.url, str(dest) + "/"], check=True)
    return {"url": src.url}


ZIM_RE = r"{name}_(\d{{4}}-\d{{2}})\.zim"


def latest_zim(category: str, name: str) -> Tuple[str, str]:
    """Newest `<name>_YYYY-MM.zim` in a download.kiwix.org folder -> (url, filename)."""
    listing = fetch_text(f"{KIWIX_BASE}/{category}/")
    rx = re.compile(ZIM_RE.format(name=re.escape(name)))
    found = sorted({(m.group(1), m.group(0)) for m in rx.finditer(listing)})
    if not found:
        raise RuntimeError(f"no {name}_*.zim in {KIWIX_BASE}/{category}/ (name changed?)")
    fname = found[-1][1]
    return f"{KIWIX_BASE}/{category}/{fname}", fname


def get_kiwix(src: Source) -> dict:
    url, fname = latest_zim(src.url, src.options["zim"])
    size = remote_size(url)
    print(f"    {fname} ({human(size) if size else 'size unknown'})")
    dest = dest_for(src)
    file = http_download(url, parts.partial_dir(src) / fname, size)
    # Kiwix publishes a .sha256 next to each file; check it when we can reach it.
    try:
        expected = fetch_text(url + ".sha256").split()[0].lower()
        print("    checking sha256 ...", flush=True)
        if sha256_of(file) != expected:
            file.unlink()
            raise RuntimeError(f"{fname} failed its checksum; deleted it, run again to re-download")
    except (urllib.error.URLError, IndexError, OSError):
        print("    (no checksum file reachable; skipped verification)")
    dest.mkdir(parents=True, exist_ok=True)
    for old in dest.glob("*.zim"):             # keep only the newest edition
        if old.name != fname:
            old.unlink()
    shutil.move(str(file), str(dest / fname))
    return {"url": url, "file": fname}


def download(src: Source, update: bool = False) -> str:
    if is_done(src) and not (update and src.kind == "git"):
        return "already downloaded"
    part = parts.part_of(src)
    dest = dest_for(src)                     # raises PartMissing if part 2 isn't there
    have = config.dir_size(dest)
    parts.ensure_room(part, dest.parent, max(int(src.est_gb * GB) - have, 0),
                      f"{src.title} (part {part})")
    kind = src.kind
    if kind == "git":
        info = get_git(src, update)
    elif kind == "http":
        info = get_http(src)
    elif kind == "github_release":
        info = get_github_release(src)
    elif kind == "python_docs":
        info = get_python_docs(src)
    elif kind == "rsync":
        info = get_rsync(src)
    elif kind == "kiwix":
        info = get_kiwix(src)
    else:
        raise ValueError(f"unknown kind {kind}")
    info["bytes"] = config.dir_size(dest_for(src))
    write_marker(src, **info)
    return f"done ({human(info['bytes'])})"


def run(sources: List[Source], update: bool = False) -> int:
    failed = 0
    for src in sources:
        print(f"[{src.group}] {src.title} ...", flush=True)
        try:
            print(f"    {download(src, update)}")
        except (NotEnoughSpace, parts.PartMissing) as e:
            failed += 1
            print(f"    SKIPPED: {e}")
        except (RuntimeError, subprocess.CalledProcessError, urllib.error.URLError, OSError) as e:
            failed += 1
            print(f"    FAILED: {e}  (run the same command again to retry/resume)")
    for p in parts.available_parts():
        print(f"\nPart {p} ({parts.part_dir(p)}): free disk {human(config.free_bytes(parts.part_dir(p)))}")
    if failed:
        print(f"{failed} source(s) didn't finish; see messages above.")
    return 1 if failed else 0
