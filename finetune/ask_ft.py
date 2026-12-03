"""Ask the brain using the FINE-TUNED model, in the exact shape it was trained on.

This is the "switch between base and fine-tuned" wiring. brain.py keeps doing
plain RAG with whatever LLM_MODEL points at (unchanged). This module reuses the
same retrieval, but hands the retrieved pages to the fine-tuned model with the
same system prompt and context layout as the training data -- so the adapter
gets exactly what it learned on.

    # base model, plain RAG:
    python brain.py --library "how do I abuse SUID on find?"

    # fine-tuned model, trained format:
    python -m finetune.ask_ft "how do I abuse SUID on find?"
    #   (set FT_MODEL / LIBRARY_LLM_MODEL to the Ollama model name; default brain-qwen-ft)

Switching is just which command (or which model name) you call -- the notes and
the library index are shared, nothing is duplicated.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from finetune.prompt import SYSTEM, build_user_turn  # noqa: E402
from finetune.evaluate import ollama_chat, ollama_up  # noqa: E402


def retrieve(question: str, scope: str = "library", top_k: int = 4):
    """Get the same chunks brain.py would, as prompt.py-style dicts + source labels."""
    import brain
    stores = []
    if scope in ("library", "all") and brain._library.count():
        stores.append(brain._library_store)
    if scope in ("notes", "all") and brain._collection.count():
        stores.append(brain._vector_store)
    exact = brain._exact_pages(question) if scope in ("library", "all") else []
    from llama_index.core import VectorStoreIndex
    nodes = list(exact)
    for store in stores:
        idx = VectorStoreIndex.from_vector_store(store)
        nodes += idx.as_retriever(similarity_top_k=top_k).retrieve(question)
    nodes = sorted(nodes, key=lambda n: n.score or 0, reverse=True)[:max(top_k, 6)]
    chunks, sources = [], []
    for n in nodes:
        md = n.metadata
        chunks.append({"title": md.get("title", ""), "source_title": md.get("source_title", ""),
                       "source_url": md.get("source_url", ""), "text": n.get_content()})
        sources.append(brain._label(n))
    return chunks, list(dict.fromkeys(sources))


def ask_finetuned(question: str, model: str, host: str, scope: str = "library"):
    chunks, sources = retrieve(question, scope)
    if not chunks:
        return "Nothing is indexed yet. Run `python -m library index` first.", []
    user = build_user_turn(question, chunks)
    answer = ollama_chat(host, model, SYSTEM, user)
    if answer is None:
        return (f"Couldn't reach the model '{model}' at {host}. Is Ollama up and the model "
                f"created (`python -m finetune export`)?"), sources
    return answer, sources


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ask the brain with the fine-tuned model.")
    ap.add_argument("question", nargs="*")
    ap.add_argument("--model", default=os.getenv("FT_MODEL", os.getenv("LIBRARY_LLM_MODEL", "brain-qwen-ft")))
    ap.add_argument("--host", default=os.getenv("OLLAMA_HOST", "http://localhost:11434"))
    ap.add_argument("--scope", default="library", choices=["library", "notes", "all"])
    args = ap.parse_args(argv)
    q = " ".join(args.question) or input("Ask (fine-tuned): ")
    if not ollama_up(args.host):
        print(f"No Ollama at {args.host}. Start it on the Mac, then try again.")
        return
    answer, sources = ask_finetuned(q, args.model, args.host, args.scope)
    print("\n" + answer + "\n\nSources:")
    for s in sources or ["none"]:
        print("  -", s)


if __name__ == "__main__":
    main()
