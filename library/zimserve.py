"""Read Kiwix ZIM files (Wikipedia, Stack Exchange, Arch Wiki) straight from the API.

Why serve instead of index: English Wikipedia is ~7 million articles. Embedding
that with nomic-embed-text on a 16 GB Mac would take weeks and the index would
be bigger than the archive. Kiwix ZIMs already carry their own full-text search
index, so we search and read them in place:

    GET /zim                          list the archives you have
    GET /zim/search?q=nmap&book=...   full-text search (all archives if no book)
    GET /zim/{book}/{path}            read a page (HTML, as Kiwix stores it)

The small security Stack Exchange sites and the ArchWiki are *also* converted
and indexed (see sources.py), so the RAG can quote them directly.
If you prefer a full browser UI, `kiwix-serve` or the Kiwix desktop app can open
the same files from library_data/zim/.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Dict, List
from urllib.parse import quote

from . import parts


def books() -> Dict[str, Path]:
    """Map book name (file name without date) -> path of the newest .zim."""
    out: Dict[str, Path] = {}
    zims = []
    for part in parts.available_parts():          # part 2 may be unplugged: serve what's here
        zims += sorted((parts.part_dir(part) / "zim").rglob("*.zim"))
    for f in zims:
        name = f.stem.rsplit("_", 1)[0] if f.stem[-7:-3].isdigit() else f.stem
        out[name] = f
    return out


@lru_cache(maxsize=32)
def _archive(path: str):
    from libzim.reader import Archive
    return Archive(path)


def search(query: str, book: str = "", limit: int = 10) -> List[dict]:
    from libzim.search import Query, Searcher
    results = []
    for name, path in books().items():
        if book and name != book:
            continue
        archive = _archive(str(path))
        if not archive.has_fulltext_index:
            continue
        result = Searcher(archive).search(Query().set_query(query))
        get = getattr(result, "get_results", None) or result.getResults   # libzim 4 / 3
        found = get(0, limit)
        for hit in found:
            if isinstance(hit, str):           # libzim 3 returns plain paths
                entry_path, snippet = hit, ""
                try:
                    title = archive.get_entry_by_path(hit).title
                except KeyError:
                    title = hit
            else:                              # libzim 4 returns SearchResult objects
                entry_path, title, snippet = hit.path, hit.title, hit.snippet
            results.append({"book": name, "title": title, "snippet": snippet,
                            "path": f"/zim/{name}/{quote(entry_path)}"})
    return results[: limit * 3]


def read(book: str, path: str):
    """Return (bytes, mimetype) for one entry, following redirects."""
    archive = _archive(str(books()[book]))
    entry = archive.get_entry_by_path(path)
    item = entry.get_item()            # get_item() follows redirects
    return bytes(item.content), item.mimetype


def router():
    from fastapi import APIRouter, HTTPException
    from fastapi.responses import Response

    r = APIRouter()

    @r.get("/zim")
    def list_books():
        return {name: path.name for name, path in books().items()}

    @r.get("/zim/search")
    def zim_search(q: str, book: str = "", limit: int = 10):
        try:
            return {"query": q, "results": search(q, book, limit)}
        except ImportError:
            raise HTTPException(500, "pip install -r requirements-library.txt to read ZIM files")

    @r.get("/zim/{book}/{path:path}")
    def zim_page(book: str, path: str):
        if book not in books():
            raise HTTPException(404, f"no archive named {book}")
        try:
            content, mimetype = read(book, path)
        except KeyError:
            raise HTTPException(404, "page not found in archive")
        return Response(content, media_type=mimetype)

    return r
