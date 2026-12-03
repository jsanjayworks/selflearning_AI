"""Core RAG engine for the Second Brain.

This is the heart of the system:
  - it reads your notes, turns them into embeddings, and stores them
  - it answers questions by finding the most relevant notes and asking the LLM

The LLM + embeddings run on Ollama (on the Mac). Everything is configurable
via environment variables (see .env.example).
"""
import os
import sys
from pathlib import Path

import chromadb
from llama_index.core import (
    VectorStoreIndex,
    SimpleDirectoryReader,
    StorageContext,
    Settings,
)
from llama_index.llms.ollama import Ollama
from llama_index.embeddings.ollama import OllamaEmbedding
from llama_index.vector_stores.chroma import ChromaVectorStore

# Read .env (KEY=VALUE lines) so the settings below pick it up without extra packages.
_env = Path(__file__).resolve().parent / ".env"
if _env.is_file():
    for _line in _env.read_text().splitlines():
        if "=" in _line and not _line.lstrip().startswith("#"):
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

# --- Config (override any of these in your .env / environment) ---
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5")          # the "brain" that answers
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")  # turns text -> vectors
NOTES_DIR = os.getenv("NOTES_DIR", "notes")            # where your .md / .pdf notes live
DB_DIR = os.getenv("DB_DIR", "chroma_db")              # where the vector index is saved
COLLECTION = "second_brain"
LIBRARY_COLLECTION = os.getenv("LIBRARY_COLLECTION", "library")  # offline security library

# Register the models once; LlamaIndex uses these everywhere via Settings.
Settings.llm = Ollama(model=LLM_MODEL, base_url=OLLAMA_HOST, request_timeout=120.0)
Settings.embed_model = OllamaEmbedding(model_name=EMBED_MODEL, base_url=OLLAMA_HOST)

# Persistent vector store on disk, so your brain survives restarts.
_client = chromadb.PersistentClient(path=DB_DIR)
_collection = _client.get_or_create_collection(COLLECTION)
_vector_store = ChromaVectorStore(chroma_collection=_collection)
_library = _client.get_or_create_collection(LIBRARY_COLLECTION)
_library_store = ChromaVectorStore(chroma_collection=_library)


def ingest() -> int:
    """Read every note in NOTES_DIR, embed it, and store it. Returns #docs read."""
    docs = SimpleDirectoryReader(NOTES_DIR, recursive=True).load_data()
    storage = StorageContext.from_defaults(vector_store=_vector_store)
    VectorStoreIndex.from_documents(docs, storage_context=storage)
    return len(docs)


def _label(node) -> str:
    md = node.metadata
    if "lib_path" in md:  # a page from the offline library
        try:
            from library.lookup import page_path
            where = page_path(md["lib_path"])
        except ImportError:
            where = md["lib_path"]
        return f"{md.get('title', '')} [{md.get('source_title', '')}] {where}"
    return md.get("file_name", "unknown")


def _exact_pages(question: str):
    """Library pages the question names by ID (CVE numbers), read straight from disk."""
    try:
        from library import lookup
    except ImportError:
        return []
    from llama_index.core.schema import NodeWithScore, TextNode
    nodes = []
    for lib_path, meta, body in lookup.cve_pages(question):
        node = TextNode(text=body[:8000], metadata={
            "lib_path": lib_path, "source": "cve-list",
            "source_title": meta.get("source", "CVE List"), "title": meta.get("title", lib_path)})
        nodes.append(NodeWithScore(node=node, score=1.0))
    return nodes


def ask(question: str, scope: str = "all", top_k: int = 4):
    """Answer a question. scope: "notes", "library" or "all" (both).

    Returns (answer, [sources]). With "all", the best chunks from your notes and
    from the library are merged by relevance before the LLM sees them.
    """
    from llama_index.core import get_response_synthesizer

    stores = []
    if scope in ("notes", "all") and _collection.count():
        stores.append(_vector_store)
    if scope in ("library", "all") and _library.count():
        stores.append(_library_store)
    exact = _exact_pages(question) if scope in ("library", "all") else []
    if not stores and not exact:
        return "Nothing is indexed yet. Run `python brain.py ingest` (notes) or `python -m library index`.", []
    nodes = []
    for store in stores:
        index = VectorStoreIndex.from_vector_store(store)
        nodes += index.as_retriever(similarity_top_k=top_k).retrieve(question)
    nodes = sorted(nodes, key=lambda n: n.score or 0, reverse=True)[: max(top_k, 6 if len(stores) > 1 else top_k)]
    nodes = exact + nodes          # pages named by ID (e.g. CVE-2021-44228) go first
    resp = get_response_synthesizer().synthesize(question, nodes)
    sources = list(dict.fromkeys(_label(n) for n in nodes))
    return str(resp), sources


# Lets you use the brain straight from the terminal, no server needed:
#   python brain.py ingest          -> index your notes
#   python brain.py "my question"   -> ask it something (notes + library)
#   python brain.py --library "q"   -> only the offline library (--notes: only notes)
if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "ingest":
        n = ingest()
        print(f"Ingested {n} note(s) from '{NOTES_DIR}'.")
    else:
        scope = "all"
        if args and args[0] in ("--library", "--notes"):
            scope = args.pop(0)[2:]
        q = " ".join(args) or input("Ask your second brain: ")
        answer, srcs = ask(q, scope)
        print("\n" + answer + "\n")
        print("Sources:")
        for src in srcs or ["none"]:
            print("  -", src)
