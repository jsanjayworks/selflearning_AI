"""FastAPI server for the Second Brain.

Run it:  uvicorn app:app --host 0.0.0.0 --port 8000
Then:
  POST /ingest            -> (re)index everything in the notes folder
  POST /chat {question, scope}  -> ask; scope is "all" (default), "notes" or "library"
  GET  /zim/search?q=...  -> full-text search in offline Wikipedia / Stack Exchange
  GET  /zim/{book}/{path} -> read a page from those archives
  GET  /                  -> health check

--host 0.0.0.0 lets you reach it from your own device over Tailscale/SSH.
"""
from fastapi import FastAPI
from pydantic import BaseModel
import brain
from library import zimserve

app = FastAPI(title="Second Brain")
app.include_router(zimserve.router())


class Query(BaseModel):
    question: str
    scope: str = "all"   # "all", "notes" or "library"


@app.get("/")
def health():
    return {"status": "alive", "hint": "POST /chat {\"question\": \"...\"}, or POST /ingest"}


@app.post("/ingest")
def ingest():
    count = brain.ingest()
    return {"status": "ok", "ingested": count}


@app.post("/chat")
def chat(q: Query):
    answer, sources = brain.ask(q.question, q.scope)
    return {"answer": answer, "sources": sources}
