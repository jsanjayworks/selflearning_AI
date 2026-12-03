# Second Brain 🧠

A private, local AI knowledge base. Drop in your notes, then chat with them —
answers come from **your** notes, with sources, and nothing leaves the machine.

**Stack:** FastAPI · LlamaIndex · ChromaDB (vector store) · Ollama (local LLM + embeddings)

```
Notes (.md / .pdf)  ->  chunk  ->  embed  ->  ChromaDB
Your question       ->  embed  ->  find top chunks  ->  LLM  ->  answer + sources
```

---

## 1. Prerequisites (on the machine that runs it — the Mac)

Install Ollama and pull the two models the brain uses:

```bash
# install Ollama (macOS)
curl -fsSL https://ollama.com/install.sh | sh    # or: brew install ollama

ollama pull qwen2.5            # the model that answers (swap for any you like)
ollama pull nomic-embed-text  # turns your notes into vectors
```

## 2. Set up the project

```bash
cd second-brain
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env           # tweak models/paths if you want
```

## 3. Add notes and index them

Put any `.md` or `.pdf` files in the `notes/` folder, then:

```bash
python brain.py ingest
```

## 4. Use it

**From the terminal (quickest test):**
```bash
python brain.py "what did I note about SQL injection?"
```

**As an API server:**
```bash
uvicorn app:app --host 0.0.0.0 --port 8000
```
Then from your own device:
```bash
curl -X POST localhost:8000/chat -H "Content-Type: application/json" \
     -d '{"question": "summarize my Linux notes"}'
```

---

## Running it on your friend's Mac (remote)

1. **Tailscale** on both machines (free) → gives the Mac an address you can reach.
2. **SSH** into the Mac, clone/copy this folder, do steps 1–3 above.
3. Start the server with `--host 0.0.0.0`, then hit `http://<mac-tailscale-ip>:8000`
   from your own device.
4. Keep it running after you log out: `tmux new -s brain` then start uvicorn inside it.

## Growing it later
- Swap `LLM_MODEL` in `.env` for a bigger model as you go.
- Add a web chat UI (e.g. point **Open WebUI** at this, or build a small page).
- Add auto-ingest (watch the notes folder) or connect it to an Obsidian vault.
