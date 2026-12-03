"""FastAPI server for the Second Brain.

Run it:  uvicorn app:app --host 0.0.0.0 --port 8000
Then:
  POST /ingest            -> (re)index everything in the notes folder
  POST /chat {question}   -> ask a question, get an answer + sources
  GET  /                  -> health check

--host 0.0.0.0 lets you reach it from your own device over Tailscale/SSH.
"""
from fastapi import FastAPI
from pydantic import BaseModel
import brain

app = FastAPI(title="Second Brain")


class Query(BaseModel):
    question: str


@app.get("/")
def health():
    return {"status": "alive", "hint": "POST /chat {\"question\": \"...\"}, or POST /ingest"}


@app.post("/ingest")
def ingest():
    count = brain.ingest()
    return {"status": "ok", "ingested": count}


@app.post("/chat")
def chat(q: Query):
    answer, sources = brain.ask(q.question)
    return {"answer": answer, "sources": sources}
