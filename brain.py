"""Core RAG engine for the Second Brain.

This is the heart of the system:
  - it reads your notes, turns them into embeddings, and stores them
  - it answers questions by finding the most relevant notes and asking the LLM

The LLM + embeddings run on Ollama (on the Mac). Everything is configurable
via environment variables (see .env.example).
"""
import os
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

# --- Config (override any of these in your .env / environment) ---
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5")          # the "brain" that answers
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")  # turns text -> vectors
NOTES_DIR = os.getenv("NOTES_DIR", "notes")            # where your .md / .pdf notes live
DB_DIR = os.getenv("DB_DIR", "chroma_db")              # where the vector index is saved
COLLECTION = "second_brain"

# Register the models once; LlamaIndex uses these everywhere via Settings.
Settings.llm = Ollama(model=LLM_MODEL, base_url=OLLAMA_HOST, request_timeout=120.0)
Settings.embed_model = OllamaEmbedding(model_name=EMBED_MODEL, base_url=OLLAMA_HOST)

# Persistent vector store on disk, so your brain survives restarts.
_client = chromadb.PersistentClient(path=DB_DIR)
_collection = _client.get_or_create_collection(COLLECTION)
_vector_store = ChromaVectorStore(chroma_collection=_collection)


def ingest() -> int:
    """Read every note in NOTES_DIR, embed it, and store it. Returns #docs read."""
    docs = SimpleDirectoryReader(NOTES_DIR, recursive=True).load_data()
    storage = StorageContext.from_defaults(vector_store=_vector_store)
    VectorStoreIndex.from_documents(docs, storage_context=storage)
    return len(docs)


def ask(question: str):
    """Answer a question grounded in your notes. Returns (answer, [source files])."""
    index = VectorStoreIndex.from_vector_store(_vector_store)
    engine = index.as_query_engine(similarity_top_k=4)  # pull the 4 best-matching chunks
    resp = engine.query(question)
    sources = sorted({
        n.metadata.get("file_name", "unknown") for n in resp.source_nodes
    })
    return str(resp), sources


# Lets you use the brain straight from the terminal, no server needed:
#   python brain.py ingest          -> index your notes
#   python brain.py "my question"   -> ask it something
if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "ingest":
        n = ingest()
        print(f"Ingested {n} note(s) from '{NOTES_DIR}'.")
    else:
        q = " ".join(sys.argv[1:]) or input("Ask your second brain: ")
        answer, srcs = ask(q)
        print("\n" + answer + "\n")
        print("Sources:", ", ".join(srcs) if srcs else "none")
