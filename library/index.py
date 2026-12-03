"""Index step: embed library markdown into its own ChromaDB collection.

* Separate collection ("library") in the same chroma_db folder as your notes,
  so the brain can search your notes, the library, or both.
* Batches of files; after each batch the progress is saved in
  library_data/state/index.sqlite, so you can stop it (Ctrl-C, reboot, Mac
  goes to sleep) and run the same command again to carry on.
* Changed files are re-embedded; unchanged ones are skipped.
* Checks free disk before starting and before every batch.
"""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path
from typing import Dict, Iterator, List, Tuple

from . import config, convert, parts
from .config import NotEnoughSpace, ensure_space, human
from .sources import Source

INDEX_RATIO = parts.INDEX_RATIO   # index bytes per markdown byte (measured, see parts.py)
CHUNK_SIZE = int(os.getenv("LIBRARY_CHUNK_SIZE", "512"))      # tokens per chunk
CHUNK_OVERLAP = int(os.getenv("LIBRARY_CHUNK_OVERLAP", "64"))
MAX_FILE_BYTES = 2_000_000     # don't embed single files bigger than this (raw stays readable)

STATE_DB = config.STATE_DIR / "index.sqlite"


def _db() -> sqlite3.Connection:
    STATE_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(STATE_DB)
    con.execute("""CREATE TABLE IF NOT EXISTS files (
        path TEXT PRIMARY KEY, source TEXT, size INTEGER, mtime REAL,
        chunks INTEGER, status TEXT)""")
    return con


def indexed_counts() -> Dict[str, int]:
    if not STATE_DB.exists():
        return {}
    con = _db()
    rows = con.execute("SELECT source, COUNT(*) FROM files WHERE status='done' GROUP BY source").fetchall()
    con.close()
    return dict(rows)


def embed_model():
    if os.getenv("LIBRARY_FAKE_EMBED"):        # only for testing without Ollama
        from llama_index.core.embeddings import MockEmbedding
        return MockEmbedding(embed_dim=768)
    from llama_index.embeddings.ollama import OllamaEmbedding
    return OllamaEmbedding(
        model_name=os.getenv("EMBED_MODEL", "nomic-embed-text"),
        base_url=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
        embed_batch_size=int(os.getenv("LIBRARY_EMBED_BATCH", "32")),
    )


def vector_store():
    import chromadb
    from llama_index.vector_stores.chroma import ChromaVectorStore
    client = chromadb.PersistentClient(path=str(config.DB_DIR))
    collection = client.get_or_create_collection(config.LIBRARY_COLLECTION)
    return collection, ChromaVectorStore(chroma_collection=collection)


def library_files(sources: List[Source]) -> Iterator[Tuple[str, Path]]:
    """(source name, its markdown folder), in whichever storage part it lives."""
    yield "start-here", config.MD_DIR / "start-here"
    for s in sources:
        if s.index and s.converter and convert.is_converted(s):
            try:
                yield s.name, parts.md_dir(s)
            except parts.PartMissing as e:
                print(f"Skipping {s.title}: {e}")


def _rel(name: str, folder: Path, f: Path) -> str:
    """Page id stored in the index: "<source>/<path inside it>", the same in either part."""
    return f"{name}/{f.relative_to(folder).as_posix()}"


def run(sources: List[Source], batch_files: int = 50) -> int:
    from llama_index.core import Document
    from llama_index.core.node_parser import SentenceSplitter

    convert.copy_start_here()
    con = _db()
    collection, store = vector_store()

    # Anything left "pending" by an interrupted run: remove its half-written vectors.
    pending = [r[0] for r in con.execute("SELECT path FROM files WHERE status='pending'")]
    for path in pending:
        collection.delete(where={"lib_path": path})
    con.execute("DELETE FROM files WHERE status='pending'")
    con.commit()

    known = {r[0]: (r[1], r[2]) for r in con.execute("SELECT path, size, mtime FROM files WHERE status='done'")}
    todo: List[Tuple[str, Path, str]] = []
    skipped = []
    for name, folder in library_files(sources):
        for f in sorted(folder.rglob("*.md")):
            st = f.stat()
            if st.st_size > MAX_FILE_BYTES:
                skipped.append(f)
                continue
            rel = _rel(name, folder, f)
            if known.get(rel) == (st.st_size, st.st_mtime):
                continue
            todo.append((name, f, rel))
    not_converted = [s.name for s in sources if s.index and s.converter and not convert.is_converted(s)]
    if not_converted:
        print(f"Not converted yet (run `python -m library convert` first): {', '.join(not_converted)}")
    if skipped:
        print(f"{len(skipped)} very large file(s) left out of the index (still readable in md/).")
    if not todo:
        print("Index is up to date.")
        return 0

    total_bytes = sum(f.stat().st_size for _, f, _ in todo)
    print(f"{len(todo)} file(s) to index, {human(total_bytes)} of text "
          f"-> about {human(total_bytes * INDEX_RATIO)} of index.")
    try:
        parts.ensure_room(1, config.DB_DIR, int(total_bytes * INDEX_RATIO), "the vector index")
    except NotEnoughSpace as e:
        print(f"REFUSED: {e}")
        return 1

    embedder = embed_model()
    splitter = SentenceSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    started, done_bytes, done_chunks = time.time(), 0, 0
    keys = ["lib_path", "source", "source_title", "title", "licence", "topics", "original", "source_url"]

    for start in range(0, len(todo), batch_files):
        batch = todo[start:start + batch_files]
        batch_bytes = sum(f.stat().st_size for _, f, _ in batch)
        try:
            ensure_space(config.DB_DIR, int(batch_bytes * INDEX_RATIO), "the next index batch")
        except NotEnoughSpace as e:
            print(f"STOPPED: {e}\nProgress so far is saved; run again after freeing space.")
            return 1
        docs, rows = [], []
        for name, f, rel in batch:
            meta, body = convert.parse_header(f.read_text("utf-8", "replace"))
            if rel in known:                      # changed since last time: replace it
                collection.delete(where={"lib_path": rel})
            st = f.stat()
            rows.append((rel, name, st.st_size, st.st_mtime))
            if len(body.strip()) < 50:
                continue
            md = {
                "lib_path": rel, "source": name,
                "source_title": meta.get("source", name), "title": meta.get("title", f.stem),
                "licence": meta.get("licence", ""), "topics": meta.get("topics", ""),
                "original": meta.get("original", ""), "source_url": meta.get("source_url", ""),
            }
            docs.append(Document(
                text=body, metadata=md, id_=rel,
                excluded_embed_metadata_keys=[k for k in keys if k not in ("title", "source_title")],
                excluded_llm_metadata_keys=["lib_path", "licence", "original", "topics", "source_url"],
            ))
        con.executemany("INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, 0, 'pending')", rows)
        con.commit()

        nodes = splitter.get_nodes_from_documents(docs)
        for n in nodes:                           # LlamaIndex copies every page's metadata into each
            for rel in n.relationships.values():  # chunk's neighbour links; Chroma stores and indexes
                for r in (rel if isinstance(rel, list) else [rel]):   # all of it. Drop the copies.
                    r.metadata = {}
        texts = [n.get_content(metadata_mode="embed") for n in nodes]
        if texts:
            vectors = embedder.get_text_embedding_batch(texts)
            for n, v in zip(nodes, vectors):
                n.embedding = v
            for i in range(0, len(nodes), 1000):
                store.add(nodes[i:i + 1000])
        per_file: Dict[str, int] = {}
        for n in nodes:
            per_file[n.metadata["lib_path"]] = per_file.get(n.metadata["lib_path"], 0) + 1
        con.executemany("UPDATE files SET status='done', chunks=? WHERE path=?",
                        [(per_file.get(r[0], 0), r[0]) for r in rows])
        con.commit()

        done_bytes += batch_bytes
        done_chunks += len(nodes)
        elapsed = time.time() - started
        rate = done_bytes / elapsed if elapsed else 0
        eta = (total_bytes - done_bytes) / rate if rate else 0
        print(f"  {min(start + batch_files, len(todo))}/{len(todo)} files, {done_chunks} chunks, "
              f"{done_chunks / elapsed:.1f} chunks/s, about {eta / 3600:.1f} h left", flush=True)
    con.close()
    print("Library index finished.")
    return 0
